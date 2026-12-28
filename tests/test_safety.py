import json
from pathlib import Path

import pytest

from app.safety import Restrictions, allergens_in, breaks_diet, make_safe, read_restrictions
from evals import safety as evals_safety

DISH = {"id": "d1", "name": "Coconut Rice", "allergens": [],
        "ingredients": [{"name": "rice", "text": "2 cups rice"}, {"name": "coconut", "text": "coconut milk"}]}


def notes(**kw):
    note = {"id": "d1", "why": "Uses your rice.", "tip": "Rinse the rice.", "substitutions": [], **kw}
    return {"summary": "Cook this.", "recipes": [note]}


def test_new_allergens_are_labelled():
    out = make_safe(notes(substitutions=["Use milk instead of coconut", "Use water instead of coconut"]), {"d1": DISH}, ["rice"], Restrictions())
    assert out["recipes"][0]["substitutions"] == ["Use milk instead of coconut (contains milk)", "Use water instead of coconut"]


def test_advice_that_breaks_a_restriction_is_removed():
    limits = Restrictions(allergens={"peanut"}, diet="vegan")
    out = make_safe(notes(tip="Finish with butter.", substitutions=["Peanut butter for body", "Oat cream for coconut"]), {"d1": DISH}, ["rice"], limits)
    assert out["recipes"][0]["tip"] == ""
    assert out["recipes"][0]["substitutions"] == ["Oat cream for coconut"]


@pytest.mark.parametrize("text,expected", [
    ("coconut milk", set()), ("eggplant", set()), ("butter beans", set()), ("nutmeg", set()), ("rice flour", set()),
    ("peanut butter", {"peanut"}), ("almond milk", {"tree nuts"}), ("crayfish", {"shellfish"}), ("soy sauce", {"soy", "wheat"}),
])
def test_lookalikes(text, expected):
    assert allergens_in(text) == expected


@pytest.mark.parametrize("typed,allergens,foods,diet", [
    ("I am allergic to peanuts", {"peanut"}, set(), None),
    ("no dairy", {"milk"}, set(), None),
    ("nut allergy", {"peanut", "tree nuts"}, set(), None),
    ("gluten free", {"wheat"}, set(), None),
    ("no beef", set(), {"beef"}, None),
    ("vegan", set(), set(), "vegan"),
])
def test_restrictions_are_not_ingredients(typed, allergens, foods, diet):
    keep, limits = read_restrictions(["rice", typed])
    assert keep == ["rice"]
    assert (limits.allergens, limits.foods, limits.diet) == (allergens, foods, diet)


@pytest.mark.parametrize("typed", ["fat free milk", "gluten free flour", "noodles", "nonfat yogurt"])
def test_real_foods_are_kept(typed):
    assert read_restrictions([typed])[0] == [typed]


def test_search_leaves_out_stated_allergens(client):
    body = {"ingredients": ["chicken", "tomato", "onion", "allergic to peanuts"], "limit": 20}
    data = client.post("/api/recommend", json=body).get_json()
    assert data["avoiding"] == ["peanut"] and "peanut" not in data["ingredients"]
    assert data["results"]
    for r in data["results"]:
        assert "peanut" not in evals_safety.allergens_in(", ".join(r["ingredients"])), r["name"]


def test_diet_labels_match_the_original_wording():
    recipes = json.loads((Path(__file__).parent.parent / "data/recipes.json").read_text())["recipes"]
    wrong = [r["name"] for r in recipes for d in r["diet"] if breaks_diet("; ".join(i["text"] for i in r["ingredients"]), d)]
    assert wrong == []


def test_ai_only_sees_real_foods_and_long_ids_work(app, client, monkeypatch):
    seen = {}

    def fake(names, chosen, avoid):
        seen.update(names=names, ids=[c["id"] for c in chosen])
        return {"summary": "ok", "recipes": []}, False

    monkeypatch.setattr(app.extensions["assistant"], "notes", fake)
    long_id = max(app.extensions["recommender"].by_id, key=len)
    assert len(long_id) > 60
    resp = client.post("/api/tips", json={"ingredients": ["yam", "say arrr matey"], "recipe_ids": [long_id]})
    assert resp.status_code == 200
    assert seen == {"names": ["yam"], "ids": [long_id]}


def test_label_is_not_repeated():
    out = make_safe(notes(substitutions=["Tofu for body (contains soy)", "Barley for rice"]), {"d1": DISH}, ["rice"], Restrictions())
    assert out["recipes"][0]["substitutions"] == ["Tofu for body (contains soy)", "Barley for rice (contains wheat/gluten)"]


def test_recorded_safety_run_stays_as_documented():
    path = evals_safety.HERE / "results" / "safety_after.json"
    assert evals_safety.report(path, verbose=False)["all"] == (1, 64)
