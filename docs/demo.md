# Public demo mode

`OCR_DEMO_MODE=true` turns the app into an anonymous demo. It uses the same web UI, API,
worker and Tesseract pipeline as a normal install. It runs at
<https://ocr-center-demo.onrender.com>. It is meant for synthetic samples and
throwaway files, not for real documents.

**The demo reads with Tesseract, not with OpenThai**, the engine recommended for a local install. Photos of
slides come out clearly worse here. OpenThai peaked at about 815 MB in [my benchmark](benchmark.md) and the free
plan has 512 MB, so I have not tried it there.

## What changes

| Area | Demo behaviour |
|---|---|
| Sessions | A random `HttpOnly` cookie per browser. Its hash is the tenant, so sessions are separated by the same checks as API-key tenants |
| Uploads | 5 MB, 3 pages, 16 megapixels per image |
| Jobs | One at a time. 2 waiting and 5 stored per session, 20 per hour per IP address, 6 in the queue overall |
| Requests | 180 per minute per IP address |
| Deletion | Files, results and corrections are deleted 15 minutes after upload, and also when the app starts or stops |
| Turned off | MCP, API keys, searchable PDF |

The size, page and request limits are maximums in the code. Environment variables can
lower them but not raise them. An OCR job that runs over 5 minutes restarts the app.

## Deploying on Render and Neon (free plans)

1. Create a free [Neon](https://neon.com) project in Singapore. Copy the direct
   connection string (connection pooling off).
2. In Render, choose **New > Blueprint** and select this repository. It reads
   [`render.yaml`](../render.yaml) and asks for `OCR_DATABASE_URL`. Paste the string there.
3. When it is live, check it:

   ```bash
   python scripts/check_demo.py https://<your-service>.onrender.com
   ```

Use a database that holds nothing else. Demo cleanup only touches `demo-` tenants, but a
public app should not share a database with private documents.

## Limits of the free plans

- Render stops the app after 15 minutes without traffic. The next visit takes about a
  minute to load.
- With the CPU and memory limited to Render's free size (0.1 CPU, 512 MB), a sample page
  took about 10 seconds on my test setup and a 16-megapixel photo 52 seconds. Memory peaked
  at 294 MB. In one run on Render itself, the image samples took 5 and 7 seconds and the
  2-page PDF 14 seconds.
- Neon allows 100 compute hours a month. Constant traffic, including an uptime monitor,
  can use them up, and the demo then stops until the next month.

## What it does not protect against

- Someone with many IP addresses can keep the queue full. The demo gets slow or refuses
  new jobs; it does not add cost.
- If Render kills the app without a normal shutdown, files are lost with its disk, but
  extracted text stays in Neon until the next start. Neon also keeps a short history of
  deleted rows for its restore feature.
- There is no malware scanning. Files are only parsed by Pillow, PDFium and Tesseract
  inside the container, and are only served back to the session that uploaded them.
