"""Optional Gemini cooking notes, cached and budgeted.

* Only called when the user asks for AI tips (never on every search).
* Responses are cached by (model, ingredients, recipes) so repeat questions are free.
* A daily budget caps total Gemini calls; per-IP limits are applied in the route.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time

log = logging.getLogger(__name__)

PROMPT_VERSION = "v1"
FALLBACK_MODEL = "gemini-2.5-flash-lite"

SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "summary": {"type": "STRING"},
        "recipes": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "id": {"type": "STRING"},
                    "why": {"type": "STRING"},
                    "substitutions": {"type": "ARRAY", "items": {"type": "STRING"}},
                    "tip": {"type": "STRING"},
                },
                "required": ["id", "why", "substitutions", "tip"],
            },
        },
    },
    "required": ["summary", "recipes"],
}


class BudgetExceeded(Exception):
    pass


class AIUnavailable(Exception):
    pass


class CookingAssistant:
    def __init__(self, api_key: str | None, model: str, cache, daily_budget: int, cache_ttl: int):
        self.model = model
        self.cache = cache
        self.daily_budget = daily_budget
        self.cache_ttl = cache_ttl
        self.client = None
        if api_key:
            from google import genai
            from google.genai import types

            self._types = types
            self.client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=20_000))

    @property
    def enabled(self) -> bool:
        return self.client is not None

    def _budget_key(self) -> str:
        return f"ai-budget:{time.strftime('%Y-%m-%d', time.gmtime())}"

    def remaining_today(self) -> int:
        return max(0, self.daily_budget - self.cache.peek_count(self._budget_key()))

    def cache_key(self, ingredients: list[str], recipe_ids: list[str]) -> str:
        raw = json.dumps([PROMPT_VERSION, self.model, sorted(ingredients), recipe_ids])
        return "ai:" + hashlib.sha256(raw.encode()).hexdigest()

    def notes(self, ingredients: list[str], recipes: list[dict]) -> tuple[dict, bool]:
        """Return (notes, from_cache)."""
        key = self.cache_key(ingredients, [r["id"] for r in recipes])
        cached = self.cache.get(key)
        if cached:
            return cached, True
        if not self.enabled:
            raise AIUnavailable("AI tips are not configured on this server.")
        if self.cache.incr(self._budget_key(), ttl=26 * 3600) > self.daily_budget:
            raise BudgetExceeded("Today's AI tip budget is used up. Recipes still work; try tips again tomorrow.")

        result = self._generate(self._prompt(ingredients, recipes))
        known = {r["id"] for r in recipes}
        result["recipes"] = [x for x in result.get("recipes", []) if x.get("id") in known]
        self.cache.set(key, result, self.cache_ttl)
        return result, False

    def _prompt(self, ingredients: list[str], recipes: list[dict]) -> str:
        lines = []
        for r in recipes:
            lines.append(json.dumps({
                "id": r["id"], "dish": r["name"], "from": r.get("country") or r["region"],
                "you_have": r["have"], "missing": r["missing"],
                "possible_swaps": [f"{s['use']} for {s['need']}" for s in r["swaps"]],
            }, ensure_ascii=False))
        return (
            "You are a warm, practical cook who knows African home cooking well.\n"
            f"The user has: {', '.join(ingredients)}.\n"
            "For each dish below write: why it suits what they have (one sentence), up to 3 realistic "
            "substitutions for missing ingredients using common or regional alternatives, and one specific "
            "cooking tip that matters for this dish. Do not invent a full recipe or quantities. "
            "Start with a one or two sentence summary recommending which dish to cook first.\n"
            "Dishes (JSON lines):\n" + "\n".join(lines)
        )

    def _generate(self, prompt: str) -> dict:
        types = self._types
        config = types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=SCHEMA,
            temperature=0.4,
            max_output_tokens=900,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        )
        last_error = None
        for model in dict.fromkeys([self.model, FALLBACK_MODEL]):
            try:
                resp = self.client.models.generate_content(model=model, contents=prompt, config=config)
                if resp.parsed:
                    return dict(resp.parsed)
                return json.loads(resp.text)
            except Exception as e:  # network, quota, safety, bad JSON
                last_error = e
                log.warning("Gemini call failed on %s: %s", model, e)
        raise AIUnavailable("The AI service didn't respond. Please try again in a moment.") from last_error
