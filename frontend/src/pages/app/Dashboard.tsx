import { useEffect } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { ArrowRight, BookOpenCheck, CalendarCheck, CheckCircle2, Clock, Compass, Flame, Gauge, GraduationCap, Plus, RotateCcw, Target, Trophy, Wand2 } from "lucide-react";
import { post } from "@/lib/api";
import { dashboardQuery } from "@/lib/pageData";
import type { Revision, Task } from "@/lib/types";
import { accuracyNote, accuracyText, cn, duration, fmtDate, MIN_ANSWERS } from "@/lib/utils";
import { ActivityHeatmap, type ActivityDay } from "@/components/ActivityHeatmap";
import { Countdown, type Exam } from "@/components/Countdown";
import { Button } from "@/components/ui/button";
import { Badge, Card, CardHeader, LoadError, Progress, Skeleton, Stat } from "@/components/ui/misc";

interface Dash {
  user: { first_name: string };
  today: string;
  exam: Exam;
  targets: { daily_minutes: number; daily_questions: number; target_percentile: number | null };
  tasks: { total: number; completed: number; pending: number; percent: number; planned_minutes: number; completed_minutes: number; items: Task[] };
  today_questions: number;
  totals: { attempted: number; correct: number; incorrect: number; unattempted: number; accuracy: number | null; study_seconds: number; total: number };
  streak: number;
  longest_streak: number;
  streak_reward: { unlocked: boolean; announce: boolean };
  subjects: { subject: string; correct: number; incorrect: number; unattempted: number }[];
  syllabus: { total: number; started: number; coverage: number; mastered: number; practised: number; needs_revision: number };
  readiness: { enough_data: boolean; score: number | null; level: string | null; needed: { answers: number; topics: number } };
  weakest: { topic_code: string; topic: string; subject: string; reason: string }[];
  revisions: { due_today: Revision[]; overdue: Revision[]; upcoming: Revision[]; overdue_count: number };
  activity: ActivityDay[];
}

function greeting() {
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
}

const more = (n: number, what: string) => n > 0 && `${n} more ${what}${n === 1 ? "" : "s"}`;

const SUBJECT_NAME: Record<string, string> = { QA: "Quantitative Ability", DILR: "Data Interpretation & LR", VARC: "Verbal & Reading" };

function TargetRow({ label, value, target }: { label: string; value: number; target: number }) {
  return (
    <div className="mt-2.5">
      <p className="mb-1.5 flex justify-between text-xs"><span className="text-fg-2">{label}</span><span className="tabular-nums text-fg">{value} / {target}</span></p>
      <Progress value={Math.min(100, (value / Math.max(1, target)) * 100)} label={`${label} today`} />
    </div>
  );
}

