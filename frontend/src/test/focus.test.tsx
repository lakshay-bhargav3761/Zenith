import { readFileSync } from "node:fs";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, useLocation, useNavigate, type NavigateFunction } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import App from "@/App";
import { LOGO_PATH } from "@/components/brand";
import { countdownAt } from "@/components/Countdown";
import { activityLevel } from "@/components/ActivityHeatmap";
import { AuthProvider } from "@/lib/auth";
import { ACTIVE_KEY, readDraft, writeDraft } from "@/lib/focusStore";
import { __setReloadedPath } from "@/lib/reload";

const SID = "s1";
const PATH = `/practice-generator/session/${SID}`;

/** A small in-memory server for one session. `down` makes every request fail like a lost connection. */
function server(active: boolean) {
  const state = { active, status: "in_progress", down: false, submitFails: false, submits: 0, exits: 0, exitBody: null as unknown, answers: {} as Record<string, string | null>, marks: {} as Record<string, boolean> };
  const question = (i: number, qtype: string) => ({
    id: `q${i}`, group_id: null, subject: "QA", topic_code: "QA.ALG.QUAD", topic: "Algebra", chapter: "Algebra", subtopic: "Quadratic", difficulty: "easy", qtype,
    stem: `Stem ${i}`, options: qtype === "mcq" ? ["w", "x", "y", "z"] : [], bookmarked: false,
    response: { answer: state.answers[`q${i}`] ?? null, marked_for_review: !!state.marks[`q${i}`], visited: false, time_seconds: 0 },
  });
  const session = () => ({
    id: SID, title: "Algebra set", subject: "QA", topic_codes: [], topics: [], difficulty: "easy", mode: "custom", status: state.status, generator: "t",
    timer_seconds: null, elapsed_seconds: 0, question_count: 3, created_at: "2026-12-01T00:00:00", completed_at: "2026-12-01T00:10:00", parent_session_id: null,
    summary: { correct: 1, incorrect: 0, unattempted: 2, total: 3, accuracy: 1, time_seconds: 5, avg_time_seconds: 5, topics: [], difficulty: {} },
    groups: [], questions: [question(1, "mcq"), question(2, "tita"), question(3, "mcq")],
  });
  const me = () => ({
    user: { id: "u1", email: "a@example.com", full_name: "Asha Rao", email_verified: true, avatar_url: null, created_at: "2026-12-01T00:00:00" },
    profile: { target_exam: "CAT", target_year: 2027, target_percentile: null, preferred_subjects: ["QA"], daily_study_minutes: 120, daily_question_target: 30, study_preferences: {}, onboarding_completed: true, bio: null },
    preferences: { theme: "dark", reduced_motion: false, practice_default_difficulty: "mixed", practice_default_count: 10, practice_timer_enabled: true },
    storage: { used_bytes: 0, quota_bytes: 1 }, active_practice_id: state.active ? SID : null,
  });
  const json = (b: unknown, status = 200) => Promise.resolve(new Response(JSON.stringify(b), { status, headers: { "Content-Type": "application/json" } }));
  vi.stubGlobal("fetch", vi.fn((url: string, init?: RequestInit) => {
    const u = String(url), body = init?.body ? JSON.parse(String(init.body)) : {};
    if (state.down) return Promise.reject(new TypeError("Failed to fetch"));
    if (u.endsWith("/auth/me")) return json(me());
    if (u.endsWith("/response")) {
      const qid = u.split("/").at(-2)!;
      if (body.clear) state.answers[qid] = null;
      else if (body.answer !== undefined) state.answers[qid] = body.answer;
      if (body.marked_for_review !== undefined) state.marks[qid] = body.marked_for_review;
      return json({});
    }
    if (u.endsWith("/start")) { state.active = true; state.status = "in_progress"; return json({}); }
    if (u.endsWith("/exit")) { state.exits++; state.exitBody = body; state.active = false; return json({}); }
    if (u.endsWith("/progress")) return json({});
    if (u.endsWith("/submit")) {
      if (state.submitFails) return json({ detail: "Scoring failed" }, 500);
      state.submits++; state.status = "completed"; state.active = false;
      return json(session());
    }
    if (u.endsWith(`/practice/sessions/${SID}`)) return json(session());
    return new Promise(() => {});
  }));
  return state;
}

