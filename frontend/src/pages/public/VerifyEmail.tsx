import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, Clock, Info, MailCheck, MailOpen, MailWarning, Send, Terminal } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Field, Input, PasswordInput } from "@/components/ui/form";
import { Spinner } from "@/components/ui/misc";
import { ApiError, get, post } from "@/lib/api";
import { homeFor, useAuth } from "@/lib/auth";
import type { Me } from "@/lib/types";
import { cn, fmtDateTime } from "@/lib/utils";
import { AuthLayout } from "./Auth";

export interface DeliveryInfo {
  status: "accepted" | "delivered" | "delayed" | "bounced" | "complained" | "failed" | "not_configured" | "logged";
  at: string;
  to: string;
  message: string;
  error: string | null;
}
export interface VerificationStatus {
  email: string;
  verified: boolean;
  provider: string;
  provider_configured: boolean;
  development_console: boolean;
  cooldown_seconds: number;
  link_ttl_minutes: number;
  last_delivery: DeliveryInfo | null;
}

const TOKEN_TITLES: Record<string, string> = {
  expired: "This link has expired",
  used: "This link was already used",
  superseded: "A newer link was sent",
  mismatch: "This link is for another address",
  invalid: "Link not valid",
};

export default function VerifyEmail() {
  const [params] = useSearchParams();
  const token = params.get("token");
  const isChange = params.get("kind") === "change";
  const { me, refresh } = useAuth();
  const nav = useNavigate();
  const [state, setState] = useState<"idle" | "working" | "ok" | "error">(token ? "working" : "idle");
  const [problem, setProblem] = useState<{ code: string; message: string }>({ code: "invalid", message: "" });
  const ran = useRef(false);

  useEffect(() => {
    if (!token || ran.current) return;
    ran.current = true;
    post(isChange ? "/auth/confirm-email-change" : "/auth/verify-email", { token })
      .then(async () => {
        setState("ok");
        await refresh();
      })
      .catch((e) => {
        setState("error");
        const code = e instanceof ApiError ? ((e.data as { code?: string } | null)?.code ?? "invalid") : "network";
        setProblem({ code, message: e instanceof ApiError ? e.message : "We could not reach Zenith. Check your connection and open the link again." });
      });
  }, [token, isChange, refresh]);

  if (state === "working") {
    return <AuthLayout title="Verifying your email"><div className="flex justify-center py-6" role="status" aria-label="Verifying"><Spinner /></div></AuthLayout>;
  }
  if (state === "ok") {
    return (
      <AuthLayout title={isChange ? "Email updated" : "Email verified"}>
        <div className="flex flex-col items-center gap-3 text-center">
          <CheckCircle2 className="size-9 text-success" />
          <p className="text-sm text-fg-2">{isChange ? "Your account now uses the new address." : "Thanks for confirming your email. Let's set up your preparation."}</p>
          {me ? <Button className="mt-2 w-full" onClick={() => nav(homeFor(me))}>Continue</Button> : <Button asChild className="mt-2 w-full"><Link to="/login">Log in to continue</Link></Button>}
        </div>
      </AuthLayout>
    );
  }
  if (state === "error") {
    if (me?.user.email_verified && !isChange) {
      return (
        <AuthLayout title="Your email is already verified">
          <div className="flex flex-col items-center gap-3 text-center">
            <CheckCircle2 className="size-9 text-success" />
            <p className="text-sm text-fg-2">This link can't be used again, but there's nothing left to do.</p>
            <Button className="mt-2 w-full" onClick={() => nav(homeFor(me))}>Continue</Button>
          </div>
        </AuthLayout>
      );
    }
    return (
      <AuthLayout title={TOKEN_TITLES[problem.code] ?? "Link not valid"}>
        <div className="flex flex-col items-center gap-3 text-center">
          <MailWarning className="size-9 text-danger" />
          <p className="text-sm text-fg-2">{problem.message}</p>
          {me && !me.user.email_verified && !isChange && (
            <Button className="mt-2 w-full" onClick={() => { setState("idle"); nav("/verify-email", { replace: true }); }}>Get a new verification link</Button>
          )}
          {me && isChange && <Button asChild variant="secondary" className="mt-2 w-full"><Link to="/settings">Back to Settings</Link></Button>}
          {!me && <Button asChild variant="secondary" className="mt-2 w-full"><Link to={`/login?next=${encodeURIComponent("/verify-email")}`}>Log in to request a new link</Link></Button>}
        </div>
      </AuthLayout>
    );
  }

  if (!me) {
    return (
      <AuthLayout title="Verify your email" subtitle="Open the link we emailed you to verify your account.">
        <Button asChild className="w-full"><Link to={`/login?next=${encodeURIComponent("/verify-email")}`}>Log in</Link></Button>
      </AuthLayout>
    );
  }
  if (me.user.email_verified) {
    return (
      <AuthLayout title="Your email is verified">
        <Button className="w-full" onClick={() => nav(homeFor(me))}>Continue</Button>
      </AuthLayout>
    );
  }
  return <PendingVerification me={me} />;
}

