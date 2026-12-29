import { useMemo, useState } from "react";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bar, BarChart, CartesianGrid, ComposedChart, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { BarChart3, ChevronRight, Clock, Download, FileText, Gauge, Layers, RotateCcw, Target } from "lucide-react";
import { toast } from "sonner";
import { download, put, qs } from "@/lib/api";
import { syncStudy } from "@/lib/sync";
import { analyticsQuery, analyticsRange } from "@/lib/pageData";
import { useChartColors, type ChartColors } from "@/lib/chart";
import { useChapters } from "@/lib/hooks";
import type { Subject } from "@/lib/types";
import { accuracyNote, accuracyText, addDays, cn, duration, fmtDate, isoDate, MASTERY_LABEL, MIN_ANSWERS, pct, SUBJECTS } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/form";
import { Badge, Card, CardHeader, EmptyState, PageHeader, Progress, Segmented, Skeleton, Stat, LoadError } from "@/components/ui/misc";

type Counts = { correct: number; incorrect: number; unattempted: number; accuracy: number | null };
interface Summary {
  totals: Counts & { attempted: number; total: number; study_seconds: number; avg_time_seconds: number | null };
  subjects: (Counts & { subject: string; avg_time: number | null })[];
  topics: (Counts & { topic_code: string; subject: string; chapter: string; subtopic: string; avg_time: number | null; trend: { week: string; accuracy: number; attempted: number }[] })[];
  difficulty: (Counts & { difficulty: string })[];
  daily: { date: string; attempted: number; correct: number; study_seconds: number }[];
  weekly: { week: string; attempted: number; correct: number; study_seconds: number }[];
  monthly: { month: string; attempted: number; correct: number; study_seconds: number }[];
  coverage: { counts: Record<string, number>; total_topics: number; touched: number; coverage: number; mastered_share: number };
  mastery_tree: { subject: string; name: string; chapters: { code: string; name: string; subtopics: { code: string; name: string; status: string; attempts: number; accuracy: number | null; mastery: number | null; manual: boolean }[] }[] }[];
  revision_effectiveness: { pairs: { topic: string; before: number; after: number; date: string }[]; avg_change: number | null; revisions_completed: number };
  pyq: (Counts & { year: number; slot: string; slot_id: string })[];
}

const LEVELS = ["easy", "medium", "hard"];
const RANGES = [{ v: "7", label: "7 days" }, { v: "30", label: "30 days" }, { v: "90", label: "90 days" }, { v: "all", label: "All time" }, { v: "custom", label: "Custom" }];
const STATUS_TONE: Record<string, string> = { mastered: "bg-success", practised: "bg-gold", needs_revision: "bg-warning", in_progress: "bg-info", not_started: "bg-surface-2 border border-line" };

const tip = (c: ChartColors) => ({ contentStyle: { background: c.surface, border: `1px solid ${c.line}`, borderRadius: 12, color: c.fg, fontSize: 12 }, cursor: { fill: c.surface2 } });

