import { Grid2x2, LayoutList, Search, Trash2, UploadCloud, Film } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { VideoCard, nextRoute } from "@/components/VideoCard";
import { VideoThumb } from "@/components/VideoThumb";
import { Badge, StatusBadge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input, Select } from "@/components/ui/form";
import { Modal } from "@/components/ui/dialog";
import { EmptyState, ErrorState, PageHeader, Skeleton } from "@/components/ui/misc";
import { useAction, useVideos } from "@/hooks/useApi";
import { api } from "@/services/api";
import { bytes, duration, STATUS_LABEL, TYPE_LABEL } from "@/utils/format";

export default function Library() {
  const [params, setParams] = useSearchParams();
  const [view, setView] = useState<"grid" | "list">((localStorage.getItem("libview") as "grid" | "list") ?? "grid");
  const [q, setQ] = useState(params.get("q") ?? ""); const [status, setStatus] = useState(params.get("status") ?? ""); const [cls, setCls] = useState(params.get("classification") ?? "");
  const [sort, setSort] = useState("created_desc"); const [page, setPage] = useState(1);
  const [sel, setSel] = useState<string[]>([]); const [confirm, setConfirm] = useState(false);
  const { data, isLoading, error, refetch } = useVideos({ q, status, classification: cls, sort, page, page_size: 24 });
  const del = useAction((ids: string[]) => Promise.all(ids.map((id) => api.del(`/videos/${id}`))), { success: "Removed from the library (files on disk were kept).", onSuccess: () => { setSel([]); setConfirm(false); } });
  const toggle = (id: string) => setSel((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]));
  const setView2 = (v: "grid" | "list") => { setView(v); localStorage.setItem("libview", v); };
  const sync = (k: string, v: string) => { const p = new URLSearchParams(params); v ? p.set(k, v) : p.delete(k); setParams(p, { replace: true }); };
  const pages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;

  return (
    <>
      <PageHeader title="Video library" subtitle={data ? `${data.total} video${data.total === 1 ? "" : "s"}` : " "} actions={<Link to="/import"><Button variant="primary"><UploadCloud className="h-4 w-4" />Import</Button></Link>} />
      <div className="mb-5 flex flex-wrap items-center gap-2.5">
        <div className="relative min-w-[220px] flex-1"><Search className="pointer-events-none absolute left-3.5 top-3 h-4 w-4 text-muted" /><Input aria-label="Search videos" className="pl-10" placeholder="Search by filename or topic…" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); sync("q", e.target.value); }} /></div>
        <Select aria-label="Filter by status" className="w-44" value={status} onChange={(e) => { setStatus(e.target.value); setPage(1); sync("status", e.target.value); }}>
          <option value="">All statuses</option>{Object.entries(STATUS_LABEL).filter(([k]) => !["RETRY_WAIT", "PAUSED", "VERIFYING", "COMPLETED", "PENDING_APPROVAL"].includes(k)).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select>
        <Select aria-label="Filter by type" className="w-36" value={cls} onChange={(e) => { setCls(e.target.value); setPage(1); sync("classification", e.target.value); }}>
          <option value="">All types</option>{Object.entries(TYPE_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select>
        <Select aria-label="Sort" className="w-40" value={sort} onChange={(e) => setSort(e.target.value)}>
          <option value="created_desc">Newest first</option><option value="created_asc">Oldest first</option><option value="name">Name</option><option value="duration_desc">Longest</option><option value="size_desc">Largest</option></Select>
        <div className="inline-flex rounded-xl border border-line bg-surface-2 p-1" role="group" aria-label="View">
          <Button size="icon" variant={view === "grid" ? "secondary" : "ghost"} className="h-7 w-8" aria-pressed={view === "grid"} aria-label="Grid view" onClick={() => setView2("grid")}><Grid2x2 className="h-4 w-4" /></Button>
          <Button size="icon" variant={view === "list" ? "secondary" : "ghost"} className="h-7 w-8" aria-pressed={view === "list"} aria-label="List view" onClick={() => setView2("list")}><LayoutList className="h-4 w-4" /></Button></div>
      </div>

      {sel.length > 0 && (
        <div className="pop sticky top-16 z-20 mb-4 flex items-center gap-3 rounded-xl border border-accent/40 bg-surface px-4 py-2.5 shadow-lg">
          <span className="text-sm font-medium">{sel.length} selected</span><div className="flex-1" />
          <Button size="sm" variant="ghost" onClick={() => setSel([])}>Clear</Button><Button size="sm" variant="danger" onClick={() => setConfirm(true)}><Trash2 className="h-3.5 w-3.5" />Remove from library</Button>
        </div>)}

      {error ? <ErrorState error={error} retry={refetch} /> : isLoading ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">{Array.from({ length: 8 }).map((_, i) => <Skeleton key={i} className="h-64 rounded-2xl" />)}</div>
      ) : data!.items.length === 0 ? (
        <EmptyState icon={Film} title={q || status || cls ? "No videos match your filters" : "No videos yet"} body={q || status || cls ? "Try clearing the filters." : "Import videos to start building your library."} action={!(q || status || cls) && <Link to="/import"><Button variant="primary">Import videos</Button></Link>} />
      ) : view === "grid" ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">{data!.items.map((v) => <VideoCard key={v.id} video={v} selected={sel.includes(v.id)} onSelect={toggle} />)}</div>
      ) : (
        <div className="overflow-hidden rounded-2xl border border-line bg-surface">
          <table className="w-full text-left text-sm"><thead className="border-b border-line text-xs uppercase tracking-wide text-muted"><tr><th className="w-10 p-3" /><th className="p-3">Video</th><th className="hidden p-3 md:table-cell">Type</th><th className="p-3">Status</th><th className="hidden p-3 lg:table-cell">Resolution</th><th className="hidden p-3 lg:table-cell">Duration</th><th className="hidden p-3 xl:table-cell">Size</th></tr></thead>
            <tbody>{data!.items.map((v) => (
              <tr key={v.id} className="border-b border-line/60 last:border-0 hover:bg-surface-2/50">
                <td className="p-3"><input type="checkbox" aria-label={`Select ${v.original_filename}`} checked={sel.includes(v.id)} onChange={() => toggle(v.id)} className="h-4 w-4 accent-[var(--accent)]" /></td>
                <td className="p-3"><Link to={nextRoute(v)} className="flex items-center gap-3"><VideoThumb video={v} className="w-24 shrink-0" showDuration={false} /><span className="line-clamp-2 font-medium">{v.title || v.original_filename}</span></Link></td>
                <td className="hidden p-3 md:table-cell"><Badge tone={v.classification === "SHORT" ? "accent" : "neutral"}>{TYPE_LABEL[v.classification]}</Badge></td><td className="p-3"><StatusBadge status={v.status} /></td>
                <td className="hidden p-3 text-muted lg:table-cell">{v.resolution}</td><td className="hidden p-3 tabular-nums text-muted lg:table-cell">{duration(v.duration_seconds)}</td><td className="hidden p-3 text-muted xl:table-cell">{bytes(v.file_size)}</td></tr>))}</tbody></table>
        </div>)}

      {data && pages > 1 && <div className="mt-6 flex items-center justify-center gap-3 text-sm"><Button size="sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button><span className="text-muted">Page {page} of {pages}</span><Button size="sm" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</Button></div>}

      <Modal open={confirm} onOpenChange={setConfirm} title={`Remove ${sel.length} video${sel.length === 1 ? "" : "s"} from the library?`}
        description="This removes the records from Automation Studio only. Your original files are never deleted, and videos with an active upload cannot be removed."
        footer={<><Button onClick={() => setConfirm(false)}>Cancel</Button><Button variant="danger" loading={del.isPending} onClick={() => del.mutate(sel)}>Remove</Button></>} />
    </>
  );
}
