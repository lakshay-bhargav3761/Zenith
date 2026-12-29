import { useEffect, useMemo, useState } from "react";
import { fmtDate } from "@/lib/utils";

export interface Exam { year: number; exam_date: string | null; exam_at: string | null; server_now: string; is_official: boolean; note: string }

const istDay = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata", year: "numeric", month: "2-digit", day: "2-digit" });
const istTime = new Intl.DateTimeFormat("en-IN", { timeZone: "Asia/Kolkata", hour: "numeric", minute: "2-digit" });

export type CountdownState = { phase: "counting"; days: number; hours: number; minutes: number; seconds: number } | { phase: "exam-day" | "passed" };

/** Time left until `examAt`. Never negative: from the start time it is exam day until midnight IST, then passed. */
export function countdownAt(examAt: number, now: number): CountdownState {
  const s = Math.ceil((examAt - now) / 1000);
  if (s <= 0) return { phase: istDay.format(now) === istDay.format(examAt) ? "exam-day" : "passed" };
  return { phase: "counting", days: Math.floor(s / 86400), hours: Math.floor(s / 3600) % 24, minutes: Math.floor(s / 60) % 60, seconds: s % 60 };
}

const two = (n: number) => String(n).padStart(2, "0");

/** Owns the only ticking state on the Dashboard, so nothing else re-renders each second. */
export function Countdown({ exam, fetchedAt }: { exam: Exam; fetchedAt: number }) {
  const examAt = exam.exam_at ? Date.parse(exam.exam_at) : NaN;
  // Follow the server clock, so a wrong clock or time zone on the device does not shift the countdown.
  const skew = useMemo(() => Date.parse(exam.server_now) - fetchedAt || 0, [exam.server_now, fetchedAt]);
  const [now, setNow] = useState(() => Date.now() + skew);
  useEffect(() => {
    // Checked four times a second but only stored when the second changes: no skipped or doubled seconds.
    let last = NaN;
    const tick = () => {
      const t = Date.now() + skew;
      const sec = Math.ceil((examAt - t) / 1000);
      if (sec !== last) { last = sec; setNow(t); }
    };
    tick();
    const id = setInterval(tick, 250);
    return () => clearInterval(id);
  }, [examAt, skew]);

  if (Number.isNaN(examAt)) return null;
  const c = countdownAt(examAt, now);

  return (
    <section aria-label={`CAT ${exam.year} countdown`} className="countdown flex flex-col items-center gap-6 px-5 py-8 text-center sm:px-10 sm:py-10 lg:flex-row lg:justify-between lg:text-left">
      <div className="shrink-0">
        <h2 className="text-2xl font-semibold text-fg sm:text-3xl">{c.phase === "counting" ? "Countdown to " : ""}CAT {exam.year}</h2>
        <p className="mt-2 text-sm text-fg-2">
          {exam.exam_date && fmtDate(exam.exam_date, { weekday: "short", day: "numeric", month: "long", year: "numeric" })}, {istTime.format(examAt)} IST
        </p>
        {!exam.is_official && <p className="mt-1 text-xs text-warning" title={exam.note}>Estimated date, until the official notification</p>}
      </div>
      {c.phase === "counting" ? (
        <div role="timer" aria-label={`${c.days} days left`} className="flex flex-wrap items-end justify-center gap-x-7 gap-y-5">
          <Unit value={String(c.days)} label={c.days === 1 ? "day" : "days"} big chars={Math.max(3, String(c.days).length)} />
          <div className="flex items-end gap-3 sm:gap-4">
            <Unit value={two(c.hours)} label="hours" />
            <Unit value={two(c.minutes)} label="minutes" />
            <Unit value={two(c.seconds)} label="seconds" />
          </div>
        </div>
      ) : (
        <div className="max-w-md lg:text-right">
          <p className="countdown-digits text-3xl font-semibold sm:text-4xl">{c.phase === "exam-day" ? "It's exam day" : `CAT ${exam.year} is complete`}</p>
          <p className="mt-2 text-sm text-fg-2">{c.phase === "exam-day" ? "Trust your preparation, read carefully and stay calm. All the best." : "The exam date has passed. Your practice history and analytics stay available."}</p>
        </div>
      )}
    </section>
  );
}

function Unit({ value, label, big, chars = 2 }: { value: string; label: string; big?: boolean; chars?: number }) {
  return (
    <div className={big ? "text-center" : "countdown-cell text-center"} data-unit={label}>
      <span className={`countdown-digits block font-semibold leading-none tabular-nums ${big ? "text-7xl sm:text-8xl" : "text-3xl sm:text-4xl"}`} style={{ minWidth: `${chars}ch` }}>{value}</span>
      <span className="mt-2 block text-xs font-medium text-fg-2">{label}</span>
    </div>
  );
}
