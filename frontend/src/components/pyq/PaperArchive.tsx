import { useState } from "react";
import { BookOpenCheck, CircleSlash, Download, ExternalLink, FileText, Info, KeyRound, PlayCircle, ShieldAlert } from "lucide-react";
import type { Subject } from "@/lib/types";
import { cn, fmtDate } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Badge, Card, EmptyState, Segmented, type Tone } from "@/components/ui/misc";

export type Verification = "verified_source" | "third_party_copy" | "memory_based" | "partial" | "reconstructed" | "unverified";
export type SlotStatus = "available" | "link_only" | "memory_based" | "reconstructed" | "partial" | "unavailable";
export type Progress = "not_attempted" | "in_progress" | "completed";
const PROGRESS: Record<Progress, { label: string; tone: Tone; dot: string }> = {
  not_attempted: { label: "Not Attempted", tone: "neutral", dot: "border border-line-strong" },
  in_progress: { label: "In Progress", tone: "info", dot: "bg-info" },
  completed: { label: "Completed", tone: "success", dot: "bg-success" },
};
type SectionState = "complete" | "partial" | "missing";

export interface PaperDoc {
  id: string; title: string; file_name: string; subject: Subject | null; doc_type: string; publisher: string;
  verification: Verification; verification_note: string; permission: string; license_note: string;
  page_count: number | null; question_count: number | null; expected_questions: number | null; section_counts: Partial<Record<Subject, number>>;
  completeness: "complete" | "partial" | "unknown"; completeness_checked: boolean;
  has_answer_key: boolean; answer_key_kind: string; has_solutions: boolean; checked_at: string | null; source_page_url: string;
  stored: boolean; practice_questions: number;
  actions: { open: string; open_external: boolean; download: string | null; solutions: string | null; practice: boolean };
}
export interface ArchiveSlot {
  slot_number: number; exam_date: string | null; time_window: string | null; date_source: string; status: SlotStatus;
  subjects: Record<Subject, SectionState>; practice_slot_id: string | null; practice_questions: number; documents: PaperDoc[];
  progress: { status: Progress; tracked: boolean; attempted: number };
}
export interface ArchiveYear { year: number; status: "available" | "partial" | "unavailable"; slots: ArchiveSlot[] }
export interface Archive { years: ArchiveYear[]; practice_available: boolean }

const SUBJECTS: Subject[] = ["VARC", "DILR", "QA"];

export const VERIFICATION: Record<Verification, { label: string; tone: Tone; help: string }> = {
  verified_source: { label: "Verified source", tone: "success", help: "Obtained from the official publisher of the paper." },
  third_party_copy: { label: "Third-party copy", tone: "info", help: "A copy hosted by an education website, not by the IIMs." },
  memory_based: { label: "Memory-based", tone: "warning", help: "Recalled by candidates after the exam; not the actual paper." },
  partial: { label: "Partial", tone: "warning", help: "Only some of the paper's questions are present." },
  reconstructed: { label: "Reconstructed", tone: "warning", help: "Rebuilt by a coaching website; wording may differ from the exam." },
  unverified: { label: "Unverified", tone: "neutral", help: "Not yet checked." },
};
const SLOT_STATUS: Record<SlotStatus, { label: string; tone: Tone }> = {
  available: { label: "In Zenith", tone: "success" },
  link_only: { label: "Full paper · external link", tone: "gold" },
  memory_based: { label: "Memory-based only", tone: "warning" },
  reconstructed: { label: "Reconstructed only", tone: "warning" },
  partial: { label: "Partial only", tone: "warning" },
  unavailable: { label: "Unavailable", tone: "neutral" },
};
const DOC_TYPE: Record<string, string> = {
  full_paper: "Full paper", paper_with_solutions: "Full paper with solutions", section_paper: "Section paper",
  section_with_solutions: "Section with solutions", answer_key: "Answer key",
};

function host(url: string) {
  try { return new URL(url).hostname.replace(/^www\./, ""); } catch { return url; }
}

function yearSummary(y: ArchiveYear) {
  if (!y.slots.length) return "No exam recorded";
  const full = y.slots.filter((s) => s.status === "available" || s.status === "link_only").length;
  if (full === y.slots.length) return `${y.slots.length} slots · full papers`;
  if (full) return `${full} of ${y.slots.length} slots complete`;
  return y.slots.some((s) => s.status !== "unavailable") ? `${y.slots.length} slots · incomplete only` : "No papers found";
}

