import { memo, useMemo, useState } from "react";
import { cn, duration, fmtDate } from "@/lib/utils";
import { StreakSnake } from "./StreakSnake";

export interface ActivityDay { date: string; attempted: number; study_seconds: number; active: boolean }

/** 0 = nothing recorded; 1–4 = share of the student's own daily target (4 = target met). */
export function activityLevel(d: ActivityDay, targetQuestions: number, targetMinutes: number): 0 | 1 | 2 | 3 | 4 {
  if (!d.active) return 0;
  const share = Math.max(d.attempted / Math.max(1, targetQuestions), d.study_seconds / 60 / Math.max(1, targetMinutes));
  return share >= 1 ? 4 : share >= 0.5 ? 3 : share >= 0.25 ? 2 : 1;
}

export function activityText(d: ActivityDay): string {
  if (!d.active) return "No study activity";
  const parts = [d.attempted ? `${d.attempted} question${d.attempted === 1 ? "" : "s"}` : "", d.study_seconds ? `${duration(d.study_seconds)} studied` : ""].filter(Boolean);
  return parts.join(" · ") || "Practice submitted without answers";
}

const FILL = ["var(--surface-2)", ...[28, 50, 74, 100].map((p) => `color-mix(in oklab, var(--gold) ${p}%, var(--surface-2))`)];
const MOBILE_WEEKS = 16;

/** Weeks run left to right (Monday on top). `days` starts on a Monday and ends today. */
export const ActivityHeatmap = memo(function ActivityHeatmap({ days, targetQuestions, targetMinutes, snake = false }: {
  days: ActivityDay[]; targetQuestions: number; targetMinutes: number; snake?: boolean;
}) {
  const [tip, setTip] = useState<{ day: ActivityDay; x: number; y: number } | null>(null);
  const weeks = useMemo(() => {
    const w: ActivityDay[][] = [];
    for (let i = 0; i < days.length; i += 7) w.push(days.slice(i, i + 7));
    return w;
  }, [days]);
  const month = (w: ActivityDay[]) => fmtDate(w[0].date, { month: "short" });
  const activeCount = days.filter((d) => d.active).length;
  const show = (e: React.SyntheticEvent) => {
    const el = (e.target as HTMLElement).closest<HTMLElement>("[data-day]");
    if (!el) return setTip(null);
    setTip({ day: days[Number(el.dataset.day)], x: el.offsetLeft + el.offsetWidth / 2, y: el.offsetTop });
  };
  return (
    <div>
      <div className="flex" role="img" aria-label={`Study activity over the last ${weeks.length} weeks: active on ${activeCount} of ${days.length} days`}>
          <div className="mr-2 hidden w-7 shrink-0 flex-col gap-1 pt-5 text-[10px] text-fg-3 sm:flex" aria-hidden>
            {["Mon", "", "Wed", "", "Fri", "", "Sun"].map((l, i) => <span key={i} className="flex flex-1 items-center">{l}</span>)}
          </div>
        <div className="relative flex min-w-0 flex-1 gap-[3px] sm:gap-1" onPointerOver={show} onClick={show} onPointerLeave={() => setTip(null)}>
          {weeks.map((w, wi) => (
            <div key={w[0].date} className={cn("min-w-0 flex-1 flex-col gap-[3px] sm:gap-1", wi < weeks.length - MOBILE_WEEKS ? "hidden sm:flex" : "flex")}>
              <span className="h-4 overflow-visible whitespace-nowrap text-[10px] leading-4 text-fg-3" aria-hidden>{wi === 0 || month(w) !== month(weeks[wi - 1]) ? month(w) : ""}</span>
              {Array.from({ length: 7 }, (_, di) => {
                const d = w[di];
                if (!d) return <span key={di} className="aspect-square w-full" />;
                const i = wi * 7 + di;
                const level = activityLevel(d, targetQuestions, targetMinutes);
                return <span key={di} data-day={i} data-level={level} style={{ background: FILL[level] }}
                  className={cn("aspect-square w-full rounded-[4px] border", i === days.length - 1 ? "border-gold" : "border-line")} />;
              })}
            </div>
          ))}
          {/* Each overlay reaches half a gap past the cells, so one SVG unit is exactly one cell plus its gap. */}
          {snake && <>
            <StreakSnake weeks={Math.min(MOBILE_WEEKS, weeks.length)} className="-left-[1.5px] top-[17.5px] h-[calc(100%-16px)] w-[calc(100%+3px)] sm:hidden" />
            <StreakSnake weeks={weeks.length} className="-left-0.5 top-[18px] hidden h-[calc(100%-16px)] w-[calc(100%+4px)] sm:block" />
          </>}
        {tip && (
          <div role="tooltip" className="pointer-events-none absolute z-20 w-max max-w-[220px] -translate-y-full rounded-lg border border-line-strong bg-surface px-3 py-2 text-xs shadow-xl"
            style={{ top: tip.y - 8, left: `clamp(0px, ${tip.x - 80}px, calc(100% - 180px))` }}>
            <p className="font-semibold text-fg">{fmtDate(tip.day.date, { weekday: "short", day: "numeric", month: "short", year: "numeric" })}</p>
            <p className="mt-0.5 text-fg-2">{activityText(tip.day)}</p>
          </div>
        )}
        </div>
      </div>
      <div className="mt-4 flex flex-wrap items-center justify-between gap-2 text-[11px] text-fg-3">
        <span>{activeCount} active day{activeCount === 1 ? "" : "s"} in {weeks.length} weeks</span>
        <span className="flex items-center gap-1.5" aria-hidden>No activity {FILL.map((f, i) => <span key={i} className="size-3 rounded-[3px] border border-line" style={{ background: f }} />)} Daily target met</span>
      </div>
    </div>
  );
});
