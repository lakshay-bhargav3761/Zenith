import { memo, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle, ArrowLeft, ArrowRight, Bookmark, BookmarkCheck, Clock, CloudOff, Eraser, Flag, Layers, LayoutGrid, LogOut, Send,
} from "lucide-react";
import { toast } from "sonner";
import { ApiError, get, post } from "@/lib/api";
import { initialDraft, sessionKey, useAnswerSync, useBookmark, useLeaveFocus } from "@/lib/focus";
import { allowExit } from "@/lib/focusStore";
import type { PracticeSession, Question } from "@/lib/types";
import { clock, cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Badge, Card, Dialog } from "@/components/ui/misc";
import { LoadingScreen, LogoMark } from "@/components/brand";
import { QuestionView } from "@/components/QuestionView";
import { RichText } from "@/components/RichText";

const MAX_ELAPSED = 6 * 3600; // the most the server records for one session

/** Loads the active session. Nothing here offers a way out except a finished session or one that no longer exists. */
export default function FocusMode({ id }: { id: string }) {
  const leave = useLeaveFocus();
  const { data: s, error, refetch, isFetching } = useQuery({
    queryKey: sessionKey(id), queryFn: () => get<PracticeSession>(`/practice/sessions/${id}`), staleTime: Infinity,
  });
  const over = s?.status === "completed" || (error instanceof ApiError && error.status === 404) || (s && !s.questions?.length);
  useEffect(() => {
    if (over) void leave(id); // submitted in another tab, or removed: there is nothing left to be locked to
  }, [over, leave, id]);

  if (over || (!s && !error)) return <LoadingScreen />;
  if (!s) {
    return (
      <div className="grid min-h-dvh place-items-center bg-bg p-6">
        <Card className="max-w-md p-7 text-center">
          <AlertTriangle className="mx-auto size-7 text-warning" />
          <h1 className="mt-3 text-lg font-semibold text-fg">Your practice session could not be loaded</h1>
          <p className="mt-2 text-sm text-fg-2">Your answers are safe and the session is still active. {(error as Error).message}</p>
          <Button className="mt-5" loading={isFetching} onClick={() => refetch()}>Try again</Button>
        </Card>
      </div>
    );
  }
  return <Player s={s} />;
}

/** The clock owns its own state, so the question, options and palette do not re-render every second. */
const SessionClock = memo(function SessionClock({ sessionId, start, limit, onTick, onExpire }: {
  sessionId: string; start: number; limit: number | null; onTick: (elapsed: number) => void; onExpire: () => void;
}) {
  const [elapsed, setElapsed] = useState(start);
  const cb = useRef({ onTick, onExpire });
  cb.current = { onTick, onExpire };
  const [began] = useState(() => Date.now() - start * 1000); // wall-clock based: a throttled background tab does not lose time
  useEffect(() => {
    const t = setInterval(() => {
      const e = Math.floor((Date.now() - began) / 1000);
      cb.current.onTick(e);
      setElapsed(e);
    }, 1000);
    return () => clearInterval(t);
  }, [began]);
  useEffect(() => {
    if (elapsed > start && elapsed % 15 === 0) post(`/practice/sessions/${sessionId}/progress`, { elapsed_seconds: Math.min(MAX_ELAPSED, elapsed) }).catch(() => undefined);
  }, [elapsed, sessionId, start]);
  const remaining = limit ? limit - elapsed : null;
  const expired = remaining !== null && remaining <= 0;
  useEffect(() => { if (expired) cb.current.onExpire(); }, [expired]);
  return (
    <span className={cn("flex min-w-[6.5rem] items-center justify-center gap-2 rounded-xl border px-3 py-2 text-base font-semibold tabular-nums sm:text-lg",
      remaining !== null && remaining < 60 ? "border-danger text-danger" : "border-line-strong text-fg")} role="timer" aria-label={remaining !== null ? "Time remaining" : "Time elapsed"}>
      <Clock className="size-4 shrink-0" /> {clock(remaining !== null ? Math.max(0, remaining) : elapsed)}
    </span>
  );
});

/** "Questions 5 to 8": the ones that belong to the passage on screen. */
function span(questions: Question[], groupId: string) {
  const at = questions.flatMap((x, i) => (x.group_id === groupId ? [i + 1] : []));
  return at.length > 1 ? `Questions ${at[0]} to ${at[at.length - 1]}` : `Question ${at[0]}`;
}

