import { useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, BookOpen, Check, Clock, History, Info, Wand2 } from "lucide-react";
import { toast } from "sonner";
import { get, post } from "@/lib/api";
import { syncStudy } from "@/lib/sync";
import { sessionsQuery } from "@/lib/pageData";
import { useAuth } from "@/lib/auth";
import { useChapters, usePublicConfig } from "@/lib/hooks";
import type { Paged, PracticeSession, Resource, Subject } from "@/lib/types";
import { cn, fmtDateTime, generatorText, pct, SUBJECTS } from "@/lib/utils";
import { useVarcOptions, VARC_DEFAULTS, VarcFields, varcPlan } from "@/components/VarcFields";
import { Button } from "@/components/ui/button";
import { Field, Input, Select } from "@/components/ui/form";
import { Badge, Card, CardHeader, PageHeader, Segmented, Skeleton, Switch, LoadError } from "@/components/ui/misc";

type Mode = "custom" | "adaptive";

const MODE_INFO: Record<Mode, string> = {
  custom: "You choose the subject, chapter and subtopics.",
  adaptive: "Zenith picks topics and difficulty from your weak areas and mastery levels.",
};

function SessionHistory() {
  const nav = useNavigate();
  const [subject, setSubject] = useState("");
  const [status, setStatus] = useState("");
  const [page, setPage] = useState(1);
  const { data, isLoading, error, refetch } = useQuery({ ...sessionsQuery<Paged<PracticeSession>>(subject, status, page), placeholderData: keepPreviousData });
  const pages = data ? Math.max(1, Math.ceil(data.total / 10)) : 1;
  return (
    <Card>
      <CardHeader title="Saved practice sessions" icon={History} description="Every session is saved exactly as generated and can be reopened at any time."
        action={<div className="flex gap-2">
          <Select aria-label="Filter by subject" className="h-9 w-28" value={subject} onChange={(e) => { setSubject(e.target.value); setPage(1); }}><option value="">All</option>{SUBJECTS.map((s) => <option key={s.code}>{s.code}</option>)}</Select>
          <Select aria-label="Filter by status" className="h-9 w-36" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); }}><option value="">Any status</option><option value="ready">Not started</option><option value="in_progress">In progress</option><option value="completed">Completed</option></Select>
        </div>} />
      <div className="px-2 pb-3 pt-3">
        {isLoading ? <div className="grid gap-2 px-3">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-14" />)}</div> : !data ? <LoadError what="Your saved sessions" error={error} onRetry={refetch} /> : data.items.length ? (
          <ul>
            {data.items.map((s) => (
              <li key={s.id}>
                <button onClick={() => nav(`/practice-generator/session/${s.id}`)} className="flex w-full items-center gap-3 rounded-xl px-3 py-3 text-left hover:bg-surface-2">
                  <Badge tone="gold">{s.subject}</Badge>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-sm font-medium text-fg">{s.title}</span>
                    <span className="text-xs text-fg-3">{fmtDateTime(s.created_at)} · {s.question_count} questions · {s.difficulty} · {s.mode} · {generatorText(s.generator)}</span>
                  </span>
                  {s.status === "completed" ? <Badge tone={(s.summary?.accuracy ?? 0) >= 0.6 ? "success" : "warning"}>{s.summary.correct}/{s.summary.total} · {pct(s.summary.accuracy)}</Badge>
                    : <Badge tone="info">{s.status === "ready" ? "Not started" : "In progress"}</Badge>}
                </button>
              </li>
            ))}
          </ul>
        ) : <p className="px-3 py-6 text-center text-sm text-fg-2">No sessions yet. Generate your first set above.</p>}
        {pages > 1 && (
          <div className="flex items-center justify-end gap-2 px-3 pt-2 text-sm text-fg-2">
            <Button variant="ghost" size="sm" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>Previous</Button>
            <span>{page} / {pages}</span>
            <Button variant="ghost" size="sm" disabled={page >= pages} onClick={() => setPage((p) => p + 1)}>Next</Button>
          </div>
        )}
      </div>
    </Card>
  );
}

