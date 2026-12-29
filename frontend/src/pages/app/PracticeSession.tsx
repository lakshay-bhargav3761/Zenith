import { useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle, ArrowLeft, BookOpen, CalendarPlus, CheckCircle2, ChevronDown, Clock, Layers, LayoutDashboard, Play, RotateCcw, Send, ShieldCheck, Sparkles, Target, XCircle,
} from "lucide-react";
import { toast } from "sonner";
import { get, post } from "@/lib/api";
import { CompleteDialog, RATINGS } from "@/components/CompleteRevision";
import { syncStudy } from "@/lib/sync";
import { useBookmark, useEnterFocus } from "@/lib/focus";
import type { PracticeSession as PS } from "@/lib/types";
import { generatorText, cn, duration, fmtDate, fmtDateTime, pct } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Badge, Card, CardHeader, EmptyState, Segmented, Skeleton, Stat, LoadError } from "@/components/ui/misc";
import { RichText } from "@/components/RichText";
import { QuestionView } from "@/components/QuestionView";

/* ------------------------------------------------------------------ results */

function compositionText(c: { total: number; from_mistakes: number; types: number; repeats: number }) {
  return [`${c.types} different question type${c.types === 1 ? "" : "s"}.`,
    c.from_mistakes ? `${c.from_mistakes} question${c.from_mistakes === 1 ? "" : "s"} you got wrong before.` : "",
    c.repeats ? `${c.repeats} use${c.repeats === 1 ? "s" : ""} the same type as another question, with different numbers.` : ""].filter(Boolean).join(" ");
}

type Varc = NonNullable<NonNullable<PS["generation_report"]>["varc"]>;

function varcText(v: Varc, total: number) {
  const n = (k: number, one: string, many = `${one}s`) => `${k} ${k === 1 ? one : many}`;
  const parts = [v.passages.length ? `${n(v.passages.length, "passage")} with ${n(total - v.verbal, "question")}` : "", v.verbal ? n(v.verbal, "Verbal Ability question") : ""].filter(Boolean);
  return [`${parts.join(" and ")}.`,
    v.on_topic < total ? `${v.on_topic} of ${total} are on the chosen question types; the others belong to the same passages.` : "",
    v.from_mistakes ? `${n(v.from_mistakes, "question")} you got wrong before.` : "",
    v.seen_before > v.from_mistakes ? `${n(v.seen_before - v.from_mistakes, "question")} you have had before: the library has no unseen ones left for this choice.` : "",
    v.widened ? "Other question types were added, because your weakest ones have too few questions in the library." : "",
    v.written_by_ai ? `${n(v.written_by_ai, "question was", "questions were")} written by AI.` : v.ai_note ? "The AI model was not available, so the set comes from Zenith's library." : ""].filter(Boolean).join(" ");
}

/** A revision's set leads back to the planner it was opened from. */
function BackLink({ s }: { s: PS }) {
  const [to, name] = s.revision ? ["/revision", "Revision Planner"] : ["/practice-generator", "Practice Generator"];
  return <Link to={to} className="mb-4 inline-flex items-center gap-1.5 text-sm text-fg-2 hover:text-fg"><ArrowLeft className="size-4" /> {name}</Link>;
}

