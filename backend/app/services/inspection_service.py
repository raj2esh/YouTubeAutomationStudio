from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..utils.video_utils import ffprobe, parse_fraction


@dataclass
class MediaInfo:
    duration_seconds: float | None
    width: int | None
    height: int | None
    aspect_ratio: float | None
    frame_rate: float | None
    video_codec: str | None
    audio_codec: str | None
    has_audio: bool
    has_video: bool
    container: str | None
    resolution: str | None


def inspect(path: Path) -> MediaInfo:
    data = ffprobe(path)
    streams = data.get("streams", [])
    v = next((s for s in streams if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")), None)
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    fmt = data.get("format", {})
    dur = None
    for cand in ((v or {}).get("duration"), fmt.get("duration")):
        try:
            if cand not in (None, "N/A"): dur = round(float(cand), 3); break
        except ValueError: pass
    w = h = None
    if v:
        w, h = v.get("width"), v.get("height")
        rot = 0
        for sd in v.get("side_data_list", []) or []:
            if "rotation" in sd: rot = int(sd["rotation"])
        rot = rot or int((v.get("tags") or {}).get("rotate", 0) or 0)
        if abs(rot) % 180 == 90 and w and h: w, h = h, w          # phone footage: stored landscape, displayed portrait
    ar = round(w / h, 4) if w and h else None
    fr = parse_fraction((v or {}).get("avg_frame_rate")) or parse_fraction((v or {}).get("r_frame_rate"))
    return MediaInfo(dur, w, h, ar, fr, (v or {}).get("codec_name"), (a or {}).get("codec_name"), a is not None, v is not None,
                     fmt.get("format_name"), f"{w}x{h}" if w and h else None)