export default function PracticeGenerator() {
  const nav = useNavigate();
  const [params] = useSearchParams();
  const qc = useQueryClient();
  const { me } = useAuth();
  const cfg = usePublicConfig();
  const [mode, setMode] = useState<Mode>(params.get("mode") === "adaptive" ? "adaptive" : "custom");
  const [subject, setSubject] = useState<Subject>((params.get("subject") as Subject) || me?.profile.preferred_subjects[0] || "QA");
  const [chapter, setChapter] = useState(params.get("chapter") ?? params.get("topic")?.split(".").slice(0, 2).join(".") ?? "");
  const [topics, setTopics] = useState<string[]>(params.get("topic") ? [params.get("topic")!] : []);
  const [difficulty, setDifficulty] = useState(me?.preferences.practice_default_difficulty ?? "mixed");
  const [count, setCount] = useState(me?.preferences.practice_default_count ?? 10);
  const [timerOn, setTimerOn] = useState(me?.preferences.practice_timer_enabled ?? true);
  const [minutes, setMinutes] = useState(20);
  // Set only by "Practise from this" on a file. Otherwise the server searches the whole library on its own.
  const [resourceId, setResourceId] = useState(params.get("resource"));
  const [preferWeak, setPreferWeak] = useState(false);
  const [error, setError] = useState<{ status: number; message: string } | null>(null);
  const [varc, setVarc] = useState({ ...VARC_DEFAULTS, verbal: Math.min(18, count) });
  const chapters = useChapters(subject);
  const varcForm = subject === "VARC" && mode === "custom";
  const options = useVarcOptions(varcForm);
  const plan = varcForm && options.data ? varcPlan(options.data, chapter, topics, difficulty, varc) : null;
  const total = plan ? plan.total : count;
  const subs = chapters.find((c) => c.code === chapter)?.subtopics ?? [];

  const source = useQuery({ queryKey: ["resource", resourceId], enabled: !!resourceId, queryFn: () => get<Resource>(`/resources/${resourceId}`) });

  useEffect(() => setMinutes(Math.max(5, Math.round(total * (subject === "QA" ? 2 : 2.2)))), [total, subject]);

  const gen = useMutation({
    mutationFn: () => post<PracticeSession>("/practice/generate", {
      subject, mode, difficulty, count: total,
      chapter_code: mode === "custom" ? chapter || null : null,
      topic_codes: mode === "custom" ? topics : [],
      timer_minutes: timerOn ? minutes : null,
      resource_ids: resourceId ? [resourceId] : [], prefer_weak_topics: preferWeak,
      ...(plan ? { rc_passages: plan.rc ? plan.passages : null, questions_per_passage: plan.rc ? plan.perPassage : null, area: plan.area || null, source: varc.source } : {}),
    }),
    onSuccess: (s) => { toast.success(`${s.question_count} questions ready`); qc.setQueryData(["practice-session", s.id], s); void syncStudy(qc); nav(`/practice-generator/session/${s.id}`); },
    onError: (e: Error & { status?: number }) => setError({ status: e.status ?? 0, message: e.message }),
  });

  const llm = cfg.data?.llm_enabled;
  const needsLLM = subject === "DILR" && chapter === "DILR.LR";

  return (
    <div>
      <PageHeader eyebrow="Learning" title="AI Practice Generator" description="CAT-style practice from the syllabus and your own study material. For real past papers, use the Question Bank." />
        <div className="flex flex-col gap-6">
          <Card className="p-5 sm:p-6">
            {resourceId && (
              <p className="mb-5 flex items-center gap-2 rounded-xl border border-line bg-surface-2/60 px-4 py-2.5 text-sm text-fg-2">
                <BookOpen className="size-4 shrink-0 text-gold" /><span className="min-w-0 flex-1 truncate">Practising from <span className="text-fg">{source.data?.display_name ?? "your file"}</span></span>
                <Button size="sm" variant="ghost" onClick={() => setResourceId(null)}>Practise from everything</Button>
              </p>
            )}
            <div className="flex flex-wrap items-center justify-between gap-3">
              <Segmented label="Practice mode" value={mode} onChange={(m) => { setMode(m); setError(null); }} options={[
                { value: "custom", label: "Custom" }, { value: "adaptive", label: "Adaptive" },
              ]} />
              <p className="text-sm text-fg-2">{MODE_INFO[mode]}</p>
            </div>

            <div className="mt-6 grid gap-4 sm:grid-cols-2">
              <Field label="Subject">{(p) => <Select {...p} value={subject} onChange={(e) => { setSubject(e.target.value as Subject); setChapter(""); setTopics([]); setError(null); }}>{SUBJECTS.map((s) => <option key={s.code} value={s.code}>{s.code} · {s.name}</option>)}</Select>}</Field>
              {mode === "custom" && (
                <Field label={subject === "VARC" ? "Section" : "Chapter"}>{(p) => <Select {...p} value={chapter} onChange={(e) => { setChapter(e.target.value); setTopics([]); }}><option value="">{subject === "VARC" ? "Reading Comprehension and Verbal Ability" : "Any chapter"}</option>{chapters.map((c) => <option key={c.code} value={c.code}>{c.name}</option>)}</Select>}</Field>
              )}
            </div>

            {mode === "custom" && chapter && (
              <fieldset className="mt-5">
                <legend className="mb-2 text-[13px] font-medium text-fg-2">{subject === "VARC" ? "Question types" : "Subtopics"} <span className="text-fg-3">{subject === "VARC" ? "(none selected = all types)" : "(none selected = whole chapter)"}</span></legend>
                <div className="flex flex-wrap gap-2">
                  {subs.map((t) => {
                    const on = topics.includes(t.code);
                    return (
                      <button key={t.code} type="button" aria-pressed={on} onClick={() => setTopics(on ? topics.filter((x) => x !== t.code) : [...topics, t.code])}
                        className={cn("inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-sm transition-colors", on ? "border-gold bg-surface-2 text-gold" : "border-line text-fg-2 hover:border-line-strong hover:text-fg")}>
                        {on && <Check className="size-3.5" />}{t.name}
                      </button>
                    );
                  })}
                </div>
              </fieldset>
            )}

            {varcForm && chapter === "VARC.RC" && topics.length > 0 && plan && topics.length < plan.perPassage && (
              <p className="mt-2 text-xs text-fg-3">Each passage has one question of each type, so {plan.perPassage} questions per passage include other types too.</p>
            )}
            {varcForm && (options.error ? <p role="alert" className="mt-5 text-sm text-danger">The VARC options could not be loaded. {(options.error as Error).message} <button type="button" className="underline" onClick={() => void options.refetch()}>Try again</button></p>
              : <VarcFields options={options.data} section={chapter} topics={topics} level={difficulty} value={varc} onChange={setVarc} />)}

            <div className={cn("mt-5 grid gap-4", varcForm ? "sm:grid-cols-2" : "sm:grid-cols-3")}>
              <Field label="Difficulty">{(p) => <Select {...p} value={difficulty} onChange={(e) => setDifficulty(e.target.value)} disabled={mode === "adaptive"}>
                <option value="mixed">Mixed</option><option value="easy">Easy</option><option value="medium">Medium</option><option value="hard">Hard</option></Select>}</Field>
              {!varcForm && <Field label="Number of questions" hint="1–30">{(p) => <Input {...p} type="number" min={1} max={30} value={count} onChange={(e) => setCount(Math.max(1, Math.min(30, Number(e.target.value) || 1)))} />}</Field>}
              <Field label="Time limit (minutes)">{(p) => <Input {...p} type="number" min={1} max={180} value={minutes} disabled={!timerOn} onChange={(e) => setMinutes(Math.max(1, Math.min(180, Number(e.target.value) || 1)))} />}</Field>
            </div>
            {mode === "adaptive" && <p className="mt-2 text-xs text-fg-3">In adaptive mode, difficulty follows your recent accuracy on each topic.</p>}

            <div className="mt-5 grid gap-3 sm:grid-cols-2">
              <label className="flex items-center justify-between gap-3 rounded-xl border border-line px-4 py-3">
                <span className="flex items-center gap-2 text-sm text-fg"><Clock className="size-4 text-gold-muted" /> Timed session</span>
                <Switch checked={timerOn} onCheckedChange={setTimerOn} label="Timed session" />
              </label>
              {mode === "custom" && (
                <label className="flex items-center justify-between gap-3 rounded-xl border border-line px-4 py-3">
                  <span className="text-sm text-fg">Lean towards my weak topics</span>
                  <Switch checked={preferWeak} onCheckedChange={setPreferWeak} label="Lean towards weak topics" />
                </label>
              )}
            </div>

            {needsLLM && llm === false && (
              <div className="mt-5 flex gap-2.5 rounded-xl border border-warning/40 bg-warning/10 p-3.5 text-sm text-fg-2">
                <Info className="size-4 shrink-0 text-warning" />
                <span>Logical Reasoning sets are written by an AI model, and none is set up on this server. Data Interpretation, QA and VARC work without one.</span>
              </div>
            )}
            {error && (
              <div role="alert" className="mt-5 flex gap-2.5 rounded-xl border border-danger/40 bg-danger/10 p-3.5 text-sm text-fg-2">
                <AlertTriangle className="size-4 shrink-0 text-danger" /><span>{error.message}</span>
              </div>
            )}

            <div className="mt-6 flex flex-wrap items-center justify-between gap-3">
              <p className="text-xs text-fg-3">{subject === "VARC" ? "Original passages and questions from Zenith's library, each with a checked answer and explanation." : llm === undefined ? "\u00a0" : llm ? "Written by AI and checked before you see them." : "QA and Data Interpretation use validated templates with exactly computed answers."}</p>
              <Button size="lg" loading={gen.isPending} disabled={varcForm && !plan?.total} onClick={() => { setError(null); gen.mutate(); }}><Wand2 /> Generate {total} question{total === 1 ? "" : "s"}</Button>
            </div>
          </Card>
          <SessionHistory />
        </div>
      {gen.isPending && (
        <div className="fixed inset-0 z-50 grid place-items-center bg-black/50 backdrop-blur-sm" role="status" aria-live="polite">
          <Card className="flex max-w-sm flex-col items-center gap-3 p-8 text-center">
            <Wand2 className="size-7 animate-pulse text-gold" />
            <p className="font-semibold text-fg">{subject === "VARC" ? "Preparing your VARC set…" : "Generating and validating questions…"}</p>
            {llm && !(varcForm && varc.source === "library") && <p className="text-sm text-fg-2">AI generation can take up to a minute.</p>}
          </Card>
        </div>
      )}
    </div>
  );
}
