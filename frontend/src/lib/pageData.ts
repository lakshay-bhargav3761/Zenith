import type { QueryClient } from "@tanstack/react-query";
import { get, qs } from "./api";
import { addDays, isoDate } from "./utils";

/**
 * The first request of each tab. Pages build their queries from these, and the sidebar loads them on hover or focus,
 * so a tab opens with its content instead of flashing placeholders first.
 */
const q = <T,>(queryKey: unknown[], path: string) => ({ queryKey, queryFn: () => get<T>(path) });

export const dashboardQuery = <T,>() => q<T>(["dashboard"], "/dashboard");
export const planQuery = <T,>(date: string) => q<T>(["plan", date], `/daily-plan${qs({ day: date })}`);
export const RESOURCE_PAGE_SIZE = 25;
export const resourcesQuery = <T,>(f: { q: string; folder: string; kind: string; subject: string; sort: string; page: number }) =>
  q<T>(["resources", f.q, f.folder, f.kind, f.subject, f.sort, f.page],
    `/resources${qs({ q: f.q, folder_id: f.folder, kind: f.kind, subject: f.subject, sort: f.sort, page: f.page, page_size: RESOURCE_PAGE_SIZE })}`);
export const foldersQuery = <T,>() => q<T>(["folders"], "/resources/folders");
export const storageQuery = <T,>() => q<T>(["storage"], "/resources/storage");
export const sessionsQuery = <T,>(subject: string, status: string, page: number) =>
  q<T>(["sessions", subject, status, page], `/practice/sessions${qs({ subject, status, page, page_size: 10 })}`);
export const archiveQuery = <T,>() => q<T>(["pyq-archive"], "/pyq/archive");
export const weakAreasQuery = <T,>(subject: string) => q<T>(["weak-areas", subject], `/weak-areas${qs({ subject })}`);
export const revisionsQuery = <T,>() => q<T>(["revisions"], "/revisions");
export interface AnalyticsFilters { start?: string; end?: string; subject: string; topic: string }
export const analyticsRange = (days: string) => (days === "all" ? undefined : addDays(isoDate(), -Number(days) + 1));
export const analyticsQuery = <T,>(f: AnalyticsFilters) => q<T>(["analytics", f], `/analytics${qs({ ...f })}`);
export interface ActivityFilters { type: string; subject: string; chapter: string; start: string; end: string; page: number }
export const activityQuery = <T,>(f: ActivityFilters) =>
  q<T>(["activity", f.type, f.subject, f.chapter, f.start, f.end, f.page], `/activity${qs({ ...f, page_size: 30 })}`);

const FIRST: Record<string, () => { queryKey: unknown[]; queryFn: () => Promise<unknown> }[]> = {
  "/dashboard": () => [dashboardQuery()],
  "/daily-plan": () => [planQuery(isoDate())],
  "/resources": () => [resourcesQuery({ q: "", folder: "", kind: "", subject: "", sort: "newest", page: 1 }), foldersQuery(), storageQuery()],
  "/practice-generator": () => [sessionsQuery("", "", 1)],
  "/question-bank": () => [archiveQuery()],
  "/weak-areas": () => [weakAreasQuery("")],
  "/revision": () => [revisionsQuery()],
  "/analytics": () => [analyticsQuery({ start: analyticsRange("30"), end: undefined, subject: "", topic: "" })],
  "/activity": () => [activityQuery({ type: "", subject: "", chapter: "", start: "", end: "", page: 1 })],
};

/** Loads a tab's first content if it is missing or old. Never repeats a request that is already running. */
export function prefetchPage(qc: QueryClient, path: string): Promise<unknown> {
  return Promise.all((FIRST[path]?.() ?? []).map((x) => qc.prefetchQuery(x)));
}

/** After the first page has settled, load the other tabs once, one at a time, while the browser is idle. */
export function prefetchAllPages(qc: QueryClient): () => void {
  let stopped = false;
  const paths = Object.keys(FIRST);
  const next = async () => {
    const path = paths.shift();
    if (stopped || !path) return;
    // Content that is already here stays as it is; the page itself refreshes it when opened.
    await Promise.all(FIRST[path]().map((x) => (qc.getQueryState(x.queryKey)?.data === undefined ? qc.prefetchQuery(x) : undefined)));
    if (!stopped) timer = setTimeout(next, 150);
  };
  let timer = setTimeout(next, 1500);
  return () => { stopped = true; clearTimeout(timer); };
}
