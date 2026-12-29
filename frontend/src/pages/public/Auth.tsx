import { toast } from "sonner";
import { useState, type ReactNode } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { ArrowLeft, ArrowRight, CheckCircle2, MailCheck } from "lucide-react";
import { Logo } from "@/components/brand";
import { Button } from "@/components/ui/button";
import { Field, Input, PasswordInput } from "@/components/ui/form";
import { ApiError, post } from "@/lib/api";
import { homeFor, useAuth } from "@/lib/auth";
import type { Me } from "@/lib/types";
import { safeNext } from "@/lib/utils";

export function AuthLayout({ title, subtitle, children, footer }: { title: string; subtitle?: ReactNode; children: ReactNode; footer?: ReactNode }) {
  return (
    <div className="relative flex min-h-screen flex-col bg-bg">
      <div className="pointer-events-none absolute inset-x-0 top-0 h-72 bg-[radial-gradient(ellipse_at_top,color-mix(in_oklab,var(--gold)_10%,transparent),transparent_70%)]" aria-hidden />
      <header className="relative mx-auto flex w-full max-w-6xl items-center justify-between px-5 py-5">
        <Logo />
        <Link to="/" className="inline-flex items-center gap-1.5 text-sm text-fg-2 hover:text-fg"><ArrowLeft className="size-4" /> Home</Link>
      </header>
      <main className="relative flex flex-1 items-start justify-center px-5 pb-16 pt-6 sm:items-center sm:pt-0">
        <div className="w-full max-w-[420px]">
          <div className="mb-7 text-center">
            <h1 className="text-2xl font-semibold text-fg">{title}</h1>
            {subtitle && <p className="mt-2 text-sm text-fg-2">{subtitle}</p>}
          </div>
          <div className="card p-6 sm:p-7">{children}</div>
          {footer && <div className="mt-6 text-center text-sm text-fg-2">{footer}</div>}
        </div>
      </main>
    </div>
  );
}

function FormError({ message }: { message?: string }) {
  if (!message) return null;
  return <div role="alert" className="mb-4 rounded-xl border border-danger/40 bg-danger/10 px-3.5 py-2.5 text-sm text-danger">{message}</div>;
}


const loginSchema = z.object({ email: z.string().email("Enter a valid email address"), password: z.string().min(1, "Enter your password"), remember: z.boolean() });

export function Login() {
  const { me, setMe, logout } = useAuth();
  const nav = useNavigate();
  const [params] = useSearchParams();
  const [error, setError] = useState<string>();
  const { register, handleSubmit, formState } = useForm<z.infer<typeof loginSchema>>({ resolver: zodResolver(loginSchema), defaultValues: { remember: true } });

  if (me) {
    return (
      <AuthLayout title="You're already signed in" subtitle={`Signed in as ${me.user.email}`}>
        <div className="flex flex-col gap-3">
          <Button onClick={() => nav(safeNext(params.get("next")) ?? homeFor(me))}>Continue to Dashboard <ArrowRight /></Button>
          <Button variant="secondary" onClick={() => logout().catch((e: Error) => toast.error(e.message))}>Use a different account</Button>
        </div>
      </AuthLayout>
    );
  }

  const onSubmit = handleSubmit(async (v) => {
    setError(undefined);
    try {
      const m = await post<Me>("/auth/login", v);
      setMe(m);
      const home = homeFor(m);
      nav(home === "/dashboard" ? safeNext(params.get("next")) ?? home : home, { replace: true });
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not log in. Please try again.");
    }
  });

  return (
    <AuthLayout title="Welcome back" subtitle="Log in to continue your CAT preparation."
      footer={<>New to Zenith? <Link to="/signup" className="font-semibold text-gold hover:underline">Create an account</Link></>}>
      <FormError message={error} />
      <form onSubmit={onSubmit} className="flex flex-col gap-4" noValidate>
        <Field label="Email" error={formState.errors.email?.message}>
          {(p) => <Input {...p} type="email" autoComplete="email" placeholder="you@example.com" {...register("email")} />}
        </Field>
        <Field label="Password" error={formState.errors.password?.message}>
          {(p) => <PasswordInput {...p} autoComplete="current-password" {...register("password")} />}
        </Field>
        <div className="flex items-center justify-between text-sm">
          <label className="flex cursor-pointer items-center gap-2 text-fg-2">
            <input type="checkbox" className="size-4 accent-[var(--gold)]" {...register("remember")} /> Keep me signed in
          </label>
          <Link to="/forgot-password" className="text-gold hover:underline">Forgot password?</Link>
        </div>
        <Button type="submit" loading={formState.isSubmitting} className="mt-1">Log in</Button>
      </form>
    </AuthLayout>
  );
}

const pw = z.string().min(10, "Use at least 10 characters").max(128).regex(/[A-Za-z]/, "Include a letter").regex(/\d/, "Include a number");
const signupSchema = z.object({
  full_name: z.string().trim().min(2, "Enter your full name").max(120),
  email: z.string().email("Enter a valid email address"),
  password: pw,
  confirm_password: z.string(),
  accept: z.literal(true, { errorMap: () => ({ message: "Please accept the terms to continue" }) }),
}).refine((v) => v.password === v.confirm_password, { path: ["confirm_password"], message: "Passwords do not match" });

