import { useQuery } from "@tanstack/react-query";
import { get } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Field, Input, Select } from "@/components/ui/form";
import { Skeleton } from "@/components/ui/misc";

type Counts = Record<"easy" | "medium" | "hard", number>;
export interface VarcOptions {
  verbal: { code: string; name: string; counts: Counts; total: number }[];
  areas: { code: string; name: string; counts: Counts; total: number }[];
  passages: Counts;
  max_per_passage: number;
  ai: boolean;
}
export interface VarcSettings { passages: number; perPassage: number; verbal: number; area: string; source: "auto" | "library" | "ai" }
export const VARC_DEFAULTS: VarcSettings = { passages: 2, perPassage: 4, verbal: 6, area: "", source: "auto" };

const MOST = 30; // questions in one set
const at = (c: Counts, level: string) => (level === "mixed" ? c.easy + c.medium + c.hard : c[level as keyof Counts] ?? 0);
const range = (from: number, to: number) => Array.from({ length: Math.max(0, to - from + 1) }, (_, i) => from + i);

export const useVarcOptions = (enabled: boolean) => useQuery({ queryKey: ["varc-options"], enabled, staleTime: 5 * 60_000, queryFn: () => get<VarcOptions>("/practice/varc/options") });

/** What the settings come to: the set that is asked for is always one that exists. */
export function varcPlan(o: VarcOptions, section: string, topics: string[], level: string, s: VarcSettings) {
  const rc = section !== "VARC.VA", va = section !== "VARC.RC";
  const open = o.ai && s.source !== "library"; // an AI model can write what the library does not have
  const area = section === "VARC.RC" ? s.area : "";
  const inLibrary = at(area ? o.areas.find((a) => a.code === area)!.counts : o.passages, level);
  const verbalInLibrary = o.verbal.filter((v) => !topics.length || topics.includes(v.code)).reduce((n, v) => n + at(v.counts, level), 0);
  const perPassage = rc ? Math.min(s.perPassage, o.max_per_passage) : 0;
  const maxPassages = rc ? Math.min(10, Math.floor((MOST - (va ? 1 : 0)) / perPassage), open ? 10 : inLibrary) : 0;
  const passages = Math.min(s.passages, maxPassages);
  const maxVerbal = va ? Math.min(MOST - passages * perPassage, open ? MOST : verbalInLibrary) : 0;
  const verbal = Math.min(s.verbal, maxVerbal);
  return { rc, va, area, perPassage, passages, maxPassages, verbal, maxVerbal, inLibrary, verbalInLibrary, total: passages * perPassage + verbal };
}

export function VarcFields({ options: o, section, topics, level, value, onChange }: {
  options: VarcOptions | undefined; section: string; topics: string[]; level: string; value: VarcSettings; onChange: (v: VarcSettings) => void;
}) {
  if (!o) return <Skeleton className="mt-5 h-20" />;
  const p = varcPlan(o, section, topics, level, value);
  const set = (x: Partial<VarcSettings>) => onChange({ ...value, ...x });
  const kind = level === "mixed" ? "" : ` ${level}`;
  return (
    <div className={cn("mt-5 grid gap-4 sm:grid-cols-2", p.rc && "lg:grid-cols-3")} data-testid="varc-fields">
      {p.rc && <>
        <Field label="Reading passages" hint={`${p.inLibrary}${kind} passage${p.inLibrary === 1 ? "" : "s"} in the library`}>{(f) => (
          <Select {...f} value={p.passages} onChange={(e) => set({ passages: Number(e.target.value) })}>{range(1, p.maxPassages).map((n) => <option key={n}>{n}</option>)}</Select>)}
        </Field>
        <Field label="Questions per passage">{(f) => (
          <Select {...f} value={p.perPassage} onChange={(e) => set({ perPassage: Number(e.target.value) })}>{range(1, o.max_per_passage).map((n) => <option key={n}>{n}</option>)}</Select>)}
        </Field>
      </>}
      {p.va && (
        <Field label={p.rc ? "Verbal Ability questions" : "Number of questions"} hint={`${p.verbalInLibrary} different${kind} questions in the library`}>{(f) => (
          <Input {...f} type="number" min={1} max={p.maxVerbal} value={p.verbal} onChange={(e) => set({ verbal: Math.max(1, Math.min(p.maxVerbal, Number(e.target.value) || 1)) })} />)}
        </Field>
      )}
      {section === "VARC.RC" && (
        <Field label="Subject of the passages">{(f) => (
          <Select {...f} value={value.area} onChange={(e) => set({ area: e.target.value })}>
            <option value="">Any subject</option>
            {o.areas.map((a) => <option key={a.code} value={a.code} disabled={!at(a.counts, level) && !o.ai}>{a.name}</option>)}
          </Select>)}
        </Field>
      )}
      {o.ai && (
        <Field label="Questions from">{(f) => (
          <Select {...f} value={value.source} onChange={(e) => set({ source: e.target.value as VarcSettings["source"] })}>
            <option value="auto">Library first, AI for new ones</option><option value="library">Zenith's library only</option><option value="ai">Newly written by AI</option>
          </Select>)}
        </Field>
      )}
    </div>
  );
}
