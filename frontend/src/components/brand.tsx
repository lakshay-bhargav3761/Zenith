import { Link } from "react-router-dom";
import { cn } from "@/lib/utils";

/** The Zenith mark: two upward triangles on one baseline. `public/favicon.svg` uses the same path (checked by a test). */
export const LOGO_PATH = "M11.6 9.2 18.2 22.6H5Z M23 14.8 26.9 22.6H19.1Z";

export function LogoMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" className={cn("size-8 shrink-0", className)} aria-hidden fill="none">
      <rect x="0.75" y="0.75" width="30.5" height="30.5" rx="9" stroke="var(--border-strong)" strokeWidth="1.5" />
      <path d={LOGO_PATH} fill="var(--gold)" />
    </svg>
  );
}

export function Logo({ to = "/", className, compact }: { to?: string; className?: string; compact?: boolean }) {
  return (
    <Link to={to} className={cn("group inline-flex items-center gap-2.5", className)} aria-label="Zenith home">
      <LogoMark />
      {!compact && <span className="text-[17px] font-semibold tracking-[0.14em] text-fg">ZENITH</span>}
    </Link>
  );
}

/** Full-screen loading state while the session is restored. */
export function LoadingScreen({ message }: { message?: string }) {
  return (
    <div className="grid min-h-dvh place-items-center bg-bg" role="status" aria-label={message ?? "Loading"}>
      <div className="flex flex-col items-center gap-4 px-6 text-center">
        <LogoMark className="size-14 animate-pulse" />
        <span className="pl-[0.14em] text-[17px] font-semibold tracking-[0.14em] text-fg">ZENITH</span>
        {message && <p className="max-w-sm text-sm text-fg-2">{message}</p>}
      </div>
    </div>
  );
}
