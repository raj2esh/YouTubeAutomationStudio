"""Rule-based metadata drafts. NOT AI: the result is labelled ai_generated=False and is meant to be edited by the creator."""
from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

from .base import GeneratedMetadata, MetadataContext, ProviderStatus, Preferences

STOP = set("a an the and or of to in on for with from by at as is are was were be been this that these those it its into about your you our we i my not no yes how what why when who which if then than so do does did can could would should will just more most very".split())


def humanize(filename: str) -> str:
    stem = Path(filename).stem
    stem = re.sub(r"^[0-9a-f]{32}_", "", stem)                 # library id prefix
    stem = re.sub(r"[_\-.]+", " ", stem)
    stem = re.sub(r"\s+", " ", stem).strip()
    return stem[:1].upper() + stem[1:] if stem else "Untitled video"


def keywords(text: str, n: int = 8) -> list[str]:
    words = [w.lower() for w in re.findall(r"[A-Za-z][A-Za-z']{2,}", text) if w.lower() not in STOP]
    return [w for w, _ in Counter(words).most_common(n)]


class FallbackProvider:
    name = "fallback"

    def health(self) -> ProviderStatus:
        return ProviderStatus(self.name, True, "Rule-based drafts (no AI model). Always available.")

    def generate_metadata(self, ctx: MetadataContext, prefs: Preferences) -> GeneratedMetadata:
        subject = (ctx.topic or "").strip() or humanize(ctx.filename)
        kw = keywords(" ".join([ctx.topic, ctx.summary, ctx.transcript, humanize(ctx.filename)]))
        short = ctx.video_type == "SHORT"
        titles = [subject, f"{subject} Explained", f"The Truth About {subject}", f"{subject}: What You Need to Know", f"Everything About {subject}"]
        if short: titles = [t if len(t) <= 90 else t[:90] for t in titles]
        titles = [t[:100] for t in titles]
        lines = [ctx.summary.strip() or f"{subject}.", ""]
        if ctx.transcript.strip():
            first = re.split(r"(?<=[.!?])\s+", ctx.transcript.strip())[:2]
            lines += [" ".join(first), ""]
        lines.append("Thanks for watching! Like and subscribe for more." if not prefs.creator_name else f"Thanks for watching — {prefs.creator_name}.")
        tags = list(dict.fromkeys([*kw, *(w for w in re.findall(r"[A-Za-z]{3,}", subject.lower()) if w not in STOP)]))[:15]
        hashtags = [f"#{w.capitalize()}" for w in kw[:4]]
        if short: hashtags = ["#Shorts"] + hashtags
        return GeneratedMetadata(titles=titles, recommended_title=titles[0], description="\n".join(lines).strip(), hashtags=hashtags, tags=tags,
                                 category_id="22", pinned_comment="", thumbnail_concept=f"A clear, high-contrast frame that shows: {subject}.",
                                 thumbnail_texts=[subject.split(":")[0][:28]], provider=self.name, model=None, prompt=None, ai_generated=False)
