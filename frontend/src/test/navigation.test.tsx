import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import App from "@/App";
import { AuthProvider } from "@/lib/auth";
import { __setReloadedPath, isUnhandledReload } from "@/lib/reload";

const ME = {
  user: { id: "u1", email: "a@example.com", full_name: "Asha Rao", email_verified: true, avatar_url: null, created_at: "2026-12-01T00:00:00" },
  profile: { target_exam: "CAT", target_year: 2027, target_percentile: null, preferred_subjects: ["QA"], daily_study_minutes: 120,
    daily_question_target: 30, study_preferences: {}, onboarding_completed: true, bio: null },
  preferences: { theme: "dark", reduced_motion: false, practice_default_difficulty: "medium", practice_default_count: 10,
    practice_timer_enabled: true, revision_reminders: true, reminder_time: "07:00", email_notifications: true,
    processing_notifications: true, allow_llm_resource_context: true },
  storage: { used_bytes: 0, quota_bytes: 1 },
};

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

/** Signed in (or not); every other API call stays pending so pages remain in their loading state. */
function stubApi(signedIn: boolean) {
  const calls: string[] = [];
  vi.stubGlobal("fetch", vi.fn((url: string) => {
    calls.push(String(url));
    if (String(url).endsWith("/auth/me")) return Promise.resolve(signedIn ? json(ME) : json({ detail: "Not signed in" }, 401));
    return new Promise(() => {});
  }));
  return calls;
}

function Probe() {
  const loc = useLocation();
  return <div data-testid="loc">{loc.pathname + loc.search}</div>;
}

function renderAt(path: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <AuthProvider>
          <App />
          <Probe />
        </AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const loc = () => screen.getByTestId("loc").textContent;

beforeAll(() => {
  window.scrollTo = vi.fn() as unknown as typeof window.scrollTo;
});
afterEach(() => {
  vi.unstubAllGlobals();
  __setReloadedPath(null);
});

describe("refresh inside the workspace", () => {
  for (const path of ["/resources", "/question-bank", "/analytics", "/settings", "/practice-generator/session/abc"]) {
    it(`a reload on ${path} restores the session and lands on the Dashboard`, async () => {
      const calls = stubApi(true);
      __setReloadedPath(path.split("?")[0]);
      renderAt(path);
      await waitFor(() => expect(loc()).toBe("/dashboard"));
      expect(calls.filter((c) => c.endsWith("/auth/me"))).toHaveLength(1); // session restored once, not logged out
      expect(isUnhandledReload(path)).toBe(false);
    });
  }

  it("an expired session on reload goes through login, and the reload is not applied afterwards", async () => {
    stubApi(false);
    __setReloadedPath("/resources");
    renderAt("/resources");
    await waitFor(() => expect(loc()).toBe("/login?next=%2Fresources"));
    expect(isUnhandledReload("/resources")).toBe(false);
  });

  it("opening a page without a reload keeps the page", async () => {
    stubApi(true);
    renderAt("/question-bank");
    await waitFor(() => expect(screen.getByRole("navigation", { name: "Main" })).toBeInTheDocument());
    expect(loc()).toBe("/question-bank");
  });

  it("after the reload redirect, clicking a tab opens that tab", async () => {
    stubApi(true);
    __setReloadedPath("/resources");
    renderAt("/resources");
    await waitFor(() => expect(loc()).toBe("/dashboard"));
    await act(async () => fireEvent.click(await screen.findByRole("link", { name: "My Resources" })));
    await waitFor(() => expect(loc()).toBe("/resources"));
  });
});

describe("tab navigation", () => {
  it("keeps the sidebar mounted while switching to pages that are not loaded yet", { timeout: 30_000 }, async () => {
    stubApi(true);
    renderAt("/dashboard");
    const sidebar = await screen.findByRole("navigation", { name: "Main" });
    for (const name of ["My Resources", "Question Bank", "Analytics & Reports", "Revision Planner", "My Weak Areas", "My Daily Plan"]) {
      await act(async () => fireEvent.click(screen.getByRole("link", { name })));
      // Same DOM node: the layout was never replaced by a full-page fallback or remounted.
      expect(screen.getByRole("navigation", { name: "Main" })).toBe(sidebar);
    }
    await waitFor(() => expect(loc()).toBe("/daily-plan"), { timeout: 15_000 });
    expect(screen.getByRole("navigation", { name: "Main" })).toBe(sidebar);
  });
});