function PendingVerification({ me }: { me: Me }) {
  const { refresh, setMe, logout } = useAuth();
  const qc = useQueryClient();
  const nav = useNavigate();
  const status = useQuery({
    queryKey: ["verification-status"],
    queryFn: () => get<VerificationStatus>("/auth/verification-status"),
    // Picks up provider webhooks (delivered / bounced) and verification done in another tab.
    refetchInterval: 15_000,
  });
  const s = status.data;
  const [cooldownUntil, setCooldownUntil] = useState(0);
  const [now, setNow] = useState(Date.now());
  const [sending, setSending] = useState(false);
  const [changing, setChanging] = useState(false);
  const [signingOut, setSigningOut] = useState(false);

  useEffect(() => {
    if (s?.cooldown_seconds) setCooldownUntil((u) => Math.max(u, Date.now() + s.cooldown_seconds * 1000));
    if (s?.verified) void refresh();
  }, [s?.cooldown_seconds, s?.verified, s?.last_delivery?.at, refresh]);

  const wait = Math.max(0, Math.ceil((cooldownUntil - now) / 1000));
  useEffect(() => {
    if (!wait) return;
    const id = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(id);
  }, [wait]);

  async function resend() {
    setSending(true);
    try {
      const r = await post<VerificationStatus & { code: string }>("/auth/resend-verification");
      qc.setQueryData(["verification-status"], r);
      setCooldownUntil(Date.now() + r.cooldown_seconds * 1000);
      setNow(Date.now());
      if (r.code === "already_verified") {
        await refresh();
      } else if (r.code === "logged") {
        toast.info("Development mode: no email was sent. The new link is in the API server log.");
      } else {
        toast.success(`The email provider accepted a new verification email for ${r.email}.`);
      }
    } catch (e) {
      if (e instanceof ApiError) {
        const d = e.data as Partial<VerificationStatus> & { cooldown_seconds?: number } | null;
        if (d?.cooldown_seconds) { setCooldownUntil(Date.now() + d.cooldown_seconds * 1000); setNow(Date.now()); }
        if (d && "last_delivery" in d) qc.setQueryData(["verification-status"], d as VerificationStatus);
        toast.error(e.message);
      } else {
        toast.error("We could not reach Zenith. Check your connection and try again.");
      }
    } finally {
      setSending(false);
    }
  }

  const email = s?.email ?? me.user.email;
  return (
    <AuthLayout title="Verify your email" subtitle={<>Your account is waiting for confirmation of <span className="inline-block max-w-full break-words text-fg">{email}</span>.</>}>
      <div className="flex flex-col gap-5">
        {status.isLoading ? (
          <div className="flex justify-center py-4" role="status" aria-label="Loading delivery status"><Spinner /></div>
        ) : status.isError ? (
          <Notice tone="danger" icon={AlertTriangle} title="Couldn't load the delivery status">
            <button className="underline underline-offset-2" onClick={() => status.refetch()}>Try again</button>
          </Notice>
        ) : (
          <DeliveryNotice s={s!} />
        )}

        <ul className="space-y-1.5 text-[13px] text-fg-2">
          <li>Open the email titled <span className="text-fg">“Verify your Zenith email”</span> and select <span className="text-fg">Verify email</span>.</li>
          <li>Check your spam, junk or promotions folder if it isn't in your inbox.</li>
          <li>Each link works once and expires after {s?.link_ttl_minutes ?? 60} minutes. Only the newest link works.</li>
        </ul>

        {changing ? (
          <ChangeEmailForm
            current={email}
            onCancel={() => setChanging(false)}
            onDone={(next) => {
              setMe(next);
              qc.setQueryData(["verification-status"], next.verification);
              setCooldownUntil(Date.now() + next.verification.cooldown_seconds * 1000);
              setNow(Date.now());
              setChanging(false);
            }}
          />
        ) : (
          <div className="flex flex-col gap-2">
            <Button onClick={resend} loading={sending} disabled={wait > 0 || sending || status.isLoading}>
              {!sending && <Send />}
              {wait > 0 ? `Resend available in ${wait}s` : "Resend verification email"}
            </Button>
            <div className="grid grid-cols-2 gap-2">
              <Button variant="secondary" onClick={() => setChanging(true)}>Change email</Button>
              <Button variant="ghost" loading={signingOut} onClick={() => { setSigningOut(true); logout().then(() => nav("/"), (e: Error) => { setSigningOut(false); toast.error(e.message); }); }}>Sign out</Button>
            </div>
          </div>
        )}
      </div>
    </AuthLayout>
  );
}

