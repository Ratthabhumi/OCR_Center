"""Application services. REST, MCP and the web UI all go through this module.

Every read and write takes a `tenant` and filters on it in SQL, so one tenant
can never see or touch another tenant's documents.
"""

import hashlib
import logging
import re
import tempfile
import threading
import time
import uuid
from pathlib import Path
from typing import BinaryIO

from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from . import searchable
from .config import Settings
from .engines import OCREngine
from .pipeline import IMAGE_MIMES, PDF_MIME, ProcessingError, ProcessResult, preview_page, process_file, sniff_mime
from .storage import Storage

log = logging.getLogger(__name__)

EXT = {PDF_MIME: ".pdf", "image/png": ".png", "image/jpeg": ".jpg", "image/tiff": ".tif", "image/webp": ".webp", "image/bmp": ".bmp"}
LANG_RE = re.compile(r"^[a-z_]{3,10}(\+[a-z_]{3,10}){0,3}$")
DOC_COLUMNS = (
    "id, filename, mime_type, size_bytes, sha256, language, status, engine, engine_version,"
    " page_count, attempts, error, warnings, quality, created_at, started_at, completed_at"
)
SEARCHABLE_FORMAT = 1  # raise it when searchable.py changes, so cached files are rebuilt
PREVIEW_SIDE = 2000  # pixels, longer side of a page preview


def _review_sql(d: str) -> str:
    """Where a completed document stands with people. `d` is the documents table or its alias.
    needs_review: a page was flagged by a person, or has an OCR warning nobody has checked yet."""
    page = f"SELECT 1 FROM corrections c WHERE c.document_id = {d}.id"
    return f"""CASE WHEN {d}.status <> 'completed' THEN NULL
        WHEN EXISTS ({page} AND c.status = 'NEEDS_SOURCE_VERIFICATION') THEN 'needs_review'
        WHEN (SELECT count(*) FROM corrections c WHERE c.document_id = {d}.id) >= {d}.page_count THEN 'verified'
        WHEN EXISTS (SELECT 1 FROM jsonb_array_elements_text({d}.warnings) w WHERE NOT EXISTS
                     ({page} AND c.page::text = substring(w from '^page ([0-9]+):'))) THEN 'needs_review'
        ELSE 'unverified' END"""


def _filter_sql(d: str, status: str | None, kind: str | None) -> tuple[str, list]:
    sql, params = "", []
    if status in ("needs_review", "verified", "unverified"):
        sql, params = f" AND {_review_sql(d)} = %s", [status]
    elif status:
        sql, params = f" AND {d}.status = %s", [status]
    if kind:
        sql += f" AND {d}.mime_type {'=' if kind == 'pdf' else '<>'} %s"
        params.append(PDF_MIME)
    return sql, params


class ServiceError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


def storable(text: str) -> str:
    """PostgreSQL text holds neither NUL nor lone surrogates; refuse them instead of failing later."""
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        raise ServiceError(400, "invalid_text", "text is not valid Unicode") from None
    if "\x00" in text:
        raise ServiceError(400, "invalid_text", "text contains a NUL character")
    return text


def not_found() -> ServiceError:
    return ServiceError(404, "not_found", "document not found")


