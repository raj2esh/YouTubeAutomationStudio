import { Film } from "lucide-react";
import { mediaUrl } from "@/services/api";
import { cn, duration } from "@/utils/format";
import type { Video } from "@/types/api";

export function VideoThumb({ video, className, showDuration = true }: { video: Pick<Video, "id" | "has_thumbnail" | "duration_seconds" | "classification" | "updated_at">; className?: string; showDuration?: boolean }) {
  const vertical = video.classification === "SHORT";
  return (
    <div className={cn("relative aspect-video overflow-hidden rounded-xl bg-surface-2", className)}>
      {video.has_thumbnail ? (
        <img src={mediaUrl.thumb(video.id, video.updated_at)} alt="" loading="lazy" className={cn("h-full w-full", vertical ? "object-contain bg-black/70" : "object-cover")} />
      ) : (
        <div className="grid h-full w-full place-items-center text-muted"><Film className="h-7 w-7" /></div>
      )}
      {showDuration && video.duration_seconds != null && <span className="absolute bottom-1.5 right-1.5 rounded-md bg-black/75 px-1.5 py-0.5 text-[11px] font-medium tabular-nums text-white">{duration(video.duration_seconds)}</span>}
    </div>
  );
}