export default function Analytics() {
  const c = useChartColors();
  const [range, setRange] = useState("30");
  const [cStart, setCStart] = useState(addDays(isoDate(), -30));
  const [cEnd, setCEnd] = useState(isoDate());
  const [subject, setSubject] = useState("");
  const [chapter, setChapter] = useState("");
  const [granularity, setGranularity] = useState<"daily" | "weekly" | "monthly">("daily");
  const [exporting, setExporting] = useState<string | null>(null);
  const chapters = useChapters((subject || null) as Subject | null);

  const filters = useMemo(() => ({
    start: range === "custom" ? cStart : analyticsRange(range),
    end: range === "custom" ? cEnd : undefined, subject, topic: chapter,
  }), [range, cStart, cEnd, subject, chapter]);
  // The current figures stay (dimmed) while a filter change loads, so the page keeps its height and scroll position.
  const { data: d, isLoading, isPlaceholderData, error, refetch } = useQuery({ ...analyticsQuery<Summary>(filters), placeholderData: keepPreviousData });

  async function exp(format: "csv" | "pdf") {
    setExporting(format);
    try {
      await download(`/api/v1/analytics/export${qs({ format, ...filters })}`, `zenith-report.${format}`);
    } catch (e) {
      toast.error((e as Error).message);
    } finally {
      setExporting(null);
    }
  }

  const series = d ? (granularity === "daily" ? d.daily.map((x) => ({ label: fmtDate(x.date, { day: "numeric", month: "short" }), ...x }))
    : granularity === "weekly" ? d.weekly.map((x) => ({ label: x.week, ...x })) : d.monthly.map((x) => ({ label: x.month, ...x })))
    .map((x) => ({ ...x, accuracy: x.attempted >= MIN_ANSWERS ? Math.round((x.correct / x.attempted) * 100) : null, minutes: Math.round(x.study_seconds / 60) })) : [];

  return (
    <div>
      <PageHeader eyebrow="Performance" title="Analytics & Reports" description="Accuracy, speed and coverage from your own practice, previous-year questions and revisions."
        actions={<><Button variant="secondary" loading={exporting === "csv"} onClick={() => exp("csv")}><Download /> CSV</Button><Button variant="secondary" loading={exporting === "pdf"} onClick={() => exp("pdf")}><FileText /> PDF report</Button></>} />

      <Card className="mb-6 flex flex-wrap items-end gap-3 p-4">
        <Segmented label="Date range" value={range} onChange={setRange} options={RANGES.map((r) => ({ value: r.v, label: r.label }))} />
        {range === "custom" && (
          <div className="flex items-center gap-2">
            <Input type="date" aria-label="From" className="h-9 w-40" value={cStart} max={cEnd} onChange={(e) => setCStart(e.target.value)} />
            <span className="text-fg-3">–</span>
            <Input type="date" aria-label="To" className="h-9 w-40" value={cEnd} min={cStart} onChange={(e) => setCEnd(e.target.value)} />
          </div>
        )}
        <Select aria-label="Subject" className="h-9 w-40" value={subject} onChange={(e) => { setSubject(e.target.value); setChapter(""); }}><option value="">All subjects</option>{SUBJECTS.map((s) => <option key={s.code}>{s.code}</option>)}</Select>
        <Select aria-label="Chapter" className="h-9 w-52" value={chapter} disabled={!subject} onChange={(e) => setChapter(e.target.value)}><option value="">All chapters</option>{chapters.map((ch) => <option key={ch.code} value={ch.code}>{ch.name}</option>)}</Select>
      </Card>

      {isLoading ? <div className="grid gap-4">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-48" />)}</div> : !d ? <Card><LoadError what="Your analytics" error={error} onRetry={refetch} /></Card> : (
        <div className={cn("grid gap-6 transition-opacity", isPlaceholderData && "opacity-60")} aria-busy={isPlaceholderData}>
          <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
            <Stat label="Accuracy" icon={Gauge} value={accuracyText(d.totals.correct, d.totals.incorrect)} sub={accuracyNote(d.totals.correct, d.totals.incorrect)} />
            <Stat label="Average solving time" icon={Clock} value={d.totals.avg_time_seconds ? `${Math.round(d.totals.avg_time_seconds)}s` : "—"} sub="per answered question" />
            <Stat label="Questions attempted" icon={Target} value={d.totals.attempted} sub={`${d.totals.unattempted} left unattempted`} />
            <Stat label="Study time" value={duration(d.totals.study_seconds)} sub="in this period" />
          </div>

          <div className="grid gap-6 lg:grid-cols-2">
            <Card>
              <CardHeader title="By section" icon={Target} />
              <div className="grid gap-4 px-5 pb-5 pt-4">
                {SUBJECTS.map((s) => {
                  const x = d.subjects.find((y) => y.subject === s.code);
                  const att = x ? x.correct + x.incorrect : 0;
                  return (
                    <div key={s.code}>
                      <div className="flex items-baseline justify-between text-sm"><span className="font-medium text-fg">{s.code} <span className="font-normal text-fg-3">· {att} attempted{x?.avg_time ? ` · ${Math.round(x.avg_time)}s each` : ""}</span></span><span className="tabular-nums text-fg">{accuracyText(x?.correct ?? 0, x?.incorrect ?? 0)}</span></div>
                      <Progress className="mt-2" value={att >= MIN_ANSWERS ? (x?.accuracy ?? 0) * 100 : 0} label={`${s.code} accuracy`} />
                    </div>
                  );
                })}
              </div>
            </Card>
            <Card>
              <CardHeader title="By difficulty" icon={Gauge} />
              <div className="h-56 px-2 pb-3 pt-3">
                {d.totals.attempted >= MIN_ANSWERS ? (
                  <ResponsiveContainer>
                    <BarChart data={[...d.difficulty].sort((a, b) => LEVELS.indexOf(a.difficulty) - LEVELS.indexOf(b.difficulty)).map((x) => ({ ...x, label: x.difficulty[0].toUpperCase() + x.difficulty.slice(1) }))} margin={{ left: 0, right: 8, top: 8, bottom: 0 }}>
                      <CartesianGrid stroke={c.line} vertical={false} />
                      <XAxis dataKey="label" tick={{ fill: c.fg3, fontSize: 11 }} axisLine={false} tickLine={false} />
                      <YAxis tick={{ fill: c.fg3, fontSize: 11 }} axisLine={false} tickLine={false} width={32} allowDecimals={false} />
                      <Tooltip {...tip(c)} />
                      <Bar isAnimationActive={false} dataKey="correct" name="Correct" stackId="a" fill={c.gold} maxBarSize={48} />
                      <Bar isAnimationActive={false} dataKey="incorrect" name="Incorrect" stackId="a" fill={c.danger} radius={[4, 4, 0, 0]} maxBarSize={48} />
                    </BarChart>
                  </ResponsiveContainer>
                ) : <p className="px-3 text-sm text-fg-2">Shown after {MIN_ANSWERS} answers in this period.</p>}
              </div>
            </Card>
          </div>

          <TopicTable topics={d.topics} c={c} />
          <Coverage tree={d.mastery_tree} counts={d.coverage.counts} touched={d.coverage.touched} total={d.coverage.total_topics} />

          <Card>
            <CardHeader title="Activity and accuracy over time" icon={BarChart3}
              action={<Segmented label="Granularity" value={granularity} onChange={setGranularity} options={[{ value: "daily", label: "Daily" }, { value: "weekly", label: "Weekly" }, { value: "monthly", label: "Monthly" }]} />} />
            <div className="h-72 px-2 pb-4 pt-4">
              {series.length ? (
                <ResponsiveContainer>
                  <ComposedChart data={series} margin={{ left: 0, right: 8, top: 8, bottom: 0 }}>
                    <CartesianGrid stroke={c.line} vertical={false} />
                    <XAxis dataKey="label" tick={{ fill: c.fg3, fontSize: 11 }} axisLine={false} tickLine={false} minTickGap={16} />
                    <YAxis yAxisId="q" tick={{ fill: c.fg3, fontSize: 11 }} axisLine={false} tickLine={false} width={36} allowDecimals={false} />
                    <YAxis yAxisId="a" orientation="right" domain={[0, 100]} unit="%" tick={{ fill: c.fg3, fontSize: 11 }} axisLine={false} tickLine={false} width={44} />
                    <Tooltip {...tip(c)} />
                    <Bar isAnimationActive={false} yAxisId="q" dataKey="attempted" name="Questions" fill={c.goldMuted} radius={[4, 4, 0, 0]} maxBarSize={28} />
                    <Line isAnimationActive={false} yAxisId="a" type="monotone" dataKey="accuracy" name="Accuracy %" stroke={c.fg} strokeWidth={2} dot={{ r: 2.5, fill: c.fg }} connectNulls />
                  </ComposedChart>
                </ResponsiveContainer>
              ) : <EmptyState icon={BarChart3} title="No activity in this period" />}
            </div>
            <div className="flex gap-4 px-5 pb-4 text-xs text-fg-3">
              <span className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm" style={{ background: c.goldMuted }} /> Questions attempted</span>
              <span className="flex items-center gap-1.5"><span className="h-0.5 w-3" style={{ background: c.fg }} /> Accuracy, on periods with {MIN_ANSWERS} or more answers</span>
            </div>
          </Card>

          <div className="grid gap-6 lg:grid-cols-2">
            <Card className="p-5">
              <p className="flex items-center gap-2 text-[15px] font-semibold text-fg"><RotateCcw className="size-4 text-gold" /> Revision effectiveness</p>
              <p className="mt-3 text-sm text-fg-2">{d.revision_effectiveness.revisions_completed} revisions completed</p>
              {d.revision_effectiveness.avg_change != null ? (
                <>
                  <p className="mt-2 text-3xl font-semibold tabular-nums text-fg">{d.revision_effectiveness.avg_change >= 0 ? "+" : ""}{Math.round(d.revision_effectiveness.avg_change * 100)} pts</p>
                  <p className="text-xs text-fg-3">average change in topic accuracy: the 14 days before a revision against its practice set and the 14 days after</p>
                  <ul className="mt-3 grid gap-1 text-xs text-fg-2">{d.revision_effectiveness.pairs.slice(-5).reverse().map((p, i) => <li key={i} className="flex justify-between"><span className="truncate">{p.topic}</span><span className="tabular-nums">{Math.round(p.before * 100)}% → {Math.round(p.after * 100)}%</span></li>)}</ul>
                </>
              ) : <p className="mt-2 text-xs text-fg-3">Shown once you practise a topic both before and after revising it.</p>}
            </Card>
            <Card className="p-5">
              <p className="flex items-center gap-2 text-[15px] font-semibold text-fg"><FileText className="size-4 text-gold" /> Previous-year papers</p>
              {d.pyq.length ? (
                <ul className="mt-3 grid gap-2 text-sm">{d.pyq.map((p) => (
                  <li key={p.slot_id} className="flex justify-between"><span className="text-fg-2">CAT {p.year} · {p.slot}</span><span className="tabular-nums text-fg">{p.correct}/{p.correct + p.incorrect}{enough(p) ? ` · ${pct(p.accuracy)}` : ""}</span></li>
                ))}</ul>
              ) : <p className="mt-3 text-sm text-fg-2">No previous-year questions attempted in this period.</p>}
            </Card>
          </div>
        </div>
      )}
    </div>
  );
}

