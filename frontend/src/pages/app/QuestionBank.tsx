import { useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient, keepPreviousData } from "@tanstack/react-query";
import { ArrowLeft, ArrowRight, BadgeCheck, BookMarked, BookOpen, CheckCircle2, Flag, Layers, RotateCcw, Search, XCircle } from "lucide-react";
import { PaperArchive, type Archive, type Progress } from "@/components/pyq/PaperArchive";
import { toast } from "sonner";
import { get, post, put, qs } from "@/lib/api";
import { useSearchParams } from "react-router-dom";
import { syncPyq } from "@/lib/sync";
import { archiveQuery } from "@/lib/pageData";
import { useTaxonomy } from "@/lib/hooks";
import type { Question, Subject } from "@/lib/types";
import { cn, fmtDateTime } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/form";
import { Badge, Card, EmptyState, PageHeader, Segmented, Skeleton, LoadError } from "@/components/ui/misc";
import { RichText } from "@/components/RichText";
import { QuestionView } from "@/components/QuestionView";

interface Slot { id: string; slot_number: number; label: string; verification: string; is_complete: boolean; source: string; license_note: string | null; subjects: Record<string, number>; attempted: number; total: number }
interface Year { year: number; source_note: string | null; slots: Slot[] }
interface PyqQ extends Question {
  is_reconstructed: boolean; marked_for_review: boolean; status: "correct" | "incorrect" | "unattempted";
  slot_id: string; attempts: { selected: string; outcome: string; time_seconds: number; attempted_at: string }[]; answer_key_source?: string | null;
}
interface QPage { items: PyqQ[]; groups: { id: string; kind: string; title: string; context: string; subject: string }[]; total: number }

const ORDER: Subject[] = ["VARC", "DILR", "QA"];

export default function QuestionBank() {
  const archive = useQuery(archiveQuery<Archive>());
  // Activity History links to one question: ?slot=…&question=…
  const [params] = useSearchParams();
  const [mode, setMode] = useState<"archive" | "practice">(params.get("slot") ? "practice" : "archive");
  const [practiceSlot, setPracticeSlot] = useState<string | null>(params.get("slot"));
  const qc = useQueryClient();
  const setStatus = useMutation({
    mutationFn: (v: { year: number; slot: number; status: Progress }) => put(`/pyq/papers/${v.year}/${v.slot}/status`, { status: v.status }),
    onMutate: (v) => {
      const before = qc.getQueryData<Archive>(["pyq-archive"]);
      qc.setQueryData<Archive>(["pyq-archive"], (d) => d && { ...d, years: d.years.map((y) => y.year !== v.year ? y : {
        ...y, slots: y.slots.map((s) => s.slot_number !== v.slot ? s : { ...s, progress: { ...s.progress, status: v.status } }) }) });
      return before;
    },
    onError: (e: Error, _v, before) => { qc.setQueryData(["pyq-archive"], before); toast.error(e.message); },
  });
  const canPractise = !!archive.data?.practice_available;
  return (
    <div>
      <PageHeader eyebrow="Learning" title="Question Bank"
        description="CAT previous-year papers from 2015 to 2026, by year and slot, with the source of each one."
        actions={mode === "practice" ? <Button variant="secondary" onClick={() => setMode("archive")}><ArrowLeft /> All papers</Button>
          : canPractise ? <Button variant="secondary" onClick={() => { setPracticeSlot(null); setMode("practice"); }}><Search /> Search questions</Button> : undefined} />
      {archive.isLoading ? <div className="grid gap-4"><Skeleton className="h-16" /><Skeleton className="h-96" /></div>
        : archive.isError || !archive.data ? <Card><LoadError what="The paper archive" error={archive.error} onRetry={archive.refetch} /></Card>
        : mode === "practice" && canPractise ? <PracticeBank initialSlotId={practiceSlot} initialQuestionId={params.get("question")} />
        : <PaperArchive data={archive.data} onPractice={(id) => { setPracticeSlot(id); setMode("practice"); }} onStatus={(year, slot, status) => setStatus.mutate({ year, slot, status })} />}
    </div>
  );
}