export function PaperArchive({ data, onPractice, onStatus }: { data: Archive; onPractice: (slotId: string) => void; onStatus: (year: number, slot: number, status: Progress) => void }) {
  const [year, setYear] = useState<number>(data.years[0]?.year ?? 2026);
  const [slotNo, setSlotNo] = useState<number | null>(null);
  const y = data.years.find((x) => x.year === year) ?? data.years[0];
  const slot = y?.slots.find((s) => s.slot_number === slotNo) ?? y?.slots[0];

  return (
    <div className="grid gap-6 xl:grid-cols-[240px_minmax(0,1fr)]">
      <aside aria-label="CAT years">
        <Card className="p-2">
          <ul className="flex flex-wrap gap-1 xl:grid xl:gap-0.5">
            {data.years.map((x) => (
              <li key={x.year}>
                <button onClick={() => { setYear(x.year); setSlotNo(null); }} aria-current={x.year === year ? "true" : undefined}
                  className={cn("flex w-full items-center justify-between gap-2 rounded-lg px-3 py-2 text-left transition-colors max-xl:w-auto",
                    x.year === year ? "bg-surface-2 text-gold" : "text-fg-2 hover:text-fg")}>
                  <span className="text-sm font-semibold tabular-nums">CAT {x.year}</span>
                  <span className={cn("text-[11px] max-xl:sr-only", x.status === "available" ? "text-fg-3" : "text-warning")}>{yearSummary(x)}</span>
                  {x.status !== "available" && <span aria-hidden className="size-1.5 rounded-full bg-warning xl:hidden" />}
                </button>
              </li>
            ))}
          </ul>
        </Card>
        <p className="mt-3 flex max-w-2xl gap-2 px-1 text-xs leading-relaxed text-fg-3">
          <Info className="mt-0.5 size-3.5 shrink-0" />
          Papers open at their publishers' websites. None of them has given Zenith permission to store the PDFs or copy their
          questions, so practice with answer tracking only covers papers imported with permission.
        </p>
      </aside>

      <div className="min-w-0">
        {!y?.slots.length || !slot ? (
          <Card><EmptyState icon={CircleSlash} title={`No slots recorded for CAT ${year}`} /></Card>
        ) : (
          <>
            <div role="group" aria-label={`CAT ${y.year} slots`} className="mb-4 grid gap-2 sm:grid-cols-3">
              {y.slots.map((s) => {
                const on = s.slot_number === slot.slot_number;
                const pr = PROGRESS[s.progress.status];
                return (
                  <button key={s.slot_number} aria-pressed={on} onClick={() => setSlotNo(s.slot_number)}
                    className={cn("rounded-xl border px-4 py-3 text-left transition-colors", on ? "border-gold bg-surface-2" : "border-line hover:border-line-strong")}>
                    <span className={cn("block text-sm font-semibold", on ? "text-gold" : "text-fg")}>Slot {s.slot_number}</span>
                    <span className="mt-1 flex items-center gap-1.5 text-xs text-fg-3"><span className={cn("size-2 rounded-full", pr.dot)} aria-hidden /> {pr.label}</span>
                  </button>
                );
              })}
            </div>
            <SlotCard key={`${y.year}-${slot.slot_number}`} year={y.year} slot={slot} onPractice={onPractice} onStatus={(st) => onStatus(y.year, slot.slot_number, st)} />
          </>
        )}
      </div>
    </div>
  );
}

function SlotCard({ year, slot, onPractice, onStatus }: { year: number; slot: ArchiveSlot; onPractice: (id: string) => void; onStatus: (s: Progress) => void }) {
  const st = SLOT_STATUS[slot.status];
  const missing = slot.status === "unavailable";
  return (
    <section aria-labelledby={`slot-${year}-${slot.slot_number}`}
      className={cn("min-w-0 rounded-2xl border p-4 sm:p-5", missing ? "border-dashed border-line bg-transparent" : "border-line bg-surface")}>
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 id={`slot-${year}-${slot.slot_number}`} className="text-lg font-semibold text-fg">CAT {year} · Slot {slot.slot_number}</h2>
          <p className="mt-0.5 text-xs text-fg-3" title={slot.date_source}>
            {slot.exam_date ? fmtDate(slot.exam_date) : "Date not verified"}{slot.time_window ? ` · ${slot.time_window}` : ""}
            {year <= 2016 && " · date from exam-analysis reports"}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <Badge tone={st.tone}>{st.label}</Badge>
          {SUBJECTS.map((sub) => (
            <span key={sub} title={`${sub}: ${slot.subjects[sub]}`}
              className={cn("rounded-md border px-1.5 py-0.5 text-[10px] font-semibold",
                slot.subjects[sub] === "complete" ? "border-line-strong text-fg-2" : slot.subjects[sub] === "partial" ? "border-warning/40 text-warning" : "border-line text-fg-3 line-through")}>
              {sub}
            </span>
          ))}
        </div>
      </header>

      {!missing && (slot.progress.tracked ? (
        <p className="mt-3 flex items-center gap-2 text-sm text-fg-2"><Badge tone={PROGRESS[slot.progress.status].tone}>{PROGRESS[slot.progress.status].label}</Badge> {slot.progress.attempted} of {slot.practice_questions} questions answered</p>
      ) : (
        <div className="mt-4 flex flex-wrap items-center gap-3">
          <Segmented label="Your status for this paper" value={slot.progress.status} onChange={onStatus} options={(Object.keys(PROGRESS) as Progress[]).map((k) => ({ value: k, label: PROGRESS[k].label }))} />
          <span className="text-xs text-fg-3">Set by you, because this paper is solved on its publisher's website.</span>
        </div>
      ))}

      {slot.practice_slot_id && slot.practice_questions > 0 && (
        <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-gold/30 bg-gold/5 px-4 py-3">
          <p className="text-sm text-fg">{slot.practice_questions} questions from this slot are in Zenith's practice bank.</p>
          <Button size="sm" onClick={() => onPractice(slot.practice_slot_id!)}><PlayCircle /> {slot.progress.attempted ? "Continue paper" : "Start practice"}</Button>
        </div>
      )}

      {missing ? (
        <p className="mt-3 text-sm text-fg-3">No paper for this slot could be found from a source that could be checked. Nothing has been substituted.</p>
      ) : !slot.documents.length ? (
        <p className="mt-3 text-sm text-fg-3">No documents.</p>
      ) : (
        <ul className="mt-4 grid gap-3">
          {slot.documents.map((d) => <DocRow key={d.id} d={d} />)}
        </ul>
      )}
    </section>
  );
}

