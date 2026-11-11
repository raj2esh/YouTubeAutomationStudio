import { forwardRef, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from "react";
import { cn } from "@/utils/format";

const base = "w-full rounded-xl border border-line bg-surface-2 px-3.5 text-sm text-fg placeholder:text-muted/70 transition-colors focus:border-accent/60 focus:outline-none focus:ring-2 focus:ring-accent/25 disabled:opacity-50";
export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement> & { invalid?: boolean }>(({ className, invalid, ...p }, ref) => (
  <input ref={ref} className={cn(base, "h-10", invalid && "border-bad/60 focus:border-bad focus:ring-bad/25", className)} aria-invalid={invalid || undefined} {...p} />));
Input.displayName = "Input";
export const Textarea = forwardRef<HTMLTextAreaElement, TextareaHTMLAttributes<HTMLTextAreaElement> & { invalid?: boolean }>(({ className, invalid, ...p }, ref) => (
  <textarea ref={ref} className={cn(base, "min-h-24 resize-y py-2.5 leading-relaxed", invalid && "border-bad/60 focus:border-bad focus:ring-bad/25", className)} aria-invalid={invalid || undefined} {...p} />));
Textarea.displayName = "Textarea";
export const Select = forwardRef<HTMLSelectElement, SelectHTMLAttributes<HTMLSelectElement>>(({ className, children, ...p }, ref) => (
  <select ref={ref} className={cn(base, "h-10 appearance-none bg-[length:16px] bg-[right_10px_center] bg-no-repeat pr-9 [background-image:url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%238b93a7' stroke-width='2'%3E%3Cpath d='m6 9 6 6 6-6'/%3E%3C/svg%3E\")]", className)} {...p}>{children}</select>));
Select.displayName = "Select";

export function Field({ label, hint, error, children, htmlFor, count }: { label: string; hint?: ReactNode; error?: string; children: ReactNode; htmlFor?: string; count?: ReactNode }) {
  return (
    <div className="space-y-1.5">
      <div className="flex items-baseline justify-between gap-3">
        <label htmlFor={htmlFor} className="text-[13px] font-medium">{label}</label>
        {count && <span className="text-xs tabular-nums text-muted">{count}</span>}
      </div>
      {children}
      {error ? <p role="alert" className="text-xs text-bad">{error}</p> : hint ? <p className="text-xs text-muted">{hint}</p> : null}
    </div>
  );
}

export function Switch({ checked, onChange, label, id }: { checked: boolean; onChange: (v: boolean) => void; label: string; id?: string }) {
  return (
    <button type="button" role="switch" id={id} aria-checked={checked} aria-label={label} onClick={() => onChange(!checked)}
      className={cn("relative h-6 w-11 shrink-0 rounded-full border border-line transition-colors", checked ? "bg-accent" : "bg-surface-2")}>
      <span className={cn("absolute top-0.5 h-[18px] w-[18px] rounded-full bg-white shadow transition-all", checked ? "left-[23px]" : "left-0.5")} />
    </button>
  );
}
