import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function formatBytes(n: number): string {
  if (!n) return "0 B";
  const u = ["B", "KB", "MB", "GB", "TB"];
  const i = Math.min(Math.floor(Math.log(n) / Math.log(1024)), u.length - 1);
  return `${(n / 1024 ** i).toFixed(i >= 2 ? 1 : 0)} ${u[i]}`;
}

export function pct(v: number | null | undefined, digits = 0): string {
  return v === null || v === undefined ? "—" : `${(v * 100).toFixed(digits)}%`;
}

/** Below this many answers a percentage says little, so pages show the count instead. */
export const MIN_ANSWERS = 5;
export function accuracyText(correct: number, incorrect: number): string {
  return correct + incorrect >= MIN_ANSWERS ? pct(correct / (correct + incorrect)) : "—";
}
export function accuracyNote(correct: number, incorrect: number): string {
  const n = correct + incorrect;
  return n >= MIN_ANSWERS ? `${correct} of ${n} correct` : n ? `${correct} of ${n} correct · shown from ${MIN_ANSWERS} answers` : "No answers yet";
}

export function duration(sec: number | null | undefined): string {
  if (!sec) return "0m";
  if (sec < 60) return `${Math.round(sec)}s`;
  const h = Math.floor(sec / 3600);
  const m = Math.round((sec % 3600) / 60);
  return h ? `${h}h ${m}m` : `${m}m`;
}

export function clock(sec: number): string {
  const s = Math.max(0, Math.floor(sec));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const r = s % 60;
  return (h ? `${h}:${String(m).padStart(2, "0")}` : `${m}`) + `:${String(r).padStart(2, "0")}`;
}

export function fmtDate(d: string | Date, opts: Intl.DateTimeFormatOptions = { day: "numeric", month: "short", year: "numeric" }) {
  const date = typeof d === "string" ? new Date(d.length === 10 ? d + "T00:00:00" : d.endsWith("Z") || d.includes("+") ? d : d + "Z") : d;
  return date.toLocaleDateString(undefined, opts);
}

export function fmtDateTime(d: string) {
  const date = new Date(d.endsWith("Z") || d.includes("+") ? d : d + "Z");
  return date.toLocaleString(undefined, { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
}

export function isoDate(d: Date = new Date()): string {
  const off = d.getTimezoneOffset();
  return new Date(d.getTime() - off * 60000).toISOString().slice(0, 10);
}

export function addDays(iso: string, n: number): string {
  const d = new Date(iso + "T00:00:00");
  d.setDate(d.getDate() + n);
  return isoDate(d);
}

export const SUBJECTS = [
  { code: "QA", name: "Quantitative Ability", short: "QA" },
  { code: "DILR", name: "Data Interpretation & Logical Reasoning", short: "DILR" },
  { code: "VARC", name: "Verbal Ability & Reading Comprehension", short: "VARC" },
] as const;

export const STATUS_LABEL: Record<string, string> = {
  uploaded: "Upload completed",
  queued: "Queued",
  preprocessing: "Image preprocessing",
  extracting: "Text extraction",
  ocr_processing: "OCR processing",
  structuring: "Topic classification",
  embedding: "Preparing index",
  indexing: "Indexing",
  completed: "Indexing completed",
  failed: "Processing failed",
  needs_review: "Needs review",
};

export const MASTERY_LABEL: Record<string, string> = {
  not_started: "Not started",
  in_progress: "In progress",
  practised: "Practised",
  needs_revision: "Needs revision",
  mastered: "Mastered",
};

/** Only same-origin app paths are accepted as a post-login destination (no //host or /\host). */
export function safeNext(n: string | null | undefined): string | null {
  if (!n || !n.startsWith("/") || n.startsWith("//") || n.includes("\\")) return null;
  return n;
}

/** File states in which the server is still working on it. */
export const PROCESSING = new Set(["uploaded", "queued", "preprocessing", "extracting", "ocr_processing", "structuring", "embedding", "indexing"]);

/** Where a set's questions come from. */
export const generatorText = (g: string) => (g.startsWith("llm") ? "written by AI, checked" : g.startsWith("library") ? "Zenith's library" : "validated templates");
