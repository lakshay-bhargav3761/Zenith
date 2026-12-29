import { lazy, type ComponentType } from "react";

/**
 * Workspace pages are code-split. Each one can be preloaded, so its code is usually already in the browser
 * before the user clicks: the shell preloads every page when the browser is idle, and nav links preload
 * their page on hover or focus.
 */
type Loader = () => Promise<{ default: ComponentType<any> }>;

function page(loader: Loader) {
  let promise: Promise<{ default: ComponentType<any> }> | null = null;
  const load = () => (promise ??= loader().catch((e) => { promise = null; throw e; }));
  return Object.assign(lazy(load), { preload: load });
}

export const Dashboard = page(() => import("@/pages/app/Dashboard"));
export const DailyPlan = page(() => import("@/pages/app/DailyPlan"));
export const Resources = page(() => import("@/pages/app/Resources"));
export const ResourceDetail = page(() => import("@/pages/app/ResourceDetail"));
export const PracticeGenerator = page(() => import("@/pages/app/PracticeGenerator"));
export const PracticeSession = page(() => import("@/pages/app/PracticeSession"));
export const FocusMode = page(() => import("@/pages/app/FocusMode"));
export const QuestionBank = page(() => import("@/pages/app/QuestionBank"));
export const WeakAreas = page(() => import("@/pages/app/WeakAreas"));
export const Revision = page(() => import("@/pages/app/Revision"));
export const Analytics = page(() => import("@/pages/app/Analytics"));
export const Activity = page(() => import("@/pages/app/Activity"));
export const Settings = page(() => import("@/pages/app/Settings"));
export const Profile = page(() => import("@/pages/app/Profile"));

/** Nav target -> page, for preloading on hover/focus. */
export const PAGE_FOR_PATH: Record<string, { preload: () => Promise<unknown> }> = {
  "/dashboard": Dashboard,
  "/daily-plan": DailyPlan,
  "/resources": Resources,
  "/practice-generator": PracticeGenerator,
  "/question-bank": QuestionBank,
  "/weak-areas": WeakAreas,
  "/revision": Revision,
  "/analytics": Analytics,
  "/activity": Activity,
  "/settings": Settings,
  "/profile": Profile,
};

export function preloadPath(path: string) {
  void PAGE_FOR_PATH[path]?.preload().catch(() => undefined);
}

/** Load every workspace page in the background, one at a time, without competing with the current page. */
export function preloadAllPages() {
  const all = [Dashboard, DailyPlan, Resources, PracticeGenerator, QuestionBank, WeakAreas, Revision, Analytics, Activity,
    Settings, Profile, ResourceDetail, PracticeSession, FocusMode];
  const idle = (cb: () => void) =>
    typeof window.requestIdleCallback === "function" ? window.requestIdleCallback(cb, { timeout: 3000 }) : setTimeout(cb, 1200);
  let i = 0;
  const next = () => {
    if (i >= all.length || typeof window === "undefined") return;
    void all[i++].preload().catch(() => undefined).finally(() => { if (typeof window !== "undefined") idle(next); });
  };
  idle(next);
}
