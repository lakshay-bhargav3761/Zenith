import { memo } from "react";
import { cn } from "@/lib/utils";
import { useReducedMotion } from "@/lib/hooks";

type Pt = [number, number];
const ROWS = 7;
const CELLS_PER_SECOND = 3.5;
/** Body layers from tail to head: length in cells and thickness, so the snake tapers. */
const LAYERS = [{ len: 9, w: 0.3 }, { len: 7, w: 0.4 }, { len: 4.5, w: 0.5 }];

/** Closed route over the grid: up and down each week, then back along the bottom row. `weeks` must be even. */
export function snakeRoute(weeks: number): Pt[] {
  const pts: Pt[] = [];
  for (let c = 0; c < weeks; c++) {
    if (c === 0) pts.push([0, ROWS - 1], [0, 0]);
    else if (c % 2) pts.push([c, 0], [c, c === weeks - 1 ? ROWS - 1 : ROWS - 2]);
    else pts.push([c, ROWS - 2], [c, 0]);
  }
  return pts;
}

/** SVG path through cell centres with rounded corners. */
function toPath(pts: Pt[], closed: boolean): string {
  const r = 0.42;
  const c = pts.map(([x, y]) => [x + 0.5, y + 0.5] as Pt);
  const toward = (a: Pt, b: Pt): Pt => {
    const d = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1;
    return [a[0] + ((b[0] - a[0]) / d) * r, a[1] + ((b[1] - a[1]) / d) * r];
  };
  const f = (p: Pt) => `${+p[0].toFixed(3)} ${+p[1].toFixed(3)}`;
  const n = c.length;
  let d = `M${f(closed ? toward(c[0], c[1]) : c[0])}`;
  for (let i = 1; i < (closed ? n + 1 : n - 1); i++) {
    const p = c[i % n];
    d += ` L${f(toward(p, c[(i - 1) % n]))} Q${f(p)} ${f(toward(p, c[(i + 1) % n]))}`;
  }
  return closed ? `${d} Z` : `${d} L${f(c[n - 1])}`;
}

function Head() {
  return (
    <>
      <circle r="0.62" fill="var(--gold)" opacity="0.2" />
      <path d="M-0.34 -0.27 Q0.05 -0.4 0.3 -0.2 Q0.46 0 0.3 0.2 Q0.05 0.4 -0.34 0.27 Z" fill="var(--gold)" stroke="var(--bg)" strokeWidth="0.06" />
      <path d="M0.4 0 h0.16 l0.09 -0.07 m-0.09 0.07 l0.09 0.07" fill="none" stroke="var(--gold)" strokeWidth="0.045" strokeLinecap="round" />
      <circle cx="0.12" cy="-0.14" r="0.065" fill="var(--bg)" />
      <circle cx="0.12" cy="0.14" r="0.065" fill="var(--bg)" />
    </>
  );
}

/**
 * Reward for a 30-day streak: a decorative snake on top of the heatmap. It is one SVG with a fixed route, animated by
 * the browser (no timers, no React updates), ignores the pointer and is hidden from assistive technology.
 */
export const StreakSnake = memo(function StreakSnake({ weeks, className }: { weeks: number; className?: string }) {
  const still = useReducedMotion();
  const n = weeks - (weeks % 2);
  if (n < 6) return null;
  const pos = "pointer-events-none absolute z-10 overflow-visible";
  if (still) {
    const mid = Math.floor(n / 2);
    const body: Pt[] = [[mid - 3, 4], [mid - 3, 2], [mid - 1, 2], [mid - 1, 4], [mid + 1, 4], [mid + 1, 2], [mid + 3, 2]];
    return (
      <svg viewBox={`0 0 ${weeks} ${ROWS}`} preserveAspectRatio="none" className={cn(pos, className)} aria-hidden data-testid="streak-snake" data-motion="still">
        <g fill="none" stroke="var(--gold)" strokeLinecap="round" strokeLinejoin="round">
          <path d={toPath(body, false)} strokeWidth="0.85" opacity="0.18" />
          <path d={toPath(body, false)} strokeWidth="0.3" />
          <path d={toPath(body.slice(2), false)} strokeWidth="0.4" />
          <path d={toPath(body.slice(4), false)} strokeWidth="0.5" />
        </g>
        <g transform={`translate(${mid + 3.5} 2.5)`}><Head /></g>
      </svg>
    );
  }
  const route = toPath(snakeRoute(n), true);
  const total = n * ROWS; // the route visits every cell once; pathLength maps real length onto this
  const dur = `${Math.round(total / CELLS_PER_SECOND)}s`;
  const layer = (len: number, width: number, extra?: React.SVGProps<SVGPathElement>) => (
    <path key={`${len}-${width}`} d={route} pathLength={total} strokeWidth={width} strokeDasharray={`${len} ${total - len}`} {...extra}>
      <animate attributeName="stroke-dashoffset" from={len} to={len - total} dur={dur} repeatCount="indefinite" />
    </path>
  );
  return (
    <svg viewBox={`0 0 ${weeks} ${ROWS}`} preserveAspectRatio="none" className={cn(pos, className)} aria-hidden data-testid="streak-snake" data-motion="moving">
      <g fill="none" stroke="var(--gold)" strokeLinecap="round" strokeLinejoin="round">
        {layer(LAYERS[0].len, 0.85, { opacity: 0.18 })}
        {LAYERS.map((l) => layer(l.len, l.w))}
      </g>
      <g>
        <Head />
        <animateMotion path={route} dur={dur} repeatCount="indefinite" rotate="auto" calcMode="paced" />
      </g>
    </svg>
  );
});
