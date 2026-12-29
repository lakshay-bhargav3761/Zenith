import { useState, type ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, History, Pencil, Plus, Play, RotateCcw } from "lucide-react";
import { get, post, qs } from "@/lib/api";
import type { PracticeSession, Revision as Rev, RevisionList, RevisionResult } from "@/lib/types";
import { addDays, cn, duration, fmtDate, fmtDateTime, isoDate, pct } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Badge, Card, EmptyState, LoadError, PageHeader, Segmented, Skeleton } from "@/components/ui/misc";
import { CompleteDialog, RATINGS } from "@/components/CompleteRevision";
import { revisionsQuery } from "@/lib/pageData";
import { syncStudy } from "@/lib/sync";
import { AddDialog, EditDialog, settingsText, WeakDialog } from "@/components/RevisionDialogs";

interface Hist { id: string; result: RevisionResult | null; session_id: string | null; topic: string; topic_code: string; rating: number; accuracy_before: number | null; next_due_date: string | null; completed_at: string }

function RevRow({ r, onComplete, onEdit }: { r: Rev; onComplete?: () => void; onEdit?: () => void }) {
  const nav = useNavigate();
  const qc = useQueryClient();
  // Opens the practice set for this revision, made with the settings saved on it. An unfinished set is opened again.
  const start = useMutation({
    mutationFn: () => post<PracticeSession>(`/practice/revisions/${r.id}/start`),
    onSuccess: (s) => { qc.setQueryData(["practice-session", s.id], s); void syncStudy(qc); nav(`/practice-generator/session/${s.id}`); },
  });
  return (
    <li className="flex flex-col gap-3 px-5 py-3.5 sm:flex-row sm:items-center">
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <p className="font-medium text-fg">{r.subtopic}</p>
          <Badge>{r.subject}</Badge>
          {r.overdue_days > 0 && <Badge tone="danger">{r.overdue_days} day{r.overdue_days > 1 ? "s" : ""} overdue</Badge>}
          <Badge tone="neutral">Stage {r.stage + 1}</Badge>
        </div>
        <p className="mt-0.5 text-xs text-fg-3">{r.chapter} · {r.status === "completed" && r.completed_at ? `completed ${fmtDateTime(r.completed_at)}` : `due ${fmtDate(r.due_date)}`} · {r.interval_days}-day gap · from {r.origin.replace("_", " ")}</p>
        {r.result ? (
          <p className="mt-1 text-[13px] tabular-nums text-fg-2">{r.result.correct} of {r.result.total} correct · {r.result.incorrect} incorrect{r.result.unattempted ? ` · ${r.result.unattempted} skipped` : ""} · {pct(r.result.accuracy)} accuracy · {duration(r.result.time_seconds)}</p>
        ) : r.status === "completed" ? <p className="mt-1 text-[13px] text-fg-3">Marked complete without a scored practice set</p>
          : <p className="mt-1 text-[13px] text-fg-2">{settingsText(r)}</p>}
        {r.notes && <p className="mt-1 text-sm text-fg-2">{r.notes}</p>}
        {start.isError && <p role="alert" className="mt-2 flex gap-2 text-sm text-fg-2"><AlertTriangle className="mt-0.5 size-4 shrink-0 text-warning" /> {(start.error as Error).message}</p>}
      </div>
      {r.result && r.session_id && <Button asChild size="sm" variant="secondary"><Link to={`/practice-generator/session/${r.session_id}`}>View answers</Link></Button>}
      {r.status === "pending" && (
        <div className="flex flex-wrap gap-1.5">
          <Button size="sm" loading={start.isPending} onClick={() => start.mutate()} aria-label={`${r.in_progress ? "Resume" : "Start"} revision: ${r.subtopic}`}><Play /> {r.in_progress ? "Resume Revision" : "Start Revision"}</Button>
          <Button size="sm" variant="ghost" aria-label={`Edit ${r.subtopic} revision`} onClick={onEdit}><Pencil /></Button>
          <Button size="sm" variant="secondary" onClick={onComplete}><CheckCircle2 /> Complete</Button>
        </div>
      )}
    </li>
  );
}

/** Heading of a list, with the page's actions on its right. They wrap below the heading when there is no room. */
function ListHeading({ title, count, tone, actions }: { title: string; count?: number; tone?: "danger" | "gold"; actions?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-3 px-5 pt-4">
      <h2 className={cn("flex items-center gap-2 text-[15px] font-semibold", tone === "danger" ? "text-danger" : tone === "gold" ? "text-gold" : "text-fg")}>
        {title}{count !== undefined && <span className="rounded-full border border-line px-2 text-xs font-medium tabular-nums text-fg-3">{count}</span>}
      </h2>
      {actions}
    </div>
  );
}

