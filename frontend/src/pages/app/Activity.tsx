import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Bookmark, CalendarPlus, CheckCircle2, ClipboardList, FileDown, FileText, FolderUp, History, ListChecks, RotateCcw, Sparkles, XCircle, type LucideIcon } from "lucide-react";
import { get, qs } from "@/lib/api";
import { activityQuery } from "@/lib/pageData";
import type { Subject } from "@/lib/types";
import { useChapters } from "@/lib/hooks";
import { cn, fmtDate, fmtDateTime, SUBJECTS } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/form";
import { Badge, Card, EmptyState, LoadError, PageHeader, Segmented, Skeleton } from "@/components/ui/misc";
import { RichText } from "@/components/RichText";

interface Event { id: string; type: string; title: string; subject: string | null; topic: string | null; ref_type: string | null; ref_id: string | null; payload: Record<string, unknown>; created_at: string }
interface Attempt { id: string; source: string; subject: string; topic: string; outcome: string; selected: string | null; correct: string; time_seconds: number; attempted_at: string; stem: string | null; explanation: string | null; session_id: string | null; pyq_question_id: string | null; slot_id: string | null }

const ICONS: Record<string, LucideIcon> = {
  practice_generated: Sparkles, practice_completed: CheckCircle2, practice_retry: RotateCcw, pyq_attempt: FileText, revision_completed: RotateCcw, revision_scheduled: CalendarPlus,
  resource_uploaded: FolderUp, resource_processed: CheckCircle2, processing_failed: XCircle, resource_deleted: FolderUp, task_completed: ListChecks,
  bookmark_added: Bookmark, report_exported: FileDown,
};
const GROUPS = [["", "Everything"], ["practice", "AI practice"], ["pyq", "Previous-year questions"], ["revision", "Revisions"], ["resources", "Resources"], ["tasks", "Daily tasks"], ["bookmarks", "Bookmarks"], ["reports", "Reports"]];

function useOpen() {
  const nav = useNavigate();
  return (e: Pick<Event, "ref_type" | "ref_id" | "type" | "payload">): (() => void) | null => {
    if (e.ref_type === "practice_session" && e.ref_id) return () => nav(`/practice-generator/session/${e.ref_id}`);
    if (e.ref_type === "practice_question") return null;
    if (e.ref_type === "pyq_question") return () => nav(`/question-bank${qs({ slot: e.payload?.slot_id, question: e.ref_id })}`);
    if (e.ref_type === "resource" && e.ref_id && e.type !== "resource_deleted") return () => nav(`/resources/${e.ref_id}`);
    if (e.type === "revision_completed" && e.payload?.session_id) return () => nav(`/practice-generator/session/${e.payload.session_id}`);
    if (e.ref_type === "revision_task") return () => nav("/revision");
    if (e.ref_type === "daily_task") return () => nav("/daily-plan");
    if (e.type === "report_exported") return () => nav("/analytics");
    return null;
  };
}

