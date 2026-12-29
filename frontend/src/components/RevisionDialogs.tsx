import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CalendarClock, CalendarDays, Clock, Info, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { del, get, patch, post, qs } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { revisionsQuery, weakAreasQuery } from "@/lib/pageData";
import { syncStudy } from "@/lib/sync";
import type { Revision as Rev, RevisionList, RevisionSettings } from "@/lib/types";
import { addDays, cn, fmtDate, isoDate } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Field, Input, Select, Textarea } from "@/components/ui/form";
import { Badge, Dialog, Skeleton } from "@/components/ui/misc";
import { TopicPicker, type TopicValue } from "@/components/TopicPicker";

export const COUNTS = [5, 10, 15, 20, 25, 30];
const LIMITS = [10, 15, 20, 30, 45, 60, 90, 120];

interface Options { available: boolean; types: number | null; max?: number | null; levels: string[]; reason: string | null }
interface WeakTopic { topic_code: string; subject: string; chapter: string; subtopic: string }

const optionsQuery = (topic_code: string, difficulty: string) => ({
  queryKey: ["revision-options", topic_code, difficulty], staleTime: 5 * 60_000,
  queryFn: () => get<Options>(`/revisions/options${qs({ topic_code, difficulty })}`),
});

/** "10 questions · Mixed · 20 min · High priority" */
export const settingsText = (r: RevisionSettings) =>
  [`${r.question_count} questions`, r.difficulty[0].toUpperCase() + r.difficulty.slice(1), r.time_limit_minutes ? `${r.time_limit_minutes} min limit` : "No time limit",
    `${r.priority[0].toUpperCase() + r.priority.slice(1)} priority`].join(" · ");

export const settingsOf = ({ question_count, difficulty, time_limit_minutes, priority }: RevisionSettings): RevisionSettings =>
  ({ question_count, difficulty, time_limit_minutes, priority });

/** A slider whose six stops are the only possible values, so what is shown is exactly what is generated. */
export function CountSlider({ value, onChange }: { value: number; onChange: (n: number) => void }) {
  return (
    <Field label="Number of questions">
      {(p) => (
        <div>
          <div className="flex items-center gap-4">
            <input {...p} type="range" min={5} max={30} step={5} value={value} onChange={(e) => onChange(Number(e.target.value))} aria-valuetext={`${value} questions`}
              className="h-6 min-w-0 flex-1 cursor-pointer accent-[var(--gold)]" />
            <output htmlFor={p.id} className="w-8 text-right text-lg font-semibold tabular-nums text-gold">{value}</output>
          </div>
          <div className="mr-12 flex justify-between text-xs tabular-nums">
            {COUNTS.map((n) => (
              <button key={n} type="button" tabIndex={-1} aria-hidden onClick={() => onChange(n)} className={cn("min-w-6 py-1", n === value ? "font-semibold text-gold" : "text-fg-3 hover:text-fg")}>{n}</button>
            ))}
          </div>
        </div>
      )}
    </Field>
  );
}

function SettingsFields({ value, onChange }: { value: RevisionSettings; onChange: (v: RevisionSettings) => void }) {
  const limits = value.time_limit_minutes && !LIMITS.includes(value.time_limit_minutes) ? [...LIMITS, value.time_limit_minutes].sort((a, b) => a - b) : LIMITS;
  return (
    <>
      <CountSlider value={value.question_count} onChange={(question_count) => onChange({ ...value, question_count })} />
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label="Difficulty">{(p) => (
          <Select {...p} value={value.difficulty} onChange={(e) => onChange({ ...value, difficulty: e.target.value as RevisionSettings["difficulty"] })}>
            <option value="mixed">Mixed</option><option value="easy">Easy</option><option value="medium">Medium</option><option value="hard">Hard</option>
          </Select>)}
        </Field>
        <Field label="Time limit">{(p) => (
          <Select {...p} value={value.time_limit_minutes ?? ""} onChange={(e) => onChange({ ...value, time_limit_minutes: e.target.value ? Number(e.target.value) : null })}>
            <option value="">No limit</option>{limits.map((n) => <option key={n} value={n}>{n} minutes</option>)}
          </Select>)}
        </Field>
        <Field label="Priority">{(p) => (
          <Select {...p} value={value.priority} onChange={(e) => onChange({ ...value, priority: e.target.value as RevisionSettings["priority"] })}>
            <option value="low">Low</option><option value="medium">Medium</option><option value="high">High</option>
          </Select>)}
        </Field>
      </div>
    </>
  );
}

