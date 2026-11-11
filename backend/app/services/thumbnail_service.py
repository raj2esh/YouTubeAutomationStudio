"""Preview thumbnails via FFmpeg and custom-thumbnail validation against the YouTube thumbnails.set limits
(JPEG/PNG, max 2 MB; 1280x720 / 16:9 recommended, minimum width 640)."""
from __future__ import annotations

import shutil
from pathlib import Path

from PIL import Image, UnidentifiedImageError

from ..config import get_settings
from ..errors import AppError, validation
from ..utils.file_utils import ALLOWED_IMAGE_EXTENSIONS, safe_filename, unique_path
from ..utils.video_utils import find_binary, run

MAX_THUMB_BYTES = 2 * 1024 * 1024
MIN_WIDTH = 640


def extract_frame(video: Path, out: Path, at_seconds: float, width: int = 1280) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    p = run([find_binary("ffmpeg"), "-y", "-v", "error", "-ss", f"{max(0.0, at_seconds):.3f}", "-i", str(video), "-frames:v", "1",
             "-vf", f"scale={width}:-2", "-q:v", "3", str(out)], timeout=60)
    if p.returncode != 0 or not out.exists():
        raise AppError("A preview frame could not be extracted from this video.", "media", "thumbnail_failed", 422)
    return out


def default_frame_time(duration: float | None) -> float:
    return min(max(1.0, (duration or 0) * 0.1), max(0.0, (duration or 1.0) - 0.1))


def validate_thumbnail(path: Path) -> dict:
    ext = path.suffix.lower()
    if ext not in ALLOWED_IMAGE_EXTENSIONS: raise validation("Thumbnails must be JPG or PNG images.")
    size = path.stat().st_size
    if size > MAX_THUMB_BYTES: raise validation(f"The thumbnail is {size / 1e6:.1f} MB; YouTube allows at most 2 MB.")
    try:
        with Image.open(path) as im:
            fmt, (w, h) = im.format, im.size
    except (UnidentifiedImageError, OSError):
        raise validation("This file is not a valid image.")
    if fmt not in ("JPEG", "PNG"): raise validation("Thumbnails must be JPG or PNG images.")
    if w < MIN_WIDTH: raise validation(f"The thumbnail is {w}px wide; at least {MIN_WIDTH}px is required (1280×720 recommended).")
    warn = None if abs(w / h - 16 / 9) < 0.02 else "Not 16:9; YouTube may crop it. 1280×720 is recommended."
    return {"width": w, "height": h, "format": fmt, "bytes": size, "warning": warn}


def store_custom(src: Path, video_id: str) -> Path:
    info = validate_thumbnail(src)  # raises on invalid
    dest = unique_path(get_settings().thumbnails_dir, f"{video_id}-custom{src.suffix.lower()}")
    shutil.copyfile(src, dest)
    return dest