const enough = (x: { correct: number; incorrect: number }) => x.correct + x.incorrect >= MIN_ANSWERS;

function TopicTable({ topics, c }: { topics: Summary["topics"]; c: ChartColors }) {
  const [sort, setSort] = useState<"accuracy" | "attempts" | "time">("accuracy");
  const [open, setOpen] = useState<string | null>(null);
  const rows = [...topics].sort((a, b) => sort === "attempts" ? (b.correct + b.incorrect) - (a.correct + a.incorrect)
    : sort === "time" ? (b.avg_time ?? 0) - (a.avg_time ?? 0) : Number(enough(b)) - Number(enough(a)) || (a.accuracy ?? 2) - (b.accuracy ?? 2));
  return (
    <Card>
      <CardHeader title="Topic performance" icon={Layers} description={`Select a row to see its weekly trend. Topics with fewer than ${MIN_ANSWERS} answers show the count instead of a percentage.`}
        action={<Select aria-label="Sort topics" className="h-9 w-44" value={sort} onChange={(e) => setSort(e.target.value as typeof sort)}><option value="accuracy">Lowest accuracy</option><option value="attempts">Most attempted</option><option value="time">Slowest</option></Select>} />
      <div className="overflow-x-auto px-2 pb-3 pt-3">
        {rows.length ? (
          <table className="w-full text-sm">
            <thead><tr className="text-left text-xs text-fg-3"><th className="px-3 pb-2 font-medium">Topic</th><th className="pb-2 text-right font-medium">Attempted</th><th className="pb-2 text-right font-medium">Accuracy</th><th className="px-3 pb-2 text-right font-medium">Avg time</th></tr></thead>
            <tbody>
              {rows.map((t) => (
                <FragmentRow key={t.topic_code} t={t} open={open === t.topic_code} onToggle={() => setOpen(open === t.topic_code ? null : t.topic_code)} c={c} />
              ))}
            </tbody>
          </table>
        ) : <p className="px-3 text-sm text-fg-2">No topic data in this period.</p>}
      </div>
    </Card>
  );
}

