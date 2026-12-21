FROM python:3.12-slim-bookworm

# Tesseract 5 with Thai + English models. No Ghostscript: OCRmyPDF is run with
# --output-type pdf, which does not need it (and avoids its AGPL licence).
RUN apt-get update \
 && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-tha tesseract-ocr-eng \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml README.md ./
COPY ocr_center ./ocr_center
RUN pip install --no-cache-dir .

RUN useradd --create-home --uid 10001 ocr && mkdir -p /data && chown ocr /data
USER ocr
ENV OCR_DATA_DIR=/data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"
CMD ["ocr-center", "--host", "0.0.0.0", "--port", "8000"]