class DocumentService:
    def __init__(self, pool: ConnectionPool, storage: Storage, settings: Settings, engine: OCREngine):
        self.pool = pool
        self.storage = storage
        self.settings = settings
        self.engine = engine
        self.work_available = threading.Event()
        self._hits: dict[str, list[float]] = {}
        self._hits_guard = threading.Lock()
        self._pdf_locks: dict[str, threading.Lock] = {}
        self._pdf_locks_guard = threading.Lock()
        self._languages = set(engine.available_languages()) if hasattr(engine, "available_languages") else None

    def check_rate(self, tenant: str) -> None:
        """Per-tenant request limit, shared by REST and MCP. In memory, one process."""
        limit = self.settings.rate_limit_per_min
        if limit <= 0:
            return
        now = time.monotonic()
        with self._hits_guard:
            window = [x for x in self._hits.get(tenant, []) if now - x < 60]
            self._hits[tenant] = window
            if len(window) >= limit:
                raise ServiceError(429, "rate_limited", "too many requests; slow down")
            window.append(now)

    # ---------------------------------------------------------------- upload
    def upload(self, tenant: str, filename: str, stream: BinaryIO, language: str | None = None) -> dict:
        language = (language or self.settings.default_language).strip()
        self._check_language(language)
        filename = (Path(storable(filename or "upload")).name or "upload")[:255]
        limit = self.settings.max_upload_bytes
        sha = hashlib.sha256()
        size = 0
        with tempfile.NamedTemporaryFile(prefix="upload-", delete=True) as tmp:
            head = b""
            while chunk := stream.read(1024 * 1024):
                if not head:
                    head = chunk[:16]
                size += len(chunk)
                if size > limit:
                    raise ServiceError(413, "file_too_large", f"file exceeds {self.settings.max_upload_mb} MB")
                sha.update(chunk)
                tmp.write(chunk)
            tmp.flush()
            if size == 0:
                raise ServiceError(400, "empty_file", "file is empty")
            mime = sniff_mime(head)
            if mime not in IMAGE_MIMES and mime != PDF_MIME:
                raise ServiceError(415, "unsupported_type", "only PDF, PNG, JPEG, TIFF, WEBP and BMP files are accepted")
            doc_id = uuid.uuid4()
            key = f"{tenant}/{doc_id}/original{EXT[mime]}"
            self.storage.put_file(key, Path(tmp.name))
        try:
            with self.pool.connection() as conn:
                row = conn.execute(
                    f"""INSERT INTO documents (id, tenant_id, filename, mime_type, size_bytes, sha256, storage_key, language)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING {DOC_COLUMNS}""",
                    (doc_id, tenant, filename, mime, size, sha.hexdigest(), key, language),
                ).fetchone()
        except Exception:
            self.storage.delete_prefix(f"{tenant}/{doc_id}")
            raise
        self.work_available.set()
        return _doc_out(row)

    def _check_language(self, language: str) -> None:
        if language == "auto":
            return
        if not LANG_RE.match(language):
            raise ServiceError(400, "invalid_language", "language must look like 'tha+eng'")
        if self._languages is not None:
            missing = [l for l in language.split("+") if l not in self._languages]
            if missing:
                raise ServiceError(400, "invalid_language", f"OCR language(s) not installed: {', '.join(missing)}")

    # ---------------------------------------------------------------- reads
    def get(self, tenant: str, doc_id: str) -> dict:
        return _doc_out(self._row(tenant, doc_id))

    def _row(self, tenant: str, doc_id: str, extra: str = "") -> dict:
        try:
            uid = uuid.UUID(str(doc_id))
        except ValueError:
            raise not_found() from None
        with self.pool.connection() as conn:
            row = conn.execute(
                f"SELECT {DOC_COLUMNS}, {_review_sql('documents')} AS review{extra} FROM documents WHERE tenant_id = %s AND id = %s", (tenant, uid)
            ).fetchone()
        if not row:
            raise not_found()
        return row

    def get_result(self, tenant: str, doc_id: str) -> dict:
        doc = self._row(tenant, doc_id)
        if doc["status"] != "completed":
            raise ServiceError(409, "not_ready", f"document status is '{doc['status']}'" + (f": {doc['error']}" if doc["error"] else ""))
        with self.pool.connection() as conn:
            res = conn.execute("SELECT text, markdown, result FROM results WHERE document_id = %s", (doc["id"],)).fetchone()
        if not res:
            raise ServiceError(500, "result_missing", "result row missing for completed document")
        with self.pool.connection() as conn:
            corr = conn.execute("SELECT page, text, status, updated_at FROM corrections WHERE document_id = %s ORDER BY page",
                                (doc["id"],)).fetchall()
        corrections = [{"page": c["page"], "text": c["text"], "status": c["status"], "updated_at": c["updated_at"].isoformat()} for c in corr]
        by_page = {c["page"]: c for c in corrections}
        # Every page is labelled: machine text is OCR_DERIVED until a human corrects it.
        pages = [{"page": p["page"], "label": by_page[p["page"]]["status"] if p["page"] in by_page else "OCR_DERIVED",
                  "machine_text": p["text"], "final_text": by_page[p["page"]]["text"] if p["page"] in by_page else p["text"]}
                 for p in res["result"]["pages"]]
        return {"document": _doc_out(doc), "text": res["text"], "markdown": res["markdown"], "result": res["result"],
                "corrections": corrections, "pages": pages, "final_text": "\n\n".join(p["final_text"] for p in pages).strip()}

    def set_correction(self, tenant: str, doc_id: str, page: int, text: str, status: str = "HUMAN_VERIFIED") -> dict:
        if status not in ("HUMAN_VERIFIED", "NEEDS_SOURCE_VERIFICATION"):
            raise ServiceError(400, "invalid_status", "status must be HUMAN_VERIFIED or NEEDS_SOURCE_VERIFICATION")
        machine = next((p["machine_text"] for p in self.get_result(tenant, doc_id)["pages"] if p["page"] == page), None)
        if machine is None:
            raise ServiceError(404, "page_not_found", f"document has no page {page}")
        if len(text) > 200_000:
            raise ServiceError(413, "text_too_large", "correction is too large")
        storable(text)
        with self.pool.connection() as conn, conn.transaction():
            conn.execute(
                """INSERT INTO corrections (document_id, page, text, status, search_text) VALUES (%s, %s, %s, %s, %s)
                   ON CONFLICT (document_id, page) DO UPDATE SET text = EXCLUDED.text, status = EXCLUDED.status,
                       search_text = EXCLUDED.search_text, updated_at = now()""",
                (uuid.UUID(str(doc_id)), page, text, status, re.sub(r"\s+", "", text.lower())))
            conn.execute(
                "INSERT INTO correction_events (document_id, page, action, text, status, machine_text) VALUES (%s, %s, 'saved', %s, %s, %s)",
                (uuid.UUID(str(doc_id)), page, text, status, machine))
        return {"page": page, "status": status, "text": text}

    def delete_correction(self, tenant: str, doc_id: str, page: int) -> None:
        doc = self._row(tenant, doc_id)
        with self.pool.connection() as conn, conn.transaction():
            if conn.execute("DELETE FROM corrections WHERE document_id = %s AND page = %s", (doc["id"], page)).rowcount:
                conn.execute(
                    """INSERT INTO correction_events (document_id, page, action, machine_text)
                       SELECT %s, %s, 'removed', (SELECT p->>'text' FROM results r, jsonb_array_elements(r.result->'pages') p
                                                  WHERE r.document_id = %s AND (p->>'page')::int = %s)""",
                    (doc["id"], page, doc["id"], page))

    def correction_history(self, tenant: str, doc_id: str) -> list[dict]:
        """Every saved or removed correction, oldest first."""
        doc = self._row(tenant, doc_id)
        with self.pool.connection() as conn:
            rows = conn.execute("SELECT page, action, text, status, machine_text, created_at FROM correction_events"
                                " WHERE document_id = %s ORDER BY id", (doc["id"],)).fetchall()
        return [{**r, "created_at": r["created_at"].isoformat()} for r in rows]

    def result_history(self, tenant: str, doc_id: str) -> list[dict]:
        """The OCR results that later readings replaced, oldest first. `version` counts from 1."""
        doc = self._row(tenant, doc_id)
        with self.pool.connection() as conn:
            rows = conn.execute("SELECT result, created_at, replaced_at FROM result_history WHERE document_id = %s ORDER BY id",
                                (doc["id"],)).fetchall()
        return [{"version": i, "created_at": r["created_at"].isoformat(), "replaced_at": r["replaced_at"].isoformat(),
                 "engine": r["result"]["engine"], "language": r["result"]["language"], "result": r["result"]}
                for i, r in enumerate(rows, 1)]

    def original_file(self, tenant: str, doc_id: str) -> tuple[Path, dict]:
        doc = self._row(tenant, doc_id, ", storage_key")
        path = self.storage.local_path(doc["storage_key"])
        if not path.exists():
            raise ServiceError(410, "file_missing", "original file is missing from storage")
        return path, _doc_out(doc)

    def page_image(self, tenant: str, doc_id: str, page: int) -> bytes:
        """The original page as a JPEG, for viewers that cannot show PDF or TIFF."""
        path, doc = self.original_file(tenant, doc_id)
        try:
            image = preview_page(path, doc["mime_type"], page, PREVIEW_SIDE,
                                 self.settings.max_page_pixels if self.settings.demo_mode else None)
        except ProcessingError as e:
            raise ServiceError(422, "preview_failed", str(e)) from None
        except TimeoutError as e:
            raise ServiceError(503, "busy", str(e)) from None
        if image is None:
            raise ServiceError(404, "page_not_found", f"document has no page {page}")
        return image

    def summary(self, tenant: str) -> dict:
        """Document counts. Every document is in exactly one group."""
        with self.pool.connection() as conn:
            rows = conn.execute(
                f"""SELECT coalesce({_review_sql('documents')}, status) AS state, count(*) AS n, coalesce(sum(page_count), 0) AS pages
                    FROM documents WHERE tenant_id = %s GROUP BY 1""", (tenant,)).fetchall()
        states = dict.fromkeys(("uploaded", "processing", "failed", "needs_review", "unverified", "verified"), 0)
        states.update({r["state"]: r["n"] for r in rows})
        return {"total": sum(states.values()), "pages": int(sum(r["pages"] for r in rows)), "states": states}

    def list_documents(self, tenant: str, limit: int = 50, offset: int = 0, status: str | None = None,
                       kind: str | None = None, sha256: str | None = None) -> list[dict]:
        where, params = _filter_sql("documents", status, kind)
        if sha256:
            where += " AND sha256 = %s"
            params.append(sha256)
        with self.pool.connection() as conn:
            rows = conn.execute(
                f"SELECT {DOC_COLUMNS}, {_review_sql('documents')} AS review FROM documents WHERE tenant_id = %s{where}"
                " ORDER BY created_at DESC LIMIT %s OFFSET %s",
                (tenant, *params, min(max(limit, 1), 200), max(offset, 0)),
            ).fetchall()
        return [_doc_out(r) for r in rows]

    def search(self, tenant: str, query: str, limit: int = 20, status: str | None = None, kind: str | None = None) -> list[dict]:
        compact = re.sub(r"\s+", "", storable(query or "").lower())
        if not compact:
            raise ServiceError(400, "empty_query", "query is empty")
        like = "%" + compact.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        where, params = _filter_sql("d", status, kind)
        with self.pool.connection() as conn:
            rows = conn.execute(
                f"""SELECT {', '.join('d.' + c.strip() for c in DOC_COLUMNS.split(','))}, {_review_sql('d')} AS review, r.text,
                           (SELECT string_agg(c.text, E'\n\n' ORDER BY c.page) FROM corrections c WHERE c.document_id = d.id) AS corrected
                    FROM documents d LEFT JOIN results r ON r.document_id = d.id
                    WHERE d.tenant_id = %s
                      AND (r.search_text LIKE %s OR replace(lower(d.filename), ' ', '') LIKE %s
                           OR EXISTS (SELECT 1 FROM corrections c WHERE c.document_id = d.id AND c.search_text LIKE %s)){where}
                    ORDER BY d.created_at DESC LIMIT %s""",
                (tenant, like, like, like, *params, min(max(limit, 1), 100)),
            ).fetchall()
        pattern = re.compile(r"\s*".join(map(re.escape, compact)), re.IGNORECASE)
        out = []
        for r in rows:
            text, corrected = r.pop("text") or "", r.pop("corrected") or ""
            m = pattern.search(text)
            if not m and (in_correction := pattern.search(corrected)):  # words only a person's correction has
                text, m = corrected, in_correction
            snippet = text[max(m.start() - 80, 0): m.end() + 80].replace("\n", " ") if m else text[:160].replace("\n", " ")
            out.append({"document": _doc_out(r), "snippet": snippet})
        return out

    # ---------------------------------------------------------------- writes
    def delete(self, tenant: str, doc_id: str) -> None:
        doc = self._row(tenant, doc_id)
        with self.pool.connection() as conn:
            conn.execute("DELETE FROM documents WHERE tenant_id = %s AND id = %s", (tenant, doc["id"]))
        self.storage.delete_prefix(f"{tenant}/{doc['id']}")

    def reprocess(self, tenant: str, doc_id: str, language: str | None = None) -> dict:
        """Queue the document again. The current result stays until a new one replaces it, and is
        then kept in `result_history`. Corrections are not touched."""
        doc = self._row(tenant, doc_id)
        if language:
            self._check_language(language)
        with self.pool.connection() as conn:
            row = conn.execute(
                f"""UPDATE documents SET status = 'uploaded', attempts = 0, error = NULL, warnings = '[]', quality = NULL, completed_at = NULL,
                        language = COALESCE(%s, language)
                    WHERE tenant_id = %s AND id = %s AND status <> 'processing' RETURNING {DOC_COLUMNS}""",
                (language, tenant, doc["id"]),
            ).fetchone()
        if not row:
            raise ServiceError(409, "busy", "document is being processed")
        self.work_available.set()
        return _doc_out(row)

    def searchable_pdf(self, tenant: str, doc_id: str) -> Path:
        """The original with the current text, corrections applied, as an invisible layer.
        Built when first asked for, and again after the text changes."""
        res = self.get_result(tenant, doc_id)
        doc = self._row(tenant, doc_id, ", storage_key")
        pages = searchable.page_texts(res["result"], {p["page"]: p["final_text"] for p in res["pages"]},
                                      {c["page"] for c in res["corrections"]})
        folder = f"{tenant}/{doc['id']}/searchable"
        key = f"{folder}/{hashlib.sha256(repr((SEARCHABLE_FORMAT, pages)).encode()).hexdigest()[:32]}.pdf"
        out = self.storage.local_path(key)
        with self._pdf_locks_guard:
            lock = self._pdf_locks.setdefault(folder, threading.Lock())
        with lock:
            if out.exists():
                return out
            with tempfile.TemporaryDirectory(prefix="searchable-") as tmp:
                dst = Path(tmp) / "out.pdf"
                try:
                    searchable.build(self.storage.local_path(doc["storage_key"]), doc["mime_type"], pages, dst)
                except Exception as e:
                    log.warning("searchable PDF failed for %s: %s: %s", doc["id"], type(e).__name__, e)
                    raise ServiceError(422, "searchable_pdf_failed", "could not build a searchable PDF for this file") from None
                self.storage.delete_prefix(folder)
                self.storage.delete_prefix(f"{folder}.pdf")  # versions before 0.2 cached it here, without corrections
                self.storage.put_file(key, dst)
        return out

    # ---------------------------------------------------------------- worker side
    def recover_interrupted(self) -> int:
        """Requeue jobs left 'processing' by a crash or restart (single-node design). A document that was
        being read each time the process died is given up, or it could stop the service again and again."""
        with self.pool.connection() as conn:
            given_up = conn.execute("SELECT id FROM documents WHERE status = 'processing' AND attempts >= %s",
                                    (self.settings.max_attempts,)).fetchall()
        for job in given_up:
            self._fail(job, "the service stopped every time it read this document", retry=False)
        with self.pool.connection() as conn:
            n = conn.execute("UPDATE documents SET status = 'uploaded' WHERE status = 'processing'").rowcount
        if n:
            log.warning("requeued %s interrupted document(s)", n)
            self.work_available.set()
        return n

    def claim_next(self) -> dict | None:
        with self.pool.connection() as conn:
            return conn.execute(
                """UPDATE documents SET status = 'processing', started_at = now(), attempts = attempts + 1, error = NULL
                   WHERE id = (SELECT id FROM documents WHERE status = 'uploaded'
                               ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 1)
                   RETURNING id, tenant_id, storage_key, mime_type, language, attempts, sha256, filename"""
            ).fetchone()

    def process(self, job: dict) -> None:
        path = self.storage.local_path(job["storage_key"])
        try:
            res = process_file(path, job["mime_type"], job["language"], self.engine,
                               dpi=self.settings.render_dpi, max_pages=self.settings.max_pages,
                               max_page_pixels=self.settings.max_page_pixels, refuse_large_images=self.settings.demo_mode,
                               budget_s=self.settings.demo_job_budget_s if self.settings.demo_mode else None)
        except ProcessingError as e:
            self._fail(job, str(e), retry=False)
            return
        except Exception as e:  # engine crash, timeout, OOM-ish errors: retry a few times
            log.exception("processing %s failed", job["id"])
            self._fail(job, f"{type(e).__name__}: {e}"[:500], retry=job["attempts"] < self.settings.max_attempts)
            return
        try:
            self._store_result(job, res)
        except Exception as e:  # otherwise the document would stay 'processing' until a restart
            log.exception("storing the result of %s failed", job["id"])
            self._fail(job, f"could not store the result: {type(e).__name__}", retry=job["attempts"] < self.settings.max_attempts)

    def _store_result(self, job: dict, res: ProcessResult) -> None:
        engine = _engines_used(res.pages)
        result = {
            "document_id": str(job["id"]),
            "source": {"filename": job["filename"], "sha256": job["sha256"].strip(), "mime_type": job["mime_type"]},
            "engine": engine,
            "language": job["language"],
            "page_count": res.page_count,
            "warnings": res.warnings,
            "pages": res.pages,
        }
        search_text = re.sub(r"\s+", "", res.text.lower())
        quality = _quality(search_text, res.warnings)
        with self.pool.connection() as conn, conn.transaction():
            conn.execute("INSERT INTO result_history (document_id, result, created_at)"
                         " SELECT document_id, result, created_at FROM results WHERE document_id = %s", (job["id"],))
            conn.execute(
                """INSERT INTO results (document_id, text, markdown, result, search_text) VALUES (%s, %s, %s, %s, %s)
                   ON CONFLICT (document_id) DO UPDATE SET text = EXCLUDED.text, markdown = EXCLUDED.markdown,
                       result = EXCLUDED.result, search_text = EXCLUDED.search_text, created_at = now()""",
                (job["id"], res.text, res.markdown, Jsonb(result), search_text),
            )
            conn.execute(
                """UPDATE documents SET status = 'completed', completed_at = now(), engine = %s, engine_version = %s,
                       page_count = %s, error = NULL, warnings = %s, quality = %s WHERE id = %s""",
                (engine["name"], engine["version"], res.page_count, Jsonb(res.warnings), quality, job["id"]),
            )

    def _fail(self, job: dict, message: str, retry: bool) -> None:
        with self.pool.connection() as conn, conn.transaction():
            old = None if retry else conn.execute("SELECT result, search_text, created_at FROM results WHERE document_id = %s",
                                                  (job["id"],)).fetchone()
            if old:  # a re-read failed: go back to the result it was meant to replace
                res = old["result"]
                conn.execute(
                    """UPDATE documents SET status = 'completed', error = %s, engine = %s, engine_version = %s, language = %s,
                           warnings = %s, quality = %s, started_at = NULL, completed_at = %s WHERE id = %s""",
                    (f"reading again failed, the earlier result is shown: {message}", res["engine"]["name"], res["engine"]["version"],
                     res["language"], Jsonb(res["warnings"]), _quality(old["search_text"], res["warnings"]), old["created_at"], job["id"]))
            else:
                conn.execute(
                    "UPDATE documents SET status = %s, error = %s, completed_at = CASE WHEN %s THEN NULL ELSE now() END WHERE id = %s",
                    ("uploaded" if retry else "failed", message, retry, job["id"]))
        if retry:
            self.work_available.set()


def _engines_used(pages: list[dict]) -> dict:
    """The engines that read the pages, not the one that is selected: a page can go to the fallback,
    and a PDF page with its own text needs no engine."""
    used = list(dict.fromkeys((p["engine"], p["engine_version"]) for p in pages if p["source"] == "ocr"))
    if not used:
        return {"name": "pdf-text-layer", "version": None}
    return {"name": " + ".join(n for n, _ in used), "version": " + ".join(v for _, v in used)}


def _quality(search_text: str, warnings: list) -> str:
    return "completed_no_text" if not search_text else "completed_with_warnings" if warnings else "completed"


def _doc_out(row: dict) -> dict:
    d = {k: row[k] for k in row if k != "storage_key"}
    d["id"] = str(row["id"])
    d["sha256"] = row["sha256"].strip()
    for k in ("created_at", "started_at", "completed_at"):
        d[k] = row[k].isoformat() if row.get(k) else None
    return d