function FragmentRow({ t, open, onToggle, c }: { t: Summary["topics"][number]; open: boolean; onToggle: () => void; c: ChartColors }) {
  return (
    <>
      <tr className="cursor-pointer border-t border-line hover:bg-surface-2/50" onClick={onToggle} aria-expanded={open}>
        <td className="px-3 py-2.5"><span className="flex items-center gap-2"><ChevronRight className={cn("size-3.5 text-fg-3 transition-transform", open && "rotate-90")} /><Badge>{t.subject}</Badge><span className="text-fg">{t.subtopic}</span><span className="hidden text-xs text-fg-3 md:inline">{t.chapter}</span></span></td>
        <td className="py-2.5 text-right tabular-nums text-fg-2">{t.correct + t.incorrect}</td>
        <td className={cn("py-2.5 text-right tabular-nums", !enough(t) ? "text-fg-3" : (t.accuracy ?? 1) < 0.5 ? "text-danger" : "text-fg")} title={enough(t) ? undefined : `Percentage shown from ${MIN_ANSWERS} answers`}>{enough(t) ? pct(t.accuracy) : `${t.correct}/${t.correct + t.incorrect}`}</td>
        <td className="px-3 py-2.5 text-right tabular-nums text-fg-2">{t.avg_time ? `${Math.round(t.avg_time)}s` : "—"}</td>
      </tr>
      {open && (
        <tr><td colSpan={4} className="px-3 pb-3">
          <div className="h-40">
            <ResponsiveContainer>
              <LineChart data={t.trend.map((x) => ({ ...x, accuracy: Math.round(x.accuracy * 100) }))} margin={{ left: 0, right: 12, top: 8, bottom: 0 }}>
                <CartesianGrid stroke={c.line} vertical={false} />
                <XAxis dataKey="week" tick={{ fill: c.fg3, fontSize: 10 }} axisLine={false} tickLine={false} />
                <YAxis domain={[0, 100]} unit="%" tick={{ fill: c.fg3, fontSize: 10 }} axisLine={false} tickLine={false} width={40} />
                <Tooltip {...tip(c)} />
                <Line isAnimationActive={false} type="monotone" dataKey="accuracy" name="Accuracy %" stroke={c.gold} strokeWidth={2} dot={{ r: 2.5, fill: c.gold }} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </td></tr>
      )}
    </>
  );
}

