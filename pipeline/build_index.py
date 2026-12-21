"""Precompute recipe embeddings into data/embeddings.npy (the app also rebuilds them if stale).

Usage:  python -m pipeline.build_index
"""

import json
import os
from pathlib import Path

from app.embeddings import Embedder, load_or_build

ROOT = Path(__file__).resolve().parent.parent


def main() -> None:
    data = json.loads((ROOT / "data" / "recipes.json").read_text(encoding="utf-8"))
    embedder = Embedder(os.getenv("FASTEMBED_CACHE_PATH", str(ROOT / ".cache" / "fastembed")))
    vecs = load_or_build(data["recipes"], ROOT / "data", embedder)
    print(f"embeddings ready: {vecs.shape[0]} recipes x {vecs.shape[1]} dims")


if __name__ == "__main__":
    main()
