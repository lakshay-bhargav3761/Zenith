import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient, keepPreviousData } from "@tanstack/react-query";
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { AlertTriangle, ArrowLeft, CalendarPlus, Eye, Info, RotateCcw, Sparkles, Target, TrendingDown, TrendingUp } from "lucide-react";
import { toast } from "sonner";
import { get, post, qs } from "@/lib/api";
import { syncStudy } from "@/lib/sync";
import { weakAreasQuery } from "@/lib/pageData";
import type { Subject } from "@/lib/types";
import type { TopicValue } from "@/components/TopicPicker";
import { AddDialog, WeakDialog } from "@/components/RevisionDialogs";
import { useChartColors } from "@/lib/chart";
import { fmtDateTime, isoDate, MASTERY_LABEL, pct, SUBJECTS } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Badge, Card, CardHeader, EmptyState, PageHeader, Progress, Segmented, Skeleton, Stat, LoadError } from "@/components/ui/misc";

const MIN_ATTEMPTS = 4; // same evidence threshold as the server

interface WCard {
  topic_code: string; subject: string; chapter: string; subtopic: string; is_weak: boolean; score: number; confidence: number; method: string;
  attempts: number | null; accuracy: number | null; avg_time_ratio: number | null; trend: number | null; reasons: string[]; recommended_action: string; updated_at: string;
}
interface WData { weak: WCard[]; watch: WCard[]; strong: WCard[]; method: { baseline: string; min_attempts: number; min_mistakes: number; active_model: { name: string; version: string } | null } }

function useTopicActions() {
  const qc = useQueryClient();
  const plan = useMutation({
    mutationFn: (c: { topic_code: string; subtopic: string }) => post("/daily-plan/tasks", { title: `Strengthen ${c.subtopic}`, topic_code: c.topic_code, planned_minutes: 40, question_target: 15, priority: "high", due_date: isoDate() }),
    onSuccess: () => { toast.success("Added to today's plan"); void syncStudy(qc); },
    onError: (e: Error) => toast.error(e.message),
  });
  return { plan };
}

const topicOf = (code: string): TopicValue => {
  const [subject, chapter] = code.split(".");
  return { subject: subject as Subject, chapter: `${subject}.${chapter}`, topic: code };
};

function practiseLink(code: string) {
  const [s, c] = code.split(".");
  return `/practice-generator${qs({ subject: s, chapter: `${s}.${c}`, topic: code })}`;
}

function TopicCard({ c }: { c: WCard }) {
  const { plan } = useTopicActions();
  const [adding, setAdding] = useState(false);
  const nav = useNavigate();
  return (
    <Card className="flex flex-col p-5">
      {adding && <AddDialog topic={topicOf(c.topic_code)} onClose={() => setAdding(false)} />}
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-xs text-fg-3"><Badge className="mr-1.5">{c.subject}</Badge>{c.chapter}</p>
          <Link to={`/weak-areas/${c.topic_code}`} className="mt-1.5 block text-[15px] font-semibold text-fg hover:text-gold">{c.subtopic}</Link>
        </div>
        {c.is_weak && <Badge tone="danger">Weak</Badge>}
      </div>
      <div className="mt-4 grid grid-cols-3 gap-2 text-center">
        <div className="rounded-lg border border-line p-2"><p className="text-[11px] text-fg-3">Accuracy</p><p className="font-semibold tabular-nums text-fg">{(c.attempts ?? 0) >= MIN_ATTEMPTS ? pct(c.accuracy) : "—"}</p></div>
        <div className="rounded-lg border border-line p-2"><p className="text-[11px] text-fg-3">Attempts</p><p className="font-semibold tabular-nums text-fg">{c.attempts ?? 0}</p></div>
        <div className="rounded-lg border border-line p-2"><p className="text-[11px] text-fg-3">Confidence</p><p className="font-semibold tabular-nums text-fg">{pct(c.confidence)}</p></div>
      </div>
      <ul className="mt-4 grid gap-1 text-sm text-fg-2">{c.reasons.slice(0, 3).map((r, i) => <li key={i}>· {r}</li>)}</ul>
      <p className="mt-3 text-sm text-fg"><span className="text-fg-3">Next step:</span> {c.recommended_action}</p>
      <div className="mt-auto flex flex-wrap gap-1.5 pt-4">
        <Button size="sm" onClick={() => nav(practiseLink(c.topic_code))}><Sparkles /> Practise</Button>
        <Button size="sm" variant="ghost" onClick={() => setAdding(true)}><RotateCcw /> Revise</Button>
        <Button size="sm" variant="ghost" loading={plan.isPending} onClick={() => plan.mutate(c)}><CalendarPlus /> Plan today</Button>
        <Button size="sm" variant="ghost" onClick={() => nav(`/weak-areas/${c.topic_code}`)}><Eye /> Details</Button>
      </div>
    </Card>
  );
}