function Timeline() {
  const open = useOpen();
  const [type, setType] = useState("");
  const [subject, setSubject] = useState("");
  const [chapter, setChapter] = useState("");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [page, setPage] = useState(1);
  const chapters = useChapters((subject || null) as Subject | null);
  const { data, isLoading, error, refetch } = useQuery({ ...activityQuery<{ items: Event[]; total: number }>({ type, subject, chapter, start, end, page }), placeholderData: keepPreviousData });
  const pages = data ? Math.max(1, Math.ceil(data.total / 30)) : 1;
  const byDay: [string, Event[]][] = [];
  for (const e of data?.items ?? []) {
    const day = fmtDate(e.created_at, { weekday: "long", day: "numeric", month: "long", year: "numeric" });
    const last = byDay[byDay.length - 1];
    if (last && last[0] === day) last[1].push(e);
    else byDay.push([day, [e]]);
  }
  const reset = () => setPage(1);
  return (
    <>
      <Card className="mb-5 grid gap-2 p-4 sm:grid-cols-2 lg:grid-cols-5">
        <Select aria-label="Activity type" value={type} onChange={(e) => { setType(e.target.value); reset(); }}>{GROUPS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select>
        <Select aria-label="Subject" value={subject} onChange={(e) => { setSubject(e.target.value); setChapter(""); reset(); }}><option value="">All subjects</option>{SUBJECTS.map((s) => <option key={s.code}>{s.code}</option>)}</Select>
        <Select aria-label="Chapter" value={chapter} disabled={!subject} onChange={(e) => { setChapter(e.target.value); reset(); }}><option value="">All chapters</option>{chapters.map((c) => <option key={c.code} value={c.code}>{c.name}</option>)}</Select>
        <Input type="date" aria-label="From date" value={start} max={end || undefined} onChange={(e) => { setStart(e.target.value); reset(); }} />
        <Input type="date" aria-label="To date" value={end} min={start || undefined} onChange={(e) => { setEnd(e.target.value); reset(); }} />
      </Card>
      {isLoading ? <Skeleton className="h-64" /> : !data ? <Card><LoadError what="Your activity" error={error} onRetry={refetch} /></Card> : byDay.length ? (
        <div className="grid gap-6">
          {byDay.map(([day, evs]) => (
            <section key={day}>
              <h2 className="mb-2 text-xs font-semibold text-fg-3">{day}</h2>
              <Card>
                <ul className="divide-y divide-line">
                  {evs.map((e) => {
                    const Icon = ICONS[e.type] ?? History;
                    const action = open(e);
                    const outcome = e.payload?.outcome as string | undefined;
                    return (
                      <li key={e.id} className="flex items-center gap-3 px-4 py-3">
                        <span className={cn("grid size-8 shrink-0 place-items-center rounded-lg border border-line", e.type === "processing_failed" || outcome === "incorrect" ? "text-danger" : "text-gold")}><Icon className="size-4" /></span>
                        <div className="min-w-0 flex-1">
                          <p className="truncate text-sm text-fg">{e.title}</p>
                          <p className="text-xs text-fg-3">{fmtDateTime(e.created_at)}{e.topic ? ` · ${e.topic}` : ""}</p>
                        </div>
                        {e.subject && <Badge className="hidden sm:inline-flex">{e.subject}</Badge>}
                        {action && <Button size="sm" variant="ghost" onClick={action}>{e.ref_type === "practice_session" ? "Reopen" : "Open"}</Button>}
                      </li>
                    );
                  })}
                </ul>
              </Card>
            </section>
          ))}
          {pages > 1 && (
            <div className="flex items-center justify-end gap-2 text-sm text-fg-2">
              <Button variant="ghost" size="sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>Newer</Button><span>Page {page} of {pages}</span>
              <Button variant="ghost" size="sm" disabled={page >= pages} onClick={() => setPage(page + 1)}>Older</Button>
            </div>
          )}
        </div>
      ) : <Card><EmptyState icon={History} title="No activity found" description="Your practice, uploads, revisions and other actions appear here as you use Zenith." /></Card>}
    </>
  );
}

function Attempts() {
  const nav = useNavigate();
  const [subject, setSubject] = useState("");
  const [source, setSource] = useState("");
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<string | null>(null);
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["attempts", subject, source, page], placeholderData: keepPreviousData,
    queryFn: () => get<{ items: Attempt[]; total: number }>(`/activity/attempts${qs({ subject, source, page, page_size: 25 })}`),
  });
  const pages = data ? Math.max(1, Math.ceil(data.total / 25)) : 1;
  return (
    <>
      <div className="mb-5 flex flex-wrap gap-2">
        <Select aria-label="Subject" className="w-40" value={subject} onChange={(e) => { setSubject(e.target.value); setPage(1); }}><option value="">All subjects</option>{SUBJECTS.map((s) => <option key={s.code}>{s.code}</option>)}</Select>
        <Select aria-label="Source" className="w-48" value={source} onChange={(e) => { setSource(e.target.value); setPage(1); }}><option value="">All sources</option><option value="practice">AI practice</option><option value="pyq">Previous-year questions</option></Select>
      </div>
      {isLoading ? <Skeleton className="h-64" /> : !data ? <Card><LoadError what="Your attempts" error={error} onRetry={refetch} /></Card> : data.items.length ? (
        <Card>
          <ul className="divide-y divide-line">
            {data.items.map((a) => (
              <li key={a.id} className="px-4 py-3">
                <button className="flex w-full items-start gap-3 text-left" onClick={() => setOpen(open === a.id ? null : a.id)} aria-expanded={open === a.id}>
                  {a.outcome === "correct" ? <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-success" /> : a.outcome === "incorrect" ? <XCircle className="mt-0.5 size-4 shrink-0 text-danger" /> : <ClipboardList className="mt-0.5 size-4 shrink-0 text-fg-3" />}
                  <span className="min-w-0 flex-1">
                    <span className="line-clamp-2 text-sm text-fg">{a.stem ?? "Question no longer available"}</span>
                    <span className="mt-0.5 block text-xs text-fg-3">{fmtDateTime(a.attempted_at)} · {a.topic} · {a.source === "pyq" ? "PYQ" : "AI practice"} · your answer {a.selected ?? "—"}, correct {a.correct} · {a.time_seconds}s</span>
                  </span>
                </button>
                {open === a.id && (
                  <div className="ml-7 mt-3 rounded-xl border border-line bg-surface-2/60 p-3">
                    {a.explanation ? <RichText text={a.explanation} className="prose-q text-sm text-fg-2" /> : <p className="text-sm text-fg-3">No explanation stored.</p>}
                    {a.session_id && <Button size="sm" variant="ghost" className="mt-2" onClick={() => nav(`/practice-generator/session/${a.session_id}`)}>Reopen original session</Button>}
                    {a.pyq_question_id && <Button size="sm" variant="ghost" className="mt-2" onClick={() => nav(`/question-bank${qs({ slot: a.slot_id, question: a.pyq_question_id })}`)}>Open this question</Button>}
                  </div>
                )}
              </li>
            ))}
          </ul>
        </Card>
      ) : <Card><EmptyState icon={ClipboardList} title="No attempts yet" /></Card>}
      {pages > 1 && (
        <div className="mt-4 flex items-center justify-end gap-2 text-sm text-fg-2">
          <Button variant="ghost" size="sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>Newer</Button><span>Page {page} of {pages}</span>
          <Button variant="ghost" size="sm" disabled={page >= pages} onClick={() => setPage(page + 1)}>Older</Button>
        </div>
      )}
    </>
  );
}

export default function Activity() {
  const [tab, setTab] = useState<"timeline" | "attempts">("timeline");
  return (
    <div>
      <PageHeader eyebrow="Account" title="Activity History" description="Everything you've done in Zenith. Practice sessions reopen exactly as they were generated; nothing is regenerated."
        actions={<Segmented label="View" value={tab} onChange={setTab} options={[{ value: "timeline", label: "Timeline" }, { value: "attempts", label: "Question attempts" }]} />} />
      {tab === "timeline" ? <Timeline /> : <Attempts />}
    </div>
  );
}
