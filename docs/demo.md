# Public demo mode

`OCR_DEMO_MODE=true` turns the app into an anonymous demo. It uses the same web UI, API,
worker and OCR pipeline as a normal install. It runs at
<https://ocr-center-demo.onrender.com>. It is meant for synthetic samples and
throwaway files, not for real documents.

**The demo on Render reads with OpenThai. Tesseract takes a page it cannot read, and fills in numbers and English
words it left out** (`OCR_SECOND_READ`), like the local pilot.
[`render.yaml`](../render.yaml) turns on a low-memory mode, because the normal one does not fit in 512 MB.
On my 60 [benchmark](benchmark.md) pages the low-memory mode made no more errors than the normal one.
The demo does not read formulas; the local pilot does.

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
- With the CPU and memory limited to Render's free size (0.1 CPU, 512 MB) on my PC, OpenThai took 11 to
  17 seconds for a sample image, 25 for the 2-page PDF and 63 to 79 for a photo of a slide (Tesseract: 55 to
  71 for the same photos). A 16-megapixel page full of text took 150 seconds. Memory peaked at 303 MB for the
  photos and 362 MB for a 16-megapixel image. OpenThai has not been timed on Render itself.
- That was without the second read. With it, on the same limits: 21 to 27 seconds for a sample image, 52 for the 2-page
  PDF, 44 to 73 for three photos of slides. A 16-megapixel page full of text took 136 seconds and a peak of 390 MB, and its second
  read hit the 40-second limit, so that page only got OpenThai's text and a warning. Pages above 6 megapixels are made smaller for the second read.
- The three memory settings in `render.yaml` belong together. Without the two `MALLOC_` ones, one photo of a
  slide was enough for the container to be killed.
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
