import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Toaster } from "sonner";
import { Button } from "@/components/ui/button";
import DailyPlan from "@/pages/app/DailyPlan";
import Revision from "@/pages/app/Revision";
import { prefetchPage } from "@/lib/pageData";
import { syncLibrary, syncStudy } from "@/lib/sync";
import { isoDate } from "@/lib/utils";

type Handler = (url: string, init: RequestInit) => [number, unknown] | Promise<[number, unknown]>;
let calls: string[] = [];
function serve(h: Handler) {
  calls = [];
  vi.stubGlobal("fetch", vi.fn(async (url: string, init: RequestInit = {}) => {
    calls.push(`${init.method ?? "GET"} ${String(url).replace("/api/v1", "")}`);
    const [status, body] = await h(String(url).replace("/api/v1", ""), init);
    return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
  }));
}
const client = () => new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 20_000 } } });
function Where() { return <output data-testid="path">{useLocation().pathname}</output>; }
function show(page: React.ReactNode, qc = client()) {
  render(<QueryClientProvider client={qc}><MemoryRouter><Where /><Routes><Route path="*" element={page} /></Routes><Toaster /></MemoryRouter></QueryClientProvider>);
  return qc;
}
beforeEach(() => { calls = []; });
afterEach(() => vi.unstubAllGlobals());

const task = { id: "t1", title: "Read notes", subject: null, topic_code: null, chapter: null, subtopic: null, planned_minutes: 40, question_target: 0, priority: "medium", due_date: isoDate(), notes: null, status: "pending", origin: "manual", recommendation_reason: null };
const plan = (tasks: object[]) => ({ date: isoDate(), tasks, progress: { total: tasks.length, completed: 0, percent: 0, planned_minutes: 40, completed_minutes: 0 }, targets: { daily_minutes: 120, daily_questions: 30 } });

describe("daily plan", () => {
  it("ticks at once, and unticks with a message when saving fails", async () => {
    let answer: (v: [number, unknown]) => void = () => undefined;
    serve((_u, i) => (i.method === "PATCH" ? new Promise((r) => { answer = r; }) : [200, plan([task])]));
    show(<DailyPlan />);
    fireEvent.click(await screen.findByLabelText('Mark "Read notes" complete'));
    expect(await screen.findByLabelText('Mark "Read notes" as not done')).toBeInTheDocument();
    expect(screen.getByText("100%")).toBeInTheDocument();
    await waitFor(() => expect(calls.some((c) => c.startsWith("PATCH"))).toBe(true));
    answer([500, { detail: "Could not save" }]);
    expect(await screen.findByText("Could not save")).toBeInTheDocument();
    expect(await screen.findByLabelText('Mark "Read notes" complete')).toBeInTheDocument();
  });

  it("deletes only after confirmation", async () => {
    let tasks: object[] = [task];
    serve((_u, i) => { if (i.method === "DELETE") { tasks = []; return [200, { ok: true }]; } return [200, plan(tasks)]; });
    show(<DailyPlan />);
    fireEvent.click(await screen.findByLabelText("Delete Read notes"));
    const dialog = await screen.findByRole("dialog");
    expect(calls.some((c) => c.startsWith("DELETE"))).toBe(false);
    fireEvent.click(within(dialog).getByRole("button", { name: "Delete task" }));
    expect(await screen.findByText("Nothing planned for this day")).toBeInTheDocument();
    expect(calls.filter((c) => c.startsWith("DELETE"))).toEqual(["DELETE /daily-plan/tasks/t1"]);
  });

  it("says the plan could not be loaded instead of showing an empty day", async () => {
    serve(() => [500, { detail: "Server problem" }]);
    show(<DailyPlan />);
    expect(await screen.findByText("Your plan could not be loaded")).toBeInTheDocument();
    expect(screen.queryByText("Nothing planned for this day")).toBeNull();
    serve(() => [200, plan([task])]);
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Read notes")).toBeInTheDocument();
  });
});

describe("revision", () => {
  const rev = { id: "r1", title: "x", topic_code: "QA.ARITH.PLD", subject: "QA", chapter: "Arithmetic", subtopic: "Profit & Loss", due_date: isoDate(), stage: 0, interval_days: 1, status: "pending", origin: "practice", notes: null, overdue_days: 0, completed_at: null, question_count: 10, difficulty: "mixed", time_limit_minutes: null, priority: "medium", session_id: null, in_progress: false, result: null };
  it("Start Revision opens the practice set the server made for it", async () => {
    serve((u) => (u.endsWith("/start") ? [201, { id: "s9", questions: [] }] : [200, { due_today: [rev], overdue: [], upcoming: [], completed: [], ladder_days: [1] }]));
    show(<Revision />);
    fireEvent.click(await screen.findByRole("button", { name: "Start revision: Profit & Loss" }));
    await waitFor(() => expect(screen.getByTestId("path")).toHaveTextContent("/practice-generator/session/s9"));
    expect(calls.filter((c) => c.startsWith("POST"))).toEqual(["POST /practice/revisions/r1/start"]);
  });
});

describe("buttons that save", () => {
  it("act once on a burst of clicks", () => {
    const save = vi.fn(), next = vi.fn();
    render(<><Button loading={false} onClick={save}>Save</Button><Button onClick={next}>Next</Button></>);
    for (let i = 0; i < 3; i++) { fireEvent.click(screen.getByText("Save")); fireEvent.click(screen.getByText("Next")); }
    expect(save).toHaveBeenCalledTimes(1);
    expect(next).toHaveBeenCalledTimes(3); // ordinary buttons keep up with quick clicking
  });
});

describe("shared data", () => {
  it("opens a prepared tab without asking again", async () => {
    serve(() => [200, plan([task])]);
    const qc = client();
    await prefetchPage(qc, "/daily-plan");
    show(<DailyPlan />, qc);
    expect(screen.getByText("Read notes")).toBeInTheDocument(); // no placeholder first
    expect(calls).toHaveLength(1);
  });

  it("marks every page that shows the changed records as out of date", async () => {
    const qc = client();
    const keys = ["dashboard", "analytics", "weak-areas", "revisions", "activity", "plan", "resources", "storage", "me"];
    const stale = () => keys.filter((k) => qc.getQueryState([k])?.isInvalidated);
    keys.forEach((k) => qc.setQueryData([k], 1));
    await syncStudy(qc);
    expect(stale()).toEqual(["dashboard", "analytics", "weak-areas", "revisions", "activity", "plan"]);
    keys.forEach((k) => qc.setQueryData([k], 2));
    await syncLibrary(qc);
    expect(stale()).toEqual(["dashboard", "activity", "resources", "storage"]);
  });
});
