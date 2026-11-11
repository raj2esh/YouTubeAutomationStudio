from __future__ import annotations

import random


def backoff_seconds(attempt: int, base: float = 5.0, cap: float = 900.0, rng: random.Random | None = None) -> float:
    """Exponential backoff with full jitter: uniform(0, min(cap, base * 2**(attempt-1))). attempt starts at 1."""
    ceiling = min(cap, base * (2 ** max(0, attempt - 1)))
    return (rng or random).uniform(ceiling / 2, ceiling)   # "equal jitter": never collapses to ~0, still decorrelates clients


def backoff_ceiling(attempt: int, base: float = 5.0, cap: float = 900.0) -> float:
    return min(cap, base * (2 ** max(0, attempt - 1)))
