import { useSyncExternalStore } from "react";
import type { Resource } from "./types";
import { uploadFile, type UploadHandle } from "./upload";

/**
 * App-wide upload queue. It lives outside React so uploads keep going (and stay listed) when the student
 * navigates away from My Resources and back. Finished entries stay until the student dismisses them.
 */
export type JobState = "waiting" | "uploading" | "done" | "error";
export interface UploadJob {
  key: string;
  file: File;
  folderId: string | null;
  progress: number;
  state: JobState;
  error?: string;
  resource?: Resource;
  duplicate?: boolean;
}

export const ACCEPT = ".pdf,.docx,.txt,.png,.jpg,.jpeg,.webp";
const MAX_PARALLEL = 3;

let jobs: UploadJob[] = [];
const handles = new Map<string, UploadHandle>();
const listeners = new Set<() => void>();
const doneListeners = new Set<(job: UploadJob) => void>();

function emit() {
  for (const l of listeners) l();
}
function update(key: string, patch: Partial<UploadJob>) {
  jobs = jobs.map((j) => (j.key === key ? { ...j, ...patch } : j));
  emit();
}
const identity = (f: File, folderId: string | null) => `${f.name}|${f.size}|${f.lastModified}|${folderId ?? ""}`;

function pump() {
  const running = jobs.filter((j) => j.state === "uploading").length;
  // The list shows newest first; uploads start in the order the files were chosen (oldest waiting first).
  const waiting = jobs.filter((x) => x.state === "waiting").reverse();
  for (const j of waiting.slice(0, Math.max(0, MAX_PARALLEL - running))) start(j);
}

function start(job: UploadJob) {
  update(job.key, { state: "uploading", progress: 0, error: undefined });
  let last = 0;
  const handle = uploadFile(job.file, job.folderId, (p) => {
    // Throttle progress renders: whole percent steps only.
    if (Math.floor(p * 100) !== Math.floor(last * 100)) {
      last = p;
      update(job.key, { progress: p });
    }
  });
  handles.set(job.key, handle);
  handle.promise
    .then((res) => {
      update(job.key, { state: "done", progress: 1, resource: res, duplicate: !!res.duplicate });
      const done = jobs.find((j) => j.key === job.key);
      if (done) for (const l of doneListeners) l(done);
    })
    .catch((e: Error) => {
      if (e.name === "AbortError") {
        jobs = jobs.filter((j) => j.key !== job.key);
        emit();
      } else update(job.key, { state: "error", error: e.message || "Upload failed" });
    })
    .finally(() => {
      handles.delete(job.key);
      pump();
    });
}

export interface AddResult { added: number; skipped: string[] }

/** Queue files. A file already waiting or uploading to the same folder is skipped, so double clicks and repeated drops are harmless. */
export function addFiles(files: Iterable<File>, folderId: string | null, maxFileBytes?: number): AddResult {
  const exts = ACCEPT.split(",");
  const active = new Set(jobs.filter((j) => j.state === "waiting" || j.state === "uploading").map((j) => identity(j.file, j.folderId)));
  const skipped: string[] = [];
  let added = 0;
  const fresh: UploadJob[] = [];
  for (const file of files) {
    const id = identity(file, folderId);
    if (active.has(id)) {
      skipped.push(file.name);
      continue;
    }
    active.add(id);
    const key = `${id}|${Date.now()}|${Math.random().toString(36).slice(2)}`;
    const base = { key, file, folderId, progress: 0 };
    if (!exts.some((e) => file.name.toLowerCase().endsWith(e))) {
      fresh.push({ ...base, state: "error", error: "Unsupported type. Use PDF, Word (DOCX), text, PNG, JPEG or WebP." });
    } else if (maxFileBytes && file.size > maxFileBytes) {
      fresh.push({ ...base, state: "error", error: `Larger than the ${Math.round(maxFileBytes / 1024 ** 2)} MB per-file limit.` });
    } else if (file.size === 0) {
      fresh.push({ ...base, state: "error", error: "This file is empty." });
    } else {
      fresh.push({ ...base, state: "waiting" });
      added++;
    }
  }
  jobs = [...fresh.reverse(), ...jobs];
  emit();
  pump();
  return { added, skipped };
}

export function cancel(key: string) {
  const h = handles.get(key);
  if (h) h.cancel();
  else {
    jobs = jobs.filter((j) => j.key !== key);
    emit();
  }
}

export function retry(key: string) {
  const j = jobs.find((x) => x.key === key);
  if (!j || j.state !== "error") return;
  update(key, { state: "waiting", progress: 0, error: undefined });
  pump();
}

export function dismiss(key: string) {
  jobs = jobs.filter((j) => j.key !== key || j.state === "uploading" || j.state === "waiting");
  emit();
}

/** Remove finished and failed entries; uploads in progress stay. */
export function clearFinished() {
  jobs = jobs.filter((j) => j.state === "uploading" || j.state === "waiting");
  emit();
}

export function onUploaded(fn: (job: UploadJob) => void) {
  doneListeners.add(fn);
  return () => {
    doneListeners.delete(fn);
  };
}

function subscribe(l: () => void) {
  listeners.add(l);
  return () => {
    listeners.delete(l);
  };
}
const snapshot = () => jobs;

export function useUploadJobs(): UploadJob[] {
  return useSyncExternalStore(subscribe, snapshot, snapshot);
}

/** Warn before closing the tab while bytes are still being sent. */
if (typeof window !== "undefined") {
  window.addEventListener("beforeunload", (e) => {
    if (jobs.some((j) => j.state === "uploading" || j.state === "waiting")) {
      e.preventDefault();
      e.returnValue = "";
    }
  });
}

/** Stop and forget every upload: used when the account changes. */
export function clearUploads() {
  const running = [...handles.values()];
  jobs = [];
  handles.clear();
  for (const h of running) h.cancel();
  emit();
}