function Results({ s }: { s: PS }) {
  const nav = useNavigate();
  const qc = useQueryClient();
  const key = ["practice-session", s.id];
  const bookmark = useBookmark(key);
  const [filter, setFilter] = useState<"all" | "incorrect" | "unattempted" | "correct" | "bookmarked">("all");
  const [showMeta, setShowMeta] = useState(false);
  const solutions = useRef<HTMLDivElement>(null);
  const [completing, setCompleting] = useState(false);
  const sum = s.summary;
  const questions = s.questions ?? [];
  const groups = Object.fromEntries((s.groups ?? []).map((g) => [g.id, g]));

  const retry = useMutation({ mutationFn: () => post<PS>(`/practice/sessions/${s.id}/retry-incorrect`), onSuccess: (n) => { void syncStudy(qc); nav(`/practice-generator/session/${n.id}`); }, onError: (e: Error) => toast.error(e.message) });
  const similar = useMutation({
    mutationFn: (question_id?: string) => post<PS>(`/practice/sessions/${s.id}/similar`, { question_id: question_id ?? null, count: question_id ? 3 : 5 }),
    onSuccess: (n) => { void syncStudy(qc); nav(`/practice-generator/session/${n.id}`); },
    onError: (e: Error) => toast.error(e.message),
  });
  const addRevision = useMutation({
    mutationFn: async (codes: string[]) => { for (const topic_code of codes) await post("/revisions", { topic_code }); },
    onSuccess: (_, codes) => {
      toast.success(codes.length === 1 ? "Topic is in your revision plan" : `${codes.length} topics are in your revision plan`);
      void syncStudy(qc);
    },
    onError: (e: Error) => toast.error(e.message),
  });

  const shown = questions.filter((q) => filter === "all" || (filter === "bookmarked" ? q.bookmarked : q.outcome === filter));
  const wrongCount = sum.incorrect + sum.unattempted;

  return (
    <div>
      <BackLink s={s} />
      <div className="mb-6 grid gap-4">
        <div>
          <p className="eyebrow">Results · {s.subject}</p>
          <h1 className="mt-2 text-2xl font-semibold text-fg">{s.title}</h1>
          <p className="mt-1 text-sm text-fg-3">Submitted {s.completed_at ? fmtDateTime(s.completed_at) : ""} · {s.difficulty} · {s.mode}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          {s.revision?.status === "pending" && <Button onClick={() => setCompleting(true)}><CheckCircle2 /> Complete Revision</Button>}
          <Button variant="secondary" onClick={() => { setFilter("all"); solutions.current?.scrollIntoView({ behavior: "smooth", block: "start" }); }}><BookOpen /> Review Answers</Button>
          {wrongCount > 0 && <Button variant="secondary" loading={retry.isPending} onClick={() => retry.mutate()}><RotateCcw /> Retry Incorrect ({wrongCount})</Button>}
          <Button variant="secondary" loading={similar.isPending && !similar.variables} onClick={() => similar.mutate(undefined)}><Sparkles /> Generate Similar</Button>
          <Button variant="secondary" loading={addRevision.isPending && addRevision.variables.length > 1} onClick={() => addRevision.mutate(sum.topics.map((x) => x.topic_code))}><CalendarPlus /> Add to Revision</Button>
          <Button asChild variant={s.revision?.status === "pending" ? "secondary" : "primary"}><Link to="/dashboard"><LayoutDashboard /> Return to Dashboard</Link></Button>
        </div>
      </div>

      {s.revision && (s.revision.completed_here || (s.revision.status === "pending" && !sum.correct && !sum.incorrect)) && (
        <p className="mb-5 flex gap-2.5 rounded-xl border border-line bg-surface p-4 text-sm text-fg-2" role="status">
          {s.revision.completed_here ? <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-success" /> : <AlertTriangle className="mt-0.5 size-4 shrink-0 text-warning" />}
          <span>{s.revision.completed_here ? <>
            <span className="font-medium text-fg">Revision complete.</span> Recall: {RATINGS[(s.revision.rating ?? 1) - 1]?.label}, from your score of {sum.correct} out of {sum.total}.{" "}
            {s.revision.next_due_date ? `Next revision of ${s.revision.subtopic} on ${fmtDate(s.revision.next_due_date)}.` : `${s.revision.subtopic} has finished its revision series.`}
          </> : "No question was answered, so this revision is still due. Start it again from the Revision Planner."}</span>
        </p>
      )}
      {completing && s.revision && <CompleteDialog r={s.revision} onClose={() => setCompleting(false)} />}
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat label="Score" icon={Target} value={`${sum.correct}/${sum.total}`} sub={`${sum.incorrect} incorrect · ${sum.unattempted} unattempted`} />
        <Stat label="Accuracy" icon={CheckCircle2} value={pct(sum.accuracy)} sub="of attempted questions" />
        <Stat label="Time taken" icon={Clock} value={duration(sum.time_seconds)} sub={sum.avg_time_seconds ? `${Math.round(sum.avg_time_seconds)} s per attempted question` : undefined} />
        <Stat label="Attempt rate" icon={Send} value={pct(sum.total ? (sum.correct + sum.incorrect) / sum.total : null)} />
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader title="By topic" icon={Layers} description={sum.incorrect ? "Topics with mistakes were added to your revision plan automatically." : undefined} />
          <div className="overflow-x-auto px-5 pb-5 pt-3">
            <table className="w-full text-sm">
              <thead><tr className="text-left text-xs text-fg-3"><th className="pb-2 font-medium">Topic</th><th className="pb-2 pl-4 text-right font-medium">Correct</th><th className="pb-2 pl-4 text-right font-medium">Wrong</th><th className="pb-2 pl-4 text-right font-medium">Skipped</th><th className="pb-2 pl-4 text-right font-medium">Accuracy</th></tr></thead>
              <tbody>
                {sum.topics.map((t) => (
                  <tr key={t.topic_code} className="border-t border-line">
                    <td className="py-2 pr-3 text-fg">{t.topic}</td><td className="py-2 text-right text-success tabular-nums">{t.correct}</td>
                    <td className="py-2 text-right text-danger tabular-nums">{t.incorrect}</td><td className="py-2 text-right text-fg-3 tabular-nums">{t.unattempted}</td>
                    <td className="py-2 text-right tabular-nums text-fg">{pct(t.accuracy)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
        <Card>
          <CardHeader title="By difficulty" icon={Target} />
          <div className="grid gap-3 px-5 pb-5 pt-4">
            {Object.entries(sum.difficulty).length ? ["easy", "medium", "hard"].filter((d) => sum.difficulty[d]).map((d) => [d, sum.difficulty[d]] as const).map(([d, v]) => (
              <div key={d} className="flex items-center gap-3 text-sm">
                <span className="w-16 capitalize text-fg-2">{d}</span>
                <div className="h-2 flex-1 overflow-hidden rounded-full bg-surface-2"><div className="h-full rounded-full bg-gold" style={{ width: `${(v.accuracy ?? 0) * 100}%` }} /></div>
                <span className="w-24 text-right tabular-nums text-fg">{v.correct}/{v.total} · {pct(v.accuracy)}</span>
              </div>
            )) : <p className="text-sm text-fg-2">No questions were attempted.</p>}
            <button onClick={() => setShowMeta((x) => !x)} className="mt-3 flex items-center gap-1.5 text-left text-xs text-fg-3 hover:text-fg" aria-expanded={showMeta}>
              <ChevronDown className={cn("size-3.5 transition-transform", showMeta && "rotate-180")} /> How this set was made
            </button>
            {showMeta && (
              <div className="rounded-xl border border-line p-3 text-xs text-fg-2">
                <p>Generator: {s.generator.startsWith("llm") ? `AI (${s.generator.replace("llm:", "")})` : generatorText(s.generator)}</p>
                {s.generation_report && "accepted" in s.generation_report && <p className="mt-1">{s.generation_report.accepted} questions accepted, {s.generation_report.rejected?.length ?? 0} discarded by validation, duplicate checks or the difficulty rubric.</p>}
                {s.generation_report?.varc ? <p className="mt-1">{varcText(s.generation_report.varc, sum.total)}</p> : s.generation_report?.composition ? <p className="mt-1">{compositionText(s.generation_report.composition)}</p> : s.generation_report?.plan?.length ? (
                  <p className="mt-1">Each question tests a different concept: {Array.from(new Set(s.generation_report.plan.map((x) => x.concept))).join("; ")}.</p>
                ) : null}
                {s.retrieval?.chunks?.length ? (
                  <>
                    <p className="mt-2 font-medium text-fg">Passages retrieved from your resources{s.retrieval.used_in_prompt ? "" : " (not sent to the AI: disabled in Settings)"}:</p>
                    <ul className="mt-1 grid gap-1">{s.retrieval.chunks.slice(0, 5).map((c, i) => <li key={i}>· {c.resource_name}, p. {c.page_start}</li>)}</ul>
                  </>
                ) : <p className="mt-1">No passages from your resources were used.</p>}
              </div>
            )}
          </div>
        </Card>
      </div>

      <div ref={solutions} className="mb-4 mt-8 flex scroll-mt-20 flex-wrap items-center justify-between gap-3">
        <h2 className="text-lg font-semibold text-fg">Solutions</h2>
        <Segmented label="Filter solutions" value={filter} onChange={setFilter} options={[
          { value: "all", label: `All (${questions.length})` }, { value: "incorrect", label: `Incorrect (${sum.incorrect})` },
          { value: "unattempted", label: `Skipped (${sum.unattempted})` }, { value: "correct", label: `Correct (${sum.correct})` }, { value: "bookmarked", label: "Bookmarked" },
        ]} />
      </div>
      <div className="grid gap-5">
        {shown.map((q) => {
          const i = questions.indexOf(q);
          const g = q.group_id ? groups[q.group_id] : null;
          return (
            <Card key={q.id} className="p-5 sm:p-6">
              <div className="mb-3 flex items-center gap-2">
                {q.outcome === "correct" ? <Badge tone="success"><CheckCircle2 className="size-3" /> Correct</Badge> : q.outcome === "incorrect" ? <Badge tone="danger"><XCircle className="size-3" /> Incorrect</Badge> : <Badge>Not attempted</Badge>}
                {q.response?.time_seconds ? <span className="text-xs text-fg-3">{q.response.time_seconds}s</span> : null}
                {q.validation?.checks?.some((c) => c.sympy === "verified") && <Badge tone="info"><ShieldCheck className="size-3" /> Answer verified symbolically</Badge>}
              </div>
              {g && (
                <details className="mb-4 rounded-xl border border-line p-3">
                  <summary className="cursor-pointer text-sm font-medium text-fg">{g.title}</summary>
                  <RichText text={g.context} className="prose-q mt-3 text-sm text-fg-2" />
                </details>
              )}
              <QuestionView q={q} number={i + 1} total={questions.length} answer={q.response?.answer ?? null} disabled
                reveal={{ correct: q.correct_answer ?? "", outcome: q.outcome }} onBookmark={() => bookmark.mutate({ q })} />
              <div className="mt-5 rounded-xl border border-line bg-surface-2/60 p-4">
                <p className="mb-2 flex items-center gap-2 text-sm font-semibold text-fg"><BookOpen className="size-4 text-gold" /> Explanation</p>
                <RichText text={q.explanation ?? ""} className="prose-q text-sm text-fg-2" />
                {q.formulas && q.formulas.length > 0 && (
                  <div className="mt-3"><p className="text-xs font-semibold text-fg-3">Formulas used</p><ul className="mt-1 grid gap-1">{q.formulas.map((f, k) => <li key={k}><RichText text={f} className="text-sm text-fg-2" /></li>)}</ul></div>
                )}
                {q.source_refs && q.source_refs.length > 0 && (
                  <p className="mt-3 text-xs text-fg-3">Based on: {q.source_refs.map((r) => `${r.resource_name} (p. ${r.page_start}${r.page_end !== r.page_start ? `–${r.page_end}` : ""})`).join("; ")}</p>
                )}
              </div>
              <div className="mt-4 flex flex-wrap gap-2">
                <Button variant="ghost" size="sm" loading={similar.isPending && similar.variables === q.id} onClick={() => similar.mutate(q.id)}><Sparkles /> Similar questions</Button>
                <Button variant="ghost" size="sm" onClick={() => addRevision.mutate([q.topic_code])}><RotateCcw /> Add topic to revision</Button>
              </div>
            </Card>
          );
        })}
        {!shown.length && <p className="text-sm text-fg-2">No questions in this filter.</p>}
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ page */

export default function PracticeSession() {
  const { id = "" } = useParams();
  const qc = useQueryClient();
  const key = ["practice-session", id];
  const { data: s, isLoading, error, refetch } = useQuery({ queryKey: key, queryFn: () => get<PS>(`/practice/sessions/${id}`), staleTime: Infinity });
  const enterFocus = useEnterFocus();
  const start = useMutation({
    mutationFn: async () => { await post(`/practice/sessions/${id}/start`); await enterFocus(id); },
    onError: (e: Error) => { toast.error(e.message); void qc.invalidateQueries({ queryKey: ["me"] }); },
  });

  if (isLoading) return <div className="grid gap-4"><Skeleton className="h-16" /><Skeleton className="h-96" /></div>;
  if (error && (error as { status?: number }).status !== 404) return <Card><LoadError what="This practice session" error={error} onRetry={refetch} /></Card>;
  if (!s) return <EmptyState icon={AlertTriangle} title="Practice session not found" action={<Button asChild variant="secondary"><Link to="/practice-generator">Back</Link></Button>} />;
  if (s.status === "completed") return <Results s={s} />;
  // Not submitted: a new session, or one the student left. Either way it opens in Focus Mode from here.
  const resuming = s.status === "in_progress";
  const answered = s.questions?.filter((q) => q.response?.answer).length ?? 0;
  const report = s.generation_report;
  const sources = report?.grounding?.passages ? report.grounding.resources : [];
  const facts = [
    ["Questions", s.question_count], ["Time limit", s.timer_seconds ? `${Math.round(s.timer_seconds / 60)} min` : "None"],
    ["Difficulty", <span key="d" className="capitalize">{s.difficulty}</span>], report?.varc ? ["Passages", report.varc.passages.length] : ["Resources used", sources.length],
  ] as [string, React.ReactNode][];
  return (
    <div className="mx-auto max-w-2xl">
      <BackLink s={s} />
      <Card className="p-5 sm:p-7">
        <p className="eyebrow">{s.subject} · {s.mode} practice · {generatorText(s.generator)}</p>
        <h1 className="mt-2 text-xl font-semibold text-fg sm:text-2xl">{s.title}</h1>
        <dl className="mt-5 grid grid-cols-2 gap-px overflow-hidden rounded-xl border border-line bg-line sm:grid-cols-4">
          {facts.map(([k, v]) => <div key={k} className="bg-surface px-3.5 py-2.5"><dt className="text-xs text-fg-3">{k}</dt><dd className="mt-0.5 text-lg font-semibold tabular-nums text-fg">{v}</dd></div>)}
        </dl>
        <ul className="mt-4 flex max-h-24 flex-wrap gap-1.5 overflow-y-auto scrollbar-thin" aria-label="Topics">
          {s.topics.map((t) => <li key={t}><Badge>{t.split(" › ").pop()}</Badge></li>)}
        </ul>
        {report?.varc ? <p className="mt-4 text-sm text-fg-2">{varcText(report.varc, s.question_count)}</p> : report?.composition && <p className="mt-4 text-sm text-fg-2">{compositionText(report.composition)}</p>}
        {resuming && <p className="mt-4 text-sm text-fg">You answered {answered} of {s.question_count} and used {duration(s.elapsed_seconds)}. It continues from there.</p>}
        {report?.shortfall && (
          <p className="mt-4 flex gap-2 text-sm text-fg-2"><AlertTriangle className="mt-0.5 size-4 shrink-0 text-warning" />
            {report.shortfall.generated} of {report.shortfall.requested} questions could be made without repeating a concept.</p>
        )}
        {sources.length > 0 && (
          <details className="mt-4 text-sm">
            <summary className="w-fit cursor-pointer font-medium text-gold">View Sources</summary>
            <ul className="mt-2 grid max-h-32 gap-1 overflow-y-auto text-fg-2 scrollbar-thin">
              {sources.map((n) => <li key={n} className="flex items-center gap-2"><BookOpen className="size-3.5 shrink-0 text-gold-muted" /><span className="truncate">{n}</span></li>)}
            </ul>
          </details>
        )}
        <div className="mt-6 border-t border-line pt-5">
          <Button size="lg" className="w-full" loading={start.isPending} onClick={() => start.mutate()}><Play /> {resuming ? "Resume" : "Start"} {s.revision ? "Revision" : "Practice"}</Button>
          <p className="mt-3 text-center text-xs text-fg-3">
            {s.timer_seconds ? "Focus Mode enabled · Solutions appear after submission · Auto-submit when time expires." : "Focus Mode enabled · Solutions appear after submission."}
          </p>
        </div>
      </Card>
    </div>
  );
}
