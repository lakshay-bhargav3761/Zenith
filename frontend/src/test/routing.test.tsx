import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import App from "@/App";
import { PageBoundary } from "@/components/PageBoundary";
import { AuthProvider, homeFor, useAuth } from "@/lib/auth";
import type { Me } from "@/lib/types";

function LocationProbe() {
  const loc = useLocation();
  return <div data-testid="loc">{loc.pathname + loc.search}</div>;
}

function renderAt(path: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]}>
        <AuthProvider>
          <App />
          <LocationProbe />
        </AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("route protection", () => {
  it("sends signed-out visitors to login and keeps where they were going", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ detail: "Not signed in" }), {
      status: 401, headers: { "Content-Type": "application/json" },
    })));
    renderAt("/revision?tab=calendar");
    expect(await screen.findByText("Welcome back")).toBeInTheDocument();
    expect(screen.getByTestId("loc").textContent).toBe("/login?next=%2Frevision%3Ftab%3Dcalendar");
  });

  it("waits instead of showing the login page when the server cannot be reached", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("", { status: 502 })));
    renderAt("/revision");
    expect(await screen.findByText(/can't be reached right now/)).toBeInTheDocument();
    expect(screen.getByTestId("loc").textContent).toBe("/revision");
  });

  it("keeps a crash inside the page and recovers on the next one", () => {
    const quiet = vi.spyOn(console, "error").mockImplementation(() => undefined);
    const Boom = (): JSX.Element => { throw new Error("x"); };
    const { rerender } = render(<PageBoundary resetKey="/a"><Boom /></PageBoundary>);
    expect(screen.getByText("This page could not be loaded")).toBeInTheDocument();
    rerender(<PageBoundary resetKey="/b"><p>Next page</p></PageBoundary>);
    expect(screen.getByText("Next page")).toBeInTheDocument();
    quiet.mockRestore();
  });

  it("sign-out takes effect at once and removes the account's data; a failed sign-out changes nothing", async () => {
    let fail = true;
    const me = { user: { id: "u1", email_verified: true }, profile: { onboarding_completed: true }, preferences: { theme: "dark", reduced_motion: false } };
    vi.stubGlobal("fetch", vi.fn(async (u: string) => (String(u).endsWith("/logout") && fail
      ? new Response(JSON.stringify({ detail: "Server problem" }), { status: 500, headers: { "Content-Type": "application/json" } })
      : new Response(JSON.stringify(String(u).endsWith("/me") ? me : { ok: true }), { status: 200, headers: { "Content-Type": "application/json" } }))));
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    qc.setQueryData(["dashboard"], { secret: 1 });
    let out: () => Promise<void> = async () => undefined;
    const Who = () => { const a = useAuth(); out = a.logout; return <p>{a.me ? "in" : a.loading ? "wait" : a.signedOut ? "out" : "expired"}</p>; };
    render(<QueryClientProvider client={qc}><AuthProvider><Who /></AuthProvider></QueryClientProvider>);
    await screen.findByText("in");
    await expect(out()).rejects.toThrow("Server problem");
    expect(screen.getByText("in")).toBeInTheDocument();
    fail = false;
    await out();
    expect(await screen.findByText("out")).toBeInTheDocument();
    expect(qc.getQueryData(["dashboard"])).toBeUndefined();
  });

  it("routes signed-in users by verification and onboarding state", () => {
    const me = (verified: boolean, onboarded: boolean) =>
      ({ user: { email_verified: verified }, profile: { onboarding_completed: onboarded } }) as unknown as Me;
    expect(homeFor(null)).toBe("/login");
    expect(homeFor(me(false, false))).toBe("/verify-email");
    expect(homeFor(me(true, false))).toBe("/onboarding");
    expect(homeFor(me(true, true))).toBe("/dashboard");
  });
});
