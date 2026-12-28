"""Merge raw scraped recipes into the cleaned, cited dataset the app serves.

Inputs (any that exist):
  data/raw/scraped.jsonl          food blogs (pipeline.scrape)
  data/raw/wikibooks.jsonl        Wikibooks Cookbook (pipeline.wikibooks)
  data/raw/seriouseats_2025.json  the original 2025 Serious Eats scrape

Output: data/recipes.json

Usage:  python -m pipeline.clean
"""

from __future__ import annotations

import hashlib
import html
import json
import re
from collections import Counter
from datetime import date
from pathlib import Path

from app.africa import dish_country, find_country, find_region, region_of
from app.ingredients import is_staple, known, parse_line
from app.safety import allergens_in, breaks_diet

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "recipes.json"

MEAT = {"chicken", "chicken thigh", "chicken breast", "chicken wing", "beef", "ground beef", "goat", "lamb",
        "ground lamb", "turkey", "guinea fowl", "pork", "sausage", "offal", "fish", "dried fish", "crayfish",
        "shrimp", "seafood", "meat", "stock"}
ANIMAL = MEAT | {"egg", "butter", "milk", "yogurt", "cream", "cheese", "honey"}

# Clickbait headlines from the original Serious Eats scrape -> dish names.
TITLE_OVERRIDES = {
    "My Family’s One-Pot Nigerian Beef Stew Is Rich, Comforting, and Weeknight-Ready": "One-Pot Nigerian Beef Stew",
    "If You Love Ratatouille, You Need to Try This Bold, Saucy Eggplant Dish": "Nigerian Garden Egg Stew",
    "Yes, Cucumbers Belong in Your Omelet—This Recipe Proves It": "Nigerian Cucumber Omelet",
    "Move Over Coleslaw: This 10-Minute Nigerian Salad Deserves a Spot at Your Next Cookout": "Nigerian Salad",
    "I Traded Pumpkin Pie for This Egyptian Classic—and It Might Be Even Better": "Egyptian Pumpkin Pie (Feteer Bil Ara’)",
    "How to Make Smoky Shawarma That Rivals the Best Street Stalls": "Egyptian Chicken Shawarma",
    "This Egyptian Brunch Classic Is the Ultimate Crowd-Pleaser": "Ful Medames (Egyptian Fava Beans)",
    "This Creamy, Cheesy Baked Pasta Is Egypt's Ultimate Comfort Food": "Macarona Béchamel (Egyptian Baked Pasta)",
    "This Smoky Moroccan Dish Is All You Need for an Effortless Summer Feast": "Moroccan Grilled Meat Skewers",
}

COURSES = [
    ("Drink", r"\b(drink|beverage|juice|smoothie|zobo|bissap|kunu|tea|cocktail|punch|chapman|lemonade|shake)\b"),
    ("Dessert", r"\b(dessert|cake|cookie|biscuit|pie|pudding|sweet|candy|donut|doughnut|ice cream|basbousa|brownie|muffin)\b"),
    ("Bread & Pastry", r"\b(bread|chapati|injera|flatbread|pastr\w*|harcha|msemen|baghrir|roll|bun|briouat|bastila|pastilla|samosa|meat pie)\b"),
    ("Soup & Stew", r"\b(soup|stew|wat|wot|tagine|tajine|harira|chorba|sauce|curry|egusi|ogbono|okra|okro|efo|pepper ?soup|banga|afang|edikaikong|oha|bitterleaf|potage|mafe|maafe)\b"),
    ("Snack", r"\b(snack|small chops|chin ?chin|puff ?puff|akara|plantain chips|kebab|kabob|skewer|suya|fritter|appetizer|dip|bites|street food)\b"),
    ("Breakfast", r"\b(breakfast|porridge|pap|akamu|ogi|omelet|omelette|pancake|brunch)\b"),
    ("Side", r"\b(side|salad|slaw|dodo|fried plantain|swallow|fufu|ugali|eba|amala|pounded yam|tuwo|banku|kenkey)\b"),
    ("Main", r"\b(main|dinner|lunch|rice|jollof|couscous|pasta|chicken|beef|fish|lamb|goat|beans|yam|entree|entrée)\b"),
]


def clean_title(title: str, site: str = "") -> tuple[str, str | None]:
    t = " ".join(html.unescape(title).split())
    t = TITLE_OVERRIDES.get(t, t)
    subtitle = None
    if site:
        site_rx = r"\s*".join(re.escape(w) for w in re.findall(r"[A-Za-z0-9]+", site))
        t = re.sub(rf"\s*[-–|:]\s*[^-–|]*{site_rx}[^-–|]*$", "", t, flags=re.I)
        t = re.sub(rf"\s+(recipe\s+)?(from|by)\s+{site_rx}\b.*$", "", t, flags=re.I)
    m = re.match(r"^(.*?)\s+[-–|]\s+(.+)$", t)
    if m and len(m.group(1)) >= 4:
        t, subtitle = m.group(1), m.group(2)
        site_words = re.sub(r"[^a-z]", "", site.lower())
        if site_words and site_words in re.sub(r"[^a-z]", "", subtitle.lower()) or re.search(r"\bblog\b", subtitle, re.I):
            subtitle = None  # "... - Afrolems Nigerian Food Blog"
    t = re.sub(r"^(how to (make|cook) |easy |the best |best |perfect |authentic |homemade |simple |quick )+", "", t, flags=re.I)
    t = re.sub(r"\s+recipes?\b", "", t, flags=re.I).strip(" :-")
    t = re.sub(r"\s*\(\s*\)", "", t)
    return (t[:1].upper() + t[1:]) if t else title.strip(), subtitle