type Panel = "palette" | "submit" | "exit" | null;

function Player({ s }: { s: PracticeSession }) {
  const qc = useQueryClient();
  const nav = useNavigate();
  const leave = useLeaveFocus();
  const questions = s.questions as Question[];
  const groups = useMemo(() => Object.fromEntries((s.groups ?? []).map((g) => [g.id, g])), [s.groups]);

  // Server state, with changes this device could not send yet laid over it.
  const [init] = useState(() => initialDraft(s));
  const [idx, setIdx] = useState(init.position);
  const [answers, setAnswers] = useState<Record<string, string | null>>(() => Object.fromEntries(questions.map((q) => {
    const p = init.pending[q.id];
    return [q.id, p && p.answer !== undefined ? p.answer : q.response?.answer ?? null];
  })));
  const [marks, setMarks] = useState<Record<string, boolean>>(() => Object.fromEntries(questions.map((q) => [q.id, init.pending[q.id]?.marked ?? !!q.response?.marked_for_review])));
  const [visited, setVisited] = useState<Record<string, boolean>>(() => Object.fromEntries(questions.map((q, i) => [q.id, i === init.position || !!q.response?.visited || q.id in init.pending])));
  const [panel, setPanel] = useState<Panel>(null);
  const [timeUp, setTimeUp] = useState(false);

  const onRefused = useCallback((status: number) => {
    void qc.invalidateQueries({ queryKey: status === 401 ? ["me"] : sessionKey(s.id) }); // sign in again, or see that it is over
  }, [qc, s.id]);
  const onFail = (e: Error) => { if (e instanceof ApiError && [401, 404, 409].includes(e.status)) onRefused(e.status); };
  const sync = useAnswerSync(s.id, init, onRefused);
  const elapsed = useRef(init.elapsed);
  const since = useRef(Date.now());
  const scroller = useRef<HTMLDivElement>(null);
  const bookmark = useBookmark(sessionKey(s.id), true);
  const q = questions[idx];

  /** Seconds on the current question since they were last counted. */
  const spent = () => {
    const sec = Math.min(3600, Math.round((Date.now() - since.current) / 1000));
    since.current = Date.now();
    return sec;
  };
  const progress = () => ({ elapsed_seconds: Math.min(MAX_ELAPSED, s.timer_seconds ? Math.min(elapsed.current, s.timer_seconds) : elapsed.current), position: idx });

  const submit = useMutation({
    mutationFn: async () => {
      sync.queue(q.id, { seconds: spent() });
      await sync.flush(); // every answer must be on the server before it is scored
      return post<PracticeSession>(`/practice/sessions/${s.id}/submit`, progress());
    },
    onSuccess: async (res) => {
      await leave(s.id, res);
      window.scrollTo({ top: 0 });
    },
    onError: onFail,
  });
  const exit = useMutation({
    mutationFn: async () => {
      sync.queue(q.id, { seconds: spent() });
      await sync.flush();
      await post(`/practice/sessions/${s.id}/exit`, progress());
    },
    onSuccess: async () => {
      await qc.invalidateQueries({ queryKey: sessionKey(s.id), refetchType: "none" });
      allowExit(s.id); // the lock lifts itself when this navigation arrives
      nav(s.revision ? "/revision" : "/practice-generator", { replace: true });
      toast.info(s.revision ? "Revision saved without submitting. Resume it from the Revision Planner." : "Session saved without submitting. Resume it from Saved practice sessions.");
    },
    onError: onFail,
  });
  const locked = timeUp || submit.isPending || exit.isPending;

  const onTick = useCallback((e: number) => { elapsed.current = e; sync.setElapsed(e); }, [sync.setElapsed]);
  const onExpire = useCallback(() => { setPanel(null); setTimeUp(true); }, []);
  const submitRef = useRef(submit);
  submitRef.current = submit;
  useEffect(() => {
    if (!timeUp) return;
    if (!submitRef.current.isPending) submitRef.current.mutate();
    const t = setInterval(() => { if (submitRef.current.isError) submitRef.current.mutate(); }, 10_000);
    return () => clearInterval(t);
  }, [timeUp]);

  useEffect(() => {
    const h = (e: BeforeUnloadEvent) => { e.preventDefault(); };
    window.addEventListener("beforeunload", h);
    return () => window.removeEventListener("beforeunload", h);
  }, []);

  function go(n: number) {
    if (locked || n < 0 || n >= questions.length) return;
    setPanel(null);
    if (n === idx) return;
    sync.queue(q.id, { seconds: spent() });
    sync.setPosition(n);
    post(`/practice/sessions/${s.id}/progress`, { ...progress(), position: n }).catch(() => undefined);
    setIdx(n);
    setVisited((v) => ({ ...v, [questions[n].id]: true }));
    scroller.current?.scrollTo({ top: 0 });
  }
  function answer(a: string) {
    if (locked) return;
    const value = a.trim() ? a : null;
    setAnswers((x) => ({ ...x, [q.id]: value }));
    sync.queue(q.id, { answer: value, seconds: spent() }, q.qtype === "mcq" ? 0 : 500);
  }
  function toggleMark() {
    const m = !marks[q.id];
    setMarks((x) => ({ ...x, [q.id]: m }));
    sync.queue(q.id, { marked: m, seconds: spent() });
  }
  function open(p: Panel) {
    submit.reset();
    exit.reset();
    setPanel(p);
  }

  // Stable callback for the memoised question: it always calls the latest handler.
  const latest = useRef(answer);
  latest.current = answer;
  const onAnswer = useCallback((a: string) => latest.current(a), []);

  // ← → move, 1–4 choose
  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || panel || e.altKey || e.ctrlKey || e.metaKey) return;
      if (e.key === "ArrowRight") go(idx + 1);
      else if (e.key === "ArrowLeft") go(idx - 1);
      else if (q.qtype === "mcq" && ["1", "2", "3", "4"].includes(e.key)) answer("ABCD"[Number(e.key) - 1]);
    };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  });

  const answeredCount = questions.filter((x) => answers[x.id]).length;
  const markedCount = questions.filter((x) => marks[x.id]).length;
  const group = q.group_id ? groups[q.group_id] : null;
  const hasGroups = (s.groups?.length ?? 0) > 0; // keep the two-column layout for every question, so moving does not reflow

  const palette = (
    <div>
      <div className="grid grid-cols-6 gap-2 lg:grid-cols-5">
        {questions.map((x, i) => {
          const a = !!answers[x.id], m = marks[x.id], v = visited[x.id];
          return (
            <button key={x.id} onClick={() => go(i)} aria-label={`Question ${i + 1}${a ? ", answered" : v ? ", not answered" : ", not visited"}${m ? ", marked for review" : ""}`}
              aria-current={i === idx ? "true" : undefined}
              className={cn("relative grid aspect-square place-items-center rounded-lg border text-sm font-semibold tabular-nums transition-colors",
                m ? "border-info bg-info/15 text-info" : a ? "border-success bg-success/15 text-success" : v ? "border-danger/60 text-danger" : "border-line text-fg-3",
                i === idx && "ring-2 ring-gold ring-offset-2 ring-offset-[var(--surface)]")}>
              {i + 1}
              {m && a && <span className="absolute right-0.5 top-0.5 size-1.5 rounded-full bg-success" />}
            </button>
          );
        })}
      </div>
      <ul className="mt-5 grid grid-cols-2 gap-x-3 gap-y-2 text-xs text-fg-2">
        <li className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm border border-success bg-success/15" /> Answered</li>
        <li className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm border border-danger/60" /> Not answered</li>
        <li className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm border border-info bg-info/15" /> Marked</li>
        <li className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm border border-line" /> Not visited</li>
      </ul>
    </div>
  );
  const failed = (e: Error, what: string) => (
    <p role="alert" className="mt-4 flex gap-2 rounded-xl border border-danger/40 bg-danger/10 p-3 text-sm text-fg-2">
      <AlertTriangle className="mt-0.5 size-4 shrink-0 text-danger" />
      <span>{what} {e instanceof ApiError ? e.message : "Zenith could not be reached."} Your answers are kept; try again.</span>
    </p>
  );

  return (
    <div className="focus-mode fixed inset-0 z-40 flex flex-col bg-bg" data-testid="focus-mode">
      <header className="flex shrink-0 items-center gap-3 border-b border-line bg-bg-2 px-4 py-3 sm:px-6">
        <LogoMark className="hidden size-9 sm:block" />
        <div className="min-w-0 flex-1">
          <h1 className="truncate text-sm font-semibold text-fg sm:text-base">{s.title}</h1>
          <p className="truncate text-xs tabular-nums text-fg-2">
            {s.subject} · {answeredCount}/{questions.length} answered{markedCount ? ` · ${markedCount} marked` : ""}
            {sync.state === "offline" && <span className="ml-2 inline-flex items-center gap-1 text-warning" role="status"><CloudOff className="size-3" /> Saved on this device, reconnecting</span>}
          </p>
        </div>
        <SessionClock sessionId={s.id} start={init.elapsed} limit={s.timer_seconds ?? null} onTick={onTick} onExpire={onExpire} />
        <Button variant="secondary" size="icon" className="lg:hidden" aria-label="Question palette" onClick={() => open("palette")}><LayoutGrid /></Button>
        <Button variant="ghost" className="hidden sm:inline-flex" onClick={() => open("exit")}><LogOut /> Exit</Button>
        <Button className="hidden sm:inline-flex" onClick={() => open("submit")}><Send /> Submit practice</Button>
      </header>

      <div className="flex min-h-0 flex-1">
        <div className="flex min-w-0 flex-1 flex-col">
          <div className={cn("grid min-h-0 flex-1", hasGroups && "grid-rows-[minmax(0,2fr)_minmax(0,3fr)] md:grid-cols-2 md:grid-rows-1")}>
            {hasGroups && (
              <section key={group?.id ?? "none"} aria-label="Passage or data" className="overflow-y-auto border-b border-line bg-surface/50 px-5 py-5 scrollbar-thin sm:px-8 sm:py-7 md:border-b-0 md:border-r">
                {group ? (
                  <>
                    <p className="mb-3 flex items-center gap-2 text-sm font-semibold text-fg"><Layers className="size-4 shrink-0 text-gold" /> {group.title}</p>
                    {group.kind === "rc_passage" && <p className="-mt-1 mb-4 text-xs text-fg-2">{[group.data?.area, span(questions, group.id)].filter(Boolean).join(" · ")}</p>}
                    <RichText text={group.context} className="prose-q text-[15px] text-fg" />
                  </>
                ) : <p className="text-sm text-fg-2">This question stands on its own. There is no passage or data set for it.</p>}
              </section>
            )}
            <section ref={scroller} aria-label={`Question ${idx + 1}`} className="overflow-y-auto px-5 py-6 scrollbar-thin sm:px-10 sm:py-9">
              <div className={cn("mx-auto w-full", !hasGroups && "max-w-4xl")}>
                <div className="mb-6 flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-line pb-4">
                  <p className="text-lg font-semibold tabular-nums text-fg">Question {idx + 1} <span className="font-normal text-fg-2">of {questions.length}</span></p>
                  <Badge>{q.qtype === "mcq" ? "MCQ" : "TITA"}</Badge>
                  <Badge tone="gold"><span className="capitalize">{q.difficulty}</span></Badge>
                  <p className="basis-full text-sm text-fg-2">{q.chapter && q.subtopic ? <>{q.chapter} <span className="text-fg-3">›</span> {q.subtopic}</> : q.topic}</p>
                </div>
                <QuestionView q={q} number={idx + 1} total={questions.length} answer={answers[q.id] ?? null} onAnswer={onAnswer} disabled={locked} focus />
              </div>
            </section>
          </div>
          <footer className="flex shrink-0 flex-wrap items-center gap-1 sm:gap-2 border-t border-line bg-bg-2 px-4 py-3 sm:px-6">
            <Button variant="secondary" onClick={() => go(idx - 1)} disabled={idx === 0 || locked} aria-label="Previous"><ArrowLeft /> <span className="hidden sm:inline">Previous</span></Button>
            <Button variant="ghost" onClick={() => answer("")} disabled={!answers[q.id] || locked} aria-label="Clear answer"><Eraser /> <span className="hidden sm:inline">Clear answer</span></Button>
            <Button variant={marks[q.id] ? "subtle" : "ghost"} onClick={toggleMark} disabled={locked} aria-pressed={!!marks[q.id]} aria-label="Mark for review"><Flag /> <span className="hidden sm:inline">{marks[q.id] ? "Marked for review" : "Mark for review"}</span></Button>
            <Button variant={q.bookmarked ? "subtle" : "ghost"} onClick={() => bookmark.mutate({ q })} aria-pressed={!!q.bookmarked} aria-label="Bookmark">
              {q.bookmarked ? <BookmarkCheck /> : <Bookmark />} <span className="hidden sm:inline">{q.bookmarked ? "Bookmarked" : "Bookmark"}</span>
            </Button>
            <span className="flex-1" />
            <Button onClick={() => go(idx + 1)} disabled={idx === questions.length - 1 || locked} className="sm:min-w-[9.5rem]">{answers[q.id] ? <><span className="sm:hidden">Next</span><span className="hidden sm:inline">Save and Next</span></> : "Next"} <ArrowRight /></Button>
            <div className="flex basis-full gap-2 sm:hidden">
              <Button variant="ghost" onClick={() => open("exit")}><LogOut /> Exit</Button>
              <Button variant="secondary" className="flex-1" onClick={() => open("submit")}><Send /> Submit practice</Button>
            </div>
          </footer>
        </div>
        <aside className="hidden w-[290px] shrink-0 overflow-y-auto border-l border-line bg-surface p-5 scrollbar-thin lg:block" aria-label="Question palette">
          <p className="mb-4 text-sm font-semibold text-fg">Question palette</p>
          {palette}
          <p className="mt-5 text-xs text-fg-3">Keys: ← → to move, 1–4 to choose an option.</p>
        </aside>
      </div>

      <Dialog open={panel === "palette"} onOpenChange={(o) => !o && setPanel(null)} title="Question palette">{palette}</Dialog>

      <Dialog open={panel === "submit"} onOpenChange={(o) => !o && !submit.isPending && setPanel(null)} title="Submit this practice?"
        description="Your answers are scored and the solutions are shown. You cannot change answers afterwards."
        footer={<>
          <Button variant="ghost" disabled={submit.isPending} onClick={() => setPanel(null)}>Keep working</Button>
          <Button loading={submit.isPending} onClick={() => submit.mutate()}><Send /> {submit.isError ? "Try again" : "Submit practice"}</Button>
        </>}>
        <Counts answered={answeredCount} total={questions.length} marked={markedCount} />
        {submit.isError && failed(submit.error, "The session was not submitted.")}
      </Dialog>

      <Dialog open={panel === "exit"} onOpenChange={(o) => !o && !exit.isPending && setPanel(null)} title="Leave without submitting?"
        description="Nothing is scored and no results are shown. Your answers, marks and time are kept, and you can resume later."
        footer={<>
          <Button variant="ghost" disabled={exit.isPending} onClick={() => setPanel(null)}>Keep working</Button>
          <Button variant="danger" loading={exit.isPending} onClick={() => exit.mutate()}>Leave session</Button>
        </>}>
        <Counts answered={answeredCount} total={questions.length} marked={markedCount} />
        {exit.isError && failed(exit.error, "The session is still open.")}
      </Dialog>

      {timeUp && (
        <div className="fixed inset-0 z-50 grid place-items-center bg-black/60 p-6" role="alertdialog" aria-label="Time is up">
          <Card className="w-full max-w-md p-7">
            <h2 className="text-lg font-semibold text-fg">Time is up</h2>
            <p className="mt-1.5 text-sm text-fg-2">{submit.isError ? "Zenith keeps trying to submit your answers." : "Submitting your answers…"}</p>
            {submit.isError && <>{failed(submit.error, "The session was not submitted.")}<Button className="mt-5" onClick={() => submit.mutate()}>Try again</Button></>}
          </Card>
        </div>
      )}
    </div>
  );
}

function Counts({ answered, total, marked }: { answered: number; total: number; marked: number }) {
  return (
    <dl className="grid grid-cols-3 gap-3 text-center">
      <div className="rounded-xl border border-line p-3"><dt className="text-xs text-fg-2">Answered</dt><dd className="text-xl font-semibold text-success">{answered}</dd></div>
      <div className="rounded-xl border border-line p-3"><dt className="text-xs text-fg-2">Unanswered</dt><dd className="text-xl font-semibold text-danger">{total - answered}</dd></div>
      <div className="rounded-xl border border-line p-3"><dt className="text-xs text-fg-2">Marked</dt><dd className="text-xl font-semibold text-info">{marked}</dd></div>
    </dl>
  );
}
