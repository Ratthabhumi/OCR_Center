"""FastAPI app: REST API, web UI and the MCP endpoint (/mcp) in one process."""

import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from importlib import resources
from typing import Annotated
from urllib.parse import quote

from fastapi import Depends, FastAPI, File, Form, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, Response
from mcp.server.transport_security import TransportSecuritySettings
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import mcp_server
from .app_factory import build_service
from .auth import tenant_from_headers
from .config import Settings, get_settings
from .service import DocumentService, ServiceError
from .worker import Worker

log = logging.getLogger(__name__)


def create_app(settings: Settings | None = None, start_worker: bool = True) -> FastAPI:
    settings = settings or get_settings()
    service = build_service(settings)
    mcp_server.state.service = service
    mcp_server.state.settings = settings
    if settings.dev_mode:
        log.warning("DEVELOPMENT MODE: no authentication (set OCR_API_KEYS before exposing this service)")

    extra_hosts = [h.strip() for h in settings.allowed_hosts.split(",") if h.strip()]
    security = None
    if extra_hosts:
        security = TransportSecuritySettings(
            allowed_hosts=["127.0.0.1:*", "localhost:*", "[::1]:*", *extra_hosts],
            allowed_origins=["http://127.0.0.1:*", "http://localhost:*", *[f"https://{h}" for h in extra_hosts]],
        )
    mcp_app = mcp_server.mcp.streamable_http_app(
        stateless_http=True,
        max_request_body_size=int(settings.max_upload_bytes * 1.4) + 1_000_000,  # base64 overhead
        transport_security=security,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        worker = Worker(service, threads=settings.workers) if start_worker else None
        if worker:
            worker.start()
        async with mcp_server.mcp.session_manager.run():
            yield
        if worker:
            worker.stop()
        service.pool.close()

    app = FastAPI(
        title="OCR_Center",
        version="0.1.0",
        description="Thai/English document OCR and storage. Auth: `Authorization: Bearer <key>` "
        "(not required in development mode).",
        lifespan=lifespan,
    )
    app.state.service = service

    # ------------------------------------------------------------ errors
    def err(status: int, code: str, message: str) -> JSONResponse:
        return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)

    @app.exception_handler(ServiceError)
    async def _service_error(_: Request, e: ServiceError):
        return err(e.status, e.code, e.message)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, e: RequestValidationError):
        first = e.errors()[0] if e.errors() else {}
        loc = ".".join(str(x) for x in first.get("loc", []))
        return err(422, "invalid_request", f"{loc}: {first.get('msg', 'invalid request')}")

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, e: StarletteHTTPException):
        return err(e.status_code, "http_error", str(e.detail))

    @app.exception_handler(Exception)
    async def _unexpected(_: Request, e: Exception):
        log.exception("unhandled error")
        return err(500, "internal_error", "internal server error")

    # ------------------------------------------------------------ deps
    hits: dict[str, list[float]] = {}

    def tenant(request: Request) -> str:
        t = tenant_from_headers(request.headers, settings)
        if settings.rate_limit_per_min > 0:
            now = time.monotonic()
            window = [x for x in hits.get(t, []) if now - x < 60]
            if len(window) >= settings.rate_limit_per_min:
                hits[t] = window
                raise ServiceError(429, "rate_limited", "too many requests; slow down")
            window.append(now)
            hits[t] = window
        return t

    Tenant = Annotated[str, Depends(tenant)]

    def svc() -> DocumentService:
        return service

    # ------------------------------------------------------------ routes
    @app.get("/", include_in_schema=False)
    def index() -> HTMLResponse:
        return HTMLResponse(resources.files("ocr_center").joinpath("static/index.html").read_text(encoding="utf-8"))

    @app.get("/health", tags=["system"])
    def health() -> dict:
        with service.pool.connection() as conn:
            conn.execute("SELECT 1")
        return {
            "status": "ok",
            "database": "ok",
            "engine": {"name": service.engine.name, "version": service.engine.version()},
            "languages": sorted(service._languages or []),
            "auth": "disabled (development mode)" if settings.dev_mode else "api-key",
            "max_upload_mb": settings.max_upload_mb,
        }

    @app.post("/api/documents", status_code=202, tags=["documents"])
    def upload_document(
        request: Request,
        t: Tenant,
        file: Annotated[UploadFile, File(description="PDF or image")],
        language: Annotated[str | None, Form(description="Tesseract languages, default tha+eng")] = None,
    ) -> dict:
        """Upload a PDF or image. Returns immediately with status `uploaded`; OCR runs in the background."""
        cl = request.headers.get("content-length")
        if cl and cl.isdigit() and int(cl) > settings.max_upload_bytes + 1_000_000:
            raise ServiceError(413, "file_too_large", f"file exceeds {settings.max_upload_mb} MB")
        return service.upload(t, file.filename or "upload", file.file, language)

    @app.get("/api/documents", tags=["documents"])
    def list_documents(t: Tenant, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)) -> list[dict]:
        return service.list_documents(t, limit, offset)

    @app.get("/api/documents/search", tags=["documents"])
    def search_documents(t: Tenant, q: str = Query(..., min_length=1, max_length=500), limit: int = Query(20, ge=1, le=100)) -> list[dict]:
        """Substring search over extracted text and filenames (Thai-safe: whitespace is ignored)."""
        return service.search(t, q, limit)

    @app.get("/api/documents/{doc_id}", tags=["documents"])
    def get_document(t: Tenant, doc_id: str) -> dict:
        return service.get(t, doc_id)

    @app.get("/api/documents/{doc_id}/status", tags=["documents"])
    def get_status(t: Tenant, doc_id: str) -> dict:
        d = service.get(t, doc_id)
        return {k: d[k] for k in ("id", "status", "error", "warnings", "attempts", "page_count", "completed_at")}

    @app.get("/api/documents/{doc_id}/result", tags=["results"])
    def get_result(t: Tenant, doc_id: str) -> dict:
        """Full result: plain text, Markdown and structured JSON (pages, blocks, lines, confidence, boxes)."""
        return service.get_result(t, doc_id)

    @app.get("/api/documents/{doc_id}/result.md", tags=["results"], response_class=PlainTextResponse)
    def get_markdown(t: Tenant, doc_id: str) -> Response:
        return PlainTextResponse(service.get_result(t, doc_id)["markdown"], media_type="text/markdown; charset=utf-8")

    @app.get("/api/documents/{doc_id}/result.txt", tags=["results"], response_class=PlainTextResponse)
    def get_text(t: Tenant, doc_id: str) -> Response:
        return PlainTextResponse(service.get_result(t, doc_id)["text"])

    @app.get("/api/documents/{doc_id}/original", tags=["documents"], response_class=FileResponse)
    def get_original(t: Tenant, doc_id: str) -> FileResponse:
        path, doc = service.original_file(t, doc_id)
        return FileResponse(
            path, media_type=doc["mime_type"],
            headers={"Content-Disposition": f"inline; filename*=UTF-8''{quote(doc['filename'])}",
                     "X-Content-SHA256": doc["sha256"], "X-Content-Type-Options": "nosniff"},
        )

    @app.get("/api/documents/{doc_id}/searchable.pdf", tags=["results"], response_class=FileResponse)
    def get_searchable_pdf(t: Tenant, doc_id: str) -> FileResponse:
        """PDF with an invisible OCR text layer (built on first request with OCRmyPDF, then cached)."""
        doc = service.get(t, doc_id)
        path = service.searchable_pdf(t, doc_id)
        name = doc["filename"].rsplit(".", 1)[0] + ".searchable.pdf"
        return FileResponse(path, media_type="application/pdf",
                            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})

    @app.put("/api/documents/{doc_id}/pages/{page}/correction", tags=["results"])
    def put_correction(t: Tenant, doc_id: str, page: int, body: dict) -> dict:
        """Store a human correction for a page. Machine output is kept untouched."""
        return service.set_correction(t, doc_id, page, str(body.get("text", "")), body.get("status", "HUMAN_VERIFIED"))

    @app.delete("/api/documents/{doc_id}/pages/{page}/correction", status_code=204, tags=["results"])
    def remove_correction(t: Tenant, doc_id: str, page: int) -> Response:
        service.delete_correction(t, doc_id, page)
        return Response(status_code=204)

    @app.post("/api/documents/{doc_id}/reprocess", status_code=202, tags=["documents"])
    def reprocess(t: Tenant, doc_id: str, language: str | None = Query(None)) -> dict:
        """Queue the document for OCR again (e.g. after a failure, or with another language)."""
        return service.reprocess(t, doc_id, language)

    @app.delete("/api/documents/{doc_id}", status_code=204, tags=["documents"])
    def delete_document(t: Tenant, doc_id: str) -> Response:
        service.delete(t, doc_id)
        return Response(status_code=204)

    # MCP streamable HTTP endpoint at /mcp. Must be last: Mount("/") matches everything.
    app.mount("/", mcp_app)
    return app
