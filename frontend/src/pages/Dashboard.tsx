import { AlertTriangle, CheckCircle2, CloudUpload, Film, Loader2, Smartphone, UploadCloud, CalendarClock, ListVideo, Hourglass } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { Link } from "react-router-dom";
import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { VideoCard } from "@/components/VideoCard";
import { VideoThumb } from "@/components/VideoThumb";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { EmptyState, ErrorState, PageHeader, Skeleton } from "@/components/ui/misc";
import { useStats } from "@/hooks/useApi";
import { cn, shortDate } from "@/utils/format";
import { StatusBadge } from "@/components/ui/badge";

function Stat({ icon: Icon, label, value, tone, to }: { icon: LucideIcon; label: string; value: number; tone: string; to: string }) {
  return (
    <Link to={to} className="group rounded-2xl border border-line bg-surface p-4 transition-all hover:-translate-y-0.5 hover:border-accent/40">
      <div className="flex items-center justify-between"><span className="text-[13px] text-muted">{label}</span><span className={cn("grid h-8 w-8 place-items-center rounded-lg", tone)}><Icon className="h-4 w-4" /></span></div>
      <p className="mt-3 text-3xl font-semibold tabular-nums tracking-tight">{value}</p>
    </Link>
  );
}

export default function Dashboard() {
  const { data, isLoading, error, refetch } = useStats();
  if (error) return <ErrorState error={error} retry={refetch} />;
  const t = data?.totals;
  const empty = t && t.videos === 0;
  return (
    <>
      <PageHeader title="Dashboard" subtitle="Everything here is real data from your local library and upload history."
        actions={<Link to="/import"><Button variant="primary"><UploadCloud className="h-4 w-4" />Import videos</Button></Link>} />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        {isLoading || !t ? Array.from({ length: 8 }).map((_, i) => <Skeleton key={i} className="h-[106px] rounded-2xl" />) : (<>
          <Stat icon={Film} label="Total videos" value={t.videos} tone="bg-accent/15 text-accent" to="/library" />
          <Stat icon={Smartphone} label="Shorts" value={t.shorts} tone="bg-info/15 text-info" to="/library?classification=SHORT" />
          <Stat icon={Hourglass} label="Pending approval" value={t.pending_approval} tone="bg-warn/15 text-warn" to="/approvals" />
          <Stat icon={ListVideo} label="Queued uploads" value={t.queued} tone="bg-info/15 text-info" to="/queue" />
          <Stat icon={Loader2} label="Uploading now" value={t.uploading} tone="bg-accent/15 text-accent" to="/queue" />
          <Stat icon={CheckCircle2} label="Uploaded" value={t.uploaded} tone="bg-ok/15 text-ok" to="/history" />
          <Stat icon={AlertTriangle} label="Failed uploads" value={t.failed} tone="bg-bad/15 text-bad" to="/queue" />
          <Stat icon={CalendarClock} label="Scheduled" value={t.scheduled} tone="bg-info/15 text-info" to="/calendar" />
        </>)}
      </div>

      {empty ? (
        <div className="mt-8"><EmptyState icon={CloudUpload} title="Your library is empty" body="Import a few videos to get started. Nothing is uploaded until you review and approve each one." action={<Link to="/import"><Button variant="primary">Import your first video</Button></Link>} /></div>
      ) : (
        <div className="mt-6 grid gap-6 lg:grid-cols-3">
          <Card className="lg:col-span-2">
            <CardHeader title="Upload activity" subtitle="Completed uploads, last 14 days" />
            <CardBody className="h-60 pt-3">
              {isLoading ? <Skeleton className="h-full" /> : (
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={data!.upload_activity} margin={{ left: -22, right: 6, top: 8 }}>
                    <defs><linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="var(--accent)" stopOpacity={0.45} /><stop offset="100%" stopColor="var(--accent)" stopOpacity={0} /></linearGradient></defs>
                    <CartesianGrid stroke="var(--line)" vertical={false} />
                    <XAxis dataKey="date" tickFormatter={shortDate} tick={{ fill: "var(--muted)", fontSize: 11 }} axisLine={false} tickLine={false} interval={2} />
                    <YAxis allowDecimals={false} tick={{ fill: "var(--muted)", fontSize: 11 }} axisLine={false} tickLine={false} />
                    <Tooltip contentStyle={{ background: "var(--surface-2)", border: "1px solid var(--line)", borderRadius: 12, fontSize: 12 }} labelFormatter={(l) => shortDate(String(l))} />
                    <Area type="monotone" dataKey="uploads" stroke="var(--accent)" strokeWidth={2} fill="url(#g)" />
                  </AreaChart>
                </ResponsiveContainer>)}
            </CardBody>
          </Card>
          <Card>
            <CardHeader title="Upcoming scheduled" subtitle={data ? `Times shown in ${data.timezone}` : undefined} action={<Link to="/calendar" className="text-xs text-accent hover:underline">Calendar</Link>} />
            <CardBody className="space-y-3 pt-3">
              {isLoading ? <Skeleton className="h-16" /> : data!.upcoming.length === 0 ? <p className="py-6 text-center text-sm text-muted">Nothing scheduled.</p> : data!.upcoming.map((s) => (
                <Link key={s.id} to={`/approvals/${s.video_id}`} className="block rounded-xl border border-line bg-surface-2/50 p-3 hover:border-accent/40"><p className="truncate text-sm font-medium">{s.title}</p><p className="mt-0.5 text-xs text-muted">{s.display_time}</p></Link>))}
            </CardBody>
          </Card>
          <Card className="lg:col-span-2">
            <CardHeader title="Recent videos" action={<Link to="/library" className="text-xs text-accent hover:underline">View library</Link>} />
            <CardBody className="grid gap-3 pt-3 sm:grid-cols-2 xl:grid-cols-3">{isLoading ? Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-52" />) : data!.recent_videos.slice(0, 3).map((v) => <VideoCard key={v.id} video={v} />)}</CardBody>
          </Card>
          <Card>
            <CardHeader title="Pending approvals" action={<Link to="/approvals" className="text-xs text-accent hover:underline">Open queue</Link>} />
            <CardBody className="space-y-2.5 pt-3">
              {isLoading ? <Skeleton className="h-16" /> : data!.pending_approvals.length === 0 ? <p className="py-6 text-center text-sm text-muted">Nothing waiting for review.</p> : data!.pending_approvals.map((v) => (
                <Link key={v.id} to={`/approvals/${v.id}`} className="flex items-center gap-3 rounded-xl border border-line bg-surface-2/50 p-2 hover:border-accent/40">
                  <VideoThumb video={v} className="w-20 shrink-0" showDuration={false} /><div className="min-w-0"><p className="truncate text-sm font-medium">{v.title || v.original_filename}</p><StatusBadge status={v.status} /></div></Link>))}
            </CardBody>
          </Card>
        </div>
      )}
    </>
  );
}