function Coverage({ tree, counts, touched, total }: { tree: Summary["mastery_tree"]; counts: Record<string, number>; touched: number; total: number }) {
  const qc = useQueryClient();
  const [subject, setSubject] = useState(tree[0]?.subject ?? "QA");
  const setStatus = useMutation({
    mutationFn: ({ code, status }: { code: string; status: string | null }) => put(`/syllabus/${code}/status`, { status }),
    onSuccess: () => { void syncStudy(qc); toast.success("Status updated"); },
    onError: (e: Error) => toast.error(e.message),
  });
  const s = tree.find((x) => x.subject === subject);
  return (
    <Card>
      <CardHeader title="Syllabus coverage and mastery" icon={Layers} description={`${touched} of ${total} subtopics started. Change a status yourself if it is wrong; choose Auto to undo.`}
        action={<Segmented label="Subject" value={subject} onChange={setSubject} options={tree.map((t) => ({ value: t.subject, label: t.subject }))} />} />
      <div className="flex flex-wrap gap-3 px-5 pt-3 text-xs text-fg-3">
        {Object.entries(MASTERY_LABEL).map(([k, l]) => <span key={k} className="flex items-center gap-1.5"><span className={cn("size-2.5 rounded-sm", STATUS_TONE[k])} /> {l} ({counts[k] ?? 0})</span>)}
      </div>
      <div className="grid gap-4 px-5 pb-5 pt-4 md:grid-cols-2">
        {s?.chapters.map((ch) => (
          <div key={ch.code} className="rounded-xl border border-line p-3">
            <p className="mb-2 text-sm font-semibold text-fg">{ch.name}</p>
            <ul className="grid gap-1.5">
              {ch.subtopics.map((t) => (
                <li key={t.code} className="flex items-center gap-2 text-sm">
                  <span className={cn("size-2.5 shrink-0 rounded-sm", STATUS_TONE[t.status])} aria-hidden />
                  <span className="min-w-0 flex-1 truncate text-fg-2">{t.name}</span>
                  <span className="hidden text-xs tabular-nums text-fg-3 sm:inline">{t.attempts >= MIN_ANSWERS ? `${t.attempts} · ${pct(t.accuracy)}` : t.attempts ? `${t.attempts} answered` : ""}</span>
                  <select aria-label={`Status for ${t.name}`} value={t.manual ? t.status : ""} onChange={(e) => setStatus.mutate({ code: t.code, status: e.target.value || null })}
                    className="h-7 rounded-md border border-line bg-surface-2 px-1.5 text-xs text-fg-2 focus:border-gold focus:outline-none">
                    <option value="">Auto: {MASTERY_LABEL[t.status]}</option>
                    {Object.entries(MASTERY_LABEL).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
                  </select>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
    </Card>
  );
}
