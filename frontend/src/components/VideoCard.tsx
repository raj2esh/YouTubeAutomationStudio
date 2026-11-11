import { Link } from "react-router-dom";
import { Badge, StatusBadge } from "@/components/ui/badge";
import { VideoThumb } from "@/components/VideoThumb";
import { cn, duration, TYPE_LABEL } from "@/utils/format";
import type { Video } from "@/types/api";

export function nextRoute(v: Video): string {
  return ["METADATA_READY", "PENDING_APPROVAL", "APPROVED", "QUEUED", "UPLOADING", "UPLOADED", "SCHEDULED", "PUBLISHED", "REJECTED"].includes(v.status) ? `/approvals/${v.id}` : `/studio/${v.id}`;
}

export function VideoCard({ video, selected, onSelect, to }: { video: Video; selected?: boolean; onSelect?: (id: string) => void; to?: string }) {
  return (
    <div className={cn("group relative rounded-2xl border bg-surface p-3 transition-all hover:-translate-y-0.5 hover:border-accent/40 hover:shadow-lg", selected ? "border-accent ring-2 ring-accent/30" : "border-line")}>
      {onSelect && (
        <input type="checkbox" aria-label={`Select ${video.title ?? video.original_filename}`} checked={!!selected} onChange={() => onSelect(video.id)}
          className="absolute left-5 top-5 z-10 h-4 w-4 accent-[var(--accent)] opacity-0 transition-opacity focus:opacity-100 group-hover:opacity-100 data-[on=true]:opacity-100" data-on={selected} />
      )}
      <Link to={to ?? nextRoute(video)} className="block focus-visible:outline-offset-4">
        <VideoThumb video={video} />
        <div className="mt-3 space-y-2 px-0.5">
          <h3 className="line-clamp-2 min-h-[2.5rem] text-sm font-medium leading-snug">{video.title || video.original_filename}</h3>
          <div className="flex flex-wrap items-center gap-1.5"><StatusBadge status={video.status} /><Badge tone={video.classification === "SHORT" ? "accent" : "neutral"}>{TYPE_LABEL[video.classification]}</Badge></div>
          <p className="text-xs text-muted">{video.resolution ?? "—"} · {duration(video.duration_seconds)}</p>
        </div>
      </Link>
    </div>
  );
}