function Section({ title, items, tone, empty, actions, onComplete, onEdit }: { actions?: ReactNode; title: string; items: Rev[]; tone?: "danger" | "gold"; empty: string; onComplete: (r: Rev) => void; onEdit: (r: Rev) => void }) {
  return (
    <Card>
      <ListHeading title={title} count={items.length} tone={tone} actions={actions} />
      {items.length ? <ul className="divide-y divide-line pb-1 pt-1">{items.map((r) => <RevRow key={r.id} r={r} onComplete={() => onComplete(r)} onEdit={() => onEdit(r)} />)}</ul>
        : <p className="px-5 pb-5 pt-2 text-sm text-fg-2">{empty}</p>}
    </Card>
  );
}

export default function Revision() {
  const [view, setView] = useState<"plan" | "calendar" | "completed" | "history">("plan");
  const [completing, setCompleting] = useState<Rev | null>(null);
  const [editing, setEditing] = useState<Rev | null>(null);
  const [dialog, setDialog] = useState<"add" | "weak" | null>(null);
  const { data, isLoading, error, refetch } = useQuery(revisionsQuery<RevisionList>());
  const actions = (
    <div className="flex flex-wrap gap-2 max-sm:w-full" role="group" aria-label="Revision actions">
      <Button size="sm" variant="secondary" className="max-sm:h-10 max-sm:flex-1" onClick={() => setDialog("weak")}><RotateCcw /> Schedule Weak Topics</Button>
      <Button size="sm" className="max-sm:h-10 max-sm:flex-1" onClick={() => setDialog("add")}><Plus /> Add Revision</Button>
    </div>
  );

  return (
    <div>
      <PageHeader eyebrow="Performance" title="Revision Planner" description={`Spaced revision keeps topics fresh. Gaps follow ${data?.ladder_days.join(", ") ?? "1, 2, 4, 7, 15"} days and adapt to how well you recall each topic.`} />
      <div className="mb-5">
        <Segmented label="View" value={view} onChange={setView} options={[
          { value: "plan", label: "Due & Upcoming" }, { value: "calendar", label: "Calendar" }, { value: "completed", label: `Completed (${data?.completed.length ?? 0})` }, { value: "history", label: "Recall History" },
        ]} />
      </div>
      {isLoading ? <div className="grid gap-4">{[0, 1].map((i) => <Skeleton key={i} className="h-40" />)}</div> : !data ? <Card><LoadError what="Your revisions" error={error} onRetry={refetch} /></Card> : view === "plan" ? (
        <div className="grid gap-5">
          {data.overdue.length > 0 && <Section title="Overdue" tone="danger" actions={actions} items={data.overdue} empty="" onComplete={setCompleting} onEdit={setEditing} />}
          <Section title="Due Today" tone="gold" actions={data.overdue.length ? undefined : actions} items={data.due_today} empty="Nothing due today." onComplete={setCompleting} onEdit={setEditing} />
          <Section title="Upcoming" items={data.upcoming} empty="No upcoming revisions. Topics you get wrong in practice are scheduled automatically." onComplete={setCompleting} onEdit={setEditing} />
        </div>
      ) : view === "calendar" ? <RevCalendar onPick={setCompleting} actions={actions} /> : view === "completed" ? (
        <Card><ListHeading title="Completed" actions={actions} />{data.completed.length ? <ul className="mt-2 divide-y divide-line">{data.completed.map((r) => <RevRow key={r.id} r={r} />)}</ul> : <EmptyState icon={CheckCircle2} title="No completed revisions yet" />}</Card>
      ) : <HistoryView actions={actions} />}

      {completing && <CompleteDialog r={completing} onClose={() => setCompleting(null)} />}
      {editing && <EditDialog r={editing} onClose={() => setEditing(null)} />}
      {dialog === "add" && <AddDialog onClose={() => setDialog(null)} />}
      {dialog === "weak" && <WeakDialog onClose={() => setDialog(null)} />}
    </div>
  );
}

