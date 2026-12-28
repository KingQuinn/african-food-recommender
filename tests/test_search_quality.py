import numpy as np

from evals.search import evaluate


def test_hybrid_beats_each_half(app):
    """Uses the labelled searches in evals/. If ranking changes surface new dishes, label them first."""
    results, _ = evaluate(app.extensions["recommender"])
    ndcg = {name: np.mean(r["ndcg"]) for name, r in results.items()}
    assert ndcg["hybrid"] >= 0.78
    assert ndcg["hybrid"] > ndcg["ingredient-only"] > ndcg["embedding-only"]
