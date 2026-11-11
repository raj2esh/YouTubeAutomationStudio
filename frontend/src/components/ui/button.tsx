import { cva, type VariantProps } from "class-variance-authority";
import { forwardRef, type ButtonHTMLAttributes } from "react";
import { Loader2 } from "lucide-react";
import { cn } from "@/utils/format";

const button = cva("inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-xl text-sm font-medium transition-all duration-150 disabled:pointer-events-none disabled:opacity-45 active:scale-[0.98] select-none", {
  variants: {
    variant: {
      primary: "bg-accent text-accent-fg shadow-[0_1px_0_rgba(255,255,255,0.25)_inset,0_6px_18px_-8px_var(--accent)] hover:brightness-110",
      secondary: "bg-surface-2 text-fg border border-line hover:bg-[color-mix(in_srgb,var(--surface-2)_82%,var(--fg)_6%)]",
      ghost: "text-muted hover:text-fg hover:bg-surface-2",
      danger: "bg-bad/15 text-bad border border-bad/30 hover:bg-bad/25",
      ok: "bg-ok/15 text-ok border border-ok/30 hover:bg-ok/25",
    },
    size: { sm: "h-8 px-3 text-[13px]", md: "h-9 px-4", lg: "h-11 px-6 text-[15px]", icon: "h-9 w-9" },
  },
  defaultVariants: { variant: "secondary", size: "md" },
});

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement>, VariantProps<typeof button> { loading?: boolean }
export const Button = forwardRef<HTMLButtonElement, ButtonProps>(({ className, variant, size, loading, children, disabled, ...p }, ref) => (
  <button ref={ref} className={cn(button({ variant, size }), className)} disabled={disabled || loading} {...p}>
    {loading && <Loader2 className="h-4 w-4 animate-spin" aria-hidden />}{children}
  </button>
));
Button.displayName = "Button";
