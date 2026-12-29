/** What Focus Mode keeps on this device: which session is active, and a copy of its answers until the server has them. */

export const ACTIVE_KEY = "zenith-active-practice";
const draftKey = (sid: string) => `zenith-focus:${sid}`;

function read(key: string): string | null {
  try { return localStorage.getItem(key); } catch { return null; }
}
function write(key: string, value: string | null) {
  try {
    if (value === null) localStorage.removeItem(key);
    else if (localStorage.getItem(key) !== value) localStorage.setItem(key, value);
  } catch { /* storage full or blocked: the server copy still exists */ }
}

export const activeMarker = () => read(ACTIVE_KEY);
export const setActiveMarker = (id: string | null) => write(ACTIVE_KEY, id);

/** One-shot note that the student confirmed leaving, so the lock lets the next navigation through. */
let exiting: string | null = null;
export const allowExit = (id: string) => { exiting = id; };
export function takeExit(id: string): boolean {
  const ok = exiting === id;
  exiting = null;
  return ok;
}

/** A change the server has not confirmed yet. `answer: null` clears the answer. */
export interface PendingSave { answer?: string | null; marked?: boolean; seconds: number }
export interface Draft { position: number; elapsed: number; pending: Record<string, PendingSave> }

export function readDraft(sid: string): Draft | null {
  try {
    const d = JSON.parse(read(draftKey(sid)) ?? "null");
    return d && typeof d.position === "number" && typeof d.elapsed === "number" && d.pending && typeof d.pending === "object" ? d : null;
  } catch {
    return null;
  }
}
export const writeDraft = (sid: string, d: Draft) => write(draftKey(sid), JSON.stringify(d));
export const clearDraft = (sid: string) => write(draftKey(sid), null);
