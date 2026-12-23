import os
import re
import time
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

from ocr_center.api import create_app
from ocr_center.config import Settings

SAMPLES = Path(__file__).resolve().parent.parent / "samples"
ADMIN_URL = os.environ.get("OCR_TEST_ADMIN_URL", "postgresql://postgres@127.0.0.1:5432/postgres")
TEST_DB = "ocr_center_test"


@pytest.fixture(scope="session")
def database_url() -> str:
    """A fresh, empty database for the test session (real PostgreSQL, no mocks)."""
    with psycopg.connect(ADMIN_URL, autocommit=True) as conn:
        conn.execute(f"DROP DATABASE IF EXISTS {TEST_DB} WITH (FORCE)")
        conn.execute(f"CREATE DATABASE {TEST_DB}")
    return re.sub(r"/[^/]*$", f"/{TEST_DB}", ADMIN_URL)


@pytest.fixture(scope="session")
def data_dir(tmp_path_factory) -> Path:
    return tmp_path_factory.mktemp("data")


@pytest.fixture
def make_client(database_url, data_dir):
    clients = []

    def _make(**overrides) -> TestClient:
        settings = Settings(database_url=database_url, data_dir=data_dir, **overrides)
        c = TestClient(create_app(settings), base_url="http://localhost")
        c.__enter__()  # runs lifespan: schema, worker, MCP session manager
        clients.append(c)
        return c

    yield _make
    for c in clients:
        c.__exit__(None, None, None)


@pytest.fixture
def client(make_client) -> TestClient:
    return make_client()


def upload(client: TestClient, name: str, headers=None, language=None) -> dict:
    with open(SAMPLES / name, "rb") as fh:
        data = {"language": language} if language else None
        r = client.post("/api/documents", files={"file": (name, fh)}, data=data, headers=headers or {})
    assert r.status_code == 202, r.text
    return r.json()


def wait_done(client: TestClient, doc_id: str, headers=None, timeout: float = 120) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        d = client.get(f"/api/documents/{doc_id}", headers=headers or {}).json()
        if d["status"] in ("completed", "failed"):
            return d
        time.sleep(0.3)
    raise AssertionError(f"document {doc_id} not processed within {timeout}s")
