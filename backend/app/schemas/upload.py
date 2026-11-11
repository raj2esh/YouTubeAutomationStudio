from __future__ import annotations

from pydantic import BaseModel


class ReorderRequest(BaseModel):
    job_ids: list[str]


class QueueState(BaseModel):
    paused: bool
