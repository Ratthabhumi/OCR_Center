"""ASGI middleware: request body limit, response headers, and the host check for installs without keys."""

from fastapi import HTTPException
from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse


class BodyLimit:
    """Stop reading an /api request once it is over the limit, with or without a
    Content-Length. Without this the whole body is parsed before any handler runs."""

    def __init__(self, app, max_bytes: int, message: str):
        self.app, self.max_bytes, self.message = app, max_bytes, message

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith("/api/"):
            return await self.app(scope, receive, send)
        length = dict(scope["headers"]).get(b"content-length", b"")
        if length.isdigit() and int(length) > self.max_bytes:
            error = {"error": {"code": "file_too_large", "message": self.message}}
            return await JSONResponse(error, 413, headers={"Connection": "close"})(scope, receive, send)
        seen = 0

        async def limited():
            nonlocal seen
            msg = await receive()
            seen += len(msg.get("body", b""))
            if seen > self.max_bytes:
                raise HTTPException(413, self.message)
            return msg

        await self.app(scope, limited, send)


class LocalHostOnly:
    """Development mode has no authentication, so a web page that rebinds its own host
    name to 127.0.0.1 could read every document. Accept only names of this machine."""

    def __init__(self, app, extra_hosts: list[str]):
        self.app = app
        self.allowed = {"localhost", "127.0.0.1", "[::1]", *(h.lower() for h in extra_hosts)}

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            host = dict(scope["headers"]).get(b"host", b"").decode("latin-1").lower()
            name = host if host.endswith("]") else host.rpartition(":")[0] or host
            if name not in self.allowed and host not in self.allowed:
                error = {"error": {"code": "host_not_allowed", "message": "without API keys only localhost is served; see OCR_ALLOWED_HOSTS"}}
                return await JSONResponse(error, 403)(scope, receive, send)
        await self.app(scope, receive, send)


class SecurityHeaders:
    CSP = (
        "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' blob: data:; "
        "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    )

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        async def with_headers(msg):
            if msg["type"] == "http.response.start":
                h = MutableHeaders(scope=msg)
                # The UI's own files hold no document data; the browser may keep them if it revalidates.
                h["Cache-Control"] = "no-cache" if scope["path"].startswith("/static/") else "no-store"
                h["X-Content-Type-Options"] = "nosniff"
                h["X-Frame-Options"] = "DENY"
                h["Referrer-Policy"] = "no-referrer"
                if scope["path"] == "/":
                    h["Content-Security-Policy"] = self.CSP
            await send(msg)

        await self.app(scope, receive, with_headers if scope["type"] == "http" else send)
