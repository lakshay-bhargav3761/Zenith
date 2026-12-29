import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarDays, Check, ChevronLeft, ChevronRight, Clock, History, List, Pencil, Plus, Sparkles, Target, Trash2, Wand2 } from "lucide-react";
import { toast } from "sonner";
import { del, get, patch, post, qs } from "@/lib/api";
import { syncStudy } from "@/lib/sync";
import { planQuery } from "@/lib/pageData";
import type { Task } from "@/lib/types";
import { addDays, cn, fmtDate, isoDate } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Field, Input, Select, Textarea } from "@/components/ui/form";
import { Badge, Card, Dialog, EmptyState, PageHeader, Progress, Segmented, Skeleton, LoadError } from "@/components/ui/misc";
import { TopicPicker, type TopicValue } from "@/components/TopicPicker";

interface Plan {
  date: string;
  tasks: Task[];
  progress: { total: number; completed: number; percent: number; planned_minutes: number; completed_minutes: number };
  targets: { daily_minutes: number; daily_questions: number };
}
interface Suggestion { kind: string; title: string; subject: string | null; topic_code: string | null; planned_minutes: number; question_target: number; priority: string; reason: string; source_task_id?: string }

/** The plan as it will be once the task has this status. */
export function withStatus(p: Plan, id: string, status: Task["status"]): Plan {
  const tasks = p.tasks.map((t) => (t.id === id ? { ...t, status } : t));
  const done = tasks.filter((t) => t.status === "completed");
  return { ...p, tasks, progress: { ...p.progress, completed: done.length, percent: tasks.length ? Math.round((done.length / tasks.length) * 100) : 0,
    completed_minutes: done.reduce((n, t) => n + t.planned_minutes, 0) } };
}

const PRIORITY_TONE = { high: "danger", medium: "gold", low: "neutral" } as const;

function TaskDialog({ open, onOpenChange, task, date }: { open: boolean; onOpenChange: (o: boolean) => void; task: Task | null; date: string }) {
  const qc = useQueryClient();
  const [form, setForm] = useState(() => ({
    title: task?.title ?? "", planned_minutes: task?.planned_minutes ?? 30, question_target: task?.question_target ?? 10,
    priority: task?.priority ?? "medium", due_date: task?.due_date ?? date, notes: task?.notes ?? "",
  }));
  const [newId] = useState(() => crypto.randomUUID()); // sending the form again never creates a second task
  const [topic, setTopic] = useState<TopicValue>({ subject: task?.subject ?? "", chapter: task?.topic_code?.split(".").slice(0, 2).join(".") ?? "", topic: task?.topic_code ?? "" });
  const save = useMutation({
    mutationFn: () => {
      const body = { ...form, notes: form.notes || null, subject: topic.subject || null, topic_code: topic.topic || null };
      return task ? patch(`/daily-plan/tasks/${task.id}`, body) : post("/daily-plan/tasks", { ...body, id: newId });
    },
    onSuccess: () => {
      toast.success(task ? "Task updated" : "Task added");
      void syncStudy(qc);
      onOpenChange(false);
    },
    onError: (e: Error) => toast.error(e.message),
  });
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title={task ? "Edit task" : "Add a task"} wide
      footer={<><Button variant="ghost" onClick={() => onOpenChange(false)}>Cancel</Button><Button loading={save.isPending} disabled={!form.title.trim()} onClick={() => save.mutate()}>{task ? "Save changes" : "Add task"}</Button></>}>
      <div className="grid gap-4">
        <Field label="Title">{(p) => <Input {...p} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} placeholder="e.g. Practise Time, Speed and Distance" />}</Field>
        <TopicPicker value={topic} onChange={setTopic} compact />
        <div className="grid gap-4 sm:grid-cols-4">
          <Field label="Duration (min)">{(p) => <Input {...p} type="number" min={5} max={600} value={form.planned_minutes} onChange={(e) => setForm({ ...form, planned_minutes: Number(e.target.value) })} />}</Field>
          <Field label="Question target">{(p) => <Input {...p} type="number" min={0} max={500} value={form.question_target} onChange={(e) => setForm({ ...form, question_target: Number(e.target.value) })} />}</Field>
          <Field label="Priority">{(p) => <Select {...p} value={form.priority} onChange={(e) => setForm({ ...form, priority: e.target.value as Task["priority"] })}><option value="high">High</option><option value="medium">Medium</option><option value="low">Low</option></Select>}</Field>
          <Field label="Due date">{(p) => <Input {...p} type="date" value={form.due_date} onChange={(e) => setForm({ ...form, due_date: e.target.value })} />}</Field>
        </div>
        <Field label="Notes">{(p) => <Textarea {...p} value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} />}</Field>
      </div>
    </Dialog>
  );
}

