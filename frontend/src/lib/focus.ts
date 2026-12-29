import { useCallback, useEffect, useRef, useState } from "react";
import { notifyManager, useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { ApiError, get, post, put } from "./api";
import { clearDraft, readDraft, setActiveMarker, writeDraft, type Draft, type PendingSave } from "./focusStore";
import { FocusMode } from "./pages";
import type { Me, PracticeSession, Question } from "./types";

export const sessionKey = (id: string) => ["practice-session", id];

/** `quiet`: no success message, for screens where the button itself shows the state. */
export function useBookmark(key: unknown[], quiet = false) {
  const qc = useQueryClient();
  const flip = (id: string, bookmarked: boolean) =>
    qc.setQueryData<PracticeSession>(key, (s) => s && { ...s, questions: s.questions?.map((x) => (x.id === id ? { ...x, bookmarked } : x)) });
  return useMutation({
    mutationFn: ({ q }: { q: Question }) => post("/practice/bookmarks", { kind: "practice", question_id: q.id, bookmarked: !q.bookmarked }),
    onMutate: ({ q }) => { flip(q.id, !q.bookmarked); },
    onSuccess: (_d, { q }) => { if (!quiet) toast.success(q.bookmarked ? "Bookmark removed" : "Bookmarked"); },
    onError: (e: Error, { q }) => { toast.error(e.message); flip(q.id, !!q.bookmarked); },
  });
}

/** Locks the app to a session the server has just started. The screen's code and data are loaded first, so the switch
 *  is a single step with no blank page in between. */
export function useEnterFocus() {
  const qc = useQueryClient();
  return useCallback(async (id: string) => {
    await Promise.all([
      FocusMode.preload(),
      qc.fetchQuery({ queryKey: sessionKey(id), queryFn: () => get<PracticeSession>(`/practice/sessions/${id}`), staleTime: 0 }),
      qc.cancelQueries({ queryKey: ["me"] }),
    ]);
    qc.setQueryData<Me | null>(["me"], (m) => m && { ...m, active_practice_id: id });
  }, [qc]);
}

/** Lifts the lock, once the server has confirmed the submit or exit. The result, if any, is shown in the same step. */
export function useLeaveFocus() {
  const qc = useQueryClient();
  return useCallback(async (id: string, result?: PracticeSession) => {
    clearDraft(id);
    setActiveMarker(null);
    await qc.cancelQueries({ queryKey: ["me"] });
    // Dashboard, analytics, weak areas, revisions, activity… all read the new attempts next time they are shown.
    void qc.invalidateQueries({ predicate: (q) => q.queryKey[0] !== "practice-session" && q.queryKey[0] !== "me" });
    notifyManager.batch(() => {
      if (result) qc.setQueryData(sessionKey(id), result);
      qc.setQueryData<Me | null>(["me"], (m) => m && { ...m, active_practice_id: null });
    });
  }, [qc]);
}

export type SaveState = "saved" | "saving" | "offline";
const RETRY_MS = 5000;

/**
 * Sends answers and marks to the server. Every change is first written to this device and stays there until the server
 * confirms it, so a refresh, a crash or a lost connection never loses an answer. Failed saves are retried on a timer
 * and when the connection returns.
 */
export function useAnswerSync(sid: string, initial: Draft, onRefused: (status: number) => void) {
  const draft = useRef<Draft>(initial);
  const [state, setState] = useState<SaveState>(Object.keys(initial.pending).length ? "saving" : "saved");
  const running = useRef<Promise<void> | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout>>();
  const refused = useRef(onRefused);
  refused.current = onRefused;
  const alive = useRef(true);

  const persist = useCallback(() => writeDraft(sid, draft.current), [sid]);

  /** Resolves when everything is on the server; rejects with the reason if something could not be saved. */
  const flush = useCallback((): Promise<void> => {
    clearTimeout(timer.current);
    if (running.current) return running.current.then(() => (Object.keys(draft.current.pending).length ? flush() : undefined));
    const run = async () => {
      setState("saving");
      for (let ids = Object.keys(draft.current.pending); ids.length; ids = Object.keys(draft.current.pending)) {
        const qid = ids[0];
        const sent = draft.current.pending[qid];
        const seconds = Math.min(3600, sent.seconds);
        try {
          await put(`/practice/sessions/${sid}/questions/${qid}/response`, {
            time_seconds: seconds,
            ...(sent.answer === null ? { clear: true } : sent.answer !== undefined ? { answer: sent.answer } : {}),
            ...(sent.marked !== undefined ? { marked_for_review: sent.marked } : {}),
          });
        } catch (e) {
          if (e instanceof ApiError && e.status === 422) {
            toast.error(`One answer was not accepted: ${e.message}`); // retrying the same value cannot succeed
          } else {
            setState("offline");
            if (alive.current) timer.current = setTimeout(() => { flush().catch(() => undefined); }, RETRY_MS);
            // 401: signed out meanwhile. 404/409: finished or removed elsewhere.
            if (e instanceof ApiError && [401, 404, 409].includes(e.status)) refused.current(e.status);
            throw e;
          }
        }
        // Keep whatever changed while the request was on its way.
        const now = draft.current.pending[qid];
        const left: PendingSave = { seconds: Math.max(0, now.seconds - seconds) };
        if (now.answer !== sent.answer) left.answer = now.answer;
        if (now.marked !== sent.marked) left.marked = now.marked;
        if (left.seconds || "answer" in left || "marked" in left) draft.current.pending[qid] = left;
        else delete draft.current.pending[qid];
        persist();
      }
      setState("saved");
    };
    const p = run().finally(() => { running.current = null; });
    running.current = p;
    return p;
  }, [persist, sid]);

  const schedule = useCallback((ms: number) => {
    clearTimeout(timer.current);
    timer.current = setTimeout(() => { flush().catch(() => undefined); }, ms);
  }, [flush]);

  const queue = useCallback((qid: string, change: Partial<PendingSave>, delay = 0) => {
    const prev = draft.current.pending[qid];
    draft.current.pending[qid] = { ...prev, ...change, seconds: (prev?.seconds ?? 0) + (change.seconds ?? 0) };
    persist();
    schedule(delay);
  }, [persist, schedule]);

  const setPosition = useCallback((position: number) => { draft.current.position = position; persist(); }, [persist]);
  const setElapsed = useCallback((elapsed: number) => { draft.current.elapsed = elapsed; persist(); }, [persist]);

  useEffect(() => {
    alive.current = true;
    if (Object.keys(draft.current.pending).length) schedule(0);
    const online = () => { if (Object.keys(draft.current.pending).length) schedule(0); };
    window.addEventListener("online", online);
    return () => { alive.current = false; window.removeEventListener("online", online); clearTimeout(timer.current); };
  }, [schedule]);

  return { queue, flush, setPosition, setElapsed, state };
}

export function initialDraft(s: PracticeSession): Draft {
  const local = readDraft(s.id);
  const n = s.questions?.length ?? 0;
  const firstUnseen = Math.max(0, s.questions?.findIndex((q) => !q.response?.visited) ?? 0);
  const ids = new Set(s.questions?.map((q) => q.id));
  return {
    position: Math.min(Math.max(0, local?.position ?? s.position ?? firstUnseen), Math.max(0, n - 1)),
    elapsed: Math.max(s.elapsed_seconds, local?.elapsed ?? 0),
    pending: Object.fromEntries(Object.entries(local?.pending ?? {}).filter(([k]) => ids.has(k))),
  };
}
