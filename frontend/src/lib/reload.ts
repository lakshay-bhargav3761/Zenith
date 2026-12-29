/**
 * "Refresh inside the workspace returns to the Dashboard."
 *
 * The browser reports how the current document was loaded (Navigation Timing: "navigate" | "reload" |
 * "back_forward" | "prerender"). That value describes the document load only, so it stays "reload" for the whole
 * life of the page. To act on it exactly once, we remember the path that was reloaded and let the route guard
 * consume it after the session check. Ordinary in-app navigation never reloads the document, so it is unaffected.
 */
function wasReloaded(): boolean {
  try {
    const nav = performance.getEntriesByType("navigation")[0] as PerformanceNavigationTiming | undefined;
    if (nav) return nav.type === "reload";
    return (performance as any).navigation?.type === 1; // legacy API (TYPE_RELOAD)
  } catch {
    return false;
  }
}

let pendingPath: string | null = typeof window !== "undefined" && wasReloaded() ? window.location.pathname : null;

/** True while the page reloaded at `pathname` has not been handled yet. Pure: safe to call during render. */
export function isUnhandledReload(pathname: string): boolean {
  return pendingPath !== null && pendingPath === pathname;
}

/** Mark the reload as handled (call once the session check finished, whatever the outcome). */
export function markReloadHandled(): void {
  pendingPath = null;
}

/** Testing hook. */
export function __setReloadedPath(path: string | null): void {
  pendingPath = path;
}
