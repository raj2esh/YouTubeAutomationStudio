from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

from ..errors import AppError

_bins: dict[str, str] = {}


def find_binary(name: str) -> str:
    """Locate ffmpeg/ffprobe: STUDIO_FFMPEG_DIR, system PATH, then the bundled static-ffmpeg package."""
    if name in _bins: return _bins[name]
    d = os.environ.get("STUDIO_FFMPEG_DIR")
    cand = str(Path(d) / name) if d else None
    found = cand if cand and Path(cand).exists() else shutil.which(name)
    if not found:
        try:
            import static_ffmpeg
            static_ffmpeg.add_paths()
            found = shutil.which(name)
        except Exception:  # noqa: BLE001
            found = None
    if not found:
        raise AppError(f"{name} was not found.", "media", "ffmpeg_missing", 500, suggested_action="Install FFmpeg or run scripts/setup.sh.")
    _bins[name] = found
    return found


def run(args: list[str], timeout: float = 120) -> subprocess.CompletedProcess:
    # argument arrays only; never a shell
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout, shell=False)


def parse_fraction(s: str | None) -> float | None:
    if not s or s in ("0/0", "N/A"): return None
    try:
        if "/" in s:
            a, b = s.split("/"); return round(float(a) / float(b), 3) if float(b) else None
        return round(float(s), 3)
    except ValueError:
        return None


def ffprobe(path: Path) -> dict:
    p = run([find_binary("ffprobe"), "-v", "error", "-print_format", "json", "-show_format", "-show_streams", "--", str(path)], timeout=60)
    if p.returncode != 0:
        raise AppError("This file could not be read as a video.", "media", "unreadable_media", 422, suggested_action="Check that the file is a valid, complete video.")
    try:
        return json.loads(p.stdout)
    except json.JSONDecodeError:
        raise AppError("This file could not be read as a video.", "media", "unreadable_media", 422)