function Overview() {
  const [subject, setSubject] = useState("");
  const [tab, setTab] = useState<"weak" | "watch" | "strong">("weak");
  const { data, isLoading, error, refetch } = useQuery({ ...weakAreasQuery<WData>(subject), placeholderData: keepPreviousData });
  const [scheduling, setScheduling] = useState(false);
  const list = data?.[tab] ?? [];

  return (
    <div>
      <PageHeader eyebrow="Performance" title="My Weak Areas" description="Topics where your own attempts show a consistent problem. It updates on its own after practice, previous-year questions and revisions."
        actions={data?.weak.length ? <Button onClick={() => setScheduling(true)}><RotateCcw /> Schedule for revision</Button> : undefined} />
      {scheduling && <WeakDialog onClose={() => setScheduling(false)} />}
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <Segmented label="Group" value={tab} onChange={setTab} options={[
          { value: "weak", label: `Weak (${data?.weak.length ?? 0})` }, { value: "watch", label: `Not enough data (${data?.watch.length ?? 0})` }, { value: "strong", label: `On track (${data?.strong.length ?? 0})` },
        ]} />
        <Segmented label="Subject" value={subject || "ALL"} onChange={(v) => setSubject(v === "ALL" ? "" : v)} options={[{ value: "ALL", label: "All" }, ...SUBJECTS.map((s) => ({ value: s.code as string, label: s.code }))]} />
      </div>
      {isLoading ? <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-64" />)}</div> : !data ? <Card><LoadError what="Your weak areas" error={error} onRetry={refetch} /></Card> : list.length ? (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">{list.map((c) => <TopicCard key={c.topic_code} c={c} />)}</div>
      ) : (
        <Card><EmptyState icon={Target} title={tab === "weak" ? "No weak topics identified" : tab === "watch" ? "Nothing waiting for more data" : "No topics with enough evidence yet"}
          description={tab === "weak" ? `A topic is flagged only after at least ${data?.method.min_attempts ?? 4} attempts and ${data?.method.min_mistakes ?? 2} mistakes. Keep practising and Zenith will spot patterns as they appear.` : undefined}
          action={<Button asChild><Link to="/practice-generator">Generate practice</Link></Button>} /></Card>
      )}
      {data && (
        <p className="mt-6 flex gap-2.5 text-xs text-fg-3">
          <Info className="size-4 shrink-0 text-gold-muted" />
          Based on your accuracy, time taken, recent trend, repeated mistakes and revisions. A topic needs at least {data.method.min_attempts} attempts and {data.method.min_mistakes} mistakes to be called weak.
        </p>
      )}
    </div>
  );
}

interface Detail {
  topic_code: string; subject: string; chapter: string; subtopic: string;
  prediction: { score: number; confidence: number; is_weak: boolean; reasons: string[]; method: string; features: Record<string, number> } | null;
  mastery: { p_known: number; status: string; attempts: number; correct: number } | null;
  attempts: { id: string; source: string; outcome: string; difficulty: string; time_seconds: number; attempted_at: string; session_id: string | null }[];
  incorrect: { attempt_id: string; source: string; stem: string; selected: string | null; correct: string; session_id: string | null; pyq_question_id: string | null; attempted_at: string }[];
  repeated_mistakes: number; difficulty: Record<string, { correct: number; incorrect: number }>; trend: { week: string; accuracy: number; attempted: number }[];
}

