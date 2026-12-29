import { useEffect, useState } from "react";

const VARS = ["--gold", "--gold-muted", "--fg", "--fg-2", "--fg-3", "--border", "--surface", "--surface-2", "--success", "--danger", "--info", "--warning"] as const;
export type ChartColors = Record<"gold" | "goldMuted" | "fg" | "fg2" | "fg3" | "line" | "surface" | "surface2" | "success" | "danger" | "info" | "warning", string>;

function read(): ChartColors {
  const cs = getComputedStyle(document.documentElement);
  const v = VARS.map((k) => cs.getPropertyValue(k).trim());
  return { gold: v[0], goldMuted: v[1], fg: v[2], fg2: v[3], fg3: v[4], line: v[5], surface: v[6], surface2: v[7], success: v[8], danger: v[9], info: v[10], warning: v[11] };
}

/** Resolved theme colours for SVG charts; updates when the theme class on <html> changes. */
export function useChartColors(): ChartColors {
  const [c, setC] = useState(read);
  useEffect(() => {
    const obs = new MutationObserver(() => setC(read()));
    obs.observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
    return () => obs.disconnect();
  }, []);
  return c;
}

export const SUBJECT_COLOR_KEYS = { QA: "gold", DILR: "info", VARC: "success" } as const;
