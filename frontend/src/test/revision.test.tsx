import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";
import Revision from "@/pages/app/Revision";
import { cleanAnswer, QuestionView } from "@/components/QuestionView";
import type { Question } from "@/lib/types";

vi.mock("@/lib/auth", () => ({ useAuth: () => ({ me: { preferences: { revision_default_count: 15 } } }) }));

const rev = {
  id: "r1", title: "x", topic_code: "QA.ARITH.PLD", subject: "QA", chapter: "Arithmetic", subtopic: "Profit & Loss", due_date: "2026-01-02", stage: 0, interval_days: 1,
  status: "pending", origin: "practice", notes: null, overdue_days: 3, completed_at: null, question_count: 20, difficulty: "hard", time_limit_minutes: 45, priority: "high",
  session_id: null, in_progress: false, result: null,
};
const done = { ...rev, id: "r2", status: "completed", completed_at: "2026-01-01T10:00:00", session_id: "s2",
  result: { total: 10, attempted: 9, correct: 8, incorrect: 1, unattempted: 1, accuracy: 0.8889, time_seconds: 300 } };
const tree = { subjects: [{ code: "QA", name: "Quant", chapters: [{ code: "QA.ARITH", name: "Arithmetic", subtopics: [{ code: "QA.ARITH.PERCENT", name: "Percentages" }, { code: "QA.ARITH.PLD", name: "Profit & Loss" }] }] }] };
let sent: { method: string; url: string; body: any }[] = [];
let capacity: object;

beforeEach(() => {
  sent = [];
  capacity = { available: true, types: 7, levels: ["easy", "medium", "hard", "mixed"], reason: null };
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    if (method !== "GET") sent.push({ method, url: url.replace("/api/v1", ""), body: init?.body ? JSON.parse(String(init.body)) : null });
    const body = url.includes("/options") ? capacity : url.includes("/weak-areas") ? { weak: [
      { topic_code: "QA.ARITH.PLD", subject: "QA", chapter: "Arithmetic", subtopic: "Profit & Loss" }, { topic_code: "QA.ALG.LOG", subject: "QA", chapter: "Algebra", subtopic: "Logarithms" }] }
      : url.includes("/start") ? { detail: "Only 3 of the 20 Hard questions you asked for passed Zenith's checks" }
      : url.includes("syllabus") || url.includes("taxonomy") ? tree : url.includes("/from-recommendations") ? [rev]
      : method === "GET" ? { due_today: [], overdue: [rev], upcoming: [], completed: [done], ladder_days: [1] } : rev;
    return new Response(JSON.stringify(body), { status: url.includes("/start") ? 422 : 200, headers: { "content-type": "application/json" } });
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

const show = () => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><Revision /></MemoryRouter></QueryClientProvider>);

describe("Revision Planner", () => {
  it("has both actions in the heading of the first list, in order, on every view", async () => {
    show();
    const heading = await screen.findByRole("heading", { name: /Overdue/ });
    const names = () => within(screen.getByRole("group", { name: "Revision actions" })).getAllByRole("button").map((b) => b.textContent?.trim());
    expect(heading.parentElement).toContainElement(screen.getByRole("group", { name: "Revision actions" }));
    expect(names()).toEqual(["Schedule Weak Topics", "Add Revision"]);
    for (const tab of ["Calendar", "Completed (1)", "Recall History"]) {
      fireEvent.click(screen.getByRole("radio", { name: tab }));
      expect(names()).toHaveLength(2);
    }
  });

  it("shows saved settings and the real result", async () => {
    show();
    expect(await screen.findByText("20 questions · Hard · 45 min limit · High priority")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("radio", { name: "Completed (1)" }));
    expect(screen.getByText(/8 of 10 correct · 1 incorrect · 1 skipped · 89% accuracy/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "View answers" })).toHaveAttribute("href", "/practice-generator/session/s2");
  });

  it("explains on the row why a set could not be made", async () => {
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Start revision: Profit & Loss" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Only 3 of the 20 Hard questions");
  });

  it("reopens the saved settings and sends exactly the chosen number", async () => {
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Edit Profit & Loss revision" }));
    const slider = screen.getByRole("slider", { name: "Number of questions" });
    expect(slider).toHaveValue("20");
    expect([slider.getAttribute("min"), slider.getAttribute("max"), slider.getAttribute("step")]).toEqual(["5", "30", "5"]);
    expect(await screen.findByText(/This topic has 7 different question types/)).toBeInTheDocument();
    fireEvent.change(slider, { target: { value: "25" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(sent).toHaveLength(1));
    expect(sent[0]).toMatchObject({ method: "PATCH", url: "/revisions/r1", body: { question_count: 25, difficulty: "hard", time_limit_minutes: 45, priority: "high", due_date: "2026-01-02" } });
  });

  it("does not schedule a level the topic has no questions for", async () => {
    capacity = { available: false, types: 0, levels: ["easy", "mixed"], reason: "Zenith has no verified Hard questions on X. Choose Easy or Mixed." };
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Edit Profit & Loss revision" }));
    expect(await screen.findByText(/no verified Hard questions/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
  });

  it("schedules only weak topics that are ticked and not already planned", async () => {
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Schedule Weak Topics" }));
    expect(await screen.findByRole("checkbox", { name: /Profit & Loss/ })).toBeDisabled();
    expect(screen.getByRole("slider")).toHaveValue("15"); // the default from Settings
    fireEvent.change(screen.getByLabelText("Difficulty"), { target: { value: "medium" } });
    fireEvent.click(await screen.findByRole("button", { name: "Schedule 1 topic" }));
    await waitFor(() => expect(sent).toHaveLength(1));
    expect(sent[0]).toMatchObject({ url: "/revisions/from-recommendations", body: { topic_codes: ["QA.ALG.LOG"], question_count: 15, difficulty: "medium", priority: "high" } });
  });
});

describe("answer box", () => {
  const q = { id: "q", qtype: "tita", stem: "x", options: [], difficulty: "easy", topic: "t", bookmarked: false } as unknown as Question;
  function Box({ start = "" }) {
    const [a, setA] = useState<string | null>(start);
    return <><QuestionView q={q} number={1} total={1} answer={a} onAnswer={setA} focus /><output data-testid="a">{a}</output></>;
  }
  it.each([["-10", "-10"], ["\u221210", "-10"], ["\u201310", "-10"], ["\u201410", "-10"], ["+10", "+10"], ["-7/2", "-7/2"], ["-2 1/2", "-2 1/2"], ["-10%", "-10%"], ["1,200", "1,200"], ["10a", "10"]])("keeps the sign of %s", (typed, kept) => {
    expect(cleanAnswer(typed)).toBe(kept);
    render(<Box />);
    fireEvent.change(screen.getByRole("textbox"), { target: { value: typed } });
    expect(screen.getByTestId("a")).toHaveTextContent(kept);
  });
  it("changes the sign with one press, for keypads without a minus", () => {
    render(<Box start="10" />);
    const flip = screen.getByRole("button", { name: "Change sign" });
    fireEvent.click(flip);
    expect(screen.getByRole("textbox")).toHaveValue("-10");
    fireEvent.click(flip);
    expect(screen.getByRole("textbox")).toHaveValue("10");
  });
  it("says when only the sign was wrong", () => {
    render(<QuestionView q={{ ...q, sign_slip: true }} number={1} total={1} answer="10" disabled reveal={{ correct: "-10", outcome: "incorrect" }} />);
    expect(screen.getByText("-10")).toBeInTheDocument();
    expect(screen.getByText(/its sign is not/)).toBeInTheDocument();
  });
});
