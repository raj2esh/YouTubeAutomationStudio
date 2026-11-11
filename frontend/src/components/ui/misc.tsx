import type { LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "@/utils/format";
import { Button } from "./button";

export const Skeleton = ({ className }: { className?: string }) => <div className={cn("skeleton", className)} aria-hidden />;

export function Progress({ value, indeterminate, tone = "accent", className }: { value: number; indeterminate?: boolean; tone?: "accent" | "ok" | "warn" | "bad"; className?: string }) {
  const color = { accent: "bg-accent", ok: "bg-ok", warn: "bg-warn", bad: "bg-bad" }[tone];
  return (
    <div role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={indeterminate ? undefined : Math.round(value)} className={cn("h-2 w-full overflow-hidden rounded-full bg-surface-2", className)}>
      <div className={cn("h-full rounded-full transition-[width] duration-500", color, indeterminate && "stripes w-full opacity-60")} style={indeterminate ? undefined : { width: `${Math.max(0, Math.min(100, value))}%` }} />
    </div>
  );
}

export function EmptyState({ icon: Icon, title, body, action }: { icon: LucideIcon; title: string; body?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center rounded-2xl border border-dashed border-line px-6 py-14 text-center">
      <div className="mb-4 grid h-12 w-12 place-items-center rounded-2xl bg-surface-2 text-muted"><Icon className="h-6 w-6" /></div>
      <h3 className="text-[15px] font-semibold">{title}</h3>
      {body && <p className="mt-1.5 max-w-sm text-sm text-muted">{body}</p>}
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}

export function ErrorState({ error, retry }: { error: Error; retry?: () => void }) {
  return (
    <div role="alert" className="rounded-2xl border border-bad/30 bg-bad/8 p-5 text-sm">
      <p className="font-medium text-bad">{error.message}</p>
      {retry && <Button className="mt-3" size="sm" onClick={retry}>Try again</Button>}
    </div>
  );
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="mb-7 flex flex-wrap items-end justify-between gap-4">
      <div><h1 className="text-[26px] font-semibold tracking-tight">{title}</h1>{subtitle && <p className="mt-1 text-sm text-muted">{subtitle}</p>}</div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}

export function Notice({ tone = "info", title, children }: { tone?: "info" | "warn" | "bad" | "ok"; title?: string; children: ReactNode }) {
  const c = { info: "border-info/30 bg-info/8 text-info", warn: "border-warn/30 bg-warn/8 text-warn", bad: "border-bad/30 bg-bad/8 text-bad", ok: "border-ok/30 bg-ok/8 text-ok" }[tone];
  return <div role={tone === "bad" ? "alert" : "status"} className={cn("rounded-xl border px-4 py-3 text-sm", c)}>{title && <p className="font-medium">{title}</p>}<div className={cn("text-fg/85", title && "mt-0.5")}>{children}</div></div>;
}

export function Tabs<T extends string>({ value, onChange, items }: { value: T; onChange: (v: T) => void; items: { id: T; label: string; count?: number }[] }) {
  return (
    <div role="tablist" className="inline-flex rounded-xl border border-line bg-surface-2 p-1">
      {items.map((i) => (
        <button key={i.id} role="tab" aria-selected={value === i.id} onClick={() => onChange(i.id)}
          className={cn("rounded-lg px-3.5 py-1.5 text-[13px] font-medium transition-colors", value === i.id ? "bg-surface text-fg shadow-sm" : "text-muted hover:text-fg")}>
          {i.label}{i.count !== undefined && <span className="ml-1.5 text-xs tabular-nums opacity-70">{i.count}</span>}
        </button>
      ))}
    </div>
  );
}