function Suggestions({ open, onOpenChange, date }: { open: boolean; onOpenChange: (o: boolean) => void; date: string }) {
  const qc = useQueryClient();
  const { data, isFetching, refetch } = useQuery({
    queryKey: ["plan-suggest", date], enabled: open, staleTime: 0,
    queryFn: () => post<{ suggestions: Suggestion[] }>(`/daily-plan/recommendations${qs({ day: date })}`),
  });
  const [picked, setPicked] = useState<Set<number> | null>(null);
  const sel = picked ?? new Set((data?.suggestions ?? []).map((_, i) => i));
  const approve = useMutation({
    mutationFn: () => post<Task[]>("/daily-plan/recommendations/approve", { date, suggestions: (data?.suggestions ?? []).filter((_, i) => sel.has(i)) }),
    onSuccess: (r) => {
      toast.success(`${r.length} task(s) added to your plan`);
      void syncStudy(qc);
      setPicked(null);
      onOpenChange(false);
    },
    onError: (e: Error) => toast.error(e.message),
  });
  return (
    <Dialog open={open} onOpenChange={(o) => { onOpenChange(o); if (!o) setPicked(null); }} wide title={`Suggested plan for ${fmtDate(date)}`}
      description="Built from your weak areas, revision deadlines, unfinished tasks and daily goals. Nothing is saved until you approve it."
      footer={<><Button variant="ghost" onClick={() => refetch()} disabled={isFetching}>Refresh</Button><Button loading={approve.isPending} disabled={!sel.size} onClick={() => approve.mutate()}><Check /> Approve {sel.size} task(s)</Button></>}>
      {isFetching ? <div className="grid gap-2">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-16" />)}</div> : data?.suggestions.length ? (
        <ul className="grid gap-2">
          {data.suggestions.map((s, i) => {
            const on = sel.has(i);
            return (
              <li key={i}>
                <label className={cn("flex cursor-pointer gap-3 rounded-xl border p-3.5 transition-colors", on ? "border-gold bg-surface-2" : "border-line")}>
                  <input type="checkbox" className="mt-1 size-4 accent-[var(--gold)]" checked={on}
                    onChange={() => { const n = new Set(sel); n.has(i) ? n.delete(i) : n.add(i); setPicked(n); }} />
                  <span className="min-w-0 flex-1">
                    <span className="flex flex-wrap items-center gap-2"><span className="font-medium text-fg">{s.title}</span>{s.subject && <Badge>{s.subject}</Badge>}<Badge tone={PRIORITY_TONE[s.priority as keyof typeof PRIORITY_TONE]}>{s.priority}</Badge></span>
                    <span className="mt-1 block text-xs text-fg-2">{s.reason}</span>
                    <span className="mt-1 block text-xs text-fg-3">{s.planned_minutes} min · {s.question_target} questions</span>
                  </span>
                </label>
              </li>
            );
          })}
        </ul>
      ) : <p className="text-sm text-fg-2">No suggestions right now. Your plan already covers today's revisions and weak areas.</p>}
    </Dialog>
  );
}

