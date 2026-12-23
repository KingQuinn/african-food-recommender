"""Download the embedding model into model/ so it ships with the app.

For hosts with a read-only disk, such as Vercel, where this runs as the build command.
Standard library only. The revision is pinned and every file is checked against its SHA-256.
"""

from __future__ import annotations

import hashlib
import urllib.request
from pathlib import Path

REPO = "Qdrant/bge-small-en-v1.5-onnx-Q"  # the ONNX build fastembed uses for BAAI/bge-small-en-v1.5
REVISION = "aa8f8b060edb00e03bfdd08813a2949946c8ba55"
FILES = {
    "model_optimized.onnx": "51f1bd0addd6e859e42c2c8021a5e5461385bb676a649f4b269aa445449f2431",
    "tokenizer.json": "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
    "tokenizer_config.json": "0b29c7bfc889e53b36d9dd3e686dd4300f6525110eaa98c76a5dafceb2029f53",
    "special_tokens_map.json": "5d5b662e421ea9fac075174bb0688ee0d9431699900b90662acd44b2a350503a",
    "config.json": "13582bcf2effc85b7bf3d3f5532e686bc1c9ce86bb009d10f0ec33cbe92299dd",
}
MODEL_DIR = Path(__file__).resolve().parent.parent / "model"


def main() -> None:
    MODEL_DIR.mkdir(exist_ok=True)
    for name, sha256 in FILES.items():
        url = f"https://huggingface.co/{REPO}/resolve/{REVISION}/{name}"
        with urllib.request.urlopen(url, timeout=60) as resp:
            data = resp.read()
        if hashlib.sha256(data).hexdigest() != sha256:
            raise SystemExit(f"checksum mismatch for {name}")
        (MODEL_DIR / name).write_bytes(data)
        print(f"{name}: {len(data) / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
