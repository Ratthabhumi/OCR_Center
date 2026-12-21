"""MCP tools over the real protocol (in-memory transport) against the same
database and storage as the REST API."""

import base64

import pytest
from mcp import Client

from conftest import SAMPLES
from ocr_center import mcp_server


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_mcp_tools_share_rest_storage(client):
    async with Client(mcp_server.mcp, raise_exceptions=True) as mc:
        names = {t.name for t in (await mc.list_tools()).tools}
        assert {"document_upload", "document_get", "document_ocr", "document_search",
                "document_status", "document_delete"} <= names

        b64 = base64.b64encode((SAMPLES / "invoice_clean.png").read_bytes()).decode()
        up = (await mc.call_tool("document_upload", {"filename": "mcp.png", "content_base64": b64, "wait_seconds": 120})).structured_content
        assert up["status"] == "completed"
        doc_id = up["id"]

        # REST sees the document MCP uploaded
        assert client.get(f"/api/documents/{doc_id}").json()["sha256"] == up["sha256"]

        ocr = (await mc.call_tool("document_ocr", {"document_id": doc_id})).structured_content
        assert "ใบแจ้งหนี้" in ocr["text"]
        md = (await mc.call_tool("document_ocr", {"document_id": doc_id, "format": "markdown"})).structured_content
        assert "INVOICE" in md["markdown"]
        js = (await mc.call_tool("document_ocr", {"document_id": doc_id, "format": "json"})).structured_content
        assert js["result"]["pages"][0]["mean_confidence"] > 80

        st = (await mc.call_tool("document_status", {"document_id": doc_id})).structured_content
        assert st["status"] == "completed"
        got = (await mc.call_tool("document_get", {"document_id": doc_id})).structured_content
        assert got["filename"] == "mcp.png"

        hits = (await mc.call_tool("document_search", {"query": "กรุงเทพมหานคร"})).structured_content["result"]
        assert doc_id in [h["document"]["id"] for h in hits]

        # local-path upload (stdio-style, headers absent in-memory)
        up2 = (await mc.call_tool("document_upload", {"filename": "letter.jpg", "path": str(SAMPLES / "letter_en.jpg"),
                                                      "language": "eng", "wait_seconds": 120})).structured_content
        assert up2["status"] == "completed"

        bad = await mc.call_tool("document_get", {"document_id": "00000000-0000-0000-0000-000000000000"})
        assert bad.is_error

        assert (await mc.call_tool("document_delete", {"document_id": doc_id})).structured_content == {"deleted": doc_id}
        assert client.get(f"/api/documents/{doc_id}").status_code == 404
