import type { ReactNode } from "react";
import { cn, STATUS_LABEL, STATUS_TONE, type Tone } from "@/utils/format";

const tones: Record<Tone, string> = {
  neutral: "bg-surface-2 text-muted border-line", ok: "bg-ok/12 text-ok border-ok/25", warn: "bg-warn/12 text-warn border-warn/25",
  bad: "bg-bad/12 text-bad border-bad/25", info: "bg-info/12 text-info border-info/25", accent: "bg-accent/14 text-accent border-accent/30",
};
export const Badge = ({ tone = "neutral", children, className, dot }: { tone?: Tone; children: ReactNode; className?: string; dot?: boolean }) => (
  <span className={cn("inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium leading-5", tones[tone], className)}>
    {dot && <span className="h-1.5 w-1.5 rounded-full bg-current" aria-hidden />}{children}
  </span>
);
export const StatusBadge = ({ status }: { status: string }) => <Badge tone={STATUS_TONE[status] ?? "neutral"} dot>{STATUS_LABEL[status] ?? status}</Badge>;
