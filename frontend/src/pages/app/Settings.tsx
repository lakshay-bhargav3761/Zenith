import { useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, Download, HardDrive, LaptopMinimal, Monitor, Moon, Palette, ShieldCheck, Sliders, Sun, Trash2, UserCog } from "lucide-react";
import { toast } from "sonner";
import { del, download, get, patch, post } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { applyTheme } from "@/lib/theme";
import type { Me } from "@/lib/types";
import { cn, fmtDateTime, formatBytes } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Field, Input, PasswordInput, Select } from "@/components/ui/form";
import { Badge, Card, Dialog, LoadError, PageHeader, Progress, Skeleton, Switch } from "@/components/ui/misc";

const SECTIONS = [
  { id: "account", label: "Account & security", icon: UserCog },
  { id: "appearance", label: "Appearance", icon: Palette },
  { id: "study", label: "Study & practice", icon: Sliders },
  { id: "notifications", label: "Reminders & notifications", icon: Bell },
  { id: "storage", label: "Storage", icon: HardDrive },
  { id: "privacy", label: "Privacy & data", icon: ShieldCheck },
] as const;
type SectionId = (typeof SECTIONS)[number]["id"];

function Row({ title, description, children }: { title: string; description?: ReactNode; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-3 border-b border-line py-4 last:border-0 sm:flex-row sm:items-center sm:justify-between">
      <div className="min-w-0"><p className="text-sm font-medium text-fg">{title}</p>{description && <p className="mt-0.5 text-xs text-fg-3">{description}</p>}</div>
      <div className="shrink-0">{children}</div>
    </div>
  );
}

function usePrefs() {
  const { me, setMe } = useAuth();
  return useMutation({
    mutationFn: (body: Partial<Me["preferences"]>) => patch<Me>("/settings/preferences", body),
    // The switch moves at once, and moves back if the change could not be saved.
    onMutate: (body) => { if (me) setMe({ ...me, preferences: { ...me.preferences, ...body } }); return me; },
    onSuccess: (m) => { setMe(m); toast.success("Saved", { id: "prefs-saved" }); },
    onError: (e: Error, _b, before) => { if (before) setMe(before); toast.error(e.message); },
  });
}

export default function Settings() {
  const [section, setSection] = useState<SectionId>("account");
  return (
    <div>
      <PageHeader eyebrow="Account" title="Settings" description="Every change here is saved to your account and applies on all your devices." />
      <div className="grid gap-6 lg:grid-cols-[230px_1fr]">
        <nav aria-label="Settings sections" className="flex gap-1 overflow-x-auto lg:flex-col">
          {SECTIONS.map((s) => (
            <button key={s.id} onClick={() => setSection(s.id)} aria-current={section === s.id ? "page" : undefined}
              className={cn("flex shrink-0 items-center gap-2.5 rounded-xl px-3 py-2.5 text-left text-sm transition-colors", section === s.id ? "bg-surface-2 text-gold" : "text-fg-2 hover:text-fg")}>
              <s.icon className="size-4" /> {s.label}
            </button>
          ))}
        </nav>
        <div className="min-w-0">
          {section === "account" && <AccountSection />}
          {section === "appearance" && <AppearanceSection />}
          {section === "study" && <StudySection />}
          {section === "notifications" && <NotificationSection />}
          {section === "storage" && <StorageSection />}
          {section === "privacy" && <PrivacySection />}
        </div>
      </div>
    </div>
  );
}