function PracticeBank({ initialSlotId, initialQuestionId }: { initialSlotId: string | null; initialQuestionId: string | null }) {
  const qc = useQueryClient();
  const years = useQuery({ queryKey: ["pyq-years"], queryFn: () => get<Year[]>("/pyq/years") });
  const [view, setView] = useState<"paper" | "filter">(initialSlotId ? "paper" : "filter");
  const [slotId, setSlotId] = useState<string | null>(initialSlotId);
  const [year, setYear] = useState("");
  const [chapter, setChapter] = useState("");
  const [difficulty, setDifficulty] = useState("");
  const [status, setStatus] = useState("");
  const [typed, setTyped] = useState("");
  const [search, setSearch] = useState("");
  useEffect(() => { const t = setTimeout(() => setSearch(typed), 250); return () => clearTimeout(t); }, [typed]);
  const [idx, setIdx] = useState(0);
  const taxonomy = useTaxonomy();

  const allSlots = useMemo(() => (years.data ?? []).flatMap((y) => y.slots.map((s) => ({ ...s, year: y.year }))), [years.data]);
  const slot = allSlots.find((s) => s.id === slotId);
  useEffect(() => { if (!slotId && allSlots[0]) setSlotId(allSlots[0].id); }, [allSlots, slotId]);
  useEffect(() => setIdx(0), [slotId, year, chapter, difficulty, status, search, view]);

  // A paper is always shown whole, in its original order (VARC, DILR, QA). Topic filtering is in "Search & filter".
  const params = view === "paper" ? { slot_id: slotId } : { year, topic: chapter, difficulty, status, q: search };
  const key = ["pyq-questions", params];
  const list = useQuery({ queryKey: key, enabled: view === "filter" || !!slotId, queryFn: () => get<QPage>(`/pyq/questions${qs({ ...params, page_size: 200 })}`),
    // While searching, the previous matches stay on screen; another paper is never shown under the wrong name.
    placeholderData: view === "filter" ? keepPreviousData : undefined });
  const items = list.data?.items ?? [];
  const wantedQuestion = useRef(initialQuestionId);
  useEffect(() => {
    if (!wantedQuestion.current || !list.data) return;
    const at = list.data.items.findIndex((x) => x.id === wantedQuestion.current);
    wantedQuestion.current = null;
    if (at >= 0) setIdx(at);
  }, [list.data]);
  const q = items[Math.min(idx, Math.max(items.length - 1, 0))];
  const group = q?.group_id ? list.data?.groups.find((g) => g.id === q.group_id) : null;

  const [answer, setAnswer] = useState<string | null>(null);
  const [retrying, setRetrying] = useState(false);
  const shownAt = useRef(Date.now());
  const attemptId = useRef<string>(crypto.randomUUID()); // the same until the attempt is saved, so sending it again counts once
  useEffect(() => { setAnswer(null); setRetrying(false); shownAt.current = Date.now(); attemptId.current = crypto.randomUUID(); }, [q?.id]);

  const patchQ = (id: string, fn: (x: PyqQ) => PyqQ) => qc.setQueryData<QPage>(key, (d) => d && { ...d, items: d.items.map((x) => (x.id === id ? fn(x) : x)) });

  const attempt = useMutation({
    mutationFn: () => post<{ is_correct: boolean; question: PyqQ }>(`/pyq/questions/${q.id}/attempt`, {
      answer, time_seconds: Math.min(3600, Math.round((Date.now() - shownAt.current) / 1000)), client_attempt_id: attemptId.current,
    }),
    onSuccess: (r) => {
      patchQ(q.id, () => r.question);
      setRetrying(false);
      attemptId.current = crypto.randomUUID();
      toast[r.is_correct ? "success" : "error"](r.is_correct ? "Correct" : "Incorrect. This topic was added to your revision plan.");
      void syncPyq(qc);
    },
    onError: (e: Error) => toast.error(e.message),
  });
  const mark = useMutation({
    mutationFn: (m: boolean) => put(`/pyq/questions/${q.id}/mark`, { marked_for_review: m }),
    onMutate: (m) => { const id = q.id; patchQ(id, (x) => ({ ...x, marked_for_review: m })); return id; },
    onError: (e: Error, m, id) => { toast.error(e.message); if (id) patchQ(id, (x) => ({ ...x, marked_for_review: !m })); },
  });
  const bookmark = useMutation({
    mutationFn: () => post("/practice/bookmarks", { kind: "pyq", question_id: q.id, bookmarked: !q.bookmarked }),
    onMutate: () => { const id = q.id; patchQ(id, (x) => ({ ...x, bookmarked: !x.bookmarked })); return id; },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["activity"] }),
    onError: (e: Error, _v, id) => { toast.error(e.message); if (id) patchQ(id, (x) => ({ ...x, bookmarked: !x.bookmarked })); },
  });

  if (years.isLoading) return <div className="grid gap-4"><Skeleton className="h-16" /><Skeleton className="h-96" /></div>;
  if (!years.data) return <Card><LoadError what="The questions" error={years.error} onRetry={years.refetch} /></Card>;
  if (!years.data.length) {
    return <Card><EmptyState icon={BookMarked} title="No questions have been imported for practice yet"
      description="Practice questions come only from papers imported with permission and reviewed by an administrator. AI-generated practice is kept separate in the AI Practice Generator." /></Card>;
  }

  const revealed = q && q.attempts.length > 0 && !retrying;
  const subjectsInSlot = slot ? ORDER.filter((s) => slot.subjects[s]) : [];

  return (
    <div>
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-fg-2">Answers and solutions are shown after you attempt each question.</p>
        <Segmented label="Browse by" value={view} onChange={setView} options={[{ value: "paper", label: "By paper" }, { value: "filter", label: "Search & filter" }]} />
      </div>

      <div className="grid gap-6 lg:grid-cols-[260px_1fr]">
        <aside className="flex flex-col gap-4">
          {view === "paper" ? (
            <Card className="p-2">
              {years.data.map((y) => (
                <div key={y.year} className="mb-1">
                  <p className="px-3 pb-1 pt-2 text-xs font-semibold text-fg-3">CAT {y.year}</p>
                  {y.slots.map((s) => (
                    <button key={s.id} onClick={() => setSlotId(s.id)}
                      className={cn("flex w-full items-center justify-between rounded-lg px-3 py-2 text-left text-sm", slotId === s.id ? "bg-surface-2 text-gold" : "text-fg-2 hover:text-fg")}>
                      <span>{s.label}</span><span className="text-xs text-fg-3">{s.attempted}/{s.total}</span>
                    </button>
                  ))}
                </div>
              ))}
            </Card>
          ) : (
            <Card className="grid gap-3 p-4">
              <div className="relative">
                <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-fg-3" />
                <Input aria-label="Search question text" placeholder="Search text" className="pl-9" value={typed} onChange={(e) => setTyped(e.target.value)} />
              </div>
              <Select aria-label="Year" value={year} onChange={(e) => setYear(e.target.value)}><option value="">All years</option>{years.data.map((y) => <option key={y.year} value={y.year}>CAT {y.year}</option>)}</Select>
              <Select aria-label="Topic" value={chapter} onChange={(e) => setChapter(e.target.value)}>
                <option value="">All topics</option>
                {ORDER.map((code) => {
                  const sub = taxonomy.data?.subjects.find((x) => x.code === code);
                  return sub ? <optgroup key={code} label={code}>{sub.chapters.map((c) => <option key={c.code} value={c.code}>{c.name}</option>)}</optgroup> : null;
                })}
              </Select>
              <Select aria-label="Difficulty" value={difficulty} onChange={(e) => setDifficulty(e.target.value)}><option value="">Any difficulty</option><option value="easy">Easy</option><option value="medium">Medium</option><option value="hard">Hard</option></Select>
              <Select aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value)}><option value="">Any status</option><option value="unattempted">Not attempted</option><option value="attempted">Attempted</option><option value="incorrect">Got wrong</option><option value="bookmarked">Bookmarked</option></Select>
            </Card>
          )}
          {view === "paper" && slot && (
            <Card className="p-4 text-xs text-fg-2">
              <p className="flex items-center gap-1.5 font-semibold text-fg"><BadgeCheck className="size-4 text-gold" /> {slot.label}</p>
              <p className="mt-1.5">Source: {slot.source}</p>
              {slot.license_note && <p className="mt-1">{slot.license_note}</p>}
              {!slot.is_complete && <p className="mt-1 text-warning">Only part of this paper has been imported.</p>}
            </Card>
          )}
        </aside>

        <div className="min-w-0">
          {view === "paper" && subjectsInSlot.length > 1 && items.length > 0 && (
            <nav aria-label="Jump to section" className="mb-4 flex flex-wrap items-center gap-2 text-xs text-fg-3">
              <span>Jump to</span>
              {subjectsInSlot.map((s) => {
                const first = items.findIndex((x) => x.subject === s);
                const here = q?.subject === s;
                return first < 0 ? null : (
                  <button key={s} onClick={() => setIdx(first)} aria-current={here ? "true" : undefined}
                    className={cn("rounded-full border px-3 py-1 font-semibold tabular-nums", here ? "border-gold text-gold" : "border-line text-fg-2 hover:text-fg")}>
                    {s} · {slot!.subjects[s]}
                  </button>
                );
              })}
            </nav>
          )}
          {list.isLoading ? <Skeleton className="h-96" /> : !list.data ? <Card><LoadError what="These questions" error={list.error} onRetry={list.refetch} /></Card> : !items.length ? (
            <Card><EmptyState icon={Search} title="No questions match" description={view === "paper" ? "No questions have been imported for this paper." : "Try a different topic or remove a filter."} /></Card>
          ) : (
            <>
              <Card className="mb-4 p-3">
                <div className="flex flex-wrap gap-1.5" aria-label="Questions">
                  {items.map((x, i) => (
                    <button key={x.id} onClick={() => setIdx(i)} aria-current={i === idx ? "true" : undefined}
                      aria-label={`${x.subject} question ${x.number}, ${x.status}`}
                      className={cn("grid h-8 min-w-8 place-items-center rounded-lg border px-1.5 text-xs font-semibold tabular-nums",
                        x.status === "correct" ? "border-success bg-success/15 text-success" : x.status === "incorrect" ? "border-danger bg-danger/15 text-danger" : x.marked_for_review ? "border-info bg-info/15 text-info" : "border-line text-fg-3",
                        i === idx && "ring-2 ring-gold ring-offset-1 ring-offset-[var(--surface)]")}>
                      {x.number}
                    </button>
                  ))}
                </div>
              </Card>
              {q && (
                <div className={cn("grid gap-6", group && "xl:grid-cols-2")}>
                  {group && (
                    <Card className="max-h-[75vh] overflow-y-auto p-5 scrollbar-thin">
                      <p className="mb-3 flex items-center gap-2 text-sm font-semibold text-fg"><Layers className="size-4 text-gold" /> {group.title}</p>
                      <RichText text={group.context} className="prose-q text-sm text-fg-2" />
                    </Card>
                  )}
                  <Card className="p-5 sm:p-6">
                    <div className="mb-3 flex flex-wrap items-center gap-2 text-xs text-fg-3">
                      <Badge tone="gold">{q.subject}</Badge>
                      {view === "filter" && <span>from the {allSlots.find((s) => s.id === q.slot_id)?.label ?? "paper"}</span>}
                      {q.is_reconstructed && <Badge tone="warning">Reconstructed or memory-based</Badge>}
                    </div>
                    <QuestionView q={{ ...q, number: q.number }} number={q.number ?? idx + 1} total={items.length}
                      answer={revealed ? q.attempts[0].selected : answer} onAnswer={setAnswer} disabled={!!revealed}
                      reveal={revealed ? { correct: q.correct_answer ?? "", outcome: q.attempts[0].outcome } : undefined}
                      onBookmark={() => bookmark.mutate()} />
                    {revealed && (
                      <div className="mt-5 rounded-xl border border-line bg-surface-2/60 p-4">
                        <p className="flex items-center gap-2 text-sm font-semibold text-fg">
                          {q.attempts[0].outcome === "correct" ? <CheckCircle2 className="size-4 text-success" /> : <XCircle className="size-4 text-danger" />}
                          {q.attempts[0].outcome === "correct" ? "You answered correctly" : `Your answer: ${q.attempts[0].selected} · Correct: ${q.correct_answer}`}
                        </p>
                        {q.solution ? <><p className="mb-1 mt-3 flex items-center gap-2 text-sm font-semibold text-fg"><BookOpen className="size-4 text-gold" /> Solution</p><RichText text={q.solution} className="prose-q text-sm text-fg-2" /></>
                          : <p className="mt-2 text-sm text-fg-3">No verified solution has been added for this question.</p>}
                        {q.answer_key_source && <p className="mt-3 text-xs text-fg-3">Answer key: {q.answer_key_source}</p>}
                        {q.attempts.length > 1 && (
                          <details className="mt-3 text-xs text-fg-3"><summary className="cursor-pointer">Previous attempts ({q.attempts.length})</summary>
                            <ul className="mt-1 grid gap-0.5">{q.attempts.map((a, i) => <li key={i}>{fmtDateTime(a.attempted_at)}: {a.selected} ({a.outcome}, {a.time_seconds}s)</li>)}</ul>
                          </details>
                        )}
                      </div>
                    )}
                    <div className="mt-6 flex flex-wrap items-center gap-2 border-t border-line pt-5">
                      <Button variant="ghost" disabled={idx === 0} onClick={() => setIdx(idx - 1)}><ArrowLeft /> Previous</Button>
                      <Button variant={q.marked_for_review ? "subtle" : "ghost"} aria-pressed={q.marked_for_review} onClick={() => mark.mutate(!q.marked_for_review)}><Flag /> {q.marked_for_review ? "Marked" : "Mark for review"}</Button>
                      <span className="flex-1" />
                      {revealed ? <Button variant="secondary" onClick={() => { setRetrying(true); setAnswer(null); shownAt.current = Date.now(); }}><RotateCcw /> Try again</Button>
                        : <Button loading={attempt.isPending} disabled={!answer} onClick={() => attempt.mutate()}>Check answer</Button>}
                      <Button variant="ghost" disabled={idx >= items.length - 1} onClick={() => setIdx(idx + 1)}>Next <ArrowRight /></Button>
                    </div>
                  </Card>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