/** Says before scheduling what the set can contain, and stops a difficulty the topic has no questions for. */
function useCapacity(topics: { code: string; name?: string }[], s: RevisionSettings) {
  const res = useQueries({ queries: topics.map((t) => optionsQuery(t.code, s.difficulty)) });
  const rows = res.flatMap((r, i) => (r.data ? [{ ...r.data, name: topics[i].name }] : []));
  const refused = rows.filter((r) => !r.available && r.levels.length > 0);
  const manual = rows.filter((r) => !r.available && !r.levels.length);
  const short = rows.filter((r) => r.available && r.types !== null && r.types < s.question_count);
  const over = rows.filter((r) => r.available && r.max != null && r.max < s.question_count); // a finite library: fewer different questions than asked for
  const many = topics.length > 1;
  const note = refused.length ? null : short.length ? (
    many ? `${short.length} of ${topics.length} topics have fewer than ${s.question_count} question types at this level. Their sets still have ${s.question_count} questions; some types repeat with new numbers.`
      : `This topic has ${short[0].types} different question type${short[0].types === 1 ? "" : "s"} at this level. The set still has ${s.question_count} questions: some types repeat with new numbers, never the same question.`) : null;
  return {
    blocked: refused.length > 0 || over.length > 0,
    view: (
      <div aria-live="polite" className="grid gap-2 empty:hidden">
        {[...refused, ...manual].slice(0, 4).map((r, i) => (
          <p key={i} className="flex gap-2 text-xs text-fg-2"><AlertTriangle className="size-4 shrink-0 text-warning" /> {r.reason}</p>
        ))}
        {over.slice(0, 4).map((r, i) => (
          <p key={`m${i}`} className="flex gap-2 text-xs text-fg-2"><AlertTriangle className="size-4 shrink-0 text-warning" /> {many ? `${r.name ?? "One topic"} has` : "This topic has"} {r.max} different questions at this level. Choose {Math.floor(r.max! / 5) * 5} or fewer.</p>
        ))}
        {note && <p className="flex gap-2 text-xs text-fg-3"><Info className="size-4 shrink-0 text-gold-muted" /> {note}</p>}
      </div>
    ),
  };
}

function useDefaults(priority: RevisionSettings["priority"]): RevisionSettings {
  const { me } = useAuth();
  return { question_count: me?.preferences.revision_default_count ?? 10, difficulty: "mixed", time_limit_minutes: null, priority };
}

const fail = (e: Error) => toast.error(e.message);

