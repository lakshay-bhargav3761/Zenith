import type { QueryClient } from "@tanstack/react-query";

/**
 * What has to be read again after something is saved. The server computes every figure from the saved records, so pages
 * never add numbers up themselves: they are told here that their copy is out of date. Only what is on screen is fetched
 * again right away; everything else refreshes when it is next opened, with its old content visible meanwhile.
 */
const STUDY = ["dashboard", "analytics", "weak-areas", "weak-topic", "revisions", "rev-cal", "rev-history", "plan", "plan-cal", "plan-history",
  "plan-suggest", "sessions", "activity", "attempts"];
const LIBRARY = ["resources", "folders", "storage", "resource", "chunks", "page", "unfinished-uploads", "activity", "dashboard"];
const PYQ = [...STUDY, "pyq-years", "pyq-archive"];

const refresh = (qc: QueryClient, keys: string[]) => qc.invalidateQueries({ predicate: (q) => keys.includes(String(q.queryKey[0])) });

/** After a task, revision, practice set or attempt changes. */
export const syncStudy = (qc: QueryClient) => refresh(qc, STUDY);
/** After a previous-year question is attempted. */
export const syncPyq = (qc: QueryClient) => refresh(qc, PYQ);
/** After a file or folder changes. */
export const syncLibrary = (qc: QueryClient) => refresh(qc, LIBRARY);
