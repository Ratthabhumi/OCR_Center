"""Public demo mode (OCR_DEMO_MODE=true): anonymous sessions, hard limits, auto-delete.

Each browser gets a random session cookie, and the session is a tenant of its own
("demo-<hash>"), so the tenant isolation the rest of the app relies on applies
unchanged. Demo tenants are the only rows and files this module ever deletes.
"""

import hashlib
import logging
import os
import re
import secrets
import threading
import time
from collections import deque

from .config import Settings
from .service import DocumentService, ServiceError

log = logging.getLogger(__name__)

COOKIE = "ocr_demo"
TENANT_PREFIX = "demo-"
_TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")

# name -> (file in samples/, media type, label)
SAMPLES = {
    "thai-invoice": ("invoice_scan.jpg", "image/jpeg", "ใบแจ้งหนี้ไทย (ภาพสแกน) / Thai invoice, noisy scan"),
    "english-letter": ("letter_en.jpg", "image/jpeg", "จดหมายอังกฤษ (ภาพสแกน) / English letter, scan"),
    "thai-pdf": ("invoice_scanned_2p.pdf", "application/pdf", "PDF ไทย 2 หน้า / Thai PDF, 2 pages"),
}


def new_token() -> str:
    return secrets.token_urlsafe(32)


def valid_token(token: str | None) -> bool:
    return bool(token and _TOKEN.fullmatch(token))


def tenant_for(token: str | None) -> str:
    if not valid_token(token):
        raise ServiceError(401, "no_session", "demo session missing; reload the page (cookies must be allowed)")
    return TENANT_PREFIX + hashlib.sha256(token.encode()).hexdigest()[:40]


class WindowLimiter:
    """Sliding-window counter per key. Idle keys are dropped, so memory stays bounded
    even when a client makes up new keys."""

    def __init__(self, limit: int, window_s: float, max_keys: int = 10_000):
        self.limit, self.window_s, self.max_keys = limit, window_s, max_keys
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        with self._lock:
            if len(self._hits) >= self.max_keys:
                self._hits = {k: q for k, q in self._hits.items() if now - q[-1] < self.window_s}
                if len(self._hits) >= self.max_keys and key not in self._hits:
                    return False
            q = self._hits.setdefault(key, deque())
            while q and now - q[0] >= self.window_s:
                q.popleft()
            if len(q) >= self.limit:
                return False
            q.append(now)
            return True


class DemoGuard:
    def __init__(self, service: DocumentService, settings: Settings):
        self.service = service
        self.settings = settings
        self.requests = WindowLimiter(settings.rate_limit_per_min, 60)
        self.jobs = WindowLimiter(settings.demo_jobs_per_hour, 3600)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # ---------------------------------------------------------------- limits
    def check_request(self, ip: str) -> None:
        if not self.requests.allow(ip):
            raise ServiceError(429, "rate_limited", "too many requests; slow down")

    def check_job(self, tenant: str, ip: str) -> None:
        """Called before anything that queues OCR work."""
        with self.service.pool.connection() as conn:
            c = conn.execute(
                """SELECT count(*) FILTER (WHERE tenant_id = %s) AS mine,
                          count(*) FILTER (WHERE tenant_id = %s AND status IN ('uploaded', 'processing')) AS mine_pending,
                          count(*) FILTER (WHERE status IN ('uploaded', 'processing')) AS pending,
                          count(*) AS total
                   FROM documents WHERE starts_with(tenant_id, %s)""", (tenant, tenant, TENANT_PREFIX)).fetchone()
        s = self.settings
        if c["mine"] >= s.demo_docs_per_session:
            raise ServiceError(429, "session_full", f"the demo keeps {s.demo_docs_per_session} documents per session; delete one first")
        if c["mine_pending"] >= 2:
            raise ServiceError(429, "session_busy", "wait for your current documents to finish")
        if c["pending"] >= s.demo_max_queue or c["total"] >= s.demo_max_documents:
            raise ServiceError(503, "demo_busy", "the demo is busy; try again in a minute")
        if not self.jobs.allow(ip):
            raise ServiceError(429, "rate_limited", f"the demo allows {s.demo_jobs_per_hour} documents per hour")

    # ---------------------------------------------------------------- deletion
    def purge(self, older_than_min: float = 0) -> int:
        with self.service.pool.connection() as conn:
            rows = conn.execute(
                """DELETE FROM documents WHERE starts_with(tenant_id, %s) AND created_at <= now() - make_interval(secs => %s)
                   RETURNING id, tenant_id""", (TENANT_PREFIX, older_than_min * 60)).fetchall()
        for r in rows:
            self.service.storage.delete_prefix(f"{r['tenant_id']}/{r['id']}")
            self.service.storage.delete_if_empty(r["tenant_id"])
        if rows:
            log.info("deleted %s demo document(s)", len(rows))
        return len(rows)

    def job_is_stuck(self) -> bool:
        with self.service.pool.connection() as conn:
            return conn.execute(
                """SELECT 1 FROM documents WHERE starts_with(tenant_id, %s) AND status = 'processing'
                   AND started_at < now() - make_interval(secs => %s) LIMIT 1""",
                (TENANT_PREFIX, self.settings.demo_job_timeout_s)).fetchone() is not None

    def start(self) -> None:
        # Tesseract's threads fight over a fractional CPU: at 0.1 CPU one page took 90 s
        # with four threads and 5 s with one.
        os.environ.setdefault("OMP_THREAD_LIMIT", "1")
        # Leftovers from a previous process: their files may be gone, and one of them
        # may be what killed it.
        self.purge()
        self._thread = threading.Thread(target=self._loop, name="demo-cleanup", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(10)
        self.purge()  # the host may not start us again for days

    def _loop(self) -> None:
        while not self._stop.wait(self.settings.demo_cleanup_s):
            try:
                self.purge(self.settings.demo_ttl_min)
                if self.job_is_stuck():
                    # PDFium runs in this process and cannot be interrupted. Exit and
                    # let the host restart us; start() then drops the bad document.
                    log.error("OCR job exceeded %ss; restarting", self.settings.demo_job_timeout_s)
                    os._exit(1)
            except Exception:
                log.exception("demo cleanup failed")