export function AddDialog({ onClose, topic: preset }: { onClose: () => void; topic?: TopicValue }) {
  const qc = useQueryClient();
  const [topic, setTopic] = useState<TopicValue>(preset ?? { subject: "QA", chapter: "", topic: "" });
  const [due, setDue] = useState(isoDate());
  const [notes, setNotes] = useState("");
  const defaults = useDefaults("medium");
  const [settings, setSettings] = useState(defaults);
  const { data: all } = useQuery(revisionsQuery<RevisionList>());
  const open = topic.topic ? [...(all?.overdue ?? []), ...(all?.due_today ?? []), ...(all?.upcoming ?? [])].find((r) => r.topic_code === topic.topic) : undefined;
  const openId = open?.id;
  useEffect(() => {
    // One open revision per topic: choosing a scheduled topic shows what is saved for it, and saving updates it.
    if (!open) return;
    setSettings(settingsOf(open));
    setDue(open.due_date);
    setNotes(open.notes ?? "");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [openId]);
  const capacity = useCapacity(topic.topic ? [{ code: topic.topic }] : [], settings);
  const m = useMutation({
    mutationFn: () => post<Rev>("/revisions", { topic_code: topic.topic, due_date: due, notes: notes.trim() || null, ...settings }),
    onSuccess: (r) => { toast.success(`${open ? "Revision updated" : "Revision scheduled"}: ${r.question_count} questions on ${fmtDate(r.due_date)}`); void syncStudy(qc); onClose(); },
    onError: fail,
  });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title="Add revision" wide
      footer={<><Button variant="ghost" onClick={onClose}>Cancel</Button><Button loading={m.isPending} disabled={!topic.topic || !due || capacity.blocked} onClick={() => m.mutate()}><CalendarDays /> {open ? "Update revision" : "Schedule"}</Button></>}>
      <div className="grid gap-4">
        <TopicPicker value={topic} onChange={setTopic} allowAnySubject={false} compact choose />
        {open && <p className="flex gap-2 text-xs text-fg-2"><Info className="size-4 shrink-0 text-gold-muted" /> {open.subtopic} is already scheduled for {fmtDate(open.due_date)}. Saving updates that revision.</p>}
        <SettingsFields value={settings} onChange={setSettings} />
        {capacity.view}
        <Field label="Scheduled date">{(p) => <Input {...p} type="date" required value={due} onChange={(e) => setDue(e.target.value)} />}</Field>
        <Field label="Notes (optional)">{(p) => <Textarea {...p} value={notes} onChange={(e) => setNotes(e.target.value)} />}</Field>
      </div>
    </Dialog>
  );
}

export function EditDialog({ r, onClose }: { r: Rev; onClose: () => void }) {
  const qc = useQueryClient();
  const [due, setDue] = useState(r.due_date);
  const [notes, setNotes] = useState(r.notes ?? "");
  const [settings, setSettings] = useState(settingsOf(r));
  const capacity = useCapacity([{ code: r.topic_code }], settings);
  const done = (text: string) => () => { toast.success(text); void syncStudy(qc); onClose(); };
  const save = useMutation({ mutationFn: () => patch(`/revisions/${r.id}`, { due_date: due, notes: notes.trim() || null, ...settings }), onSuccess: done("Revision updated"), onError: fail });
  const remove = useMutation({ mutationFn: () => del(`/revisions/${r.id}`), onSuccess: done("Revision removed"), onError: fail });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title={`Edit revision: ${r.subtopic}`} wide
      footer={<><Button variant="ghost" className="mr-auto text-danger" loading={remove.isPending} onClick={() => remove.mutate()}><Trash2 /> Remove</Button><Button variant="ghost" onClick={onClose}>Cancel</Button><Button loading={save.isPending} disabled={!due || capacity.blocked} onClick={() => save.mutate()}>Save</Button></>}>
      <div className="grid gap-4">
        <SettingsFields value={settings} onChange={setSettings} />
        {capacity.view}
        <Field label="Scheduled date">{(p) => <Input {...p} type="date" value={due} onChange={(e) => setDue(e.target.value)} />}</Field>
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="subtle" onClick={() => setDue(addDays(due, 1))}><Clock /> Postpone a day</Button>
          <Button size="sm" variant="subtle" onClick={() => setDue(isoDate())}><CalendarClock /> Move to today</Button>
        </div>
        <Field label="Notes">{(p) => <Textarea {...p} value={notes} onChange={(e) => setNotes(e.target.value)} />}</Field>
      </div>
    </Dialog>
  );
}

