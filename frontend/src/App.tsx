import { Suspense, useEffect, useRef, type ReactNode } from "react";
import { Navigate, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { homeFor, useAuth } from "./lib/auth";
import { isUnhandledReload, markReloadHandled } from "./lib/reload";
import { useLeaveFocus } from "./lib/focus";
import { activeMarker, takeExit } from "./lib/focusStore";
import { LoadingScreen } from "./components/brand";
import AppShell from "./components/AppShell";
import Landing from "./pages/public/Landing";
import { Login, Signup, ForgotPassword, ResetPassword } from "./pages/public/Auth";
import VerifyEmail from "./pages/public/VerifyEmail";
import { Privacy, Terms } from "./pages/public/Legal";
import Onboarding from "./pages/public/Onboarding";
import NotFound from "./pages/NotFound";

import {
  Activity, Analytics, DailyPlan, Dashboard, FocusMode, PracticeGenerator, PracticeSession, Profile, QuestionBank, ResourceDetail, Resources,
  Revision, Settings, WeakAreas,
} from "./lib/pages";

/**
 * Focus Mode lock. While a practice session is active this replaces every route, so no other page, sidebar or header
 * exists to navigate to. The session stays mounted whatever the address bar says: Back, Forward, a typed URL or a stale
 * link only changes the URL, which is then put back. The lock comes from the server (`me.active_practice_id`), so it
 * survives a refresh and is lifted only by a successful submit or a confirmed exit.
 */
function FocusGate({ id }: { id: string }) {
  const loc = useLocation();
  const nav = useNavigate();
  const leave = useLeaveFocus();
  const path = `/practice-generator/session/${id}`;
  const settled = useRef(false); // the address has been on the session at least once
  const handled = useRef<string | null>(null);
  useEffect(() => {
    markReloadHandled(); // a refresh here restores the session instead of going to the Dashboard
    void PracticeSession.preload(); // the results page opens straight after submitting
    void PracticeGenerator.preload();
  }, []);
  useEffect(() => {
    if (loc.pathname === path) {
      settled.current = true;
      handled.current = null;
      return;
    }
    if (handled.current === loc.key) return;
    handled.current = loc.key;
    if (takeExit(id)) { void leave(id); return; }
    // On Back/Forward a new entry is pushed, so repeated Back presses cannot walk out of the app.
    nav(path, { replace: !settled.current });
    toast.info("Your practice session is still active. Submit it to open the rest of Zenith.", { id: "focus-lock", position: "top-center" });
  }, [loc, path, nav, id, leave]);
  return <Suspense fallback={<LoadingScreen />}><FocusMode key={id} id={id} /></Suspense>;
}

/** Protected application routes: authenticated, verified and onboarded. Preserves the intended destination.
 *  A browser refresh on any workspace page returns to the Dashboard once the session has been restored. */
function RequireApp({ children }: { children: ReactNode }) {
  const { me, loading, unreachable, signedOut } = useAuth();
  const loc = useLocation();
  // The reload is handled once the session check is done, whatever its result, so it can never affect a later
  // visit to the same page (e.g. coming back to it after logging in, or clicking its tab).
  useEffect(() => {
    if (!loading && !unreachable) markReloadHandled();
  }, [loading, unreachable]);
  if (loading) return <LoadingScreen />;
  // Not the login page: the student may well be signed in, and nothing they type there could work.
  if (!me && unreachable) return <LoadingScreen message="Zenith can't be reached right now. This page opens by itself as soon as the connection is back." />;
  if (!me) return <Navigate to={signedOut ? "/" : `/login?next=${encodeURIComponent(loc.pathname + loc.search)}`} replace />;
  const home = homeFor(me);
  if (home !== "/dashboard") return <Navigate to={home} replace />;
  if (isUnhandledReload(loc.pathname) && loc.pathname !== "/dashboard") return <Navigate to="/dashboard" replace />;
  return <>{children}</>;
}

function RequireStage({ stage, children }: { stage: "onboarding"; children: ReactNode }) {
  const { me, loading } = useAuth();
  if (loading) return <LoadingScreen />;
  if (!me) return <Navigate to="/login" replace />;
  const home = homeFor(me);
  if (stage === "onboarding" && home !== "/onboarding") return <Navigate to={home} replace />;
  return <>{children}</>;
}

/** Pages opened from an email link keep working while a session is active. */
const UNLOCKED = ["/reset-password", "/verify-email"];

export default function App() {
  const { me, loading, unreachable } = useAuth();
  const { pathname } = useLocation();
  if (!me && activeMarker() && (loading || unreachable)) {
    return <LoadingScreen message={unreachable ? "Zenith can't be reached right now. Your practice session is saved on this device and opens again as soon as the connection is back." : undefined} />;
  }
  if (me?.active_practice_id && homeFor(me) === "/dashboard" && !UNLOCKED.includes(pathname)) return <FocusGate id={me.active_practice_id} />;
  return (
    <Suspense fallback={<LoadingScreen />}>
      <Routes>
        <Route path="/" element={<Landing />} />
        <Route path="/login" element={<Login />} />
        <Route path="/signup" element={<Signup />} />
        <Route path="/forgot-password" element={<ForgotPassword />} />
        <Route path="/reset-password" element={<ResetPassword />} />
        <Route path="/verify-email" element={<VerifyEmail />} />
        <Route path="/privacy" element={<Privacy />} />
        <Route path="/terms" element={<Terms />} />
        <Route path="/onboarding" element={<RequireStage stage="onboarding"><Onboarding /></RequireStage>} />
        <Route element={<RequireApp><AppShell /></RequireApp>}>
          <Route path="/dashboard" element={<Dashboard />} />
          <Route path="/daily-plan" element={<DailyPlan />} />
          <Route path="/resources" element={<Resources />} />
          <Route path="/resources/:id" element={<ResourceDetail />} />
          <Route path="/practice-generator" element={<PracticeGenerator />} />
          <Route path="/practice-generator/session/:id" element={<PracticeSession />} />
          <Route path="/question-bank" element={<QuestionBank />} />
          <Route path="/weak-areas" element={<WeakAreas />} />
          <Route path="/weak-areas/:topic" element={<WeakAreas />} />
          <Route path="/revision" element={<Revision />} />
          <Route path="/analytics" element={<Analytics />} />
          <Route path="/activity" element={<Activity />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="/profile" element={<Profile />} />
        </Route>
        <Route path="*" element={<NotFound />} />
      </Routes>
    </Suspense>
  );
}
