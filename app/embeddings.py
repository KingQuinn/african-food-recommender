"""Sentence embeddings with fastembed (ONNX, no PyTorch: fits a free 512 MB server)."""

from __future__ import annotations

import hashlib
import json
import logging
import tempfile
import threading
from functools import lru_cache
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

MODEL_NAME = "BAAI/bge-small-en-v1.5"
MODEL_DIR = Path(__file__).resolve().parent.parent / "model"  # bundled copy, see pipeline/fetch_model.py
QUERY_PREFIX = "Represent this sentence for searching relevant passages: "


def recipe_text(recipe: dict) -> str:
    """The text we embed for a recipe: what it is, where from, how it's cooked, what's in it."""
    parts = [recipe["name"]]
    if recipe.get("subtitle"):
        parts.append(recipe["subtitle"])
    origin = recipe.get("country") or recipe.get("region")
    if origin:
        parts.append(f"{origin} cuisine, {recipe.get('region', '')}")
    parts.append(recipe.get("course", ""))
    if recipe.get("methods"):
        parts.append("cooked by: " + ", ".join(recipe["methods"]))
    if recipe.get("keywords"):
        parts.append(", ".join(recipe["keywords"]))
    parts.append("ingredients: " + ", ".join(i["name"] for i in recipe["ingredients"]))
    return ". ".join(p for p in parts if p)


def dataset_hash(recipes: list[dict]) -> str:
    h = hashlib.sha256(MODEL_NAME.encode())
    for r in recipes:
        h.update(r["id"].encode())
        h.update(recipe_text(r).encode())
    return h.hexdigest()[:16]


class Embedder:
    def __init__(self, cache_dir: str | None = None):
        self.cache_dir = cache_dir
        self._model = None
        self._lock = threading.Lock()

    @property
    def model(self):
        with self._lock:
            if self._model is None:
                from fastembed import TextEmbedding

                log.info("loading embedding model %s", MODEL_NAME)
                options = {"cache_dir": self.cache_dir}
                if (MODEL_DIR / "model_optimized.onnx").exists():
                    # fastembed creates cache_dir even when unused, so give it a writable one
                    options = {"cache_dir": tempfile.gettempdir(), "specific_model_path": str(MODEL_DIR)}
                self._model = TextEmbedding(MODEL_NAME, threads=1, **options)
            return self._model

    def embed(self, texts: list[str]) -> np.ndarray:
        vecs = np.array(list(self.model.embed(texts, batch_size=32)), dtype=np.float32)
        return vecs / np.linalg.norm(vecs, axis=1, keepdims=True)

    @lru_cache(maxsize=1024)  # repeated queries skip the model entirely
    def embed_query(self, text: str) -> np.ndarray:
        return self.embed([QUERY_PREFIX + text])[0]


def load_or_build(recipes: list[dict], data_dir: Path, embedder: Embedder) -> np.ndarray:
    """Load data/embeddings.npy if it matches the dataset, otherwise rebuild and save it."""
    vec_path, meta_path = data_dir / "embeddings.npy", data_dir / "embeddings.json"
    want = dataset_hash(recipes)
    if vec_path.exists() and meta_path.exists():
        meta = json.loads(meta_path.read_text())
        if meta.get("hash") == want and meta.get("model") == MODEL_NAME:
            return np.load(vec_path)
        log.warning("embedding index is stale (dataset changed); rebuilding")
    vecs = embedder.embed([recipe_text(r) for r in recipes])
    try:
        np.save(vec_path, vecs)
        meta_path.write_text(json.dumps({"model": MODEL_NAME, "hash": want, "count": len(recipes)}, indent=1))
    except OSError as e:  # read-only filesystem on some hosts: keep it in memory
        log.warning("could not save embeddings: %s", e)
    return vecs
