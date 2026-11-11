import { BarChart3, Bot, CalendarDays, CheckCircle2, History, LayoutDashboard, Library, Menu, Moon, PlaySquare, Settings, Sun, Tv2, UploadCloud, ListVideo, X, Sparkles } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { useLiveJobs, useQueue, useSettings, useStats, useYouTube } from "@/hooks/useApi";
import { cn } from "@/utils/format";

const NAV = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/library", label: "Video Library", icon: Library },
  { to: "/import", label: "Import Videos", icon: UploadCloud },
  { to: "/studio", label: "AI Metadata Studio", icon: Sparkles },
  { to: "/approvals", label: "Approval Queue", icon: CheckCircle2, badge: "approvals" },
  { to: "/queue", label: "Upload Queue", icon: ListVideo, badge: "queue" },
  { to: "/calendar", label: "Publishing Calendar", icon: CalendarDays },
  { to: "/history", label: "Upload History", icon: History },
  { to: "/analytics", label: "Analytics", icon: BarChart3 },
  { to: "/channel", label: "YouTube Channel", icon: Tv2 },
  { to: "/ai-settings", label: "AI Settings", icon: Bot },
  { to: "/settings", label: "Application Settings", icon: Settings },
];

function useTheme() {
  const [dark, setDark] = useState(() => (localStorage.getItem("theme") ?? "dark") === "dark");
  useEffect(() => { document.documentElement.classList.toggle("dark", dark); localStorage.setItem("theme", dark ? "dark" : "light"); }, [dark]);
  return [dark, setDark] as const;
}

export default function AppLayout() {
  const [open, setOpen] = useState(false);
  const [dark, setDark] = useTheme();
  const loc = useLocation(); const nav = useNavigate();
  const stats = useStats(); const yt = useYouTube(); const q = useQueue(); const settings = useSettings();
  useLiveJobs();
  useEffect(() => setOpen(false), [loc.pathname]);
  useEffect(() => { if (settings.data && !settings.data.settings.onboarding_complete && loc.pathname !== "/welcome") nav("/welcome", { replace: true }); }, [settings.data, loc.pathname, nav]);
  const counts: Record<string, number | undefined> = { approvals: stats.data?.totals.pending_approval, queue: (stats.data?.totals.queued ?? 0) + (stats.data?.totals.uploading ?? 0) };
  const active = q.data?.jobs.find((j) => j.status === "UPLOADING");

  const sidebar = (
    <nav aria-label="Main" className="flex h-full flex-col">
      <Link to="/" className="mb-6 flex items-center gap-3 px-2">
        <span className="grid h-9 w-9 place-items-center rounded-xl bg-gradient-to-br from-[#9a9bff] to-[#5b5bf0] shadow-[0_8px_24px_-8px_#6b6cff]"><PlaySquare className="h-5 w-5 text-white" /></span>
        <span className="leading-tight"><span className="block text-[15px] font-semibold tracking-tight">Automation Studio</span><span className="block text-[11px] text-muted">for YouTube creators</span></span>
      </Link>
      <ul className="flex-1 space-y-0.5 overflow-y-auto pr-1">
        {NAV.map((n) => {
          const c = n.badge ? counts[n.badge] : undefined;
          return (
            <li key={n.to}>
              <NavLink to={n.to} end={n.end} className={({ isActive }) => cn("group flex items-center gap-3 rounded-xl px-3 py-2 text-[13.5px] font-medium transition-colors", isActive ? "bg-accent/14 text-fg shadow-[inset_0_0_0_1px_color-mix(in_srgb,var(--accent)_28%,transparent)]" : "text-muted hover:bg-surface-2 hover:text-fg")}>
                {({ isActive }) => (<><n.icon className={cn("h-[18px] w-[18px]", isActive ? "text-accent" : "")} aria-hidden /><span className="flex-1">{n.label}</span>
                  {!!c && <span className="rounded-full bg-accent/20 px-2 text-[11px] font-semibold tabular-nums text-accent">{c}</span>}</>)}
              </NavLink>
            </li>
          );
        })}
      </ul>
      <div className="mt-4 rounded-xl border border-line bg-surface-2/60 p-3 text-xs">
        <div className="flex items-center gap-2"><span className={cn("h-2 w-2 rounded-full", yt.data?.connected ? "bg-ok" : "bg-warn")} />
          <span className="truncate font-medium">{yt.data?.connected ? yt.data.channel?.title : yt.data?.status === "NOT_CONNECTED" || !yt.data ? "No channel connected" : `Connection ${yt.data.status.toLowerCase()}`}</span></div>
        <p className="mt-1 text-muted">{yt.data?.connected ? "Ready to upload" : "Explore freely — uploading unlocks after you connect."}</p>
      </div>
    </nav>
  );

  return (
    <div className="flex min-h-full">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-[70] focus:rounded-lg focus:bg-accent focus:px-3 focus:py-2 focus:text-accent-fg">Skip to content</a>
      <aside className="sticky top-0 hidden h-screen w-[268px] shrink-0 border-r border-line bg-surface/70 p-4 backdrop-blur-xl lg:block">{sidebar}</aside>
      {open && <div className="fixed inset-0 z-40 bg-black/60 lg:hidden" onClick={() => setOpen(false)} />}
      <aside className={cn("fixed inset-y-0 left-0 z-50 w-[280px] border-r border-line bg-surface p-4 transition-transform lg:hidden", open ? "translate-x-0" : "-translate-x-full")} aria-hidden={!open}>{sidebar}</aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="sticky top-0 z-30 flex h-14 items-center gap-3 border-b border-line bg-bg/75 px-4 backdrop-blur-xl lg:px-8">
          <Button variant="ghost" size="icon" className="lg:hidden" aria-label={open ? "Close menu" : "Open menu"} onClick={() => setOpen(!open)}>{open ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}</Button>
          {active ? (
            <Link to="/queue" className="flex min-w-0 flex-1 items-center gap-3 rounded-xl border border-line bg-surface px-3 py-1.5 text-xs hover:border-accent/40" aria-label="View upload queue">
              <span className="h-2 w-2 shrink-0 animate-pulse rounded-full bg-accent" /><span className="truncate font-medium">Uploading “{active.title}”</span>
              <span className="ml-auto shrink-0 tabular-nums text-muted">{Math.round(active.progress_percent)}%</span>
            </Link>
          ) : <div className="flex-1" />}
          <Button variant="ghost" size="icon" aria-label={dark ? "Switch to light theme" : "Switch to dark theme"} onClick={() => setDark(!dark)}>{dark ? <Sun className="h-[18px] w-[18px]" /> : <Moon className="h-[18px] w-[18px]" />}</Button>
        </div>
        <main id="main" className="mx-auto w-full max-w-[1280px] flex-1 px-4 py-7 lg:px-8 lg:py-9"><Outlet /></main>
      </div>
    </div>
  );
}
