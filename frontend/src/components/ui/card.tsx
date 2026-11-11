import type { HTMLAttributes, ReactNode } from "react";
import { cn } from "@/utils/format";

export const Card = ({ className, ...p }: HTMLAttributes<HTMLDivElement>) => <div className={cn("card-surface rounded-2xl", className)} {...p} />;
export function CardHeader({ title, subtitle, action, className }: { title: ReactNode; subtitle?: ReactNode; action?: ReactNode; className?: string }) {
  return (
    <div className={cn("flex items-start justify-between gap-4 px-5 pt-5", className)}>
      <div className="min-w-0"><h2 className="text-[15px] font-semibold tracking-tight">{title}</h2>{subtitle && <p className="mt-0.5 text-[13px] text-muted">{subtitle}</p>}</div>
      {action}
    </div>
  );
}
export const CardBody = ({ className, ...p }: HTMLAttributes<HTMLDivElement>) => <div className={cn("p-5", className)} {...p} />;
