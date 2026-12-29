import { toast } from "sonner";
import { Suspense, useEffect, useLayoutEffect, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { NavLink, Outlet, useLocation, useNavigate, useNavigationType } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import * as Dropdown from "@radix-ui/react-dropdown-menu";
import {
  Activity, BarChart3, BookMarked, CalendarCheck, ChevronsLeft, ChevronsRight, ChevronsUpDown, FolderOpen, LayoutDashboard, LogOut, Menu,
  RotateCcw, Settings, Sparkles, Target, User, X,
} from "lucide-react";
import { useAuth } from "@/lib/auth";
import { prefetchAllPages, prefetchPage } from "@/lib/pageData";
import { preloadAllPages, preloadPath } from "@/lib/pages";
import { PageBoundary } from "./PageBoundary";
import { ProcessingNotices } from "./ProcessingNotices";
import { Skeleton } from "./ui/misc";
import { cn } from "@/lib/utils";
import { Logo, LogoMark } from "./brand";

export const NAV = [
  { group: "Overview", items: [
    { to: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
    { to: "/daily-plan", label: "My Daily Plan", icon: CalendarCheck },
  ] },
  { group: "Learning", items: [
    { to: "/resources", label: "My Resources", icon: FolderOpen },
    { to: "/practice-generator", label: "AI Practice Generator", icon: Sparkles },
    { to: "/question-bank", label: "Question Bank", icon: BookMarked },
  ] },
  { group: "Performance", items: [
    { to: "/weak-areas", label: "My Weak Areas", icon: Target },
    { to: "/revision", label: "Revision Planner", icon: RotateCcw },
    { to: "/analytics", label: "Analytics & Reports", icon: BarChart3 },
  ] },
] as const;

/** Reached from the account menu at the bottom of the sidebar. */
export const ACCOUNT = [
  { to: "/activity", label: "Activity History", icon: Activity },
  { to: "/settings", label: "Settings", icon: Settings },
  { to: "/profile", label: "Profile", icon: User },
] as const;

function Avatar({ size = 32 }: { size?: number }) {
  const { me } = useAuth();
  const initials = (me?.user.full_name ?? "?").split(" ").map((p) => p[0]).slice(0, 2).join("").toUpperCase();
  return me?.user.avatar_url ? (
    <img src={me.user.avatar_url} alt="" className="rounded-full border border-line-strong object-cover" style={{ width: size, height: size }} />
  ) : (
    <span className="grid place-items-center rounded-full border border-line-strong bg-surface-2 text-[11px] font-semibold text-gold" style={{ width: size, height: size }} aria-hidden>
      {initials}
    </span>
  );
}

function NavList({ collapsed, onNavigate }: { collapsed?: boolean; onNavigate?: () => void }) {
  const warm = useWarm();
  return (
    <nav aria-label="Main" className="flex flex-col gap-5">
      {NAV.map((g) => (
        <div key={g.group}>
          {!collapsed && <p className="eyebrow mb-1.5 px-3 !text-[10px]">{g.group}</p>}
          {collapsed && <div className="hairline mx-2 mb-2" />}
          <ul className="flex flex-col gap-0.5">
            {g.items.map(({ to, label, icon: Icon }) => (
              <li key={to}>
                <NavLink to={to} onClick={onNavigate} title={collapsed ? label : undefined}
                  onMouseEnter={() => warm(to)} onFocus={() => warm(to)} onTouchStart={() => warm(to)}
                  className={({ isActive }) => cn(
                    "group relative flex items-center gap-3 rounded-xl px-3 py-2 text-[13.5px] font-medium transition-colors",
                    collapsed && "justify-center px-0",
                    isActive ? "bg-surface-2 text-fg" : "text-fg-2 hover:bg-surface-2/60 hover:text-fg",
                  )}>
                  {({ isActive }) => (
                    <>
                      {isActive && <span className="absolute inset-y-2 left-0 w-0.5 rounded-full bg-gold" aria-hidden />}
                      <Icon className={cn("size-[18px] shrink-0", isActive ? "text-gold" : "text-fg-3 group-hover:text-fg-2")} aria-hidden />
                      {!collapsed && <span className="truncate">{label}</span>}
                      {collapsed && <span className="sr-only">{label}</span>}
                    </>
                  )}
                </NavLink>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </nav>
  );
}

/** Gets a tab's code and data ready before the click, so it opens in one step. */
function useWarm() {
  const qc = useQueryClient();
  return (to: string) => { preloadPath(to); void prefetchPage(qc, to); };
}

function UserMenu({ compact, onNavigate }: { compact?: boolean; onNavigate?: () => void }) {
  const { pathname } = useLocation();
  const warm = useWarm();
  const { me, logout } = useAuth();
  const nav = useNavigate();
  return (
    <Dropdown.Root>
      <Dropdown.Trigger className={cn("flex w-full items-center gap-3 rounded-xl p-2 text-left hover:bg-surface-2", compact && "justify-center")} aria-label="Account menu">
        <Avatar />
        {!compact && (
          <span className="min-w-0 flex-1">
            <span className="block truncate text-[13px] font-semibold text-fg">{me?.user.full_name}</span>
            <span className="block truncate text-[11px] text-fg-3">{me?.user.email}</span>
          </span>
        )}
        {!compact && <ChevronsUpDown className="size-4 shrink-0 text-fg-3" aria-hidden />}
      </Dropdown.Trigger>
      <Dropdown.Portal>
        <Dropdown.Content side="top" align="start" sideOffset={8} className="z-50 min-w-52 rounded-xl border border-line-strong bg-surface p-1.5 shadow-xl">
          {ACCOUNT.map(({ to, label, icon: Icon }) => (
            <Dropdown.Item key={to} onSelect={() => { onNavigate?.(); nav(to); }} onPointerEnter={() => warm(to)} aria-current={pathname.startsWith(to) ? "page" : undefined}
              className="flex cursor-pointer items-center gap-2 rounded-lg px-3 py-2 text-sm text-fg outline-none aria-[current=page]:font-semibold data-[highlighted]:bg-surface-2">
              <Icon className="size-4 text-fg-3" /> {label}
            </Dropdown.Item>
          ))}
          <Dropdown.Separator className="my-1 h-px bg-line" />
          <Dropdown.Item onSelect={() => logout().then(() => nav("/", { replace: true }), (e: Error) => toast.error(`You are still signed in. ${e.message}`))}
            className="flex cursor-pointer items-center gap-2 rounded-lg px-3 py-2 text-sm text-danger outline-none data-[highlighted]:bg-surface-2"><LogOut className="size-4" /> Sign Out</Dropdown.Item>
        </Dropdown.Content>
      </Dropdown.Portal>
    </Dropdown.Root>
  );
}

export default function AppShell() {
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem("zenith-sidebar") === "collapsed");
  const [drawer, setDrawer] = useState(false);
  const loc = useLocation();
  const navType = useNavigationType();
  useEffect(() => localStorage.setItem("zenith-sidebar", collapsed ? "collapsed" : "open"), [collapsed]);
  const qc = useQueryClient();
  useEffect(() => preloadAllPages(), []);
  useEffect(() => prefetchAllPages(qc), [qc]);
  // Opening a page starts at the top; Back/Forward (POP) keeps the browser's own scroll restoration.
  // Before paint: afterwards, the new page would be drawn at the old scroll position for a moment and then jump.
  useLayoutEffect(() => {
    if (navType !== "POP") window.scrollTo({ top: 0 });
  }, [loc.pathname, navType]);
  useEffect(() => setDrawer(false), [loc.pathname]);
  useEffect(() => {
    if (!drawer) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setDrawer(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [drawer]);
  const current = ([...NAV.flatMap((g) => [...g.items]), ...ACCOUNT] as { to: string; label: string }[]).find((i) => loc.pathname.startsWith(i.to));

  return (
    <div className="min-h-screen bg-bg">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-[60] focus:rounded-lg focus:bg-gold focus:px-3 focus:py-2 focus:text-black">Skip to content</a>
      <ProcessingNotices />
      {/* Desktop sidebar */}
      <aside className={cn("fixed inset-y-0 left-0 z-30 hidden flex-col border-r border-line bg-bg-2 transition-[width] duration-300 lg:flex", collapsed ? "w-[76px]" : "w-[264px]")}>
        <div className={cn("flex h-16 items-center px-5", collapsed && "justify-center px-0")}>
          {collapsed ? <LogoMark /> : <Logo to="/dashboard" />}
        </div>
        <div className="flex-1 overflow-y-auto px-3 py-3 scrollbar-thin"><NavList collapsed={collapsed} /></div>
        <div className="border-t border-line p-3">
          <UserMenu compact={collapsed} />
          <button onClick={() => setCollapsed((c) => !c)} className="mt-1 flex w-full items-center justify-center gap-2 rounded-lg py-1.5 text-[12px] text-fg-3 hover:text-fg"
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}>
            {collapsed ? <ChevronsRight className="size-4" /> : <><ChevronsLeft className="size-4" /> Collapse</>}
          </button>
        </div>
      </aside>

      {/* Mobile top bar */}
      <header className="glass sticky top-0 z-30 flex h-14 items-center justify-between border-b border-line px-4 lg:hidden">
        <button onClick={() => setDrawer(true)} className="rounded-lg p-2 text-fg-2 hover:text-fg" aria-label="Open navigation" aria-expanded={drawer}>
          <Menu className="size-5" />
        </button>
        <span className="text-sm font-semibold text-fg">{current?.label ?? "Zenith"}</span>
        <Logo to="/dashboard" compact />
      </header>
      <AnimatePresence>
        {drawer && (
          <>
            <motion.div className="fixed inset-0 z-40 bg-black/60 lg:hidden" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={() => setDrawer(false)} />
            <motion.aside role="dialog" aria-modal="true" aria-label="Navigation" className="fixed inset-y-0 left-0 z-50 flex w-[284px] flex-col border-r border-line bg-bg-2 lg:hidden"
              initial={{ x: -300 }} animate={{ x: 0 }} exit={{ x: -300 }} transition={{ type: "tween", duration: 0.22 }}>
              <div className="flex h-14 items-center justify-between px-4">
                <Logo to="/dashboard" />
                <button onClick={() => setDrawer(false)} className="rounded-lg p-2 text-fg-2" aria-label="Close navigation"><X className="size-5" /></button>
              </div>
              <div className="flex-1 overflow-y-auto px-3 py-2"><NavList onNavigate={() => setDrawer(false)} /></div>
              <div className="border-t border-line p-3"><UserMenu onNavigate={() => setDrawer(false)} /></div>
            </motion.aside>
          </>
        )}
      </AnimatePresence>

      <main id="main" className={cn("transition-[padding] duration-300", collapsed ? "lg:pl-[76px]" : "lg:pl-[264px]")}>
        <div className="mx-auto w-full max-w-[1320px] px-4 py-6 sm:px-6 lg:px-10 lg:py-9">
          {/* Page-level boundary: if a page's code is not loaded yet (e.g. straight after login), only the content
              area shows a placeholder; the sidebar and header stay. Tab clicks are transitions and keep the
              current page visible until the next one is ready, so this rarely shows during navigation. */}
          <PageBoundary resetKey={loc.pathname}>
            <Suspense fallback={<PageSkeleton />}>
              <Outlet />
            </Suspense>
          </PageBoundary>
        </div>
      </main>
    </div>
  );
}

function PageSkeleton() {
  return (
    <div aria-busy="true" aria-label="Loading page" className="space-y-6">
      <div className="space-y-2.5">
        <Skeleton className="h-3 w-24" />
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-4 w-full max-w-md" />
      </div>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {Array.from({ length: 4 }, (_, i) => <Skeleton key={i} className="h-24" />)}
      </div>
      <Skeleton className="h-64" />
    </div>
  );
}