export default function Dashboard() {
  const qc = useQueryClient();
  const { data: d, dataUpdatedAt, isLoading, error, refetch } = useQuery(dashboardQuery<Dash>());

  const announce = !!d?.streak_reward.announce;
  useEffect(() => {
    if (!announce) return;
    // The server lets exactly one request claim the notice, so it appears once across tabs and devices.
    post<{ show: boolean }>("/dashboard/streak-reward/seen").then((r) => {
      if (r.show) toast.success("30-Day Study Streak Unlocked!");
      qc.setQueryData<Dash>(["dashboard"], (x) => x && { ...x, streak_reward: { ...x.streak_reward, announce: false } });
    }).catch(() => undefined);
  }, [announce, qc]);

  if (isLoading) {
    return (
      <div className="flex flex-col gap-6" aria-busy="true" aria-label="Loading dashboard">
        <Skeleton className="h-[92px]" /><Skeleton className="h-48" /><Skeleton className="h-[420px]" />
        {[0, 1].map((r) => <div key={r} className="grid gap-4 md:grid-cols-3">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-32" />)}</div>)}
      </div>
    );
  }
  // A failed background refresh keeps the last figures on screen.
  if (!d) return <LoadError what="Your dashboard" error={error} onRetry={refetch} />;

  const todayActivity = d.activity[d.activity.length - 1];
  const revisions = [
    ...d.revisions.overdue.map((r) => ({ ...r, tag: "Overdue" as const })), ...d.revisions.due_today.map((r) => ({ ...r, tag: "Today" as const })),
    ...d.revisions.upcoming.map((r) => ({ ...r, tag: "Upcoming" as const })),
  ].slice(0, 2);
  const subjMap = Object.fromEntries(d.subjects.map((s) => [s.subject, s]));
  return (
    <div className="flex flex-col gap-6">
      {/* Welcome */}
      <div>
        <p className="eyebrow">{fmtDate(d.today, { weekday: "long", day: "numeric", month: "long", year: "numeric" })}</p>
        <h1 className="mt-2 text-[28px] font-semibold text-fg">{greeting()}, {d.user.first_name}</h1>
        <p className="mt-1 text-sm text-fg-2">
          Target: CAT {d.exam.year}{d.targets.target_percentile ? ` · ${d.targets.target_percentile} percentile goal` : ""} · {d.targets.daily_minutes} min and {d.targets.daily_questions} questions a day
        </p>
      </div>

      <Countdown exam={d.exam} fetchedAt={dataUpdatedAt} />

      {/* Streak and daily activity */}
      <Card className="p-5 sm:p-7">
        <div className="grid gap-7 xl:grid-cols-[270px_minmax(0,1fr)] xl:gap-10">
          <div className="flex flex-col gap-5">
            <div className="flex items-center gap-4">
              <span className="grid size-14 shrink-0 place-items-center rounded-2xl border border-line-strong bg-surface-2"><Flame className={cn("size-7", d.streak ? "text-gold" : "text-fg-3")} aria-hidden /></span>
              <div>
                <p className="text-5xl font-semibold leading-none tabular-nums text-fg" data-testid="current-streak">{d.streak}<span className="ml-2 text-base font-medium text-fg-2">day{d.streak === 1 ? "" : "s"}</span></p>
                <p className="mt-1.5 text-sm text-fg-2">Current streak</p>
              </div>
            </div>
            <p className="flex items-center justify-between rounded-xl border border-line px-4 py-2.5 text-sm"><span className="flex items-center gap-2 text-fg-2"><Trophy className="size-4 text-gold-muted" aria-hidden /> Longest streak</span><span className="font-semibold tabular-nums text-fg" data-testid="longest-streak">{d.longest_streak} day{d.longest_streak === 1 ? "" : "s"}</span></p>
            <div className="rounded-xl border border-line px-4 py-3">
              <p className="text-sm font-medium text-fg">Today against your target</p>
              <TargetRow label="Questions" value={d.today_questions} target={d.targets.daily_questions} />
              <TargetRow label="Minutes" value={Math.round(todayActivity.study_seconds / 60)} target={d.targets.daily_minutes} />
              {!todayActivity.active && <p className="mt-2.5 text-xs text-fg-3">{d.streak ? "Study today to keep your streak going." : "Solve questions or complete a task to start a streak."}</p>}
            </div>
          </div>
          <div className="min-w-0">
            <h2 className="mb-3 text-[15px] font-semibold text-fg">Daily activity</h2>
            <ActivityHeatmap days={d.activity} targetQuestions={d.targets.daily_questions} targetMinutes={d.targets.daily_minutes} snake={d.streak_reward.unlocked} />
          </div>
        </div>
      </Card>

      {/* Overall statistics */}
      <div className="grid gap-4 sm:grid-cols-3">
        <Stat label="Questions attempted" icon={Target} value={d.totals.attempted} sub={`${d.totals.correct} correct · ${d.totals.incorrect} incorrect`} />
        <Stat label="Overall accuracy" icon={Gauge} value={accuracyText(d.totals.correct, d.totals.incorrect)} sub={d.totals.attempted >= MIN_ANSWERS ? "of all answered questions" : `Shown after ${MIN_ANSWERS} answers`} />
        <Stat label="Total study time" icon={Clock} value={duration(d.totals.study_seconds)} sub="practice, tasks and revisions" />
      </div>

      {/* Syllabus and preparation */}
      <div className="grid gap-4 sm:grid-cols-3">
        <Stat label="Syllabus coverage" icon={BookOpenCheck} value={`${Math.round(d.syllabus.coverage * 100)}%`} sub={`${d.syllabus.started} of ${d.syllabus.total} topics started`} />
        <Stat label="Topics mastered" icon={GraduationCap} value={d.syllabus.mastered} sub={`${d.syllabus.practised} practised · ${d.syllabus.needs_revision} need revision`} />
        <Stat label="Preparation readiness" icon={Compass} value={d.readiness.enough_data ? <>{d.readiness.level} <span className="text-sm font-medium text-fg-3">{d.readiness.score}/100</span></> : "Not enough data"}
          sub={d.readiness.enough_data ? "coverage, mastery, accuracy and consistency; not a percentile"
            : `Needs ${[more(d.readiness.needed.answers, "answer"), more(d.readiness.needed.topics, "topic")].filter(Boolean).join(" and ")}`} />
      </div>

      {/* Subjects */}
      <div className="grid gap-4 md:grid-cols-3">
        {(["QA", "DILR", "VARC"] as const).map((s) => {
          const x = subjMap[s] ?? { correct: 0, incorrect: 0 };
          const att = x.correct + x.incorrect;
          return (
            <Card key={s} className="p-5">
              <div className="flex items-center justify-between"><Badge tone="gold">{s}</Badge><span className="text-xs tabular-nums text-fg-3">{att} attempted</span></div>
              <p className="mt-3 text-[13px] text-fg-2">{SUBJECT_NAME[s]}</p>
              <p className="mt-1 text-2xl font-semibold tabular-nums text-fg">{accuracyText(x.correct, x.incorrect)}</p>
              <p className="mt-1 text-xs text-fg-3">{att >= MIN_ANSWERS ? "accuracy" : accuracyNote(x.correct, x.incorrect)}</p>
            </Card>
          );
        })}
      </div>

      <div className="grid items-start gap-6 xl:grid-cols-3">
        {/* Today's plan */}
        <Card>
          <CardHeader title="Today's plan" icon={CalendarCheck} description={d.tasks.total ? `${d.tasks.completed} of ${d.tasks.total} tasks complete` : undefined}
            action={<Button asChild variant="ghost" size="sm"><Link to="/daily-plan">Open <ArrowRight /></Link></Button>} />
          <div className="px-5 pb-5 pt-3">
            {d.tasks.total ? (
              <>
                <Progress value={(d.tasks.completed_minutes / Math.max(1, d.tasks.planned_minutes)) * 100} label="Planned study completed" />
                <p className="mt-1.5 text-xs tabular-nums text-fg-3">{d.tasks.completed_minutes} of {d.tasks.planned_minutes} planned minutes done</p>
                <ul className="mt-3 divide-y divide-line">
                  {d.tasks.items.slice(0, 4).map((t) => (
                    <li key={t.id} className="flex items-center gap-3 py-2.5">
                      {t.status === "completed" ? <CheckCircle2 className="size-4 shrink-0 text-success" aria-label="Completed" /> : <span className="size-4 shrink-0 rounded-full border border-line-strong" aria-label="To do" />}
                      <span className={cn("min-w-0 flex-1 truncate text-sm", t.status === "completed" ? "text-fg-3 line-through" : "text-fg")}>{t.title}</span>
                      <span className="text-xs tabular-nums text-fg-3">{t.planned_minutes}m</span>
                    </li>
                  ))}
                </ul>
                {d.tasks.total > 4 && <Link to="/daily-plan" className="mt-2 inline-block text-xs text-gold hover:underline">{d.tasks.total - 4} more</Link>}
              </>
            ) : (
              <>
                <p className="text-sm text-fg-2">Nothing planned for today yet.</p>
                <div className="mt-4 flex flex-wrap gap-2">
                  <Button asChild size="sm" variant="secondary"><Link to="/daily-plan?new=task"><Plus /> Add task</Link></Button>
                  <Button asChild size="sm" variant="secondary"><Link to="/daily-plan?new=plan"><Wand2 /> Generate plan</Link></Button>
                </div>
              </>
            )}
          </div>
        </Card>

        {/* Upcoming revisions */}
        <Card>
          <CardHeader title="Upcoming revisions" icon={RotateCcw} description={d.revisions.overdue_count ? `${d.revisions.overdue_count} overdue` : undefined}
            action={<Button asChild variant="ghost" size="sm"><Link to="/revision">All <ArrowRight /></Link></Button>} />
          <ul className="px-5 pb-5 pt-3 text-sm">
            {revisions.map((r) => (
              <li key={r.id} className="flex items-center justify-between gap-3 border-b border-line py-2.5 last:border-0">
                <span className="min-w-0"><span className="block truncate text-fg">{r.subtopic}</span><span className="block text-xs text-fg-3">{r.question_count} questions</span></span>
                <Badge tone={r.tag === "Overdue" ? "danger" : r.tag === "Today" ? "gold" : "neutral"}>{r.tag === "Upcoming" ? fmtDate(r.due_date, { day: "numeric", month: "short" }) : r.tag}</Badge>
              </li>
            ))}
            {!revisions.length && <li className="text-fg-2">No revisions scheduled. Topics you get wrong are scheduled automatically.</li>}
          </ul>
        </Card>

        {/* Weakest topics */}
        <Card>
          <CardHeader title="Weakest topics" icon={Target} action={<Button asChild variant="ghost" size="sm"><Link to="/weak-areas">All <ArrowRight /></Link></Button>} />
          <ul className="px-5 pb-5 pt-3">
            {d.weakest.length ? d.weakest.map((w) => (
              <li key={w.topic_code} className="border-b border-line py-2.5 last:border-0">
                <Link to={`/weak-areas/${w.topic_code}`} className="group block">
                  <p className="text-sm font-medium text-fg group-hover:text-gold"><Badge className="mr-2">{w.subject}</Badge>{w.topic.split(" › ").pop()}</p>
                  <p className="mt-1 text-xs text-fg-3">{w.reason}</p>
                </Link>
              </li>
            )) : <li className="text-sm text-fg-2">No weak topics yet. Zenith needs several attempts per topic before judging one.</li>}
          </ul>
        </Card>
      </div>
    </div>
  );
}
