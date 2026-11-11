from __future__ import annotations

import hashlib
import re
from pathlib import Path

from ..errors import validation

ALLOWED_VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".webm", ".avi"}
ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png"}


def sha256_file(path: Path, chunk: int = 4 * 1024 * 1024) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while block := fh.read(chunk):
            h.update(block)
    return h.hexdigest()


def safe_filename(name: str) -> str:
    """Strip any directory part and unsafe characters; never return an empty or dot-leading name."""
    base = Path(name.replace("\\", "/")).name
    base = re.sub(r"[^\w.\- ()]+", "_", base).strip(" .") or "file"
    return base[:200]


def is_within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def require_within(path: Path, roots: list[Path]) -> Path:
    """Restrict filesystem access to configured storage directories (prevents path traversal / symlink escapes)."""
    p = path.resolve()
    if not any(is_within(p, r) for r in roots):
        raise validation("That path is outside the configured storage directories.")
    return p


def unique_path(directory: Path, filename: str) -> Path:
    candidate = directory / filename
    stem, suffix, n = candidate.stem, candidate.suffix, 1
    while candidate.exists():
        candidate = directory / f"{stem}-{n}{suffix}"; n += 1
    return candidate