function Notice({ tone, icon: Icon, title, children }: { tone: "gold" | "success" | "danger" | "warning" | "info"; icon: typeof Info; title: string; children?: ReactNode }) {
  const tones = {
    gold: "border-[color-mix(in_oklab,var(--gold)_35%,transparent)] bg-[color-mix(in_oklab,var(--gold)_8%,transparent)] [&_svg]:text-gold",
    success: "border-[color-mix(in_oklab,var(--success)_35%,transparent)] bg-[color-mix(in_oklab,var(--success)_8%,transparent)] [&_svg]:text-success",
    danger: "border-[color-mix(in_oklab,var(--danger)_35%,transparent)] bg-[color-mix(in_oklab,var(--danger)_8%,transparent)] [&_svg]:text-danger",
    warning: "border-[color-mix(in_oklab,var(--warning)_35%,transparent)] bg-[color-mix(in_oklab,var(--warning)_8%,transparent)] [&_svg]:text-warning",
    info: "border-[color-mix(in_oklab,var(--info)_35%,transparent)] bg-[color-mix(in_oklab,var(--info)_8%,transparent)] [&_svg]:text-info",
  };
  return (
    <div className={cn("flex gap-3 rounded-xl border p-3.5 text-left", tones[tone])} role="status" aria-live="polite">
      <Icon className="mt-0.5 size-5 shrink-0" />
      <div className="min-w-0 text-[13px] leading-relaxed text-fg-2">
        <p className="font-medium text-fg">{title}</p>
        {children}
      </div>
    </div>
  );
}

function DeliveryNotice({ s }: { s: VerificationStatus }) {
  const d = s.last_delivery;
  if (!d) {
    return <Notice tone="info" icon={Info} title="No verification email has been sent yet">Use the button below to send one.</Notice>;
  }
  const when = fmtDateTime(d.at);
  switch (d.status) {
    case "accepted":
      return <Notice tone="gold" icon={MailOpen} title="Sent: accepted by the email provider">{`Handed to the email provider for ${d.to} at ${when}. Delivery usually takes under a minute.`}</Notice>;
    case "delivered":
      return <Notice tone="success" icon={MailCheck} title="Delivered">{`Your mail provider confirmed delivery to ${d.to}. If you can't see it, check spam or junk.`}</Notice>;
    case "delayed":
      return <Notice tone="warning" icon={Clock} title="Delivery delayed">The receiving mail server is delaying the message. It may still arrive; you can also send a new one.</Notice>;
    case "bounced":
    case "complained":
      return <Notice tone="danger" icon={MailWarning} title={d.status === "bounced" ? "The email bounced" : "Marked as spam"}>
        {d.error ? `${d.error}. ` : ""}Check the address is correct, or change it below.
      </Notice>;
    case "failed":
      return <Notice tone="danger" icon={AlertTriangle} title="The email could not be sent">
        {d.error ?? "The email provider did not accept the message."} You can try again once the timer allows.
      </Notice>;
    case "not_configured":
      return <Notice tone="danger" icon={AlertTriangle} title="Email isn't set up on this server">No verification email was sent. Please contact the site administrator.</Notice>;
    case "logged":
      return <Notice tone="info" icon={Terminal} title="Development mode: no email was sent">
        Email delivery isn't configured, so the verification link was printed in the API server window. Look for the line starting with <code className="text-fg">[dev-mail]</code>.
      </Notice>;
  }
}

function ChangeEmailForm({ current, onCancel, onDone }: { current: string; onCancel: () => void; onDone: (me: Me & { verification: VerificationStatus }) => void }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | undefined>();
  return (
    <form
      className="flex flex-col gap-3 rounded-xl border border-line p-4"
      onSubmit={async (e) => {
        e.preventDefault();
        setBusy(true);
        setError(undefined);
        try {
          const r = await post<Me & { verification: VerificationStatus }>("/auth/change-pending-email", { new_email: email.trim(), password });
          const st = r.verification.last_delivery?.status;
          if (st === "accepted" || st === "logged") toast.success(`Address updated to ${r.user.email}. A new verification email was ${st === "logged" ? "printed in the server log" : "accepted for delivery"}.`);
          else toast.warning(`Address updated to ${r.user.email}, but the verification email was not sent.`);
          onDone(r);
        } catch (err) {
          setError(err instanceof ApiError ? err.message : "Could not update the address.");
        } finally {
          setBusy(false);
        }
      }}
    >
      <p className="text-[13px] text-fg-2">Typed it wrong? Replace <span className="break-all text-fg">{current}</span>. Links sent to the old address stop working.</p>
      <Field label="Correct email address">
        {(p) => <Input {...p} type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />}
      </Field>
      <Field label="Your password" error={error}>
        {(p) => <PasswordInput {...p} autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />}
      </Field>
      <div className="grid grid-cols-2 gap-2">
        <Button type="button" variant="ghost" onClick={onCancel} disabled={busy}>Cancel</Button>
        <Button type="submit" loading={busy} disabled={!email || !password}>Update and send</Button>
      </div>
    </form>
  );
}
