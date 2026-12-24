# MCP integration

OCR_Center exposes the same document service to AI assistants through the
[Model Context Protocol](https://modelcontextprotocol.io). Tools enforce the
same API-key → tenant rules as the REST API. With a missing or wrong key, a tool call returns an
MCP error with the reason, not HTTP 401.

## Tools

| Tool | Arguments | Returns |
|---|---|---|
| `document_upload` | `filename`, `content_base64` (or `path` over stdio), optional `language`, `wait_seconds` | Document metadata |
| `document_status` | `document_id`, optional `wait_seconds` | Status |
| `document_get` | `document_id` | Metadata |
| `document_ocr` | `document_id`, `format` = `text` \| `markdown` \| `json` | Extracted content, `final_text` with corrections, warnings, and the `engine` that read it |
| `document_search` | `query`, optional `limit` | Matching documents with snippets |
| `document_list` | optional `limit` | Recent documents |
| `document_delete` | `document_id` | Confirmation |

## Streamable HTTP (service already running)

The web service serves MCP at `/mcp`.

```bash
# Claude Code
claude mcp add --transport http ocr-center http://localhost:8000/mcp

# with authentication enabled
claude mcp add --transport http ocr-center http://localhost:8000/mcp \
  --header "Authorization: Bearer <key>"
```

Cursor and other clients: add a remote MCP server with URL
`http://localhost:8000/mcp` and, when auth is on, the `Authorization` header.
Over HTTP, files are sent as `content_base64`.

To reach `/mcp` under a host name other than localhost, add it to
`OCR_ALLOWED_HOSTS` (DNS-rebinding protection).

## stdio (client launches the process)

Uses the same database and file directory as the web service.

```bash
claude mcp add --transport stdio \
  --env OCR_DATABASE_URL=postgresql://postgres@127.0.0.1:5432/ocr_center \
  --env OCR_DATA_DIR=/path/to/OCR_Center/data \
  ocr-center -- /path/to/OCR_Center/.venv/bin/ocr-center-mcp
```

Over stdio, `document_upload` also accepts a local `path`. If the web service
is running at the same time, set `OCR_MCP_WORKER=0` so only the web service's
worker processes uploads.

## Not supported yet

ChatGPT connectors require a public HTTPS MCP endpoint with OAuth. OCR_Center
does not have OAuth yet.
