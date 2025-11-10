import requests
from bs4 import BeautifulSoup
import json
import time
import os
import random
from urllib.parse import urljoin
import argparse
import re

"""
Multi-source African recipe scraper.
Outputs JSON with schema: { dish_name, ingredients[], steps[], source }
"""

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/117.0 Safari/537.36"
}

SOURCES = [
    {
        "name": "Yummy Medley",
        "category_url": "https://www.yummymedley.com/category/african-cuisine/west-african-food-recipes",
        "page_pattern": "{base}/page/{n}/",
        "list_selectors": [
            "article h2.entry-title a",
            "article a.entry-title-link",
            ".entry-title a",
            "a.entry-title",
        ],
        "title_selector": "h1.entry-title",
        "ingredient_selectors": [
            "div.wprm-recipe-ingredient-group li.wprm-recipe-ingredient",
            "ul.wprm-recipe-ingredients li",
            "div.ingredients-section li",
        ],
        "step_selectors": [
            "div.wprm-recipe-instruction-text",
            "ol.wprm-recipe-instructions li",
            "div.instructions-section ol li",
        ],
        "limit": 120,
        "pages": 20,
    },
    {
        "name": "Chef Lola's Kitchen",
        "category_url": "https://cheflolaskitchen.com/category/recipes/african-recipes/",
        "page_pattern": "{base}page/{n}/",
        "list_selectors": [
            "h2.entry-title a",
            "article a.entry-title-link",
        ],
        "title_selector": "h1.entry-title",
        "ingredient_selectors": [
            "li.wprm-recipe-ingredient",
            "div.wprm-recipe-ingredient-group li",
        ],
        "step_selectors": [
            "div.wprm-recipe-instruction-text",
            "ol.wprm-recipe-instructions li",
        ],
        "limit": 120,
        "pages": 15,
    },
    {
        "name": "Immaculate Bites",
        "category_url": "https://www.africanbites.com/category/african",
        "page_pattern": "{base}/page/{n}/",
        "list_selectors": [
            "h2.entry-title a",
            "article a.entry-title-link",
            ".post-title a",
        ],
        "title_selector": "h1.entry-title",
        "ingredient_selectors": [
            "li.wprm-recipe-ingredient",
            "ul.wprm-recipe-ingredients li",
        ],
        "step_selectors": [
            "div.wprm-recipe-instruction-text",
            "ol.wprm-recipe-instructions li",
        ],
        "limit": 120,
        "pages": 15,
    },
    {
        "name": "Kaluhi's Kitchen",
        "category_url": "https://www.kaluhiskitchen.com/category/main/",
        "page_pattern": "{base}page/{n}/",
        "list_selectors": [
            "h2.entry-title a",
            "article a.entry-title-link",
            ".entry-title a",
        ],
        "title_selector": "h1.entry-title",
        "ingredient_selectors": [
            "li.wprm-recipe-ingredient",
            "div.wprm-recipe-ingredient-group li",
            "div.recipe-ingredients li",
            "section#recipe li",
        ],
        "step_selectors": [
            "div.wprm-recipe-instruction-text",
            "ol.wprm-recipe-instructions li",
            "div.recipe-instructions li",
            "section#recipe ol li",
        ],
        "limit": 120,
        "pages": 15,
    },
    {
        "name": "9jafoodie",
        "category_url": "https://9jafoodie.com/category/1-9jafoodie-recipes/",
        "page_pattern": "{base}page/{n}/",
        "list_selectors": [
            "h2.entry-title a",
            "article a.entry-title-link",
            ".entry-title a",
        ],
        "title_selector": "h1.entry-title",
        "ingredient_selectors": [
            "li.wprm-recipe-ingredient",
            "div.wprm-recipe-ingredient-group li",
            "ul.wprm-recipe-ingredients li",
        ],
        "step_selectors": [
            "div.wprm-recipe-instruction-text",
            "ol.wprm-recipe-instructions li",
        ],
        "limit": 120,
        "pages": 12,
    },
    {
        "name": "Taste of Maroc",
        "category_url": "https://tasteofmaroc.com/category/moroccan-food/moroccan-recipes/",
        "page_pattern": "{base}page/{n}/",
        "list_selectors": [
            "h2.entry-title a",
            "article a.entry-title-link",
            ".entry-title a",
        ],
        "title_selector": "h1.entry-title",
        "ingredient_selectors": [
            "li.wprm-recipe-ingredient",
            "div.wprm-recipe-ingredient-group li",
            "ul.wprm-recipe-ingredients li",
        ],
        "step_selectors": [
            "div.wprm-recipe-instruction-text",
            "ol.wprm-recipe-instructions li",
        ],
        "limit": 120,
        "pages": 12,
    },
    {
        "name": "Afrolems",
        "category_url": "https://www.afrolems.com/category/nigerian-recipes/",
        "page_pattern": "{base}page/{n}/",
        "list_selectors": [
            "h2.entry-title a",
            "article a.entry-title-link",
            ".entry-title a",
        ],
        "title_selector": "h1.entry-title",
        "ingredient_selectors": [
            "li.wprm-recipe-ingredient",
            "div.wprm-recipe-ingredient-group li",
            "ul.wprm-recipe-ingredients li",
        ],
        "step_selectors": [
            "div.wprm-recipe-instruction-text",
            "ol.wprm-recipe-instructions li",
        ],
        "limit": 120,
        "pages": 12,
    },
    {
        "name": "Serious Eats — West African",
        "category_url": "https://www.seriouseats.com/west-african-recipes-5117267",
        "page_pattern": "{base}",
        "list_selectors": [
            "article a",
            "a",
        ],
        "title_selector": "h1",
        "ingredient_selectors": [
            "li[itemprop='recipeIngredient']",
            "ul.ingredient-list li",
            "section.ingredients li",
        ],
        "step_selectors": [
            "li[itemprop='recipeInstructions']",
            "ol.instructions li",
            "section.instructions li",
        ],
        "allow_patterns": ["-recipe-"],
        "allow_regex": "-recipe-\\d+",
        "limit": 100,
        "pages": 1,
    },
    {
        "name": "Serious Eats — North African",
        "category_url": "https://www.seriouseats.com/north-african-recipes-5117272",
        "page_pattern": "{base}",
        "list_selectors": ["article a", "a"],
        "title_selector": "h1",
        "ingredient_selectors": [
            "li[itemprop='recipeIngredient']",
            "ul.ingredient-list li",
            "section.ingredients li",
        ],
        "step_selectors": [
            "li[itemprop='recipeInstructions']",
            "ol.instructions li",
            "section.instructions li",
        ],
        "allow_patterns": ["-recipe-"],
        "allow_regex": "-recipe-\\d+",
        "limit": 100,
        "pages": 1,
    },
    {
        "name": "Serious Eats — East African",
        "category_url": "https://www.seriouseats.com/east-african-recipes-5117274",
        "page_pattern": "{base}",
        "list_selectors": ["article a", "a"],
        "title_selector": "h1",
        "ingredient_selectors": [
            "li[itemprop='recipeIngredient']",
            "ul.ingredient-list li",
            "section.ingredients li",
        ],
        "step_selectors": [
            "li[itemprop='recipeInstructions']",
            "ol.instructions li",
            "section.instructions li",
        ],
        "allow_patterns": ["-recipe-"],
        "allow_regex": "-recipe-\\d+",
        "limit": 100,
        "pages": 1,
    },
    {
        "name": "Serious Eats — Southern African",
        "category_url": "https://www.seriouseats.com/southern-african-recipes-5117265",
        "page_pattern": "{base}",
        "list_selectors": ["article a", "a"],
        "title_selector": "h1",
        "ingredient_selectors": [
            "li[itemprop='recipeIngredient']",
            "ul.ingredient-list li",
            "section.ingredients li",
        ],
        "step_selectors": [
            "li[itemprop='recipeInstructions']",
            "ol.instructions li",
            "section.instructions li",
        ],
        "allow_patterns": ["-recipe-"],
        "allow_regex": "-recipe-\\d+",
        "limit": 100,
        "pages": 1,
    },
    {
        "name": "Serious Eats — Central African",
        "category_url": "https://www.seriouseats.com/central-african-recipes-5117275",
        "page_pattern": "{base}",
        "list_selectors": ["article a", "a"],
        "title_selector": "h1",
        "ingredient_selectors": [
            "li[itemprop='recipeIngredient']",
            "ul.ingredient-list li",
            "section.ingredients li",
        ],
        "step_selectors": [
            "li[itemprop='recipeInstructions']",
            "ol.instructions li",
            "section.instructions li",
        ],
        "allow_patterns": ["-recipe-"],
        "allow_regex": "-recipe-\\d+",
        "limit": 100,
        "pages": 1,
    },
]