function DocRow({ d }: { d: PaperDoc }) {
  const v = VERIFICATION[d.verification];
  const count = d.question_count != null && d.expected_questions
    ? `${d.question_count} of ${d.expected_questions} questions`
    : d.expected_questions ? "Question count not confirmed" : null;
  const where = d.actions.open_external ? d.publisher : null;
  return (
    <li className="min-w-0 rounded-xl border border-line bg-surface-2/40 p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="flex items-center gap-2 text-sm font-semibold text-fg"><FileText className="size-4 shrink-0 text-gold" /> <span className="truncate">{d.title}</span></p>
          <p className="mt-0.5 text-xs text-fg-3">
            {DOC_TYPE[d.doc_type] ?? d.doc_type}{d.subject ? ` · ${d.subject}` : ""} · {d.publisher}{d.page_count ? ` · ${d.page_count} pages` : ""} · <span className="break-all font-mono">{d.file_name}</span>
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button asChild size="sm" variant="secondary">
            <a href={d.actions.open} target="_blank" rel="noopener noreferrer" aria-label={`Open ${d.title}${where ? ` at ${where}` : ""} (opens in a new tab)`}>
              {where ? <ExternalLink /> : <FileText />} Open paper{where ? ` at ${where}` : ""}
            </a>
          </Button>
          {d.actions.download && (
            <Button asChild size="sm" variant="ghost"><a href={d.actions.download}><Download /> Download PDF</a></Button>
          )}
          {d.actions.solutions && d.actions.solutions !== d.actions.open && (
            <Button asChild size="sm" variant="ghost"><a href={d.actions.solutions} target="_blank" rel="noopener noreferrer"><BookOpenCheck /> View solutions</a></Button>
          )}
        </div>
      </div>

      <div className="mt-3 flex flex-wrap gap-1.5">
        <Badge tone={v.tone}>{v.label}</Badge>
        {count && (
          <Badge tone={d.completeness === "complete" ? "success" : d.completeness === "partial" ? "warning" : "neutral"}>
            {d.completeness === "partial" && d.verification !== "partial" ? `Partial · ${count}` : count}
          </Badge>
        )}
        {d.has_answer_key ? <Badge tone="neutral"><KeyRound className="size-3" /> {d.answer_key_kind === "official" ? "Official answer key" : "Third-party answer key"}</Badge>
          : <Badge tone="neutral">No answer key</Badge>}
        {d.has_solutions && <Badge tone="neutral"><BookOpenCheck className="size-3" /> Solutions included</Badge>}
        {!d.stored && <Badge tone="neutral"><ShieldAlert className="size-3" /> Link only · permission to store pending</Badge>}
      </div>

      <details className="mt-3 text-xs text-fg-2">
        <summary className="cursor-pointer text-fg-3 hover:text-fg">Source and checks</summary>
        <div className="mt-2 grid gap-1.5 leading-relaxed">
          <p>{v.help}</p>
          {d.verification_note && <p>{d.verification_note}</p>}
          <p>{d.license_note}</p>
          <p className="text-fg-3">
            Checked {d.checked_at ? fmtDate(d.checked_at) : "—"}
            {d.source_page_url && <> · listed on <a className="text-gold underline-offset-2 hover:underline" href={d.source_page_url} target="_blank" rel="noopener noreferrer">{host(d.source_page_url)}</a></>}
          </p>
        </div>
      </details>
    </li>
  );
}
