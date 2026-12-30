"""FastAPI app: REST API, web UI and the MCP endpoint (/mcp) in one process."""

import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from importlib import resources
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import Depends, FastAPI, File, Form, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from mcp.server.transport_security import TransportSecuritySettings
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import __version__, demo, mcp_server
from .app_factory import build_service
from .auth import tenant_from_headers
from .config import Settings, get_settings
from .middleware import BodyLimit, LocalHostOnly, SecurityHeaders
from .service import ServiceError
from .worker import Worker

log = logging.getLogger(__name__)

StatusFilter = Literal["uploaded", "processing", "completed", "failed", "needs_review", "unverified", "verified"]
KindFilter = Literal["pdf", "image"]


def create_app(settings: Settings | None = None, start_worker: bool = True) -> FastAPI:
    settings = settings or get_settings()
    service = build_service(settings)
    mcp_server.state.service = service
    mcp_server.state.settings = settings
    if settings.dev_mode:
        log.warning("DEVELOPMENT MODE: no authentication (set OCR_API_KEYS before exposing this service)")

    guard = demo.DemoGuard(service, settings) if settings.demo_mode else None
    if guard:
        log.warning("DEMO MODE: anonymous sessions, documents deleted after %s minutes, MCP off", settings.demo_ttl_min)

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
        if guard:
            guard.start()
        worker = Worker(service, threads=settings.workers) if start_worker else None
        if worker:
            worker.start()
        async with mcp_server.mcp.session_manager.run():
            yield
        if worker:
            worker.stop()
        if guard:
            guard.stop()
        service.pool.close()

    app = FastAPI(
        title="OCR_Center",
        version=__version__,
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
    def client_ip(request: Request) -> str:
        header = settings.client_ip_header and request.headers.get(settings.client_ip_header)
        return header or (request.client.host if request.client else "unknown")

    def tenant(request: Request) -> str:
        if guard:
            guard.check_request(client_ip(request))
            return demo.tenant_for(request.cookies.get(demo.COOKIE))
        t = tenant_from_headers(request.headers, settings)
        service.check_rate(t)
        return t

    Tenant = Annotated[str, Depends(tenant)]

    def job_tenant(request: Request, t: Tenant) -> str:
        """Tenant for calls that queue OCR work; the demo limits those further."""
        if guard:
            guard.check_job(t, client_ip(request))
        return t

    JobTenant = Annotated[str, Depends(job_tenant)]

    # ------------------------------------------------------------ routes
    @app.get("/", include_in_schema=False)
    def index(request: Request) -> HTMLResponse:
        page = HTMLResponse(resources.files("ocr_center").joinpath("static/index.html").read_text(encoding="utf-8"))
        if guard and not demo.valid_token(request.cookies.get(demo.COOKIE)):
            https = "https" in (request.url.scheme, request.headers.get("x-forwarded-proto", "").split(",")[0].strip())
            page.set_cookie(demo.COOKIE, demo.new_token(), max_age=86400, httponly=True, samesite="lax", secure=https)
        return page

    app.mount("/static", StaticFiles(packages=[("ocr_center", "static")]), name="static")

    @app.get("/health", tags=["system"])
    def health() -> dict:
        with service.pool.connection() as conn:
            conn.execute("SELECT 1")
        return {
            "status": "ok",
            "version": __version__,
            **({"commit": commit} if (commit := os.environ.get("RENDER_GIT_COMMIT")) else {}),  # set by Render, for the demo
            "database": "ok",
            "engine": {"name": service.engine.name, "version": service.engine.version()},
            "second_read": getattr(service.engine, "second_read", False),
            **({"fallback_engine": {"name": fb.name, "version": fb.version()}} if (fb := getattr(service.engine, "fallback", None)) else {}),
            "languages": sorted(service._languages or []),
            "auth": "demo session" if guard else "disabled (development mode)" if settings.dev_mode else "api-key",
            "max_upload_mb": settings.max_upload_mb,
            **({"demo": {"ttl_min": settings.demo_ttl_min, "max_pages": settings.max_pages,
                         "samples": [{"name": n, "label": s[2], "mime_type": s[1]} for n, s in demo.SAMPLES.items()]}} if guard else {}),
        }

    if guard:
        @app.post("/api/samples/{name}", status_code=202, tags=["demo"])
        def run_sample(t: JobTenant, name: str) -> dict:
            """Copy a synthetic sample into this session and queue it for OCR."""
            if name not in demo.SAMPLES:
                raise ServiceError(404, "not_found", "no such sample")
            path = settings.samples_dir / demo.SAMPLES[name][0]
            with path.open("rb") as fh:
                return service.upload(t, path.name, fh)

    @app.post("/api/documents", status_code=202, tags=["documents"])
    def upload_document(
        t: JobTenant,
        file: Annotated[UploadFile, File(description="PDF or image")],
        language: Annotated[str | None, Form(description="auto (default), or Tesseract languages such as tha+eng")] = None,
    ) -> dict:
        """Upload a PDF or image. Returns immediately with status `uploaded`; OCR runs in the background."""
        return service.upload(t, file.filename or "upload", file.file, language)

    @app.get("/api/documents", tags=["documents"])
    def list_documents(t: Tenant, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
                       status: StatusFilter | None = None, kind: KindFilter | None = None,
                       sha256: str | None = Query(None, pattern="^[0-9a-f]{64}$")) -> list[dict]:
        return service.list_documents(t, limit, offset, status, kind, sha256)

    @app.get("/api/documents/summary", tags=["documents"])
    def get_summary(t: Tenant) -> dict:
        """How many documents are in each state."""
        return service.summary(t)

    @app.get("/api/documents/search", tags=["documents"])
    def search_documents(t: Tenant, q: str = Query(..., min_length=1, max_length=500), limit: int = Query(20, ge=1, le=100),
                         status: StatusFilter | None = None, kind: KindFilter | None = None) -> list[dict]:
        """Substring search over extracted text and filenames (Thai-safe: whitespace is ignored)."""
        return service.search(t, q, limit, status, kind)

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

    @app.get("/api/documents/{doc_id}/pages/{page}/image", tags=["documents"], response_class=Response)
    def get_page_image(t: Tenant, doc_id: str, page: int) -> Response:
        """One page of the original as a JPEG preview. The original file itself is at /original."""
        return Response(service.page_image(t, doc_id, page), media_type="image/jpeg")

    @app.get("/api/documents/{doc_id}/searchable.pdf", tags=["results"], response_class=FileResponse)
    def get_searchable_pdf(t: Tenant, doc_id: str) -> FileResponse:
        """The original with the current text, corrections included, as an invisible layer. Built on first request."""
        doc = service.get(t, doc_id)
        if guard:  # it would run next to the worker, which already needs most of the demo's memory
            raise ServiceError(403, "demo_disabled", "searchable PDF is off in the demo; it works in a local install")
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

    @app.get("/api/documents/{doc_id}/corrections/history", tags=["results"])
    def get_correction_history(t: Tenant, doc_id: str) -> list[dict]:
        """Every correction saved or removed, oldest first, with the OCR text it applied to."""
        return service.correction_history(t, doc_id)

    @app.get("/api/documents/{doc_id}/result/history", tags=["results"])
    def get_result_history(t: Tenant, doc_id: str) -> list[dict]:
        """The OCR results that reprocessing replaced, oldest first, each as complete as `result`."""
        return service.result_history(t, doc_id)

    @app.post("/api/documents/{doc_id}/reprocess", status_code=202, tags=["documents"])
    def reprocess(t: JobTenant, doc_id: str, language: str | None = Query(None)) -> dict:
        """Queue the document for OCR again (e.g. after a failure, or with another language).
        The replaced result stays in /result/history. Corrections stay in place."""
        return service.reprocess(t, doc_id, language)

    @app.delete("/api/documents/{doc_id}", status_code=204, tags=["documents"])
    def delete_document(t: Tenant, doc_id: str) -> Response:
        service.delete(t, doc_id)
        return Response(status_code=204)

    app.add_middleware(BodyLimit, max_bytes=settings.max_upload_bytes + 1_000_000, message=f"file exceeds {settings.max_upload_mb} MB")
    app.add_middleware(SecurityHeaders)
    if settings.dev_mode:
        app.add_middleware(LocalHostOnly, extra_hosts=extra_hosts)
    if not guard:
        # MCP streamable HTTP endpoint at /mcp. Must be last: Mount("/") matches everything.
        app.mount("/", mcp_app)
    return app
