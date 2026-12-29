import { useState, type ReactNode } from "react";
import { Link, NavLink } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { AnimatePresence, motion } from "framer-motion";
import { ArrowRight, Menu, X } from "lucide-react";
import { Logo } from "@/components/brand";
import { Button } from "@/components/ui/button";
import { homeFor, useAuth } from "@/lib/auth";
import { get } from "@/lib/api";

const LINKS = [
  { href: "/#top", label: "Home" },
  { href: "/#features", label: "Features" },
  { href: "/#how-it-works", label: "How It Works" },
  { href: "/#about", label: "About" },
];

export function PublicNav() {
  const { me } = useAuth();
  const [open, setOpen] = useState(false);
  const signedIn = !!me;
  return (
    <header className="glass fixed inset-x-0 top-0 z-40 border-b border-line">
      <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-5">
        <Logo />
        <nav aria-label="Primary" className="hidden items-center gap-8 md:flex">
          {LINKS.map((l) => (
            <a key={l.href} href={l.href} className="text-sm text-fg-2 transition-colors hover:text-fg">{l.label}</a>
          ))}
        </nav>
        <div className="hidden items-center gap-2 md:flex">
          {signedIn ? (
            <Button asChild><Link to={homeFor(me)}>Continue to Dashboard <ArrowRight /></Link></Button>
          ) : (
            <>
              <Button asChild variant="secondary"><Link to="/login">Login</Link></Button>
              <Button asChild><Link to="/signup">Sign Up</Link></Button>
            </>
          )}
        </div>
        <button className="rounded-lg p-2 text-fg-2 md:hidden" onClick={() => setOpen((o) => !o)} aria-label={open ? "Close menu" : "Open menu"} aria-expanded={open}>
          {open ? <X className="size-5" /> : <Menu className="size-5" />}
        </button>
      </div>
      <AnimatePresence>
        {open && (
          <motion.div initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }} className="overflow-hidden border-t border-line md:hidden">
            <div className="flex flex-col gap-1 px-5 py-4">
              {LINKS.map((l) => (
                <a key={l.href} href={l.href} onClick={() => setOpen(false)} className="rounded-lg px-2 py-2.5 text-sm text-fg-2 hover:bg-surface-2 hover:text-fg">{l.label}</a>
              ))}
              <div className="mt-2 grid grid-cols-2 gap-2">
                {signedIn ? (
                  <Button asChild className="col-span-2"><Link to={homeFor(me)}>Continue to Dashboard</Link></Button>
                ) : (
                  <>
                    <Button asChild variant="secondary"><Link to="/login">Login</Link></Button>
                    <Button asChild><Link to="/signup">Sign Up</Link></Button>
                  </>
                )}
              </div>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </header>
  );
}

export function PublicFooter() {
  const { data } = useQuery({ queryKey: ["public-config"], queryFn: () => get<{ support_email: string | null }>("/config/public"), staleTime: Infinity });
  return (
    <footer className="border-t border-line bg-bg-2">
      <div className="mx-auto grid max-w-6xl gap-10 px-5 py-14 md:grid-cols-[1.4fr_1fr_1fr]">
        <div>
          <Logo />
          <p className="mt-4 max-w-sm text-sm leading-relaxed text-fg-2">
            Zenith is an intelligent CAT preparation workspace. Organise your study material, practise CAT-style questions, understand your weak areas and plan revision in one place.
          </p>
        </div>
        <div>
          <p className="eyebrow mb-3">Explore</p>
          <ul className="space-y-2 text-sm">
            {LINKS.map((l) => <li key={l.href}><a href={l.href} className="text-fg-2 hover:text-fg">{l.label}</a></li>)}
          </ul>
        </div>
        <div>
          <p className="eyebrow mb-3">Account &amp; legal</p>
          <ul className="space-y-2 text-sm">
            <li><Link to="/login" className="text-fg-2 hover:text-fg">Login</Link></li>
            <li><Link to="/signup" className="text-fg-2 hover:text-fg">Sign Up</Link></li>
            <li><NavLink to="/privacy" className="text-fg-2 hover:text-fg">Privacy Policy</NavLink></li>
            <li><NavLink to="/terms" className="text-fg-2 hover:text-fg">Terms of Service</NavLink></li>
            {data?.support_email && <li><a href={`mailto:${data.support_email}`} className="text-fg-2 hover:text-fg">Support</a></li>}
          </ul>
        </div>
      </div>
      <div className="border-t border-line">
        <p className="mx-auto max-w-6xl px-5 py-5 text-xs text-fg-3">
          © {new Date().getFullYear()} Zenith. CAT is conducted by the Indian Institutes of Management; Zenith is an independent study tool and is not affiliated with or endorsed by the IIMs.
        </p>
      </div>
    </footer>
  );
}

export function PublicPage({ children }: { children: ReactNode }) {
  return (
    <div className="min-h-screen bg-bg">
      <PublicNav />
      <main className="pt-16">{children}</main>
      <PublicFooter />
    </div>
  );
}
