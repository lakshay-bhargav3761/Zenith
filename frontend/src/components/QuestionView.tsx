import { memo } from "react";
import { Bookmark, BookmarkCheck } from "lucide-react";
import type { Question } from "@/lib/types";
import { cn } from "@/lib/utils";
import { RichText } from "@/components/RichText";
import { Badge } from "@/components/ui/misc";
import { Input } from "@/components/ui/form";

/** Phones and copied text use several characters for a minus sign. They all become "-": none may be dropped, or -10 is saved as 10. */
export const cleanAnswer = (s: string) => s.replace(/[\u2010-\u2015\u2212\ufe58\ufe63\uff0d]/g, "-").replace(/\uff0b/g, "+").replace(/[^\d.,+\-/*^() %]/g, "");
/** Para Jumbles and Odd Sentence Out are answered with sentence numbers, not quantities. */
const isOrder = (q: Question) => q.answer_format?.type === "sequence" || q.answer_format?.type === "sentence";
const flipSign = (s: string) => { const t = s.trim(); return t.startsWith("-") ? t.slice(1).trimStart() : `-${t.replace(/^\+\s*/, "")}`; };

const LETTERS = ["A", "B", "C", "D"];

/** Renders a CAT-style question with MCQ options or a TITA answer box. */
export const QuestionView = memo(function QuestionView({ q, number, total, answer, onAnswer, disabled, reveal, onBookmark, extra, focus }: {
  q: Question; number: number; total: number; answer: string | null; onAnswer?: (a: string) => void; disabled?: boolean;
  reveal?: { correct: string; outcome?: string }; onBookmark?: () => void; extra?: React.ReactNode;
  /** Focus Mode: larger type, and the page shows the question details itself. */
  focus?: boolean;
}) {
  return (
    <div>
      {!focus && <div className="mb-4 flex flex-wrap items-center gap-2">
        <span className="text-sm font-semibold text-fg">Question {number} <span className="font-normal text-fg-3">of {total}</span></span>
        <Badge>{q.qtype === "mcq" ? "MCQ" : "TITA"}</Badge>
        <Badge tone="neutral">{q.difficulty}</Badge>
        <span className="truncate text-xs text-fg-3">{q.topic}</span>
        {onBookmark && (
          <button onClick={onBookmark} aria-pressed={q.bookmarked} aria-label={q.bookmarked ? "Remove bookmark" : "Bookmark question"}
            className={cn("ml-auto rounded-lg p-1.5 hover:bg-surface-2", q.bookmarked ? "text-gold" : "text-fg-3 hover:text-fg")}>
            {q.bookmarked ? <BookmarkCheck className="size-4.5" /> : <Bookmark className="size-4.5" />}
          </button>
        )}
      </div>}
      <RichText text={q.stem} className={cn("prose-q text-fg", focus ? "text-[17px] sm:text-lg" : "text-[15px]")} />
      {q.qtype === "mcq" ? (
        <div className={cn("grid", focus ? "mt-7 gap-3" : "mt-5 gap-2.5")} role="radiogroup" aria-label={`Options for question ${number}`}>
          {q.options.map((o, i) => {
            const L = LETTERS[i];
            const selected = answer === L;
            const isCorrect = reveal && reveal.correct === L;
            const isWrong = reveal && selected && !isCorrect;
            return (
              <button key={L} type="button" role="radio" aria-checked={selected} disabled={disabled} onClick={() => onAnswer?.(L)}
                className={cn("flex items-start gap-3 rounded-xl border text-left transition-colors disabled:cursor-default", focus ? "px-5 py-4" : "px-4 py-3",
                  isCorrect ? "border-success bg-success/10" : isWrong ? "border-danger bg-danger/10" : selected ? "border-gold bg-surface-2" : "border-line hover:border-line-strong")}>
                <span className={cn("grid size-6 shrink-0 place-items-center rounded-full border text-xs font-semibold",
                  isCorrect ? "border-success bg-success text-black" : isWrong ? "border-danger bg-danger text-white" : selected ? "border-gold bg-gold text-black" : "border-line-strong text-fg-2")}>{L}</span>
                <RichText text={o} className={cn("pt-0.5 text-fg [&_p]:!my-0", focus ? "text-base" : "text-sm")} />
              </button>
            );
          })}
        </div>
      ) : (
        <div className="mt-5 max-w-xs">
          <label className="mb-1.5 block text-[13px] font-medium text-fg-2" htmlFor={`tita-${q.id}`}>{reveal ? "Your answer" : isOrder(q) ? (q.answer_format?.type === "sequence" ? "Order of the sentences" : "Sentence that does not belong") : "Your answer (type in the answer)"}</label>
          <div className="flex gap-2">
            {/* Many phone number pads have no minus key. */}
            {!disabled && !isOrder(q) && <button type="button" onClick={() => onAnswer?.(flipSign(answer ?? ""))} aria-label="Change sign" title="Change sign"
              className="grid size-11 shrink-0 place-items-center rounded-xl border border-line text-base font-semibold text-fg-2 hover:border-gold hover:text-gold">±</button>}
            <Input id={`tita-${q.id}`} inputMode={isOrder(q) ? "numeric" : "decimal"} autoComplete="off" maxLength={80} value={answer ?? ""} disabled={disabled} onChange={(e) => onAnswer?.(isOrder(q) ? e.target.value.replace(/\D/g, "").slice(0, q.answer_format?.type === "sequence" ? 4 : 1) : cleanAnswer(e.target.value))}
              aria-describedby={q.answer_format ? `tita-hint-${q.id}` : undefined}
              className={cn(reveal && (reveal.outcome === "correct" ? "border-success" : answer ? "border-danger" : ""))} placeholder={reveal ? "Not answered" : q.answer_format?.type === "sequence" ? "Four digits" : isOrder(q) ? "One digit" : "Enter a number"} />
          </div>
          {!reveal && q.answer_format && <p id={`tita-hint-${q.id}`} className="mt-1.5 text-xs text-fg-3">{q.answer_format.hint}</p>}
          {reveal && <p className="mt-2 text-sm text-fg-2">Correct answer: <span className="font-semibold text-success">{reveal.correct}</span></p>}
          {reveal && q.sign_slip && <p className="mt-1 text-sm text-fg-2">Your number is right but its sign is not.</p>}
        </div>
      )}
      {extra}
    </div>
  );
});
