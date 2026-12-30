FROM python:3.12-slim-bookworm

# Tesseract 5 with Thai + English models.
RUN apt-get update \
 && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-tha tesseract-ocr-eng \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml README.md ./
COPY ocr_center ./ocr_center
COPY samples ./samples
RUN pip install --no-cache-dir .

# Optional second engine: docker compose build --build-arg WITH_OPENTHAI=1 (docs/install.md)
ARG WITH_OPENTHAI=0
COPY scripts/fetch_openthai.py ./scripts/
RUN if [ "$WITH_OPENTHAI" = 1 ]; then pip install --no-cache-dir '.[openthai]' && python scripts/fetch_openthai.py /opt/openthai; fi

# Optional formula reader for OpenThai, about 250 MB: --build-arg WITH_FORMULAS=1
ARG WITH_FORMULAS=0
COPY scripts/fetch_formulas.py ./scripts/
RUN if [ "$WITH_FORMULAS" = 1 ]; then python scripts/fetch_formulas.py /opt/formulas; fi

RUN useradd --create-home --uid 10001 ocr && mkdir -p /data && chown ocr /data
USER ocr
ENV OCR_DATA_DIR=/data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
  CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/health' % os.environ.get('PORT', '8000'), timeout=4)"
CMD ["ocr-center", "--host", "0.0.0.0"]