let go: NavigateFunction;
function Probe() {
  go = useNavigate();
  return <div data-testid="loc">{useLocation().pathname}</div>;
}
function open(entries: string[]) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={entries} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <AuthProvider><App /><Probe /></AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}
const loc = () => screen.getByTestId("loc").textContent;
const focus = () => screen.findByTestId("focus-mode", undefined, { timeout: 10_000 });
const click = (name: string | RegExp) => act(async () => { fireEvent.click(screen.getByRole("button", { name })); });
const noNav = () => expect(screen.queryByRole("navigation", { name: "Main" })).toBeNull();

beforeAll(() => {
  window.scrollTo = vi.fn() as unknown as typeof window.scrollTo;
  Element.prototype.scrollTo = vi.fn() as unknown as typeof Element.prototype.scrollTo;
});
beforeEach(() => {
  localStorage.clear();
  vi.stubGlobal("IntersectionObserver", class { observe() {} unobserve() {} disconnect() {} }); // used by the landing page
});
afterEach(() => { vi.unstubAllGlobals(); __setReloadedPath(null); });

describe("Focus Mode", { timeout: 30_000 }, () => {
  it("starting a session removes the sidebar and header", async () => {
    const s = server(false);
    s.status = "ready";
    open([PATH]);
    await screen.findByRole("navigation", { name: "Main" });
    fireEvent.click(await screen.findByRole("button", { name: "Start Practice" }, { timeout: 10_000 }));
    await focus();
    noNav();
    expect(document.querySelector("a[href]")).toBeNull(); // no link of any kind
  });

  for (const path of ["/dashboard", "/resources", "/settings", "/practice-generator", "/", "/nowhere"]) {
    it(`opening ${path} directly returns to the active session`, async () => {
      server(true);
      open([path]);
      await focus();
      await waitFor(() => expect(loc()).toBe(PATH));
      noNav();
    });
  }

  it("Back, repeated Back and stale navigation never unmount the session", async () => {
    server(true);
    open(["/dashboard", "/resources", PATH]);
    const node = await focus();
    for (let i = 0; i < 4; i++) {
      await act(async () => { go(-1); });
      await waitFor(() => expect(loc()).toBe(PATH));
    }
    await act(async () => { go("/analytics"); });
    await waitFor(() => expect(loc()).toBe(PATH));
    expect(screen.getByTestId("focus-mode")).toBe(node);
  });

  it("a refresh restores the question, answers and marks, not the Dashboard", async () => {
    const s = server(true);
    s.answers.q1 = "B";
    s.marks.q1 = true;
    writeDraft(SID, { position: 1, elapsed: 75, pending: { q2: { answer: "42", seconds: 9 } } });
    __setReloadedPath(PATH);
    open([PATH]);
    await focus();
    expect(screen.getByLabelText(/Your answer/)).toHaveValue("42"); // typed but never sent before the refresh
    expect(screen.getByRole("timer")).toHaveTextContent("1:15");
    await waitFor(() => expect(s.answers.q2).toBe("42"));
    await click("Question 1, answered, marked for review");
    expect(screen.getByRole("radio", { name: /x/ })).toBeChecked();
    expect(loc()).toBe(PATH);
  });

  it("a failed submit keeps the lock and the answers, then succeeds on retry and opens the results", async () => {
    const s = server(true);
    s.submitFails = true;
    __setReloadedPath(PATH);
    open([PATH]);
    await focus();
    fireEvent.click(screen.getByRole("radio", { name: /y/ }));
    fireEvent.click(screen.getAllByRole("button", { name: /Submit practice/ })[0]);
    const dialog = await screen.findByRole("dialog");
    expect(dialog).toHaveTextContent(/Answered1Unanswered2Marked0/);
    await act(async () => { fireEvent.click([...dialog.querySelectorAll("button")].find((b) => /Submit practice/.test(b.textContent!))!); });
    expect(await screen.findByRole("alert")).toHaveTextContent("Scoring failed");
    expect(screen.getByTestId("focus-mode")).toBeInTheDocument();
    expect(s.answers.q1).toBe("C");
    s.submitFails = false;
    await click(/Try again/);
    expect(await screen.findByText("Solutions", undefined, { timeout: 10_000 })).toBeInTheDocument();
    expect(screen.getByRole("navigation", { name: "Main" })).toBeInTheDocument();
    expect(loc()).toBe(PATH);
    expect(s.submits).toBe(1);
    expect(localStorage.getItem(ACTIVE_KEY)).toBeNull();
  });

  it("answers given while offline are kept on the device and block submitting until they are saved", async () => {
    const s = server(true);
    open([PATH]);
    await focus();
    s.down = true;
    fireEvent.click(screen.getByRole("radio", { name: /w/ }));
    await screen.findByText(/Saved on this device/);
    expect(readDraft(SID)?.pending.q1.answer).toBe("A");
    fireEvent.click(screen.getAllByRole("button", { name: /Submit practice/ })[0]);
    const dialog = await screen.findByRole("dialog");
    await act(async () => { fireEvent.click([...dialog.querySelectorAll("button")].find((b) => /Submit practice/.test(b.textContent!))!); });
    expect(await screen.findByRole("alert")).toHaveTextContent("could not be reached");
    expect(s.submits).toBe(0);
    s.down = false;
    await act(async () => { window.dispatchEvent(new Event("online")); });
    await waitFor(() => expect(s.answers.q1).toBe("A"));
    await waitFor(() => expect(screen.queryByText(/Saved on this device/)).toBeNull());
  });

  it("leaving needs a confirmation, submits nothing and restores navigation", async () => {
    const s = server(true);
    open([PATH]);
    await focus();
    fireEvent.click(screen.getAllByRole("button", { name: "Exit" })[0]);
    await screen.findByText("Leave without submitting?");
    expect(s.exits).toBe(0);
    await click("Leave session");
    await waitFor(() => expect(loc()).toBe("/practice-generator"));
    expect(await screen.findByRole("navigation", { name: "Main" })).toBeInTheDocument();
    expect([s.exits, s.submits]).toEqual([1, 0]);
    expect(s.exitBody).toMatchObject({ position: 0 }); // resumes on the same question
  });
});

