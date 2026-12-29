import type { ReactNode } from "react";
import * as SwitchPrimitive from "@radix-ui/react-switch";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import * as TabsPrimitive from "@radix-ui/react-tabs";
import { CloudOff, X, Loader2, type LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";
import { Button } from "./button";

export function Card({ className, children, ...p }: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={cn("card", className)} {...p}>{children}</div>;
}

export function CardHeader({ title, description, action, icon: Icon }: { title: ReactNode; description?: ReactNode; action?: ReactNode; icon?: LucideIcon }) {
  return (
    <div className="flex items-start justify-between gap-3 px-5 pt-5">
      <div className="min-w-0">
        <h3 className="flex items-center gap-2 text-[15px] font-semibold text-fg">
          {Icon && <Icon className="size-4 text-gold" aria-hidden />}
          {title}
        </h3>
        {description && <p className="mt-0.5 text-[13px] text-fg-2">{description}</p>}
      </div>
      {action}
    </div>
  );
}

const tones = {
  neutral: "bg-surface-2 text-fg-2 border-line",
  gold: "bg-[color-mix(in_oklab,var(--gold)_12%,transparent)] text-gold border-[color-mix(in_oklab,var(--gold)_30%,transparent)]",
  success: "bg-[color-mix(in_oklab,var(--success)_12%,transparent)] text-success border-[color-mix(in_oklab,var(--success)_30%,transparent)]",
  danger: "bg-[color-mix(in_oklab,var(--danger)_12%,transparent)] text-danger border-[color-mix(in_oklab,var(--danger)_30%,transparent)]",
  warning: "bg-[color-mix(in_oklab,var(--warning)_12%,transparent)] text-warning border-[color-mix(in_oklab,var(--warning)_30%,transparent)]",
  info: "bg-[color-mix(in_oklab,var(--info)_12%,transparent)] text-info border-[color-mix(in_oklab,var(--info)_30%,transparent)]",
};
export type Tone = keyof typeof tones;

export function Badge({ tone = "neutral", children, className }: { tone?: Tone; children: ReactNode; className?: string }) {
  return <span className={cn("inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-semibold", tones[tone], className)}>{children}</span>;
}

export function Progress({ value, className, tone = "gold", label }: { value: number; className?: string; tone?: "gold" | "success" | "danger"; label?: string }) {
  const v = Math.max(0, Math.min(100, value));
  const color = { gold: "bg-gold", success: "bg-success", danger: "bg-danger" }[tone];
  return (
    <div className={cn("h-1.5 w-full overflow-hidden rounded-full bg-surface-2 border border-line", className)} role="progressbar" aria-valuenow={Math.round(v)} aria-valuemin={0} aria-valuemax={100} aria-label={label}>
      <div className={cn("h-full rounded-full transition-[width] duration-500", color)} style={{ width: `${v}%` }} />
    </div>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn("animate-pulse rounded-lg bg-surface-2", className)} />;
}

export function Spinner({ className }: { className?: string }) {
  return <Loader2 className={cn("size-5 animate-spin text-gold", className)} aria-label="Loading" />;
}

export function EmptyState({ icon: Icon, title, description, action }: { icon: LucideIcon; title: string; description?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center px-6 py-14 text-center">
      <div className="mb-4 grid size-12 place-items-center rounded-2xl border border-line bg-surface-2">
        <Icon className="size-5 text-gold" aria-hidden />
      </div>
      <p className="font-semibold text-fg">{title}</p>
      {description && <p className="mt-1 max-w-md text-sm text-fg-2">{description}</p>}
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}

/** A list or page that could not be loaded. Never shown as "empty", which would look like lost data. */
export function LoadError({ what, error, onRetry }: { what: string; error?: unknown; onRetry: () => void }) {
  return (
    <div role="alert">
      <EmptyState icon={CloudOff} title={`${what} could not be loaded`} description={(error as Error | null)?.message ?? "The server did not respond. Your saved data is safe."}
        action={<Button variant="secondary" onClick={onRetry}>Try again</Button>} />
    </div>
  );
}

export function PageHeader({ title, description, actions, eyebrow }: { title: string; description?: ReactNode; actions?: ReactNode; eyebrow?: string }) {
  return (
    <div className="mb-7 flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
      <div>
        {eyebrow && <p className="eyebrow mb-2">{eyebrow}</p>}
        <h1 className="text-2xl font-semibold text-fg sm:text-[28px]">{title}</h1>
        {description && <p className="mt-1.5 max-w-2xl text-sm text-fg-2">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function Stat({ label, value, sub, icon: Icon }: { label: string; value: ReactNode; sub?: ReactNode; icon?: LucideIcon }) {
  return (
    <Card className="p-4">
      <div className="flex items-center justify-between">
        <p className="text-[12px] font-medium text-fg-2">{label}</p>
        {Icon && <Icon className="size-4 text-gold-muted" aria-hidden />}
      </div>
      <p className="mt-2 text-2xl font-semibold tabular-nums text-fg">{value}</p>
      {sub && <p className="mt-0.5 text-xs text-fg-3">{sub}</p>}
    </Card>
  );
}

export function Switch({ checked, onCheckedChange, label, disabled }: { checked: boolean; onCheckedChange: (v: boolean) => void; label: string; disabled?: boolean }) {
  return (
    <SwitchPrimitive.Root checked={checked} onCheckedChange={onCheckedChange} aria-label={label} disabled={disabled}
      className="relative h-6 w-11 shrink-0 cursor-pointer rounded-full border border-line-strong bg-surface-2 transition-colors data-[state=checked]:border-gold data-[state=checked]:bg-gold disabled:opacity-50">
      <SwitchPrimitive.Thumb className="block size-4.5 translate-x-0.5 rounded-full bg-fg-2 shadow transition-transform data-[state=checked]:translate-x-[22px] data-[state=checked]:bg-[#14110b]" />
    </SwitchPrimitive.Root>
  );
}

export function Dialog({ open, onOpenChange, title, description, children, footer, wide }: {
  open: boolean; onOpenChange: (o: boolean) => void; title: string; description?: ReactNode; children?: ReactNode; footer?: ReactNode; wide?: boolean;
}) {
  return (
    <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-50 bg-black/55 backdrop-blur-sm data-[state=open]:animate-in" />
        <DialogPrimitive.Content className={cn("fixed left-1/2 top-1/2 z-50 max-h-[90vh] w-[calc(100vw-2rem)] -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-2xl border border-line-strong bg-surface p-6 shadow-2xl scrollbar-thin", wide ? "max-w-3xl" : "max-w-lg")}>
          <div className="mb-4 pr-8">
            <DialogPrimitive.Title className="text-lg font-semibold text-fg">{title}</DialogPrimitive.Title>
            {description ? <DialogPrimitive.Description className="mt-1 text-sm text-fg-2">{description}</DialogPrimitive.Description> : <DialogPrimitive.Description className="sr-only">{title}</DialogPrimitive.Description>}
          </div>
          {children}
          {footer && <div className="mt-6 flex flex-wrap justify-end gap-2">{footer}</div>}
          <DialogPrimitive.Close className="absolute right-4 top-4 rounded-lg p-1.5 text-fg-3 hover:bg-surface-2 hover:text-fg" aria-label="Close">
            <X className="size-4" />
          </DialogPrimitive.Close>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}

export const Tabs = TabsPrimitive.Root;
export function TabsList({ children, className }: { children: ReactNode; className?: string }) {
  return <TabsPrimitive.List className={cn("inline-flex flex-wrap gap-1 rounded-xl border border-line bg-surface-2 p-1", className)}>{children}</TabsPrimitive.List>;
}
export function TabsTrigger({ value, children }: { value: string; children: ReactNode }) {
  return (
    <TabsPrimitive.Trigger value={value}
      className="rounded-lg px-3 py-1.5 text-[13px] font-medium text-fg-2 transition-colors hover:text-fg data-[state=active]:bg-surface data-[state=active]:text-gold data-[state=active]:shadow-sm">
      {children}
    </TabsPrimitive.Trigger>
  );
}
export const TabsContent = TabsPrimitive.Content;

/** Segmented single-choice control (keyboard accessible radio group). */
export function Segmented<T extends string>({ value, onChange, options, label }: { value: T; onChange: (v: T) => void; options: { value: T; label: ReactNode }[]; label: string }) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex flex-wrap gap-1 rounded-xl border border-line bg-surface-2 p-1">
      {options.map((o) => (
        <button key={o.value} type="button" role="radio" aria-checked={value === o.value} onClick={() => onChange(o.value)}
          className={cn("rounded-lg px-3 py-1.5 text-[13px] font-medium transition-colors", value === o.value ? "bg-surface text-gold shadow-sm" : "text-fg-2 hover:text-fg")}>
          {o.label}
        </button>
      ))}
    </div>
  );
}
