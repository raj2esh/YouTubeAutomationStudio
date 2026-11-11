import { CheckCircle2, CopyX, FileVideo, FolderOpen, UploadCloud, XCircle } from "lucide-react";
import { useQueryClient } from "@tanstack/react-query";
import { useRef, useState, type DragEvent } from "react";
import { Link } from "react-router-dom";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardBody, CardHeader } from "@/components/ui/card";
import { Field, Input } from "@/components/ui/form";
import { Notice, PageHeader, Progress } from "@/components/ui/misc";
import { useToast } from "@/components/ui/toast";
import { ApiError, api, uploadWithProgress } from "@/services/api";
import type { ImportResult } from "@/types/api";
import { bytes, cn } from "@/utils/format";

const EXT = [".mp4", ".mov", ".mkv", ".webm", ".avi"];
interface Row { name: string; size: number; state: "waiting" | "uploading" | "done"; progress: number; result?: ImportResult; error?: string }

export default function ImportVideos() {
  const [rows, setRows] = useState<Row[]>([]); const [over, setOver] = useState(false); const [busy, setBusy] = useState(false); const [allowDup, setAllowDup] = useState(false);
  const [dir, setDir] = useState(""); const [dirBusy, setDirBusy] = useState(false); const [dirSummary, setDirSummary] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null); const folderRef = useRef<HTMLInputElement>(null);
  const qc = useQueryClient(); const toast = useToast();

  async function start(files: File[]) {
    const ok = files.filter((f) => EXT.some((e) => f.name.toLowerCase().endsWith(e)));
    const skipped = files.length - ok.length;
    if (skipped) toast.show({ tone: "info", title: `${skipped} file${skipped > 1 ? "s were" : " was"} skipped`, body: "Only MP4, MOV, MKV, WebM and AVI are supported." });
    if (!ok.length) return;
    const base = rows.length; setBusy(true);
    setRows((r) => [...r, ...ok.map((f): Row => ({ name: f.name, size: f.size, state: "waiting", progress: 0 }))]);
    for (let i = 0; i < ok.length; i++) {
      const idx = base + i; const f = ok[i]; const form = new FormData(); form.append("files", f, f.name); form.append("allow_duplicate", String(allowDup));
      setRows((r) => r.map((x, j) => (j === idx ? { ...x, state: "uploading" } : x)));
      try {
        const res = await uploadWithProgress<{ results: ImportResult[] }>("/videos/import", form, (l, t) => setRows((r) => r.map((x, j) => (j === idx ? { ...x, progress: (100 * l) / t } : x))));
        setRows((r) => r.map((x, j) => (j === idx ? { ...x, state: "done", progress: 100, result: res.results[0] } : x)));
      } catch (e) { setRows((r) => r.map((x, j) => (j === idx ? { ...x, state: "done", error: (e as ApiError).message } : x))); }
    }
    setBusy(false); qc.invalidateQueries();
  }
  const onDrop = (e: DragEvent) => { e.preventDefault(); setOver(false); void start(Array.from(e.dataTransfer.files)); };
  const done = rows.filter((r) => r.state === "done");
  const summary = { imported: done.filter((r) => r.result?.status === "imported").length, duplicate: done.filter((r) => r.result?.status === "duplicate").length, rejected: done.filter((r) => r.error || r.result?.status === "rejected").length };

  async function importDir() {
    setDirBusy(true); setDirSummary(null);
    try { const r = await api.post<{ summary: Record<string, number> }>("/videos/import-directory", { path: dir, recursive: false }); setDirSummary(`${r.summary.imported} imported, ${r.summary.duplicate} duplicate, ${r.summary.rejected} rejected`); qc.invalidateQueries(); }
    catch (e) { toast.show({ tone: "bad", title: (e as ApiError).message, body: "Directory import is limited to the inbox folder and folders you add under Application Settings." }); }
    finally { setDirBusy(false); }
  }

  return (
    <>
      <PageHeader title="Import videos" subtitle="Videos are inspected with FFprobe and copied into your library. Your originals are never modified or deleted." />
      <div onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={onDrop}
        className={cn("rounded-2xl border-2 border-dashed p-10 text-center transition-all", over ? "border-accent bg-accent/8 scale-[1.005]" : "border-line bg-surface/60")} data-testid="dropzone">
        <div className="mx-auto mb-4 grid h-14 w-14 place-items-center rounded-2xl bg-accent/15 text-accent"><UploadCloud className="h-7 w-7" /></div>
        <h2 className="text-lg font-semibold">Drag and drop videos here</h2><p className="mt-1 text-sm text-muted">MP4, MOV, MKV, WebM or AVI · multiple files and whole folders are supported</p>
        <div className="mt-5 flex flex-wrap justify-center gap-2.5">
          <Button variant="primary" onClick={() => fileRef.current?.click()}><FileVideo className="h-4 w-4" />Select files</Button>
          <Button onClick={() => folderRef.current?.click()}><FolderOpen className="h-4 w-4" />Select folder</Button></div>
        <input ref={fileRef} data-testid="file-input" type="file" multiple accept={EXT.join(",")} hidden onChange={(e) => { void start(Array.from(e.target.files ?? [])); e.target.value = ""; }} />
        <input ref={folderRef} type="file" hidden onChange={(e) => { void start(Array.from(e.target.files ?? [])); e.target.value = ""; }} {...({ webkitdirectory: "" } as object)} />
        <label className="mt-5 inline-flex cursor-pointer items-center gap-2 text-[13px] text-muted"><input type="checkbox" checked={allowDup} onChange={(e) => setAllowDup(e.target.checked)} className="accent-[var(--accent)]" />Import duplicates as another copy</label>
      </div>

      {rows.length > 0 && (
        <Card className="mt-6">
          <CardHeader title="Import progress" subtitle={busy ? "Uploading and inspecting…" : `${summary.imported} imported · ${summary.duplicate} duplicate · ${summary.rejected} rejected`}
            action={!busy && summary.imported > 0 ? <Link to="/library"><Button size="sm" variant="primary">Open library</Button></Link> : undefined} />
          <CardBody className="space-y-2 pt-3">
            {rows.map((r, i) => (
              <div key={i} className="rounded-xl border border-line bg-surface-2/50 p-3">
                <div className="flex items-center gap-3"><FileVideo className="h-5 w-5 shrink-0 text-muted" />
                  <div className="min-w-0 flex-1"><p className="truncate text-sm font-medium">{r.name}</p><p className="text-xs text-muted">{bytes(r.size)}</p></div>
                  {r.state === "waiting" && <Badge>Waiting</Badge>}{r.state === "uploading" && <Badge tone="accent">{r.progress < 100 ? `${Math.round(r.progress)}%` : "Inspecting…"}</Badge>}
                  {r.result?.status === "imported" && <Badge tone="ok"><CheckCircle2 className="h-3 w-3" />Imported · {r.result.video?.classification === "SHORT" ? "Short" : r.result.video?.classification === "LONG_FORM" ? "Long-form" : "Review type"}</Badge>}
                  {r.result?.status === "duplicate" && <Badge tone="warn"><CopyX className="h-3 w-3" />Duplicate</Badge>}
                  {(r.error || r.result?.status === "rejected") && <Badge tone="bad"><XCircle className="h-3 w-3" />Rejected</Badge>}</div>
                {r.state === "uploading" && <Progress className="mt-2.5" value={r.progress} />}
                {r.result?.status === "duplicate" && <p className="mt-2 text-xs text-muted">Identical to a video already in your library. <Link className="text-accent hover:underline" to={`/studio/${r.result.duplicate_of}`}>View existing</Link> or enable “Import duplicates as another copy”.</p>}
                {(r.error || r.result?.error) && <p className="mt-2 text-xs text-bad">{r.error ?? r.result?.error}</p>}
              </div>))}
          </CardBody>
        </Card>)}

      <Card className="mt-6">
        <CardHeader title="Import a folder on this computer" subtitle="Reads files in place from an approved folder (the inbox, or folders you allow in Application Settings)." />
        <CardBody className="space-y-3">
          <Field label="Folder path" htmlFor="dir"><Input id="dir" value={dir} onChange={(e) => setDir(e.target.value)} placeholder="/home/you/Videos/to-upload" /></Field>
          <div className="flex items-center gap-3"><Button onClick={importDir} disabled={!dir.trim()} loading={dirBusy}>Import folder</Button>{dirSummary && <span className="text-sm text-muted">{dirSummary}</span>}</div>
          <Notice>Shorts are detected locally (square/vertical, up to 3 minutes). YouTube makes the final decision, and its API provides no Shorts flag.</Notice>
        </CardBody>
      </Card>
    </>
  );
}