def fetch_category_urls(source) -> list:
    base = source["category_url"].rstrip("/")
    pages = source.get("pages", 1)
    urls = []
    for n in range(1, pages + 1):
        page_url = base if n == 1 else source["page_pattern"].format(base=base, n=n)
        print(f"Fetching {source['name']} page {n}/{pages}: {page_url}")
        try:
            r = requests.get(page_url, headers=HEADERS, timeout=20)
            if r.status_code != 200:
                print(f"  HTTP {r.status_code} - skipping")
                break
            s = BeautifulSoup(r.text, "html.parser")
            links = []
            for sel in source["list_selectors"]:
                links.extend(s.select(sel))
            raw_hrefs = [a.get("href") for a in links if a.get("href")]
            # normalize relative URLs
            normalized = []
            for href in raw_hrefs:
                if href.startswith("/"):
                    normalized.append(urljoin(base if base.startswith("http") else source["category_url"], href))
                else:
                    normalized.append(href)
            # optional filter by allow_patterns
            allow = source.get("allow_patterns")
            if allow:
                page_urls = [u for u in normalized if any(p in u for p in allow)]
            else:
                page_urls = normalized
            allow_re = source.get("allow_regex")
            if allow_re:
                try:
                    rx = re.compile(allow_re)
                    page_urls = [u for u in page_urls if rx.search(u)]
                except re.error:
                    pass
            print(f"  Found {len(page_urls)} article links")
            urls.extend(page_urls)
            if n < pages:
                delay = 1.5 + 1.5 * random.random()
                time.sleep(delay)
        except Exception as e:
            print(f"  Error fetching list page: {e}")
            break
    # Dedup
    urls = list(dict.fromkeys(urls))
    limit = source.get("limit")
    if limit:
        urls = urls[:limit]
    print(f"Collected {len(urls)} unique URLs for {source['name']}")
    return urls


