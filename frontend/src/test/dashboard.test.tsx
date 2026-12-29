import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Toaster } from "sonner";
import Dashboard from "@/pages/app/Dashboard";
import { ACCOUNT, NAV } from "@/components/AppShell";
import { snakeRoute, StreakSnake } from "@/components/StreakSnake";
import { addDays, isoDate } from "@/lib/utils";

const TOAST = "30-Day Study Streak Unlocked!";
const days = Array.from({ length: 182 }, (_, i) => ({ date: addDays("2026-06-22", i), attempted: 0, study_seconds: 0, active: false }));
const payload = (over: object = {}) => ({
  user: { first_name: "Asha" }, today: isoDate(),
  exam: { name: "CAT", year: 2027, at: "2027-11-28T08:30:00+05:30", is_official: false, server_now: new Date().toISOString() },
  targets: { daily_minutes: 120, daily_questions: 30, target_percentile: null },
  tasks: { total: 0, completed: 0, pending: 0, percent: 0, planned_minutes: 0, completed_minutes: 0, items: [] },
  today_questions: 0, totals: { attempted: 2, correct: 1, incorrect: 1, unattempted: 0, accuracy: 0.5, study_seconds: 60, total: 2 },
  streak: 0, longest_streak: 30, streak_reward: { unlocked: false, announce: false }, subjects: [], weakest: [],
  syllabus: { total: 90, started: 9, coverage: 0.1, mastered: 1, practised: 2, needs_revision: 3 },
  readiness: { enough_data: false, score: null, level: null, needed: { answers: 18, topics: 1 } },
  revisions: { due_today: [], overdue: [], upcoming: [], overdue_count: 0 }, activity: days, ...over,
});

function show(over: object = {}, claim = true) {
  const claims = { n: 0 };
  vi.stubGlobal("fetch", vi.fn((url: string) => {
    const seen = String(url).endsWith("/seen");
    if (seen) claims.n++;
    return Promise.resolve(new Response(JSON.stringify(seen ? { show: claim } : payload(over)), { status: 200, headers: { "Content-Type": "application/json" } }));
  }));
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><Dashboard /><Toaster /></MemoryRouter></QueryClientProvider>);
  return claims;
}
afterEach(() => { vi.unstubAllGlobals(); document.documentElement.classList.remove("reduce-motion"); });

describe("navigation", () => {
  it("has eight main tabs and keeps account pages out of them", () => {
    const main = NAV.flatMap((g) => g.items.map((i) => i.label as string));
    expect(main).toEqual(["Dashboard", "My Daily Plan", "My Resources", "AI Practice Generator", "Question Bank", "My Weak Areas", "Revision Planner", "Analytics & Reports"]);
    expect(ACCOUNT.map((a) => a.label)).toEqual(["Activity History", "Settings", "Profile"]);
  });
});

describe("dashboard", () => {
  it("shows the kept sections, offers a plan when empty, and hides a percentage based on two answers", async () => {
    show();
    expect(await screen.findByText("Daily activity")).toBeInTheDocument();
    for (const t of ["Questions attempted", "Overall accuracy", "Total study time", "Today's plan", "Upcoming revisions", "Weakest topics", "Syllabus coverage", "Topics mastered", "Preparation readiness"]) expect(screen.getByText(t)).toBeInTheDocument();
    expect(screen.queryByText(/percentile prediction|Processing|Recent previous-year/i)).toBeNull();
    expect(screen.queryByText("50%")).toBeNull();
    expect(screen.getByText("9 of 90 topics started")).toBeInTheDocument();
    expect(screen.getByText("Not enough data")).toBeInTheDocument();
    expect(screen.getByText("Needs 18 more answers and 1 more topic")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Add task/ })).toHaveAttribute("href", "/daily-plan?new=task");
    expect(screen.getByRole("link", { name: /Generate plan/ })).toHaveAttribute("href", "/daily-plan?new=plan");
    expect(screen.queryAllByTestId("streak-snake")).toHaveLength(0);
  });

  it("keeps the snake after the current streak ends, without blocking the heatmap", async () => {
    show({ streak: 0, streak_reward: { unlocked: true, announce: false } });
    const snakes = await screen.findAllByTestId("streak-snake");
    expect(snakes.length).toBeGreaterThan(0);
    for (const s of snakes) expect(s.getAttribute("class")).toContain("pointer-events-none");
    expect(screen.queryByText(TOAST)).toBeNull();
    const chart = screen.getByRole("img", { name: /Study activity/ });
    fireEvent.click(chart.querySelector('[data-day="100"]')!);
    expect(within(chart).getByRole("tooltip")).toHaveTextContent("No study activity");
  });

  it("announces the reward once, and only when the server grants the claim", async () => {
    const claims = show({ streak_reward: { unlocked: true, announce: true } });
    expect(await screen.findByText(TOAST)).toBeInTheDocument();
    expect(screen.getAllByText(TOAST)).toHaveLength(1);
    await waitFor(() => expect(claims.n).toBe(1));
  });
});

describe("streak snake", () => {
  it("follows a closed route that stays inside the grid and never jumps", () => {
    for (const weeks of [16, 26]) {
      const r = snakeRoute(weeks);
      let cells = 0;
      r.forEach(([x, y], i) => {
        const [nx, ny] = r[(i + 1) % r.length];
        expect(x === nx || y === ny).toBe(true);
        expect(x >= 0 && x < weeks && y >= 0 && y < 7).toBe(true);
        cells += Math.abs(nx - x) + Math.abs(ny - y);
      });
      expect(cells).toBe(weeks * 7);
    }
  });

  it("stands still when reduced motion is on", () => {
    const { container, unmount } = render(<StreakSnake weeks={26} />);
    expect(container.querySelector("svg")).toHaveAttribute("data-motion", "moving");
    unmount();
    document.documentElement.classList.add("reduce-motion");
    const still = render(<StreakSnake weeks={26} />).container;
    expect(still.querySelector("svg")).toHaveAttribute("data-motion", "still");
    expect(still.querySelector("animate, animateMotion")).toBeNull();
  });
});