/** Weak topics come from the student's own results; the settings apply to every topic ticked. */
export function WeakDialog({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const weak = useQuery(weakAreasQuery<{ weak: WeakTopic[] }>(""));
  const all = useQuery(revisionsQuery<RevisionList>());
  const [skip, setSkip] = useState<Set<string>>(new Set());
  const [due, setDue] = useState(addDays(isoDate(), 1));
  const defaults = useDefaults("high");
  const [settings, setSettings] = useState(defaults);
  const loading = weak.isLoading || all.isLoading;
  const topics = weak.data?.weak ?? [];
  const planned = new Map([...(all.data?.overdue ?? []), ...(all.data?.due_today ?? []), ...(all.data?.upcoming ?? [])].map((r) => [r.topic_code, r]));
  const chosen = topics.filter((t) => !planned.has(t.topic_code) && !skip.has(t.topic_code));
  const capacity = useCapacity(chosen.map((t) => ({ code: t.topic_code, name: t.subtopic })), settings);
  const m = useMutation({
    mutationFn: () => post<Rev[]>("/revisions/from-recommendations", { topic_codes: chosen.map((t) => t.topic_code), due_date: due, ...settings }),
    onSuccess: (r) => { toast.success(r.length ? `${r.length} weak topic${r.length > 1 ? "s" : ""} scheduled, ${settings.question_count} questions each` : "Your weak topics are already scheduled"); void syncStudy(qc); onClose(); },
    onError: fail,
  });
  const failed = weak.error || all.error;
  const free = topics.some((t) => !planned.has(t.topic_code));
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()} title="Schedule weak topics" description="Topics where your own answers show a consistent problem." wide
      footer={<><Button variant="ghost" onClick={onClose}>{free ? "Cancel" : "Close"}</Button>
        {free && <Button loading={m.isPending} disabled={!chosen.length || !due || capacity.blocked} onClick={() => m.mutate()}><CalendarDays /> Schedule {chosen.length} topic{chosen.length === 1 ? "" : "s"}</Button>}</>}>
      {loading ? <Skeleton className="h-40" /> : failed ? <p role="alert" className="text-sm text-danger">Your weak topics could not be loaded. {(failed as Error).message}</p> : !topics.length ? (
        <p className="text-sm text-fg-2">No topic is weak right now. A topic is called weak only after enough answers show it. See <Link to="/weak-areas" className="text-gold hover:underline">My Weak Areas</Link>, or add a revision yourself.</p>
      ) : (
        <div className="grid gap-4">
          <ul className="grid max-h-52 gap-1 overflow-y-auto scrollbar-thin" aria-label="Weak topics">
            {topics.map((t) => {
              const r = planned.get(t.topic_code);
              return (
                <li key={t.topic_code}>
                  <label className={cn("flex items-center gap-3 rounded-xl border border-line px-3 py-2.5 text-sm", r ? "opacity-70" : "cursor-pointer hover:border-line-strong")}>
                    <input type="checkbox" className="size-4 accent-[var(--gold)]" disabled={!!r} checked={!r && !skip.has(t.topic_code)}
                      onChange={(e) => setSkip((s) => { const n = new Set(s); if (e.target.checked) n.delete(t.topic_code); else n.add(t.topic_code); return n; })} />
                    <span className="min-w-0 flex-1 truncate text-fg">{t.subtopic}</span>
                    <span className="hidden truncate text-xs text-fg-3 sm:inline">{t.chapter}</span>
                    {r ? <Badge>Scheduled {fmtDate(r.due_date, { day: "numeric", month: "short" })}</Badge> : <Badge>{t.subject}</Badge>}
                  </label>
                </li>
              );
            })}
          </ul>
          {free ? (
            <>
              <SettingsFields value={settings} onChange={setSettings} />
              {capacity.view}
              <Field label="Scheduled date">{(p) => <Input {...p} type="date" value={due} onChange={(e) => setDue(e.target.value)} />}</Field>
            </>
          ) : <p className="text-sm text-fg-2">All your weak topics already have a revision scheduled. Edit one in the list to change its settings.</p>}
        </div>
      )}
    </Dialog>
  );
}
