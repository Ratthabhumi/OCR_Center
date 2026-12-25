"""Runtime configuration, read from environment variables (prefix OCR_)."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="OCR_", env_file=".env", extra="ignore")

    database_url: str = "postgresql://postgres@127.0.0.1:5432/ocr_center"
    data_dir: Path = Path("./data")

    # Upload / processing limits
    max_upload_mb: int = 50
    max_pages: int = 300
    max_page_pixels: int = 60_000_000  # PDF pages are scaled down to this; larger images are refused in demo mode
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

    # Public demo mode, see demo.py. The validator below caps the limits above, so a
    # forgotten variable cannot open the demo wider than intended.
    demo_mode: bool = False
    demo_ttl_min: float = 15
    demo_cleanup_s: float = 30
    demo_jobs_per_hour: int = 20  # per client IP
    demo_docs_per_session: int = 5
    demo_max_queue: int = 6
    demo_max_documents: int = 60
    demo_job_budget_s: int = 120  # no new page is started after this
    demo_job_timeout_s: int = 300  # a job still running after this restarts the process
    samples_dir: Path = Path("samples")
    # Header holding the client IP, set by a proxy that overwrites it (never one it
    # only appends to). Empty = use the socket address.
    client_ip_header: str = ""

    # "tesseract" needs no model, so it is the default. "openthai" is the engine for
    # a local pilot (.env.pilot.example) and the public demo (render.yaml), with Tesseract as the per-page fallback.
    engine: Literal["tesseract", "openthai"] = "tesseract"
    openthai_dir: str = "/opt/openthai"
    openthai_low_memory: bool = False  # for a host with 512 MB, such as the public demo

    # Formulas as LaTeX, and chart labels apart from the text. Only with "openthai"; needs about 1 GB more memory.
    formulas: bool = False
    formulas_dir: str = "/opt/formulas"

    # Tesseract reads every page too and fills in numbers and words OpenThai left out. Only with "openthai".
    second_read: bool = False

    # Tesseract tessdata dir override (None = system default)
    tessdata_dir: str | None = None

    @model_validator(mode="after")
    def _demo_limits(self) -> "Settings":
        if self.formulas and self.engine != "openthai":
            raise ValueError("OCR_FORMULAS needs OCR_ENGINE=openthai")
        if self.second_read and self.engine != "openthai":
            raise ValueError("OCR_SECOND_READ needs OCR_ENGINE=openthai")
        if self.demo_mode:
            if self.api_keys.strip():
                raise ValueError("OCR_DEMO_MODE and OCR_API_KEYS cannot be used together")
            self.max_upload_mb = min(self.max_upload_mb, 5)
            self.max_pages = min(self.max_pages, 3)
            self.max_page_pixels = min(self.max_page_pixels, 16_000_000)
            self.ocr_timeout_s = min(self.ocr_timeout_s, 40)
            self.max_attempts = 1
            self.workers = 1
            self.rate_limit_per_min = min(self.rate_limit_per_min or 180, 180)
        return self

    @property
    def dev_mode(self) -> bool:
        return not self.api_keys.strip() and not self.demo_mode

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