function AccountSection() {
  const { me } = useAuth();
  const qc = useQueryClient();
  const [pw, setPw] = useState({ current_password: "", new_password: "", confirm_password: "" });
  const [em, setEm] = useState({ new_email: "", password: "" });
  const changePw = useMutation({
    mutationFn: () => post("/auth/change-password", pw),
    onSuccess: () => { toast.success("Password changed. Other devices were signed out."); setPw({ current_password: "", new_password: "", confirm_password: "" }); qc.invalidateQueries({ queryKey: ["auth-sessions"] }); },
    onError: (e: Error) => toast.error(e.message),
  });
  const changeEmail = useMutation({
    mutationFn: () => post<{ message: string }>("/auth/change-email", em),
    onSuccess: (r) => { toast.success(r.message); setEm({ new_email: "", password: "" }); },
    onError: (e: Error) => toast.error(e.message),
  });
  const sessions = useQuery({ queryKey: ["auth-sessions"], queryFn: () => get<{ id: string; user_agent: string | null; ip_address: string | null; created_at: string; last_seen_at: string; current: boolean }[]>("/auth/sessions") });
  const revoke = useMutation({ mutationFn: (id: string) => del(`/auth/sessions/${id}`), onSuccess: () => { toast.success("Device signed out"); sessions.refetch(); }, onError: (e: Error) => toast.error(e.message) });
  const revokeOthers = useMutation({ mutationFn: () => post("/auth/sessions/revoke-others"), onSuccess: () => { toast.success("All other devices signed out"); sessions.refetch(); }, onError: (e: Error) => toast.error(e.message) });
  const device = (ua: string | null) => {
    if (!ua) return "Unknown device";
    const b = /Edg\//.test(ua) ? "Edge" : /Chrome\//.test(ua) ? "Chrome" : /Firefox\//.test(ua) ? "Firefox" : /Safari\//.test(ua) ? "Safari" : "Browser";
    const os = /Windows/.test(ua) ? "Windows" : /Mac OS/.test(ua) ? "macOS" : /Android/.test(ua) ? "Android" : /iPhone|iPad/.test(ua) ? "iOS" : /Linux/.test(ua) ? "Linux" : "";
    return `${b}${os ? ` on ${os}` : ""}`;
  };
  return (
    <div className="grid gap-6">
      <Card className="p-5 sm:p-6">
        <h2 className="text-[15px] font-semibold text-fg">Email address</h2>
        <p className="mt-1 text-sm text-fg-2">Signed in as <span className="text-fg">{me?.user.email}</span> {me?.user.email_verified ? <Badge tone="success">Verified</Badge> : <Badge tone="warning">Not verified</Badge>}</p>
        <form className="mt-4 grid gap-4 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); changeEmail.mutate(); }}>
          <Field label="New email">{(p) => <Input {...p} type="email" autoComplete="email" value={em.new_email} onChange={(e) => setEm({ ...em, new_email: e.target.value })} />}</Field>
          <Field label="Current password">{(p) => <PasswordInput {...p} autoComplete="current-password" value={em.password} onChange={(e) => setEm({ ...em, password: e.target.value })} />}</Field>
          <div className="sm:col-span-2"><Button type="submit" variant="secondary" loading={changeEmail.isPending} disabled={!em.new_email || !em.password}>Send confirmation link</Button></div>
        </form>
      </Card>
      <Card className="p-5 sm:p-6">
        <h2 className="text-[15px] font-semibold text-fg">Password</h2>
        <form className="mt-4 grid gap-4 sm:grid-cols-3" onSubmit={(e) => { e.preventDefault(); changePw.mutate(); }}>
          <Field label="Current password">{(p) => <PasswordInput {...p} autoComplete="current-password" value={pw.current_password} onChange={(e) => setPw({ ...pw, current_password: e.target.value })} />}</Field>
          <Field label="New password" hint="10+ characters, a letter and a number">{(p) => <PasswordInput {...p} autoComplete="new-password" value={pw.new_password} onChange={(e) => setPw({ ...pw, new_password: e.target.value })} />}</Field>
          <Field label="Confirm new password" error={pw.confirm_password && pw.confirm_password !== pw.new_password ? "Passwords do not match" : undefined}>{(p) => <PasswordInput {...p} autoComplete="new-password" value={pw.confirm_password} onChange={(e) => setPw({ ...pw, confirm_password: e.target.value })} />}</Field>
          <div className="sm:col-span-3"><Button type="submit" variant="secondary" loading={changePw.isPending} disabled={!pw.current_password || !pw.new_password || pw.new_password !== pw.confirm_password}>Change password</Button></div>
        </form>
      </Card>
      <Card className="p-5 sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-[15px] font-semibold text-fg">Signed-in devices</h2>
          {(sessions.data?.length ?? 0) > 1 && <Button size="sm" variant="secondary" loading={revokeOthers.isPending} onClick={() => revokeOthers.mutate()}>Sign out all other devices</Button>}
        </div>
        <ul className="mt-3 divide-y divide-line">
          {sessions.data?.map((s) => (
            <li key={s.id} className="flex items-center gap-3 py-3">
              <LaptopMinimal className="size-4 shrink-0 text-gold-muted" />
              <div className="min-w-0 flex-1">
                <p className="text-sm text-fg">{device(s.user_agent)} {s.current && <Badge tone="gold">This device</Badge>}</p>
                <p className="text-xs text-fg-3">{s.ip_address ?? "Unknown IP"} · last active {fmtDateTime(s.last_seen_at)} · signed in {fmtDateTime(s.created_at)}</p>
              </div>
              {!s.current && <Button size="sm" variant="ghost" loading={revoke.isPending && revoke.variables === s.id} onClick={() => revoke.mutate(s.id)}>Sign out</Button>}
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}

function AppearanceSection() {
  const { me } = useAuth();
  const prefs = usePrefs();
  const theme = me?.preferences.theme ?? "dark";
  const pick = (t: "dark" | "light" | "system") => { applyTheme(t, me?.preferences.reduced_motion); prefs.mutate({ theme: t }); };
  const opts = [{ v: "dark", label: "Dark", icon: Moon }, { v: "light", label: "Light", icon: Sun }, { v: "system", label: "System", icon: Monitor }] as const;
  return (
    <Card className="p-5 sm:p-6">
      <h2 className="text-[15px] font-semibold text-fg">Theme</h2>
      <div className="mt-4 grid gap-3 sm:grid-cols-3" role="radiogroup" aria-label="Theme">
        {opts.map((o) => (
          <button key={o.v} role="radio" aria-checked={theme === o.v} onClick={() => pick(o.v)}
            className={cn("flex items-center gap-3 rounded-xl border p-4 text-left transition-colors", theme === o.v ? "border-gold bg-surface-2" : "border-line hover:border-line-strong")}>
            <o.icon className="size-5 text-gold" /><span className="text-sm font-medium text-fg">{o.label}</span>
          </button>
        ))}
      </div>
      <div className="mt-4">
        <Row title="Reduce motion" description="Turns off animations and transitions. Your device's reduced-motion setting is always respected.">
          <Switch checked={!!me?.preferences.reduced_motion} label="Reduce motion" onCheckedChange={(v) => { applyTheme(theme, v); prefs.mutate({ reduced_motion: v }); }} />
        </Row>
      </div>
    </Card>
  );
}

function StudySection() {
  const { me } = useAuth();
  const prefs = usePrefs();
  const nav = useNavigate();
  const p = me?.preferences;
  if (!p) return null;
  return (
    <Card className="p-5 sm:p-6">
      <h2 className="text-[15px] font-semibold text-fg">Practice defaults</h2>
      <Row title="Default difficulty"><Select aria-label="Default difficulty" className="w-40" value={p.practice_default_difficulty} onChange={(e) => prefs.mutate({ practice_default_difficulty: e.target.value })}>
        <option value="mixed">Mixed</option><option value="easy">Easy</option><option value="medium">Medium</option><option value="hard">Hard</option></Select></Row>
      <Row title="Default number of questions"><Select aria-label="Default number of questions" className="w-40" value={p.practice_default_count} onChange={(e) => prefs.mutate({ practice_default_count: Number(e.target.value) })}>
        {[5, 10, 15, 20, 25, 30].map((n) => <option key={n} value={n}>{n}</option>)}</Select></Row>
      <Row title="Questions in a revision" description="Used for revisions scheduled automatically, and as the starting value when you schedule one."><Select aria-label="Questions in a revision" className="w-40" value={p.revision_default_count} onChange={(e) => prefs.mutate({ revision_default_count: Number(e.target.value) })}>
        {[5, 10, 15, 20, 25, 30].map((n) => <option key={n} value={n}>{n}</option>)}</Select></Row>
      <Row title="Timed sessions by default"><Switch label="Timed sessions by default" checked={p.practice_timer_enabled} onCheckedChange={(v) => prefs.mutate({ practice_timer_enabled: v })} /></Row>
      <Row title="Daily targets, subjects and goals" description={`${me.profile.daily_study_minutes} min and ${me.profile.daily_question_target} questions a day · CAT ${me.profile.target_year}`}>
        <Button variant="secondary" size="sm" onClick={() => nav("/profile")}>Edit in Profile</Button>
      </Row>
    </Card>
  );
}

function NotificationSection() {
  const { me } = useAuth();
  const prefs = usePrefs();
  const [time, setTime] = useState(me?.preferences.reminder_time ?? "19:00");
  const p = me?.preferences;
  if (!p) return null;
  return (
    <Card className="p-5 sm:p-6">
      <Row title="Revision reminders" description="A daily email listing revisions due that day, if any."><Switch label="Revision reminders" checked={p.revision_reminders} onCheckedChange={(v) => prefs.mutate({ revision_reminders: v })} /></Row>
      <Row title="Reminder time" description="Your local time.">
        <div className="flex items-center gap-2"><Input type="time" aria-label="Reminder time" className="h-9 w-32" value={time} onChange={(e) => setTime(e.target.value)} disabled={!p.revision_reminders} />
          <Button size="sm" variant="secondary" disabled={time === p.reminder_time || !p.revision_reminders} onClick={() => prefs.mutate({ reminder_time: time })}>Save</Button></div>
      </Row>
      <Row title="Email notifications" description="Account and study emails other than security messages, which are always sent."><Switch label="Email notifications" checked={p.email_notifications} onCheckedChange={(v) => prefs.mutate({ email_notifications: v })} /></Row>
      <Row title="Processing notifications" description="Show a notice when an uploaded file finishes processing."><Switch label="Processing notifications" checked={p.processing_notifications} onCheckedChange={(v) => prefs.mutate({ processing_notifications: v })} /></Row>
    </Card>
  );
}

function StorageSection() {
  const nav = useNavigate();
  const { data, isLoading, error, refetch } = useQuery({ queryKey: ["storage"], queryFn: () => get<{ used_bytes: number; quota_bytes: number; max_file_bytes: number; file_count: number; by_kind: Record<string, number> }>("/resources/storage") });
  if (isLoading) return <Skeleton className="h-64" />;
  if (!data) return <Card><LoadError what="Your storage" error={error} onRetry={refetch} /></Card>;
  const used = (data.used_bytes / data.quota_bytes) * 100;
  return (
    <Card className="p-5 sm:p-6">
      <h2 className="text-[15px] font-semibold text-fg">Storage</h2>
      <p className="mt-3 text-2xl font-semibold tabular-nums text-fg">{formatBytes(data.used_bytes)} <span className="text-sm font-normal text-fg-3">of {formatBytes(data.quota_bytes)} used</span></p>
      <Progress className="mt-3" value={used} tone={used > 90 ? "danger" : "gold"} label="Storage used" />
      <ul className="mt-5 grid gap-2 text-sm sm:grid-cols-2">
        {Object.entries(data.by_kind).map(([k, v]) => <li key={k} className="flex justify-between rounded-lg border border-line px-3 py-2"><span className="uppercase text-fg-2">{k}</span><span className="tabular-nums text-fg">{formatBytes(v)}</span></li>)}
      </ul>
      <p className="mt-4 text-xs text-fg-3">{data.file_count} files · maximum {formatBytes(data.max_file_bytes)} per file. Deleting files frees space immediately.</p>
      <Button className="mt-4" variant="secondary" onClick={() => nav("/resources")}>Manage files</Button>
    </Card>
  );
}

function PrivacySection() {
  const { me, logout } = useAuth();
  const prefs = usePrefs();
  const nav = useNavigate();
  const [exporting, setExporting] = useState(false);
  const [open, setOpen] = useState(false);
  const [pw, setPw] = useState("");
  const [confirm, setConfirm] = useState("");
  const remove = useMutation({
    mutationFn: () => del("/account", { password: pw, confirm }),
    onSuccess: async () => { toast.success("Your account and all its data were deleted"); await logout().catch(() => undefined); nav("/"); },
    onError: (e: Error) => toast.error(e.message),
  });
  return (
    <div className="grid gap-6">
      <Card className="p-5 sm:p-6">
        <Row title="Use my resources to ground AI questions" description="When on, short excerpts from your own uploaded material are sent to the AI provider with generation requests. Your name and email are never sent.">
          <Switch label="Use my resources for AI generation" checked={!!me?.preferences.allow_llm_resource_context} onCheckedChange={(v) => prefs.mutate({ allow_llm_resource_context: v })} />
        </Row>
        <Row title="Export my data" description="Download your profile, plans, practice history, revisions and activity as a JSON file. Uploaded files are downloadable individually from My Resources.">
          <Button variant="secondary" size="sm" loading={exporting} onClick={async () => { setExporting(true); try { await download("/api/v1/account/export", "zenith-export.json"); } catch (e) { toast.error((e as Error).message); } finally { setExporting(false); } }}><Download /> Export</Button>
        </Row>
      </Card>
      <Card className="border-danger/40 p-5 sm:p-6">
        <h2 className="text-[15px] font-semibold text-danger">Delete account</h2>
        <p className="mt-1 text-sm text-fg-2">Permanently deletes your account, uploaded files, search index, practice history and everything else. This cannot be undone.</p>
        <Button className="mt-4" variant="danger" onClick={() => setOpen(true)}><Trash2 /> Delete my account</Button>
      </Card>
      <Dialog open={open} onOpenChange={setOpen} title="Delete your account permanently?" description="All your data is removed immediately and cannot be recovered."
        footer={<><Button variant="ghost" onClick={() => setOpen(false)}>Cancel</Button><Button variant="danger" loading={remove.isPending} disabled={!pw || confirm !== "DELETE"} onClick={() => remove.mutate()}>Delete everything</Button></>}>
        <div className="grid gap-4">
          <Field label="Your password">{(p) => <PasswordInput {...p} autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)} />}</Field>
          <Field label='Type "DELETE" to confirm'>{(p) => <Input {...p} value={confirm} onChange={(e) => setConfirm(e.target.value)} autoComplete="off" />}</Field>
        </div>
      </Dialog>
    </div>
  );
}
