import { AlertCircle, CheckCircle2, X } from "lucide-react";
import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
import { cn } from "@/utils/format";

interface Toast { id: number; tone: "ok" | "bad" | "info"; title: string; body?: string }
const Ctx = createContext<{ show: (t: Omit<Toast, "id">) => void }>({ show: () => {} });
export const useToast = () => useContext(Ctx);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<Toast[]>([]);
  const show = useCallback((t: Omit<Toast, "id">) => {
    const id = Date.now() + Math.random(); setItems((s) => [...s, { ...t, id }]);
    setTimeout(() => setItems((s) => s.filter((x) => x.id !== id)), t.tone === "bad" ? 9000 : 4500);
  }, []);
  const v = useMemo(() => ({ show }), [show]);
  return (
    <Ctx.Provider value={v}>
      {children}
      <div className="pointer-events-none fixed bottom-5 right-5 z-[60] flex w-[min(92vw,380px)] flex-col gap-2" aria-live="polite">
        {items.map((t) => (
          <div key={t.id} className={cn("pop pointer-events-auto flex gap-3 rounded-xl border bg-surface p-3.5 shadow-xl", t.tone === "bad" ? "border-bad/40" : t.tone === "ok" ? "border-ok/40" : "border-line")}>
            {t.tone === "bad" ? <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-bad" /> : <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-ok" />}
            <div className="min-w-0 flex-1 text-sm"><p className="font-medium">{t.title}</p>{t.body && <p className="mt-0.5 text-[13px] text-muted">{t.body}</p>}</div>
            <button aria-label="Dismiss" onClick={() => setItems((s) => s.filter((x) => x.id !== t.id))} className="text-muted hover:text-fg"><X className="h-4 w-4" /></button>
          </div>
        ))}
      </div>
    </Ctx.Provider>
  );
}
