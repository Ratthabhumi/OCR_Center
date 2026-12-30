from .config import Settings
from .db import apply_schema, create_pool
from .engines import get_engine
from .service import DocumentService
from .storage import LocalStorage


def build_service(settings: Settings) -> DocumentService:
    settings.key_to_tenant  # validate OCR_API_KEYS early
    pool = create_pool(settings)
    apply_schema(pool)
    engine = get_engine("tesseract", tessdata_dir=settings.tessdata_dir, timeout_s=settings.ocr_timeout_s)
    if settings.engine != "tesseract":
        engine = get_engine(settings.engine, model_dir=settings.openthai_dir, fallback=engine,
                            threads=1 if settings.openthai_low_memory else 4, low_memory=settings.openthai_low_memory,
                            formulas_dir=settings.formulas_dir if settings.formulas else None, second_read=settings.second_read)
    storage = LocalStorage(settings.data_dir / "files")
    return DocumentService(pool, storage, settings, engine)
