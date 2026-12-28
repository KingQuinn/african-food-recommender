"""Search-quality evaluation: ingredient-only vs embedding-only vs hybrid on labelled searches.

    python -m evals.search pool      # add any unlabelled results to search_labels.csv
    python -m evals.search score     # compare the three rankers

Grades in search_labels.csv (someone has exactly these ingredients, plus salt, oil and stock cubes):
    3  great: their main ingredients are the heart of this dish and little is missing
    2  good: clearly uses their main ingredients; a normal small shop finishes it
    1  weak: uses something they have, but the dish is really about something else
    0  bad: wrong dish, or needs mostly things they don't have
`grade` is the first-pass label. Put your own in `human_grade`; it wins wherever it is filled in.
Every ranker's top 4 is pooled and shuffled, so the labeller can't see which ranker found a dish.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import random
import re
from collections import defaultdict
from pathlib import Path

import numpy as np

import app.recommender as rec_module
from app.embeddings import Embedder, load_or_build
from app.recommender import Query, Recommender

HERE = Path(__file__).parent
ROOT = HERE.parent
LABELS = HERE / "search_labels.csv"
FIELDS = ["query_id", "you_have", "recipe_id", "dish", "dish_ingredients", "grade", "human_grade"]
SYSTEMS = ["ingredient-only", "embedding-only", "hybrid"]
K = 4


def load() -> Recommender:
    recipes = json.loads((ROOT / "data/recipes.json").read_text(encoding="utf-8"))["recipes"]
    embedder = Embedder(str(ROOT / ".cache/fastembed"))
    return Recommender(recipes, load_or_build(recipes, ROOT / "data", embedder), embedder)


def rank(rec: Recommender, ingredients: list[str], system: str, hybrid_weight: float | None = None) -> list[str]:
    q = Query(ingredients=ingredients, limit=K)
    if system == "embedding-only":  # no ingredient logic at all, not even "must use one of yours"
        names, _ = rec.normalise(ingredients)
        ids, seen = [], set()
        for i in np.argsort(-rec._semantic(q, names)):
            key = re.sub(r"[^a-z]", "", rec.recipes[i]["name"].lower())
            if key not in seen:
                seen.add(key)
                ids.append(rec.recipes[i]["id"])
            if len(ids) == K:
                return ids
    live = rec_module.SEMANTIC_WEIGHT
    rec_module.SEMANTIC_WEIGHT = 0.0 if system == "ingredient-only" else live if hybrid_weight is None else hybrid_weight
    try:
        return [r["id"] for r in rec.recommend(q)["results"]]
    finally:
        rec_module.SEMANTIC_WEIGHT = live


def read_labels() -> list[dict]:
    return list(csv.DictReader(LABELS.open(encoding="utf-8"))) if LABELS.exists() else []


def queries() -> list[dict]:
    return json.loads((HERE / "search_queries.json").read_text())


def pool() -> None:
    rec, rows = load(), read_labels()
    have = {(r["query_id"], r["recipe_id"]) for r in rows}
    added = 0
    for q in queries():
        ids = {i for s in SYSTEMS for i in rank(rec, q["ingredients"], s)}
        new = sorted(i for i in ids if (q["id"], i) not in have)
        random.Random(q["id"]).shuffle(new)
        for i in new:
            r = rec.by_id[i]
            rows.append(dict(zip(FIELDS, [q["id"], ", ".join(q["ingredients"]), i, r["name"],
                                          ", ".join(x["name"] for x in r["ingredients"]), "", ""])))
        added += len(new)
    rows.sort(key=lambda r: r["query_id"])  # stable: keeps the shuffle within a query
    with LABELS.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        w.writerows(rows)
    print(f"{added} new results to label, {len(rows)} in total: {LABELS}")


def dcg(grades: list[int]) -> float:
    return sum((2 ** g - 1) / math.log2(n + 2) for n, g in enumerate(grades))


def evaluate(rec: Recommender) -> tuple[dict, dict]:
    grades, humans = defaultdict(dict), 0
    for r in read_labels():
        g = (r["human_grade"] or "").strip() or r["grade"].strip()
        humans += bool((r["human_grade"] or "").strip())
        if g:
            grades[r["query_id"]][r["recipe_id"]] = int(g)
    out = {s: {"ndcg": [], "good": [], "top1": [], "any": []} for s in SYSTEMS}
    for q in queries():
        known = grades[q["id"]]
        ideal = dcg(sorted(known.values(), reverse=True)[:K])
        for s in SYSTEMS:
            ids = rank(rec, q["ingredients"], s)
            missing = [i for i in ids if i not in known]
            if missing:
                raise SystemExit(f"{q['id']}: unlabelled results {missing}. Run `pool`, then grade the new rows.")
            got = [known[i] for i in ids]
            out[s]["ndcg"].append(dcg(got) / ideal if ideal else 0.0)
            out[s]["good"].append(sum(g >= 2 for g in got) / K)
            out[s]["top1"].append(float(bool(got) and got[0] >= 2))
            out[s]["any"].append(float(any(g >= 2 for g in got)))
    return out, {"labels": sum(map(len, grades.values())), "human": humans}


def ci_of_difference(a: list[float], b: list[float]) -> tuple[float, float, float]:
    """Mean of a-b with a 95% paired bootstrap interval over searches."""
    d = np.array(a) - np.array(b)
    means = np.random.default_rng(0).choice(d, (10_000, len(d))).mean(axis=1)
    return float(d.mean()), *map(float, np.percentile(means, [2.5, 97.5]))


def score() -> None:
    results, info = evaluate(load())
    qs = queries()
    print(f"{len(qs)} searches, {info['labels']} labelled results ({info['human']} graded by a person)\n")
    print(f"{'':16} {'nDCG@4':>7} {'good in top 4':>14} {'good first':>11} {'any good':>9}")
    for s in SYSTEMS:
        r = {k: np.mean(v) for k, v in results[s].items()}
        print(f"{s:16} {r['ndcg']:7.3f} {r['good']:14.0%} {r['top1']:11.0%} {r['any']:9.0%}")
    print("\nnDCG@4 difference (95% CI)")
    for a, b in (("hybrid", "ingredient-only"), ("hybrid", "embedding-only"), ("ingredient-only", "embedding-only")):
        m, lo, hi = ci_of_difference(results[a]["ndcg"], results[b]["ndcg"])
        print(f"  {a} - {b}: {m:+.3f} ({lo:+.3f} to {hi:+.3f}){'' if lo <= 0 <= hi else '  *'}")
    print("\nnDCG@4 by kind of search")
    for kind in dict.fromkeys(q["kind"] for q in qs):
        idx = [n for n, q in enumerate(qs) if q["kind"] == kind]
        print(f"  {kind:8} (n={len(idx):2}) " + "  ".join(f"{s} {np.mean([results[s]['ndcg'][n] for n in idx]):.3f}" for s in SYSTEMS))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["pool", "score"])
    {"pool": pool, "score": score}[ap.parse_args().cmd]()