function MonthCalendar({ month, onPick, selected }: { month: string; onPick: (d: string) => void; selected: string }) {
  const first = new Date(month + "-01T00:00:00");
  const startOffset = (first.getDay() + 6) % 7;
  const days = new Date(first.getFullYear(), first.getMonth() + 1, 0).getDate();
  const start = isoDate(new Date(first.getFullYear(), first.getMonth(), 1));
  const end = isoDate(new Date(first.getFullYear(), first.getMonth(), days));
  const { data } = useQuery({ queryKey: ["plan-cal", month], queryFn: () => get<Record<string, { total: number; completed: number }>>(`/daily-plan/calendar${qs({ start, end })}`) });
  const today = isoDate();
  return (
    <div>
      <div className="grid grid-cols-7 gap-1 text-center text-[11px] text-fg-3">{["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d) => <div key={d} className="py-1">{d}</div>)}</div>
      <div className="grid grid-cols-7 gap-1">
        {Array.from({ length: startOffset }).map((_, i) => <div key={`e${i}`} />)}
        {Array.from({ length: days }).map((_, i) => {
          const d = addDays(start, i);
          const info = data?.[d];
          return (
            <button key={d} onClick={() => onPick(d)} aria-label={`${fmtDate(d)}${info ? `, ${info.completed} of ${info.total} tasks done` : ""}`}
              className={cn("flex aspect-square flex-col items-center justify-center rounded-xl border text-sm transition-colors sm:aspect-[1.3]",
                d === selected ? "border-gold bg-surface-2 text-fg" : "border-line hover:border-line-strong", d === today && "font-semibold text-gold")}>
              {i + 1}
              {info && <span className={cn("mt-1 text-[10px]", info.completed === info.total ? "text-success" : "text-fg-3")}>{info.completed}/{info.total}</span>}
            </button>
          );
        })}
      </div>
    </div>
  );
}

export default function DailyPlan() {
  const qc = useQueryClient();
  const [date, setDate] = useState(isoDate());
  const [view, setView] = useState<"list" | "calendar" | "history">("list");
  const [month, setMonth] = useState(isoDate().slice(0, 7));
  const [editing, setEditing] = useState<Task | null | "new">(null);
  const [deleting, setDeleting] = useState<Task | null>(null);
  const [suggest, setSuggest] = useState(false);
  // The Dashboard links here with ?new=task or ?new=plan to open the matching dialog.
  const [params, setParams] = useSearchParams();
  const wanted = params.get("new");
  useEffect(() => {
    if (!wanted) return;
    if (wanted === "task") setEditing("new");
    if (wanted === "plan") setSuggest(true);
    setParams({}, { replace: true });
  }, [wanted, setParams]);
  // The previous day stays on screen (dimmed) until the next one arrives, so the page does not jump.
  const { data, isLoading, isPlaceholderData, error, refetch } = useQuery({ ...planQuery<Plan>(date), placeholderData: keepPreviousData });
  const history = useQuery({ queryKey: ["plan-history"], queryFn: () => get<{ date: string; tasks: Task[] }[]>("/daily-plan/history"), enabled: view === "history" });

  const update = useMutation({
    mutationFn: ({ id, body }: { id: string; body: Partial<Task> }) => patch<Task>(`/daily-plan/tasks/${id}`, body),
    // Ticking a task shows at once, and is undone if it could not be saved.
    onMutate: async ({ id, body }) => {
      const key = ["plan", date];
      await qc.cancelQueries({ queryKey: key });
      const before = qc.getQueryData<Plan>(key);
      if (body.status) qc.setQueryData<Plan>(key, (p) => p && withStatus(p, id, body.status!));
      return { key, before };
    },
    onError: (e: Error, _v, ctx) => { if (ctx?.before) qc.setQueryData(ctx.key, ctx.before); toast.error(e.message); },
    onSettled: () => syncStudy(qc),
  });
  const remove = useMutation({
    mutationFn: (id: string) => del(`/daily-plan/tasks/${id}`),
    onSuccess: () => { toast.success("Task deleted"); setDeleting(null); void syncStudy(qc); },
    onError: (e: Error) => toast.error(e.message),
  });

  const isToday = date === isoDate();
  const planButtons = (
    <div className="flex flex-wrap gap-2">
      <Button variant="secondary" size="sm" onClick={() => setSuggest(true)}><Wand2 /> Generate {isToday ? "Today's" : "this day's"} Plan</Button>
      <Button size="sm" onClick={() => setEditing("new")}><Plus /> Add Task</Button>
    </div>
  );
  const sorted = useMemo(() => [...(data?.tasks ?? [])].sort((a, b) => Number(a.status === "completed") - Number(b.status === "completed") || ["high", "medium", "low"].indexOf(a.priority) - ["high", "medium", "low"].indexOf(b.priority)), [data]);

  return (
    <div>
      <PageHeader eyebrow="Overview" title="My Daily Plan" description="Your day-by-day study tasks. Revisions are scheduled separately in the Revision Planner; due ones can be pulled into your day." />

      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Button variant="ghost" size="icon" onClick={() => setDate(addDays(date, -1))} aria-label="Previous day"><ChevronLeft /></Button>
          <div className="min-w-44 text-center">
            <p className="font-semibold text-fg">{isToday ? "Today" : fmtDate(date, { weekday: "long" })}</p>
            <p className="text-xs text-fg-3">{fmtDate(date)}</p>
          </div>
          <Button variant="ghost" size="icon" onClick={() => setDate(addDays(date, 1))} aria-label="Next day"><ChevronRight /></Button>
          {!isToday && <Button variant="link" size="sm" onClick={() => setDate(isoDate())}>Back to today</Button>}
        </div>
        <Segmented label="View" value={view} onChange={setView} options={[
          { value: "list", label: <span className="flex items-center gap-1.5"><List className="size-3.5" /> List</span> },
          { value: "calendar", label: <span className="flex items-center gap-1.5"><CalendarDays className="size-3.5" /> Calendar</span> },
          { value: "history", label: <span className="flex items-center gap-1.5"><History className="size-3.5" /> Previous plans</span> },
        ]} />
      </div>

      {view === "calendar" && (
        <Card className="mb-6 p-5">
          <div className="mb-4 flex items-center justify-between">
            <Button variant="ghost" size="icon" aria-label="Previous month" onClick={() => { const d = new Date(month + "-01T00:00:00"); d.setMonth(d.getMonth() - 1); setMonth(isoDate(d).slice(0, 7)); }}><ChevronLeft /></Button>
            <p className="font-semibold text-fg">{new Date(month + "-01T00:00:00").toLocaleDateString(undefined, { month: "long", year: "numeric" })}</p>
            <Button variant="ghost" size="icon" aria-label="Next month" onClick={() => { const d = new Date(month + "-01T00:00:00"); d.setMonth(d.getMonth() + 1); setMonth(isoDate(d).slice(0, 7)); }}><ChevronRight /></Button>
          </div>
          <MonthCalendar month={month} selected={date} onPick={(d) => { setDate(d); setView("list"); }} />
        </Card>
      )}

      {view === "history" ? (
        <Card className="p-5">
          {history.isLoading ? <Skeleton className="h-40" /> : !history.data ? <LoadError what="Your previous plans" error={history.error} onRetry={history.refetch} /> : history.data.length ? history.data.map((d) => (
            <div key={d.date} className="border-b border-line py-4 last:border-0">
              <div className="flex items-center justify-between"><p className="font-semibold text-fg">{fmtDate(d.date, { weekday: "short", day: "numeric", month: "short", year: "numeric" })}</p>
                <span className="text-xs text-fg-3">{d.tasks.filter((t) => t.status === "completed").length}/{d.tasks.length} done</span></div>
              <ul className="mt-2 grid gap-1 text-sm">{d.tasks.map((t) => <li key={t.id} className={cn("flex items-center gap-2", t.status === "completed" ? "text-fg-3 line-through" : "text-fg-2")}>{t.status === "completed" ? <Check className="size-3.5 text-success" /> : <span className="size-3.5" />} {t.title}</li>)}</ul>
            </div>
          )) : <EmptyState icon={History} title="No previous plans yet" />}
        </Card>
      ) : (
        <div className="grid gap-6 lg:grid-cols-[1fr_300px]">
          <Card className={cn("min-h-[340px] p-2 transition-opacity sm:p-3", isPlaceholderData && "opacity-60")} aria-busy={isPlaceholderData} {...(isPlaceholderData ? { inert: "" } : {})}>
            {sorted.length > 0 && (
              <div className="mb-1 flex flex-wrap items-center justify-between gap-2 border-b border-line px-3 pb-3 pt-1.5">
                <p className="text-sm font-semibold text-fg">{isPlaceholderData ? "Loading tasks…" : isToday ? "Today's tasks" : `Tasks for ${fmtDate(date, { weekday: "long", day: "numeric", month: "short" })}`}</p>
                {planButtons}
              </div>
            )}
            {isLoading ? <div className="grid gap-2 p-3">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-16" />)}</div> : !data ? <LoadError what="Your plan" error={error} onRetry={refetch} /> : sorted.length ? (
              <ul className="divide-y divide-line">
                {sorted.map((t) => (
                  <li key={t.id} className="group flex items-start gap-3 rounded-xl px-3 py-3.5">
                    <button aria-label={t.status === "completed" ? `Mark "${t.title}" as not done` : `Mark "${t.title}" complete`}
                      onClick={() => update.mutate({ id: t.id, body: { status: t.status === "completed" ? "pending" : "completed" } })}
                      className={cn("mt-0.5 grid size-5 shrink-0 place-items-center rounded-md border transition-colors", t.status === "completed" ? "border-success bg-success text-black" : "border-line-strong hover:border-gold")}>
                      {t.status === "completed" && <Check className="size-3.5" />}
                    </button>
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <p className={cn("font-medium", t.status === "completed" ? "text-fg-3 line-through" : "text-fg")}>{t.title}</p>
                        {t.subject && <Badge>{t.subject}</Badge>}
                        <Badge tone={PRIORITY_TONE[t.priority]}>{t.priority}</Badge>
                        {t.origin === "ai" && <Badge tone="gold"><Sparkles className="size-3" /> Suggested</Badge>}
                        {t.status === "in_progress" && <Badge tone="info">In progress</Badge>}
                      </div>
                      {(t.chapter || t.subtopic) && <p className="mt-0.5 text-xs text-fg-2">{t.chapter} › {t.subtopic}</p>}
                      <p className="mt-1 flex flex-wrap items-center gap-3 text-xs text-fg-3">
                        <span className="flex items-center gap-1"><Clock className="size-3" /> {t.planned_minutes} min</span>
                        {t.question_target > 0 && <span className="flex items-center gap-1"><Target className="size-3" /> {t.question_target} questions</span>}
                      </p>
                      {t.notes && <p className="mt-1.5 text-sm text-fg-2">{t.notes}</p>}
                      {t.recommendation_reason && <p className="mt-1.5 text-xs italic text-fg-3">{t.recommendation_reason}</p>}
                    </div>
                    <div className="flex shrink-0 items-center gap-1 opacity-100 sm:opacity-0 sm:transition-opacity sm:group-focus-within:opacity-100 sm:group-hover:opacity-100">
                      {t.status === "pending" && <Button variant="ghost" size="sm" onClick={() => update.mutate({ id: t.id, body: { status: "in_progress" } })}>Start</Button>}
                      <Button variant="ghost" size="sm" onClick={() => update.mutate({ id: t.id, body: { due_date: addDays(t.due_date, 1) } })} title="Move to the next day">+1 day</Button>
                      <Button variant="ghost" size="icon" aria-label={`Edit ${t.title}`} onClick={() => setEditing(t)}><Pencil /></Button>
                      <Button variant="ghost" size="icon" aria-label={`Delete ${t.title}`} onClick={() => setDeleting(t)}><Trash2 /></Button>
                    </div>
                  </li>
                ))}
              </ul>
            ) : (
              <EmptyState icon={CalendarDays} title="Nothing planned for this day" description="Add a task yourself, or let Zenith suggest a plan from your weak areas and due revisions."
                action={planButtons} />
            )}
          </Card>
          {isLoading ? <Skeleton className="h-60" /> : data && (
            <Card className="h-fit p-5">
              <p className="text-sm font-semibold text-fg">Daily progress</p>
              <p className="mt-3 text-3xl font-semibold tabular-nums text-fg">{data.progress.percent}%</p>
              <Progress className="mt-3" value={data.progress.percent} label="Tasks completed" />
              <dl className="mt-5 grid gap-2.5 text-sm">
                <div className="flex justify-between"><dt className="text-fg-2">Tasks done</dt><dd className="tabular-nums text-fg">{data.progress.completed}/{data.progress.total}</dd></div>
                <div className="flex justify-between"><dt className="text-fg-2">Planned time</dt><dd className="tabular-nums text-fg">{data.progress.planned_minutes} / {data.targets.daily_minutes} min</dd></div>
                <div className="flex justify-between"><dt className="text-fg-2">Completed time</dt><dd className="tabular-nums text-fg">{data.progress.completed_minutes} min</dd></div>
                <div className="flex justify-between"><dt className="text-fg-2">Question goal</dt><dd className="tabular-nums text-fg">{data.targets.daily_questions}</dd></div>
              </dl>
            </Card>
          )}
        </div>
      )}
      {editing && <TaskDialog key={editing === "new" ? "new" : editing.id} open onOpenChange={(o) => !o && setEditing(null)} task={editing === "new" ? null : editing} date={date} />}
      {deleting && (
        <Dialog open onOpenChange={(o) => !o && setDeleting(null)} title="Delete this task?" description={deleting.status === "completed" ? `“${deleting.title}” will be removed from your plan. The study time it recorded is kept.` : `“${deleting.title}” will be removed from your plan.`}
          footer={<><Button variant="ghost" onClick={() => setDeleting(null)}>Cancel</Button><Button variant="danger" loading={remove.isPending} onClick={() => remove.mutate(deleting.id)}><Trash2 /> Delete task</Button></>} />
      )}
      <Suggestions open={suggest} onOpenChange={setSuggest} date={date} />
    </div>
  );
}
