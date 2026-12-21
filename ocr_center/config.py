"""Runtime configuration, read from environment variables (prefix OCR_)."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="OCR_", env_file=".env", extra="ignore")

    database_url: str = "postgresql://postgres@127.0.0.1:5432/ocr_center"
    data_dir: Path = Path("./data")

    # Upload / processing limits
    max_upload_mb: int = 50
    max_pages: int = 300
    render_dpi: int = 300
    default_language: str = "auto"  # per-image choice between eng and tha+eng
    ocr_timeout_s: int = 180  # per page
    max_attempts: int = 3
    workers: int = 1
    rate_limit_per_min: int = 240  # per tenant, 0 = off

    # Auth: comma separated "apikey:tenant" pairs. Empty = development mode
    # (no auth, single tenant "dev"). Never expose dev mode publicly.
    api_keys: str = ""

    # Extra Host header values the MCP endpoint accepts (DNS-rebinding protection),
    # e.g. "ocr.example.com". Localhost is always allowed.
    allowed_hosts: str = ""

    # Tesseract tessdata dir override (None = system default)
    tessdata_dir: str | None = None

    @property
    def dev_mode(self) -> bool:
        return not self.api_keys.strip()

    @property
    def key_to_tenant(self) -> dict[str, str]:
        pairs = {}
        for item in self.api_keys.split(","):
            item = item.strip()
            if not item:
                continue
            key, _, tenant = item.partition(":")
            if not key or not tenant:
                raise ValueError("OCR_API_KEYS must look like 'key1:tenantA,key2:tenantB'")
            pairs[key] = tenant
        return pairs

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()
