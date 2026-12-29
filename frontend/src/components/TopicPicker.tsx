import { Field, Select } from "@/components/ui/form";
import { useChapters } from "@/lib/hooks";
import type { Subject } from "@/lib/types";
import { SUBJECTS } from "@/lib/utils";

export interface TopicValue {
  subject: Subject | "";
  chapter: string;
  topic: string;
}

/** Subject → chapter → subtopic selector bound to the central CAT taxonomy. */
export function TopicPicker({ value, onChange, allowAnySubject = true, compact, choose }: { value: TopicValue; onChange: (v: TopicValue) => void; allowAnySubject?: boolean; compact?: boolean;
  /** One subtopic has to be picked, so the empty choices ask for it instead of meaning "all". */
  choose?: boolean }) {
  const chapters = useChapters(value.subject || null);
  const subs = chapters.find((c) => c.code === value.chapter)?.subtopics ?? [];
  const cls = compact ? "grid gap-3 sm:grid-cols-3" : "grid gap-4 sm:grid-cols-3";
  return (
    <div className={cls}>
      <Field label="Subject">
        {(p) => (
          <Select {...p} value={value.subject} onChange={(e) => onChange({ subject: e.target.value as Subject, chapter: "", topic: "" })}>
            {allowAnySubject && <option value="">Any subject</option>}
            {SUBJECTS.map((s) => <option key={s.code} value={s.code}>{s.code} · {s.name}</option>)}
          </Select>
        )}
      </Field>
      <Field label="Chapter">
        {(p) => (
          <Select {...p} value={value.chapter} disabled={!value.subject} onChange={(e) => onChange({ ...value, chapter: e.target.value, topic: "" })}>
            <option value="">{choose ? "Choose a chapter" : "All chapters"}</option>
            {chapters.map((c) => <option key={c.code} value={c.code}>{c.name}</option>)}
          </Select>
        )}
      </Field>
      <Field label={choose ? "Topic" : "Subtopic"}>
        {(p) => (
          <Select {...p} value={value.topic} disabled={!value.chapter} onChange={(e) => onChange({ ...value, topic: e.target.value })}>
            <option value="">{choose ? "Choose a topic" : "All subtopics"}</option>
            {subs.map((t) => <option key={t.code} value={t.code}>{t.name}</option>)}
          </Select>
        )}
      </Field>
    </div>
  );
}
