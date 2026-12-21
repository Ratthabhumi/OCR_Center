"""In-process background worker. The queue lives in PostgreSQL (status column +
SELECT ... FOR UPDATE SKIP LOCKED), so queued jobs survive restarts and no
separate broker is needed."""

import logging
import threading

from .service import DocumentService

log = logging.getLogger(__name__)


class Worker:
    def __init__(self, service: DocumentService, threads: int = 1, poll_s: float = 5.0):
        self.service = service
        self.threads = max(threads, 1)
        self.poll_s = poll_s
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []

    def start(self, recover: bool = True) -> None:
        if recover:
            self.service.recover_interrupted()
        for i in range(self.threads):
            t = threading.Thread(target=self._loop, name=f"ocr-worker-{i}", daemon=True)
            t.start()
            self._threads.append(t)

    def stop(self, timeout: float = 10) -> None:
        self._stop.set()
        self.service.work_available.set()
        for t in self._threads:
            t.join(timeout)

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                job = self.service.claim_next()
            except Exception:
                log.exception("claiming job failed")
                job = None
            if job is None:
                self.service.work_available.wait(self.poll_s)
                self.service.work_available.clear()
                continue
            log.info("processing %s (%s, attempt %s)", job["id"], job["mime_type"], job["attempts"])
            try:
                self.service.process(job)
            except Exception:
                log.exception("unexpected worker error on %s", job["id"])