describe("dashboard pieces", () => {
  const exam = Date.parse("2027-11-28T08:30:00+05:30");
  it("counts down, then shows exam day, then passed, and never goes negative", () => {
    expect(countdownAt(exam, exam - (3 * 86400 + 4 * 3600 + 5 * 60 + 6) * 1000)).toEqual({ phase: "counting", days: 3, hours: 4, minutes: 5, seconds: 6 });
    expect(countdownAt(exam, exam - 1)).toMatchObject({ days: 0, seconds: 1 });
    expect(countdownAt(exam, exam).phase).toBe("exam-day");
    expect(countdownAt(exam, Date.parse("2027-11-28T23:59:59+05:30")).phase).toBe("exam-day");
    expect(countdownAt(exam, Date.parse("2027-11-29T00:00:00+05:30")).phase).toBe("passed");
  });
  it("shades activity against the student's own target", () => {
    const d = (attempted: number, study_seconds: number, active = true) => activityLevel({ date: "2026-12-01", attempted, study_seconds, active }, 20, 60);
    expect([d(0, 0, false), d(1, 0), d(5, 0), d(0, 1800), d(20, 0)]).toEqual([0, 1, 2, 3, 4]);
  });
  it("the favicon uses the same mark as the app", () => {
    expect(readFileSync("public/favicon.svg", "utf8")).toContain(LOGO_PATH);
  });
});
