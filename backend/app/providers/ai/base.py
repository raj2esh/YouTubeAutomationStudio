from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Protocol

CATEGORIES = {"1": "Film & Animation", "2": "Autos & Vehicles", "10": "Music", "15": "Pets & Animals", "17": "Sports", "19": "Travel & Events", "20": "Gaming",
              "22": "People & Blogs", "23": "Comedy", "24": "Entertainment", "25": "News & Politics", "26": "Howto & Style", "27": "Education",
              "28": "Science & Technology", "29": "Nonprofits & Activism"}


@dataclass
class MetadataContext:
    filename: str
    video_type: str                    # LONG_FORM | SHORT | REVIEW_REQUIRED
    duration_seconds: float | None
    topic: str = ""
    transcript: str = ""
    summary: str = ""


@dataclass
class Preferences:
    language: str = "en"
    tone: str = "clear, friendly and informative"
    title_style: str = "curiosity-driven but honest"
    creator_name: str = ""
    temperature: float = 0.6
    max_tokens: int = 1200


@dataclass
class GeneratedMetadata:
    titles: list[str]
    recommended_title: str
    description: str
    hashtags: list[str]
    tags: list[str]
    category_id: str = "22"
    pinned_comment: str = ""
    thumbnail_concept: str = ""
    thumbnail_texts: list[str] = field(default_factory=list)
    provider: str = "fallback"
    model: str | None = None
    prompt: str | None = None
    ai_generated: bool = False


@dataclass
class ProviderStatus:
    provider: str
    available: bool
    detail: str
    models: list[str] = field(default_factory=list)


class ProviderError(RuntimeError):
    pass


class AIProvider(Protocol):
    name: str
    def generate_metadata(self, ctx: MetadataContext, prefs: Preferences) -> GeneratedMetadata: ...
    def health(self) -> ProviderStatus: ...


def build_prompt(ctx: MetadataContext, prefs: Preferences) -> str:
    kind = "a YouTube Short (vertical, under 3 minutes)" if ctx.video_type == "SHORT" else "a long-form YouTube video"
    facts = [f"Filename: {ctx.filename}", f"Type: {kind}", f"Duration: {round(ctx.duration_seconds)} seconds" if ctx.duration_seconds else ""]
    if ctx.topic: facts.append(f"Creator-provided topic: {ctx.topic}")
    if ctx.summary: facts.append(f"Creator-provided summary: {ctx.summary}")
    if ctx.transcript: facts.append("Transcript (may be truncated):\n" + ctx.transcript[:6000])
    cats = ", ".join(f"{k}={v}" for k, v in CATEGORIES.items())
    return (
        "You write YouTube metadata. You can NOT see the video: use only the facts below and never invent specifics that are not stated.\n"
        f"Language: {prefs.language}. Tone: {prefs.tone}. Title style: {prefs.title_style}. Titles must be under 100 characters, honest, and not clickbait lies.\n\n"
        + "\n".join(f for f in facts if f) +
        f"\n\nChoose category_id from: {cats}.\n"
        'Reply with ONLY a JSON object with keys: "titles" (array of exactly 5 strings), "recommended_title" (string), "description" (string), '
        '"hashtags" (array of up to 8 strings starting with #), "tags" (array of up to 15 short strings), "category_id" (string), '
        '"pinned_comment" (string), "thumbnail_concept" (string), "thumbnail_texts" (array of up to 3 short strings).'
    )


def extract_json(text: str) -> dict:
    t = text.strip()
    t = re.sub(r"^```(?:json)?|```$", "", t, flags=re.M).strip()
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", t, re.S)
        if not m: raise ProviderError("The model did not return JSON.")
        try:
            return json.loads(m.group(0))
        except json.JSONDecodeError as e:
            raise ProviderError("The model returned malformed JSON.") from e


def from_json(d: dict, provider: str, model: str | None, prompt: str) -> GeneratedMetadata:
    titles = [str(t).strip() for t in d.get("titles", []) if str(t).strip()][:5]
    if not titles: raise ProviderError("The model returned no titles.")
    rec = str(d.get("recommended_title") or titles[0]).strip()
    cat = str(d.get("category_id") or "22")
    return GeneratedMetadata(titles=titles, recommended_title=rec, description=str(d.get("description", "")).strip(),
                             hashtags=[str(h) for h in d.get("hashtags", [])][:8], tags=[str(t) for t in d.get("tags", [])][:15],
                             category_id=cat if cat in CATEGORIES else "22", pinned_comment=str(d.get("pinned_comment", "")),
                             thumbnail_concept=str(d.get("thumbnail_concept", "")), thumbnail_texts=[str(t) for t in d.get("thumbnail_texts", [])][:3],
                             provider=provider, model=model, prompt=prompt, ai_generated=True)
