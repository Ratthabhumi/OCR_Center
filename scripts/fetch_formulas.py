"""Download the two pinned models that read formulas (about 250 MB) and check every hash.

    python scripts/fetch_formulas.py <new folder>

Then set OCR_ENGINE=openthai, OCR_FORMULAS=true and OCR_FORMULAS_DIR=<folder>. The models run on
this machine; no document leaves it.

- PP-DocLayoutV3 by PaddlePaddle (Apache-2.0) finds formulas and charts.
- Pix2Text MFR 1.5 by breezedeus (MIT) writes a formula as LaTeX.
"""

import hashlib
import sys
import urllib.request
from pathlib import Path

LAYOUT = "https://huggingface.co/PaddlePaddle/PP-DocLayoutV3_onnx/resolve/46bbdf188bb0a772c08aed74882ce7e51a8f1ea6/"
READER = "https://huggingface.co/breezedeus/pix2text-mfr-1.5/resolve/1cef9f0bdcd6a4c63df7de1311fb0894593340cc/"
FILES = {
    "layout.onnx": (LAYOUT + "inference.onnx", "45bf71750b00739a41fc209f132eb104a4d6b5bb29483c9078164d8b87cf28ba"),
    "encoder.onnx": (READER + "encoder_model.onnx", "080a3f660f08bc9ebcacdd96e34be6b6400f8c7e62d7cd0dd8251badc37f610b"),
    "decoder.onnx": (READER + "decoder_model.onnx", "917deb98e91a0453c5f234f58a0f32f9fb037de8527c7eb4ed394daf9e692f2a"),
    "tokenizer.json": (READER + "tokenizer.json", "4ffbeb2143e6a38324bb6111b7a8109530d38a076a8439aa5777535f0a32758a"),
}

out = Path(sys.argv[1])
out.mkdir(parents=True)
for name, (url, want) in FILES.items():
    digest = hashlib.sha256()
    with urllib.request.urlopen(url, timeout=120) as r, open(out / name, "wb") as f:
        while chunk := r.read(1 << 20):
            digest.update(chunk)
            f.write(chunk)
    if digest.hexdigest() != want:
        (out / name).unlink()
        sys.exit(f"{name}: hash {digest.hexdigest()} does not match the pinned {want}; nothing should be used from {out}")
print(f"formula models saved in {out}")
