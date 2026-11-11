from __future__ import annotations

import html
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ..errors import validation

_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def clean_text(s: str | None) -> str:
    """Remove control characters. We do NOT html-escape: YouTube treats text literally and the UI renders it as text."""
    return _CTRL.sub("", (s or "").replace("\r\n", "\n")).strip()


def clean_tag(t: str) -> str:
    return _CTRL.sub("", t).replace(",", " ").replace("<", "").replace(">", "").strip()[:100]


def clean_hashtag(t: str) -> str:
    t = re.sub(r"[^\w]", "", t.lstrip("#"), flags=re.UNICODE)
    return f"#{t}" if t else ""


def get_zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        raise validation(f"Unknown timezone '{name}'.")


def escape_for_display(s: str) -> str:
    return html.escape(s)