def parse_recipe(url: str, source: dict) -> dict | None:
    try:
        r = requests.get(url, headers=HEADERS, timeout=25)
        if r.status_code != 200:
            print(f"  [{source['name']}] {r.status_code} on {url}")
            return None
        s = BeautifulSoup(r.text, "html.parser")
        # Try JSON-LD Recipe first for modern sites
        try:
            def find_recipe_entry(obj):
                # returns a recipe dict or None
                if obj is None:
                    return None
                if isinstance(obj, list):
                    for item in obj:
                        found = find_recipe_entry(item)
                        if found:
                            return found
                    return None
                if isinstance(obj, dict):
                    t = obj.get("@type")
                    if t == "Recipe" or (isinstance(t, list) and "Recipe" in t):
                        return obj
                    # common nesting patterns
                    if "mainEntity" in obj:
                        found = find_recipe_entry(obj["mainEntity"])
                        if found:
                            return found
                    if "@graph" in obj:
                        found = find_recipe_entry(obj["@graph"])
                        if found:
                            return found
                    return None
                return None

            for script in s.find_all("script", {"type": "application/ld+json"}):
                text = script.string or script.text
                if not text:
                    continue
                # Some sites include multiple JSON-LD blocks; ignore parse errors per block
                try:
                    data = json.loads(text)
                except Exception:
                    continue
                recipe = find_recipe_entry(data)
                if not recipe:
                    continue
                title = recipe.get("name")
                ingredients = recipe.get("recipeIngredient") or []
                steps = []
                instructions = recipe.get("recipeInstructions")
                if isinstance(instructions, list):
                    for ins in instructions:
                        if isinstance(ins, dict):
                            txt = ins.get("text") or ins.get("name")
                        else:
                            txt = str(ins)
                        if txt:
                            steps.append(txt.strip())
                elif isinstance(instructions, str):
                    steps = [instructions.strip()]
                if title and len(ingredients) >= 2 and len(steps) >= 2:
                    return {
                        "dish_name": title,
                        "ingredients": ingredients,
                        "steps": steps,
                        "source": url,
                    }
        except Exception:
            pass
        title_elem = s.select_one(source["title_selector"]) or s.select_one("h1")
        if not title_elem:
            return None
        title = title_elem.get_text(strip=True)
        ingredients = []
        for sel in source["ingredient_selectors"]:
            for li in s.select(sel):
                txt = li.get_text(strip=True)
                if txt:
                    ingredients.append(txt)
        steps = []
        for sel in source["step_selectors"]:
            for li in s.select(sel):
                txt = li.get_text(strip=True)
                if txt:
                    steps.append(txt)
        # Basic validation
        if len(ingredients) < 2 or len(steps) < 2:
            return None
        return {
            "dish_name": title,
            "ingredients": ingredients,
            "steps": steps,
            "source": url,
        }
    except Exception as e:
        print(f"  Error parsing {url}: {e}")
        return None