function TopicDetail({ code }: { code: string }) {
  const nav = useNavigate();
  const c = useChartColors();
  const { plan } = useTopicActions();
  const [adding, setAdding] = useState(false);
  const { data: d, isLoading, error } = useQuery({ queryKey: ["weak-topic", code], queryFn: () => get<Detail>(`/weak-areas/${code}`) });
  if (isLoading) return <Skeleton className="h-96" />;
  if (error || !d) return <EmptyState icon={AlertTriangle} title="Topic not found" />;
  const att = d.attempts.filter((a) => a.outcome !== "unattempted");
  const correct = att.filter((a) => a.outcome === "correct").length;
  const avgTime = att.length ? Math.round(att.reduce((s, a) => s + a.time_seconds, 0) / att.length) : null;
  const trendUp = d.trend.length >= 2 ? d.trend[d.trend.length - 1].accuracy - d.trend[0].accuracy : null;
  return (
    <div>
      {adding && <AddDialog topic={topicOf(code)} onClose={() => setAdding(false)} />}
      <Link to="/weak-areas" className="mb-4 inline-flex items-center gap-1.5 text-sm text-fg-2 hover:text-fg"><ArrowLeft className="size-4" /> All weak areas</Link>
      <PageHeader eyebrow={`${d.subject} · ${d.chapter}`} title={d.subtopic}
        actions={<>
          <Button variant="secondary" onClick={() => setAdding(true)}><RotateCcw /> Add to revision</Button>
          <Button variant="secondary" loading={plan.isPending} onClick={() => plan.mutate({ topic_code: code, subtopic: d.subtopic })}><CalendarPlus /> Add to today</Button>
          <Button onClick={() => nav(practiseLink(code))}><Sparkles /> Practise this topic</Button>
        </>} />
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat label="Accuracy" value={att.length >= MIN_ATTEMPTS ? pct(correct / att.length) : "—"} sub={`${correct} of ${att.length} attempted`} icon={Target} />
        <Stat label="Mastery estimate" value={d.mastery ? pct(d.mastery.p_known) : "—"} sub={d.mastery ? MASTERY_LABEL[d.mastery.status] : "Not started"} />
        <Stat label="Average time" value={avgTime ? `${avgTime}s` : "—"} sub="per attempted question" />
        <Stat label="Repeated mistakes" value={d.repeated_mistakes} sub="same question wrong more than once" />
      </div>
      <div className="mt-6 grid gap-6 lg:grid-cols-[1.4fr_1fr]">
        <Card>
          <CardHeader title="Weekly accuracy" icon={trendUp !== null && trendUp < 0 ? TrendingDown : TrendingUp} description={d.trend.length < 2 ? "Appears after practice in at least two different weeks." : undefined} />
          <div className="h-64 px-2 pb-4 pt-4">
            {d.trend.length ? (
              <ResponsiveContainer>
                <LineChart data={d.trend.map((t) => ({ ...t, accuracy: Math.round(t.accuracy * 100) }))} margin={{ left: 0, right: 16, top: 8, bottom: 0 }}>
                  <CartesianGrid stroke={c.line} vertical={false} />
                  <XAxis dataKey="week" tick={{ fill: c.fg3, fontSize: 11 }} axisLine={false} tickLine={false} />
                  <YAxis domain={[0, 100]} unit="%" tick={{ fill: c.fg3, fontSize: 11 }} axisLine={false} tickLine={false} width={44} />
                  <Tooltip contentStyle={{ background: c.surface, border: `1px solid ${c.line}`, borderRadius: 12, color: c.fg }} formatter={(v: number, _n, p) => [`${v}% (${p.payload.attempted} attempted)`, "Accuracy"]} />
                  <Line isAnimationActive={false} type="monotone" dataKey="accuracy" stroke={c.gold} strokeWidth={2} dot={{ r: 3, fill: c.gold }} />
                </LineChart>
              </ResponsiveContainer>
            ) : <p className="px-3 text-sm text-fg-2">No attempts yet.</p>}
          </div>
        </Card>
        <Card>
          <CardHeader title={d.prediction?.is_weak ? "Why this is a weak area" : "What the evidence says"} icon={Info} />
          <div className="px-5 pb-5 pt-3 text-sm">
            {d.prediction ? (
              <>
                <div className="flex items-center justify-between"><span className="text-fg-2">Weakness score</span><span className="font-semibold tabular-nums text-fg">{Math.round(d.prediction.score * 100)}/100</span></div>
                <Progress className="mt-2" value={d.prediction.score * 100} tone={d.prediction.is_weak ? "danger" : "gold"} label="Weakness score" />
                <ul className="mt-4 grid gap-1.5 text-fg-2">{d.prediction.reasons.map((r, i) => <li key={i}>· {r}</li>)}</ul>
                <p className="mt-4 text-xs text-fg-3">Confidence in this result: {pct(d.prediction.confidence)}</p>
              </>
            ) : <p className="text-fg-2">Not enough attempts to assess this topic yet.</p>}
            <div className="mt-5 grid gap-2">
              {Object.entries(d.difficulty).map(([k, v]) => (
                <div key={k} className="flex items-center justify-between text-xs"><span className="capitalize text-fg-2">{k}</span><span className="tabular-nums text-fg">{v.correct} correct · {v.incorrect} wrong</span></div>
              ))}
            </div>
          </div>
        </Card>
      </div>
      <Card className="mt-6">
        <CardHeader title="Questions you got wrong" description="Open the original session to review the full solution." />
        <ul className="divide-y divide-line px-5 pb-3 pt-2">
          {d.incorrect.length ? d.incorrect.map((w) => (
            <li key={w.attempt_id} className="flex flex-col gap-1 py-3 sm:flex-row sm:items-center sm:justify-between">
              <div className="min-w-0">
                <p className="line-clamp-2 text-sm text-fg">{w.stem}</p>
                <p className="mt-0.5 text-xs text-fg-3">{fmtDateTime(w.attempted_at)} · {w.source === "pyq" ? "Previous-year question" : "AI practice"} · you chose {w.selected ?? "—"}, answer {w.correct}</p>
              </div>
              {w.session_id ? <Button size="sm" variant="ghost" onClick={() => nav(`/practice-generator/session/${w.session_id}`)}>Open session</Button>
                : w.pyq_question_id ? <Button size="sm" variant="ghost" onClick={() => nav("/question-bank")}>Question Bank</Button> : null}
            </li>
          )) : <li className="py-3 text-sm text-fg-2">No incorrect answers on this topic.</li>}
        </ul>
      </Card>
    </div>
  );
}

export default function WeakAreas() {
  const { topic } = useParams();
  return topic ? <TopicDetail code={topic} /> : <Overview />;
}

