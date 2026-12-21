"""API-key authentication. Each key maps to exactly one tenant.

With OCR_API_KEYS unset the service runs in development mode: no auth, every
request is tenant "dev". That mode is for localhost only.
"""

import hmac
from collections.abc import Mapping

from .config import Settings
from .service import ServiceError

DEV_TENANT = "dev"


def tenant_from_headers(headers: Mapping[str, str] | None, settings: Settings) -> str:
    if settings.dev_mode:
        return DEV_TENANT
    key = None
    if headers:
        lower = {k.lower(): v for k, v in headers.items()}
        auth = lower.get("authorization", "")
        if auth.lower().startswith("bearer "):
            key = auth[7:].strip()
        key = key or lower.get("x-api-key")
    if not key:
        raise ServiceError(401, "unauthorized", "missing API key (Authorization: Bearer <key> or X-API-Key)")
    for known, tenant in settings.key_to_tenant.items():
        if hmac.compare_digest(known.encode(), key.encode()):
            return tenant
    raise ServiceError(401, "unauthorized", "invalid API key")
