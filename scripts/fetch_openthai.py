"""Download the pinned OpenThai OCR Text model (Apache-2.0, about 8 MB) and check every hash.

    python scripts/fetch_openthai.py <new folder>

Then set OCR_ENGINE=openthai and OCR_OPENTHAI_DIR=<folder>. The model runs on this machine;
no document leaves it.
"""

import hashlib
import sys
import urllib.request
from pathlib import Path

BASE = "https://huggingface.co/iapp/OpenThai2.2-OCR-Text-20261127/resolve/81237a7e44cee9588ca31bea0f0abdf0653adcb1/"
FILES = {
    "config.json": "1964a8bcbbb62fd471a8e5d518d460381e066374f33418731000439258d3ac8d",
    "det.onnx": "193bab7a04fca699a6c82e6abb5b81bdb28177f0abd4062552b04908dafb19f8",
    "det.yml": "3ac018be6f97499a08faa3bbdeb33640968d9307f6736d152902747a9f259593",
    "judge9.onnx": "8e421711f75ecdfa974677f0b76e0771af6cd64170bde0b299c7fe02343e242a",
    "NOTICE": "bf146b77496b7893d28a5900dc7286631c767429240b61ba04aa1d495a86168d",
    "rec.onnx": "82ec89533346faadcb30df96703dad2dd7521de65709e60d83fd9745b8968124",
    "rec2.onnx": "6ec0f96f5ade665fc7eb33a9800ed055bc220870cbf963cf97c4750e64cd27ce",
    "rec_dict.txt": "259ef2636cec0eeae225ae9fd9a63fa9305285650c22d7ec34fe8a82b24c2f1a",
    "requirements.txt": "7a90814e21980363a2bedd185592094aeb53c32495cba759546f180d1bcc3c29",
    "runtime/__init__.py": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    "runtime/dewarp.py": "52670af1707950399bf505018e5aba7e60058582ad79a5a77a81025a643b2527",
    "runtime/line_engine.py": "423b8c7e195d7f577ecfc77a9dd0a561be90bf2b5ddb8edb2a9d89c038abc540",
    "runtime/thai_norm.py": "53a03ac139fb0de3e7aec0f5b8ab69b0b519fb5e636f7c1de09cb357b023344a",
}

out = Path(sys.argv[1])
out.mkdir(parents=True)
for name, want in FILES.items():
    with urllib.request.urlopen(BASE + name, timeout=120) as r:
        data = r.read()
    got = hashlib.sha256(data).hexdigest()
    if got != want:
        sys.exit(f"{name}: hash {got} does not match the pinned {want}; nothing should be run from {out}")
    target = out / name
    target.parent.mkdir(exist_ok=True)
    target.write_bytes(data)
print(f"OpenThai OCR Text saved in {out}")
