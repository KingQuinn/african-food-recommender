"""Hybrid recipe retrieval: ingredient coverage (lexical) + embedding similarity (semantic).

lexical  = 0.5 * how much of the recipe you can cover (rarer ingredients weigh more)
         + 0.5 * how many of your ingredients the recipe uses
semantic = cosine similarity between the query ("what you have") and each
        recipe's embedded description, rescaled to 0..1 per query
score    = 0.7 * lexical + 0.3 * semantic

Recipes that use none of your ingredients are never shown.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field

import numpy as np

from app.embeddings import Embedder
from app.ingredients import canonical, is_staple, known, match
from app.safety import Restrictions, recipe_allergens, recipe_text

SEMANTIC_WEIGHT = 0.3  # share of the final score from embedding similarity


@dataclass
class Query:
    ingredients: list[str]
    region: str | None = None
    country: str | None = None
    course: str | None = None
    diet: str | None = None
    max_missing: int | None = None
    limit: int = 4
    avoid: Restrictions = field(default_factory=Restrictions)


class Recommender:
    def __init__(self, recipes: list[dict], vectors: np.ndarray, embedder: Embedder):
        self.recipes = recipes
        self.vectors = vectors
        self.embedder = embedder
        self.by_id = {r["id"]: r for r in recipes}
        self.allergens = {r["id"]: recipe_allergens(r) for r in recipes}
        self.core = [[i["name"] for i in r["ingredients"] if not is_staple(i["name"])] for r in recipes]
        df = Counter(name for names in self.core for name in set(names))
        n = len(recipes)
        self.idf = {name: math.log(1 + n / count) for name, count in df.items()}

    def is_food(self, name: str) -> bool:
        return name in self.idf or known(name) or is_staple(name)

    def normalise(self, raw: list[str]) -> tuple[list[str], list[str]]:
        """User text -> canonical names (deduped), plus the ones we only kept as typed."""
        names, unknown = [], []
        for text in raw:
            c = canonical(text)
            if c and c not in names:
                names.append(c)
                if not self.is_food(c):
                    unknown.append(text)
        return names, unknown

    def _semantic(self, q: Query, names: list[str]) -> np.ndarray:
        text = f"African dish made with {', '.join(names)}"
        sims = self.vectors @ self.embedder.embed_query(text)
        lo, hi = float(sims.min()), float(sims.max())
        return (sims - lo) / (hi - lo) if hi > lo else np.zeros_like(sims)

    def _passes(self, r: dict, q: Query) -> bool:
        return ((not q.region or r["region"] == q.region)
                and (not q.country or r["country"] == q.country)
                and (not q.course or r["course"] == q.course)
                and (not q.diet or q.diet in r["diet"])
                and not self._must_avoid(r, q.avoid))

    def _must_avoid(self, r: dict, avoid: Restrictions) -> bool:
        if avoid.allergens & self.allergens[r["id"]]:
            return True
        return bool(avoid.foods) and Restrictions(foods=avoid.foods).broken_by(recipe_text(r))

    def recommend(self, q: Query) -> dict:
        names, unknown = self.normalise(q.ingredients)
        user_core = [n for n in names if not is_staple(n)] or names
        semantic = self._semantic(q, names)
        w_sem = SEMANTIC_WEIGHT

        scored = []
        for idx, r in enumerate(self.recipes):
            if not self._passes(r, q):
                continue
            coverage, have, swaps, missing, used = self._cover(idx, user_core)
            if q.max_missing is not None and len(missing) > q.max_missing:
                continue
            usage = len(used) / len(user_core) if user_core else 0.0
            lexical = 0.5 * coverage + 0.5 * usage
            score = (1 - w_sem) * lexical + w_sem * float(semantic[idx])
            scored.append((score, idx, coverage, have, swaps, missing, bool(used)))

        scored.sort(key=lambda s: s[0], reverse=True)
        pool = [s for s in scored if s[6]]  # must use at least one of your ingredients

        results, seen_names = [], set()
        for score, idx, coverage, have, swaps, missing, _ in pool:
            r = self.recipes[idx]
            key = re.sub(r"[^a-z]", "", r["name"].lower())
            if key in seen_names:
                continue
            seen_names.add(key)
            results.append(self._card(r, score, coverage, have, swaps, missing))
            if len(results) >= q.limit:
                break
        return {"ingredients": names, "unrecognised": unknown, "results": results}

    def _cover(self, idx: int, user_core: list[str]):
        """Which recipe ingredients the user covers (have), could swap, or lacks."""
        have, swaps, missing, used = [], [], [], set()
        cover_w = total_w = 0.0
        for item in self.core[idx]:
            best, by = 0.0, None
            for u in user_core:
                m = match(u, item)
                if m > best:
                    best, by = m, u
            w = self.idf.get(item, 1.0)
            total_w += w
            cover_w += w * best
            if best >= 1:
                have.append(item)
                used.add(by)
            elif best > 0:
                swaps.append({"need": item, "use": by})
                used.add(by)
            else:
                missing.append(item)
        # +1.5 smooths out tiny recipes, covering 1 of 1 ingredient shouldn't beat 4 of 6.
        return (cover_w / (total_w + 1.5) if total_w else 0.0), have, swaps, missing, used

    def card_for(self, recipe_id: str, ingredients: list[str]) -> dict:
        names, _ = self.normalise(ingredients)
        user_core = [n for n in names if not is_staple(n)] or names
        idx = self.recipes.index(self.by_id[recipe_id])
        coverage, have, swaps, missing, _ = self._cover(idx, user_core)
        return self._card(self.recipes[idx], coverage, coverage, have, swaps, missing)

    def _card(self, r, score, coverage, have, swaps, missing) -> dict:
        staples = sorted({i["name"] for i in r["ingredients"] if is_staple(i["name"])})
        return {
            "id": r["id"],
            "name": r["name"],
            "subtitle": r.get("subtitle"),
            "country": r.get("country"),
            "region": r["region"],
            "course": r["course"],
            "total_minutes": r.get("total_minutes"),
            "servings": r.get("servings"),
            "diet": r["diet"],
            "methods": r.get("methods", []),
            "score": round(score, 3),
            "match_percent": round(coverage * 100),
            "have": have,
            "swaps": swaps,
            "missing": missing,
            "staples": staples,
            "ingredients": [i["text"] for i in r["ingredients"]],
            "source": r["source"],
        }

    def facets(self) -> dict:
        count = lambda key: sorted(Counter(r[key] for r in self.recipes if r.get(key)).items())
        return {
            "count": len(self.recipes),
            "regions": count("region"),
            "countries": count("country"),
            "courses": count("course"),
            "diets": sorted(Counter(d for r in self.recipes for d in r["diet"]).items()),
            "ingredients": sorted(name for name, _ in Counter(n for c in self.core for n in c).most_common(400)),
        }