export function Signup() {
  const { me, setMe } = useAuth();
  const nav = useNavigate();
  const [error, setError] = useState<string>();
  const { register, handleSubmit, formState } = useForm<z.infer<typeof signupSchema>>({ resolver: zodResolver(signupSchema) });
  if (me) {
    return (
      <AuthLayout title="You're already signed in" subtitle={me.user.email}>
        <Button className="w-full" onClick={() => nav(homeFor(me))}>Continue to Dashboard <ArrowRight /></Button>
      </AuthLayout>
    );
  }
  const onSubmit = handleSubmit(async ({ accept: _a, ...v }) => {
    setError(undefined);
    try {
      const m = await post<Me>("/auth/register", v);
      setMe(m);
      nav(homeFor(m), { replace: true });
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not create your account.");
    }
  });
  return (
    <AuthLayout title="Create your Zenith account" subtitle="Start your CAT 2027 preparation workspace."
      footer={<>Already have an account? <Link to="/login" className="font-semibold text-gold hover:underline">Log in</Link></>}>
      <FormError message={error} />
      <form onSubmit={onSubmit} className="flex flex-col gap-4" noValidate>
        <Field label="Full name" error={formState.errors.full_name?.message}>
          {(p) => <Input {...p} autoComplete="name" {...register("full_name")} />}
        </Field>
        <Field label="Email" error={formState.errors.email?.message}>
          {(p) => <Input {...p} type="email" autoComplete="email" {...register("email")} />}
        </Field>
        <Field label="Password" error={formState.errors.password?.message} hint="At least 10 characters, with a letter and a number.">
          {(p) => <PasswordInput {...p} autoComplete="new-password" {...register("password")} />}
        </Field>
        <Field label="Confirm password" error={formState.errors.confirm_password?.message}>
          {(p) => <PasswordInput {...p} autoComplete="new-password" {...register("confirm_password")} />}
        </Field>
        <label className="flex items-start gap-2.5 text-sm text-fg-2">
          <input type="checkbox" className="mt-0.5 size-4 accent-[var(--gold)]" {...register("accept")} />
          <span>I agree to the <Link to="/terms" className="text-gold hover:underline">Terms of Service</Link> and <Link to="/privacy" className="text-gold hover:underline">Privacy Policy</Link>.</span>
        </label>
        {formState.errors.accept && <p className="-mt-2 text-xs text-danger" role="alert">{formState.errors.accept.message}</p>}
        <Button type="submit" loading={formState.isSubmitting} className="mt-1">Create account</Button>
      </form>
    </AuthLayout>
  );
}

export function ForgotPassword() {
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<string>();
  const { register, handleSubmit, formState } = useForm<{ email: string }>({ resolver: zodResolver(z.object({ email: z.string().email("Enter a valid email address") })) });
  const onSubmit = handleSubmit(async (v) => {
    setError(undefined);
    try {
      await post("/auth/forgot-password", v);
      setSent(true);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Something went wrong.");
    }
  });
  return (
    <AuthLayout title="Reset your password" subtitle="We'll email you a secure link to choose a new password."
      footer={<Link to="/login" className="text-gold hover:underline">Back to login</Link>}>
      {sent ? (
        <div className="flex flex-col items-center py-2 text-center">
          <MailCheck className="size-8 text-gold" />
          <p className="mt-3 font-semibold text-fg">Check your inbox</p>
          <p className="mt-1 text-sm text-fg-2">If an account exists for that email, a reset link is on its way. It expires in 30 minutes.</p>
        </div>
      ) : (
        <form onSubmit={onSubmit} className="flex flex-col gap-4" noValidate>
          <FormError message={error} />
          <Field label="Email" error={formState.errors.email?.message}>
            {(p) => <Input {...p} type="email" autoComplete="email" {...register("email")} />}
          </Field>
          <Button type="submit" loading={formState.isSubmitting}>Send reset link</Button>
        </form>
      )}
    </AuthLayout>
  );
}

const resetSchema = z.object({ password: pw, confirm_password: z.string() }).refine((v) => v.password === v.confirm_password, { path: ["confirm_password"], message: "Passwords do not match" });

export function ResetPassword() {
  const [params] = useSearchParams();
  const token = params.get("token");
  const [done, setDone] = useState(false);
  const [error, setError] = useState<string>();
  const { register, handleSubmit, formState } = useForm<z.infer<typeof resetSchema>>({ resolver: zodResolver(resetSchema) });
  const onSubmit = handleSubmit(async (v) => {
    setError(undefined);
    try {
      await post("/auth/reset-password", { token, ...v });
      setDone(true);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not reset the password.");
    }
  });
  return (
    <AuthLayout title="Choose a new password">
      {!token ? (
        <div className="text-center text-sm text-fg-2">This reset link is incomplete. <Link to="/forgot-password" className="text-gold hover:underline">Request a new one</Link>.</div>
      ) : done ? (
        <div className="flex flex-col items-center gap-3 text-center">
          <CheckCircle2 className="size-8 text-success" />
          <p className="font-semibold text-fg">Password updated</p>
          <p className="text-sm text-fg-2">For your security, all devices were signed out.</p>
          <Button asChild className="mt-2 w-full"><Link to="/login">Log in</Link></Button>
        </div>
      ) : (
        <form onSubmit={onSubmit} className="flex flex-col gap-4" noValidate>
          <FormError message={error} />
          <Field label="New password" error={formState.errors.password?.message} hint="At least 10 characters, with a letter and a number.">
            {(p) => <PasswordInput {...p} autoComplete="new-password" {...register("password")} />}
          </Field>
          <Field label="Confirm new password" error={formState.errors.confirm_password?.message}>
            {(p) => <PasswordInput {...p} autoComplete="new-password" {...register("confirm_password")} />}
          </Field>
          <Button type="submit" loading={formState.isSubmitting}>Update password</Button>
        </form>
      )}
    </AuthLayout>
  );
}
