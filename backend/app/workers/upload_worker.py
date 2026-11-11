from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor

from ..config import get_settings
from ..database import SessionLocal
from ..services import queue_service, settings_service as ss, upload_service

log = logging.getLogger("studio.worker")


class UploadWorker(threading.Thread):
    def __init__(self, gateway_factory=upload_service.default_gateway_factory) -> None:
        super().__init__(daemon=True, name="upload-worker")
        self.gateway_factory, self._halt = gateway_factory, threading.Event()
        self.pool: ThreadPoolExecutor | None = None

    def stop(self) -> None:
        self._halt.set()

    def run(self) -> None:
        s = get_settings()
        while not self._halt.is_set():
            try:
                with SessionLocal() as db:
                    conc = max(1, int(ss.get_setting(db, "upload_concurrency")))
                    if self.pool is None: self.pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="upload")
                    job = queue_service.claim_next(db, conc)
                if job is not None:
                    self.pool.submit(upload_service.run_job, job.id, self.gateway_factory)
                    continue
            except Exception:  # noqa: BLE001
                log.exception("upload worker loop error")
            self._halt.wait(s.worker_poll_seconds)
        if self.pool: self.pool.shutdown(wait=False, cancel_futures=True)
