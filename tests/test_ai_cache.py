import pytest

from app.cache import MemoryCache
from app.llm import BudgetExceeded, CookingAssistant

RECIPE = {"id": "r1", "name": "Jollof", "region": "West Africa", "country": "Nigeria",
          "have": ["rice"], "missing": ["tomato"], "swaps": []}


class FakeAssistant(CookingAssistant):
    def __init__(self, **kw):
        super().__init__(api_key=None, model="test-model", cache=MemoryCache(), **kw)
        self.client = object()  # pretend a key was configured
        self.calls = 0

    def _generate(self, prompt):
        self.calls += 1
        return {"summary": "Cook jollof.", "recipes": [{"id": "r1", "why": "x", "substitutions": [], "tip": "y"},
                                                        {"id": "hallucinated", "why": "", "substitutions": [], "tip": ""}]}


def test_answers_are_cached_and_filtered():
    ai = FakeAssistant(daily_budget=10, cache_ttl=60)
    first, cached = ai.notes(["rice"], [RECIPE])
    assert not cached and ai.calls == 1
    assert [r["id"] for r in first["recipes"]] == ["r1"]  # unknown ids dropped
    again, cached = ai.notes(["rice"], [RECIPE])
    assert cached and ai.calls == 1 and again == first


def test_daily_budget():
    ai = FakeAssistant(daily_budget=2, cache_ttl=60)
    ai.notes(["rice"], [RECIPE])
    ai.notes(["beans"], [RECIPE])
    with pytest.raises(BudgetExceeded):
        ai.notes(["yam"], [RECIPE])
    assert ai.calls == 2
    ai.notes(["rice"], [RECIPE])  # cached answers still work when the budget is spent


def test_memory_cache_ttl_and_eviction():
    c = MemoryCache(max_items=2)
    c.set("a", 1, ttl=60); c.set("b", 2, ttl=60); c.set("c", 3, ttl=60)
    assert c.get("a") is None and c.get("c") == 3
    c.set("old", 1, ttl=-1)
    assert c.get("old") is None