function RevCalendar({ onPick, actions }: { onPick: (r: Rev) => void; actions: ReactNode }) {
  const [start, setStart] = useState(() => { const d = new Date(); d.setDate(d.getDate() - ((d.getDay() + 6) % 7)); return isoDate(d); });
  const end = addDays(start, 27);
  const { data } = useQuery({ queryKey: ["rev-cal", start], queryFn: () => get<Record<string, Rev[]>>(`/revisions/calendar${qs({ start, end })}`) });
  const today = isoDate();
  return (
    <Card>
      <ListHeading title="Calendar" actions={actions} />
      <div className="p-4">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <Button variant="ghost" size="sm" onClick={() => setStart(addDays(start, -28))}>Previous 4 weeks</Button>
        <p className="text-sm font-semibold text-fg">{fmtDate(start)} – {fmtDate(end)}</p>
        <Button variant="ghost" size="sm" onClick={() => setStart(addDays(start, 28))}>Next 4 weeks</Button>
      </div>
      <div className="grid grid-cols-7 gap-1.5 text-center text-[11px] text-fg-3">{["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d) => <div key={d}>{d}</div>)}</div>
      <div className="mt-1 grid grid-cols-7 gap-1.5">
        {Array.from({ length: 28 }).map((_, i) => {
          const d = addDays(start, i);
          const items = data?.[d] ?? [];
          return (
            <div key={d} className={cn("min-h-24 rounded-xl border p-1.5", d === today ? "border-gold" : "border-line")}>
              <p className={cn("text-right text-[11px]", d === today ? "font-semibold text-gold" : "text-fg-3")}>{Number(d.slice(8))}</p>
              <ul className="mt-1 grid gap-1">
                {items.slice(0, 3).map((r) => (
                  <li key={r.id}>
                    <button disabled={r.status === "completed"} onClick={() => onPick(r)} title={r.subtopic}
                      className={cn("w-full truncate rounded-md px-1.5 py-0.5 text-left text-[11px]", r.status === "completed" ? "bg-success/15 text-success line-through" : d < today ? "bg-danger/15 text-danger" : "bg-surface-2 text-fg-2 hover:text-fg")}>
                      {r.subtopic}
                    </button>
                  </li>
                ))}
                {items.length > 3 && <li className="text-[10px] text-fg-3">+{items.length - 3} more</li>}
              </ul>
            </div>
          );
        })}
      </div>
      </div>
    </Card>
  );
}

function HistoryView({ actions }: { actions: ReactNode }) {
  const { data, isLoading, error, refetch } = useQuery({ queryKey: ["rev-history"], queryFn: () => get<Hist[]>("/revisions/history") });
  const heading = <ListHeading title="Recall History" count={data?.length} actions={actions} />;
  if (isLoading) return <Card>{heading}<div className="p-5"><Skeleton className="h-32" /></div></Card>;
  if (!data) return <Card>{heading}<LoadError what="Your recall history" error={error} onRetry={refetch} /></Card>;
  if (!data.length) return <Card>{heading}<EmptyState icon={History} title="No revisions recorded yet" /></Card>;
  return (
    <Card>
      {heading}
      <div className="mt-2 overflow-x-auto">
      <table className="w-full min-w-[720px] text-sm">
        <thead><tr className="border-b border-line text-left text-xs text-fg-3"><th className="px-5 py-3 font-medium">Topic</th><th className="py-3 font-medium">Recall</th><th className="py-3 font-medium">Score</th><th className="py-3 font-medium">Accuracy before</th><th className="py-3 font-medium">In this revision</th><th className="py-3 font-medium">Next due</th><th className="px-5 py-3 font-medium">Completed</th></tr></thead>
        <tbody>{data.map((h) => (
          <tr key={h.id} className="border-b border-line last:border-0">
            <td className="px-5 py-2.5 text-fg">{h.topic}</td><td className="py-2.5 text-fg-2">{RATINGS[h.rating - 1]?.label}</td><td className="py-2.5 tabular-nums text-fg-2">{h.result ? <Link className="text-gold hover:underline" to={`/practice-generator/session/${h.session_id}`}>{h.result.correct}/{h.result.total}</Link> : "—"}</td>
            <td className="py-2.5 tabular-nums text-fg-2">{h.accuracy_before != null ? pct(h.accuracy_before) : "—"}</td><td className="py-2.5 tabular-nums text-fg-2">{h.result ? pct(h.result.accuracy) : "—"}</td>
            <td className="py-2.5 text-fg-2">{h.next_due_date ? fmtDate(h.next_due_date) : "Series finished"}</td><td className="px-5 py-2.5 text-fg-3">{fmtDateTime(h.completed_at)}</td>
          </tr>
        ))}</tbody>
      </table>
      </div>
    </Card>
  );
}