def main():
    parser = argparse.ArgumentParser(description="Multi-source African recipe scraper")
    parser.add_argument(
        "--sources",
        help="Comma-separated list of source names to include",
        type=str,
        default=None,
    )
    parser.add_argument(
        "--only-serious-eats",
        help="Shortcut to run only 'Serious Eats — West African'",
        action="store_true",
    )
    parser.add_argument(
        "--max-pages",
        help="Override maximum pages to crawl per source",
        type=int,
        default=None,
    )
    parser.add_argument(
        "--limit-per-source",
        help="Override maximum number of articles to scrape per source",
        type=int,
        default=None,
    )
    args = parser.parse_args()

    selected = SOURCES
    if args.only_serious_eats:
        selected = [s for s in SOURCES if s["name"].lower().startswith("serious eats")]
    elif args.sources:
        want = {name.strip().lower() for name in args.sources.split(",")}
        selected = [s for s in SOURCES if s["name"].lower() in want]

    if args.max_pages is not None:
        for s in selected:
            s["pages"] = min(s.get("pages", 1), args.max_pages)
    if args.limit_per_source is not None:
        for s in selected:
            s["limit"] = min(s.get("limit", 100), args.limit_per_source)

    print(f"Running with {len(selected)} source(s): {[s['name'] for s in selected]}")

    all_recipes = []
    seen_titles = set()
    for src in selected:
        print(f"\n=== Fetching from {src['name']} ===")
        urls = fetch_category_urls(src)
        for url in urls:
            print(f"Scraping {url}")
            recipe = parse_recipe(url, src)
            if recipe is None:
                continue
            key = (recipe["dish_name"].strip().lower(), recipe["source"])
            if key in seen_titles:
                continue
            seen_titles.add(key)
            all_recipes.append(recipe)
            # polite delay
            time.sleep(0.8 + 0.6 * random.random())

    os.makedirs("data", exist_ok=True)
    if len(all_recipes) == 0:
        # Fail-safe: do not overwrite existing dataset if scrape yielded nothing
        out_path = os.path.join("data", "african_recipes.json")
        if os.path.exists(out_path):
            print("\nNo new recipes scraped; preserving existing data/african_recipes.json")
        else:
            print("\nNo recipes scraped and no existing dataset found; skipping save.")
        print("Done!")
        return
    print(f"\nSaving {len(all_recipes)} recipes to data/african_recipes.json")
    with open("data/african_recipes.json", "w", encoding="utf-8") as f:
        json.dump(all_recipes, f, indent=4, ensure_ascii=False)
    print("Done!")


if __name__ == "__main__":
    main()