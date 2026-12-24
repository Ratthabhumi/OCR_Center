"""MCP tools. Thin wrappers over DocumentService: no business logic lives here.

Two ways to run it:
  * Streamable HTTP, mounted in the main app at /mcp (remote or local clients).
  * stdio: `ocr-center-mcp` (local clients that launch a process).
"""

import base64
import binascii
import io
import logging
import time
from pathlib import Path

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from .auth import DEV_TENANT, tenant_from_headers
from .config import Settings
from .service import DocumentService, ServiceError

log = logging.getLogger(__name__)


class _State:
    service: DocumentService | None = None
    settings: Settings | None = None
    stdio_tenant: str = DEV_TENANT


state = _State()

mcp = MCPServer(
    "OCR_Center",
    instructions=(
        "OCR_Center stores documents (PDF/images) and extracts Thai and English text. "
        "Upload with document_upload, then read text with document_ocr. Use document_search to find "
        "earlier documents by words they contain."
    ),
)


def _ctx(ctx: Context) -> tuple[DocumentService, str]:
    if state.service is None or state.settings is None:
        raise ToolError("server is not initialised")
    headers = ctx.headers
    if headers is None:  # stdio: the operator who launched the process chose the tenant
        return state.service, state.stdio_tenant
    try:
        tenant = tenant_from_headers(headers, state.settings)
        state.service.check_rate(tenant)
        return state.service, tenant
    except ServiceError as e:
        raise ToolError(e.message) from None


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except ServiceError as e:
        raise ToolError(f"{e.code}: {e.message}") from None


@mcp.tool(structured_output=True)
def document_upload(
    ctx: Context,
    filename: str,
    content_base64: str | None = None,
    path: str | None = None,
    language: str | None = None,
    wait_seconds: int = 60,
) -> dict:
    """Upload a PDF or image for OCR.

    Give the file as base64 in `content_base64`, or (stdio only) a local `path`.
    `language` is a Tesseract language string, or "auto" (the default).
    Waits up to `wait_seconds` (max 300) for processing and returns the document
    metadata with its status; call document_ocr for the text.
    """
    service, tenant = _ctx(ctx)
    if bool(content_base64) == bool(path):
        raise ToolError("give exactly one of content_base64 or path")
    if path:
        if ctx.headers is not None:
            raise ToolError("path uploads are only allowed over stdio; send content_base64 instead")
        p = Path(path).expanduser()
        if not p.is_file():
            raise ToolError(f"file not found: {path}")
        with p.open("rb") as fh:
            doc = _call(service.upload, tenant, filename or p.name, fh, language)
    else:
        try:
            data = base64.b64decode(content_base64, validate=True)
        except (binascii.Error, ValueError):
            raise ToolError("content_base64 is not valid base64") from None
        doc = _call(service.upload, tenant, filename, io.BytesIO(data), language)
    return _wait(service, tenant, doc, wait_seconds)


def _wait(service: DocumentService, tenant: str, doc: dict, wait_seconds: int) -> dict:
    deadline = time.monotonic() + min(max(wait_seconds, 0), 300)
    while doc["status"] in ("uploaded", "processing") and time.monotonic() < deadline:
        time.sleep(0.5)
        doc = _call(service.get, tenant, doc["id"])
    return doc


@mcp.tool(structured_output=True)
def document_get(ctx: Context, document_id: str) -> dict:
    """Get a document's metadata: filename, type, size, SHA-256, status, engine, pages, timestamps."""
    service, tenant = _ctx(ctx)
    return _call(service.get, tenant, document_id)


@mcp.tool(structured_output=True)
def document_status(ctx: Context, document_id: str, wait_seconds: int = 0) -> dict:
    """Get a document's processing status (uploaded, processing, completed, failed).
    Optionally wait up to `wait_seconds` (max 300) for it to finish."""
    service, tenant = _ctx(ctx)
    doc = _call(service.get, tenant, document_id)
    doc = _wait(service, tenant, doc, wait_seconds)
    return {k: doc[k] for k in ("id", "status", "error", "warnings", "attempts", "page_count", "completed_at")}


@mcp.tool(structured_output=True)
def document_ocr(ctx: Context, document_id: str, format: str = "text") -> dict:
    """Get the OCR result of a completed document.

    `format`: "text" (plain text), "markdown", or "json" (pages, blocks, lines,
    confidence scores and bounding boxes). These hold the unchanged OCR output.
    `final_text` has human corrections applied; `corrected_pages` lists those pages.
    Prefer `final_text` when `corrected_pages` is not empty. `engine` names what read the pages;
    neither it nor a confidence score proves the text is right.
    """
    service, tenant = _ctx(ctx)
    res = _call(service.get_result, tenant, document_id)
    out = {"document_id": document_id, "filename": res["document"]["filename"],
           "sha256": res["document"]["sha256"], "warnings": res["document"]["warnings"], "engine": res["result"]["engine"],
           "corrected_pages": [c["page"] for c in res["corrections"]], "final_text": res["final_text"]}
    if format == "markdown":
        out["markdown"] = res["markdown"]
    elif format == "json":
        out["result"] = res["result"]
    elif format == "text":
        out["text"] = res["text"]
    else:
        raise ToolError("format must be text, markdown or json")
    return out


@mcp.tool(structured_output=True)
def document_search(ctx: Context, query: str, limit: int = 10) -> list[dict]:
    """Find stored documents whose extracted text or filename contains `query`
    (Thai or English; spacing is ignored). Returns metadata and a text snippet."""
    service, tenant = _ctx(ctx)
    return _call(service.search, tenant, query, limit)


@mcp.tool(structured_output=True)
def document_list(ctx: Context, limit: int = 20) -> list[dict]:
    """List the most recent documents."""
    service, tenant = _ctx(ctx)
    return _call(service.list_documents, tenant, limit)


@mcp.tool(structured_output=True)
def document_delete(ctx: Context, document_id: str) -> dict:
    """Permanently delete a document, its original file and its OCR result."""
    service, tenant = _ctx(ctx)
    _call(service.delete, tenant, document_id)
    return {"deleted": document_id}


def main() -> None:
    """stdio entry point: `ocr-center-mcp`. Uses the same database and storage as the web app."""
    import os

    from .app_factory import build_service
    from .worker import Worker

    logging.basicConfig(level=logging.INFO, handlers=[logging.StreamHandler()])  # stderr; stdout is the protocol
    settings = Settings()
    state.settings = settings
    state.stdio_tenant = os.environ.get("OCR_MCP_TENANT", DEV_TENANT)
    state.service = build_service(settings)
    worker = None
    if os.environ.get("OCR_MCP_WORKER", "1") == "1":
        worker = Worker(state.service, threads=settings.workers)
        worker.start(recover=False)
    try:
        mcp.run("stdio")
    finally:
        if worker:
            worker.stop()


if __name__ == "__main__":
    main()
