"""Heuristic Short / long-form classification. YouTube's Data API exposes NO Shorts flag; YouTube makes the final decision
(currently: vertical or square video of up to three minutes). This is only a pre-upload hint."""
from __future__ import annotations

from dataclasses import dataclass

from ..models.video import Classification

SHORTS_MAX_SECONDS = 180.0
BOUNDARY_FUZZ = 5.0

DISCLAIMER = "This is a local estimate. YouTube decides the final classification; the YouTube API provides no Shorts flag."


@dataclass
class Result:
    classification: Classification
    confidence: float
    reason: str


def classify(duration: float | None, width: int | None, height: int | None, has_video: bool = True) -> Result:
    if not has_video or not width or not height:
        return Result(Classification.REVIEW_REQUIRED, 0.0, "No readable video stream or frame size, so the format could not be classified.")
    if not duration or duration <= 0:
        return Result(Classification.REVIEW_REQUIRED, 0.0, "The duration could not be determined.")
    ratio = width / height
    mins = f"{duration / 60:.1f} min"
    if ratio > 1.05:
        return Result(Classification.LONG_FORM, 0.95, f"Landscape video ({width}×{height}), {mins}: uploaded as a regular video.")
    # square or vertical from here on
    if duration > SHORTS_MAX_SECONDS + BOUNDARY_FUZZ:
        return Result(Classification.LONG_FORM, 0.9, f"Vertical/square but {mins} is longer than three minutes, so it will not qualify as a Short.")
    if duration > SHORTS_MAX_SECONDS - BOUNDARY_FUZZ:
        return Result(Classification.REVIEW_REQUIRED, 0.5, f"Vertical/square and {duration:.0f}s is right at the three-minute Shorts limit; please review.")
    conf = 0.95 if ratio <= 0.8 else 0.8
    kind = "Vertical" if ratio < 0.95 else "Square"
    return Result(Classification.SHORT, conf, f"{kind} video ({width}×{height}) of {duration:.0f}s qualifies as a potential Short.")