def iso_minutes(value: str | None) -> int | None:
    if not value:
        return None
    m = re.fullmatch(r"P(?:\d+D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:\d+S)?", value.strip())
    if not m or not (m.group(1) or m.group(2)):
        return None
    minutes = int(m.group(1) or 0) * 60 + int(m.group(2) or 0)
    return minutes if 0 < minutes < 60 * 72 else None


def servings(value: str | None) -> int | None:
    m = re.search(r"\d+", value or "")
    return int(m.group()) if m and 0 < int(m.group()) < 100 else None


def course_of(*texts: str) -> str:
    hay = " ".join(t for t in texts if t).lower().replace("-", " ")
    for course, rx in COURSES:
        if re.search(rx, hay):
            return course
    return "Main"


def load_raw() -> list[dict]:
    records: list[dict] = []
    for name in ("scraped.jsonl", "wikibooks.jsonl"):
        path = RAW / name
        if path.exists():
            for line in path.read_text(encoding="utf-8").split("\n"):
                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError:
                    continue  # a half-written line from a scrape still in progress
    legacy = RAW / "seriouseats_2025.json"
    if legacy.exists():
        for r in json.loads(legacy.read_text(encoding="utf-8")):
            records.append({
                "url": r["source"], "site": "Serious Eats", "title": r["dish_name"],
                "ingredients": r["ingredients"], "cuisine": "", "category": "", "keywords": "",
                "method_tags": [], "listing_categories": [], "retrieved": "2025-11-03",
                "country_hint": find_country(r["dish_name"], r["source"]),
            })
    return [r for r in records if not r.get("error")]


def diet_of(names: set[str], text: str) -> list[str]:
    """Only claim a diet when every ingredient is recognised (stock is assumed meat-based) and the
    full original wording agrees, so "chicken bouillon" isn't vegan just because it's a stock cube."""
    diets = _diet_of_names(names)
    return [d for d in diets if not breaks_diet(text, d)]


def _diet_of_names(names: set[str]) -> list[str]:
    if not all(known(n) for n in names):
        return []
    if not names & ANIMAL:
        return ["vegan", "vegetarian"]
    if not names & MEAT:
        return ["vegetarian"]
    return []


def build(raw: list[dict]) -> list[dict]:
    out, seen = [], set()
    for r in raw:
        name, subtitle = clean_title(r["title"], r["site"])
        key = (re.sub(r"[^a-z]", "", name.lower()), r["site"])
        if key in seen:
            continue

        ingredients, names = [], set()
        for line in r["ingredients"]:
            if re.search(r"9jafoodie|afrolems|subscribe|newsletter|^recipe$", line, re.I):
                continue  # blog furniture picked up next to the ingredient list
            canon = parse_line(line)
            if canon and canon not in names:
                names.add(canon)
                ingredients.append({"name": canon, "text": " ".join(html.unescape(line).split())})
        core = [i for i in ingredients if not is_staple(i["name"])]
        if len(core) < 2:
            continue

        slug_text = " ".join(s.replace("-", " ") for s in r.get("listing_categories", []))
        country = (r.get("country_hint") or find_country(name, r.get("cuisine"), r.get("keywords"), r["url"])
                   or dish_country(f"{name} {subtitle or ''}"))
        region = region_of(country) or r.get("region_hint") or find_region(name, r.get("cuisine"), slug_text) or "Across Africa"
        all_names = {i["name"] for i in ingredients}
        # every original line, including repeats that were merged above
        all_text = "; ".join([name, *all_names, *(html.unescape(line) for line in r["ingredients"])])
        seen.add(key)
        out.append({
            "id": f"{re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-')[:60]}-{hashlib.sha1(r['url'].encode()).hexdigest()[:6]}",
            "name": name,
            "subtitle": subtitle,
            "country": country,
            "region": region,
            "course": course_of(r.get("category", ""), name, subtitle or "", slug_text),
            "total_minutes": iso_minutes(r.get("total_time")),
            "servings": servings(r.get("yield")),
            "methods": r.get("method_tags", []),
            "keywords": [k.strip() for k in (r.get("keywords") or "").split(",") if k.strip() and len(k) < 40][:8],
            "diet": diet_of(all_names, all_text),
            "allergens": sorted(allergens_in(all_text)),
            "tags": r.get("tags", []),
            "ingredients": ingredients,
            "source": {
                "site": r["site"],
                "url": r["url"],
                "author": r.get("author"),
                "license": r.get("license"),
                "retrieved": r.get("retrieved"),
            },
        })
    return sorted(out, key=lambda x: (x["region"], x["country"] or "", x["name"]))


def main() -> None:
    raw = load_raw()
    recipes = build(raw)
    by_site = Counter(r["source"]["site"] for r in recipes)
    payload = {
        "generated": date.today().isoformat(),
        "count": len(recipes),
        "notes": ("Ingredient lists and facts are summarised from the cited pages; full methods stay with "
                  "their authors. Wikibooks recipes are CC BY-SA 4.0 (Wikibooks contributors)."),
        "sources": [{"site": s, "recipes": n} for s, n in by_site.most_common()],
        "recipes": recipes,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(raw)} raw -> {len(recipes)} recipes written to {OUT.relative_to(ROOT)}")
    print("by site:", dict(by_site))
    print("by region:", dict(Counter(r["region"] for r in recipes)))
    print("by country:", dict(Counter(r["country"] for r in recipes).most_common(25)))
    print("by course:", dict(Counter(r["course"] for r in recipes)))


if __name__ == "__main__":
    main()
