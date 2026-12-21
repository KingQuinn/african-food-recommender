"""Collect African recipes from food blogs that publish schema.org Recipe data.

Polite by design:
  * honest User-Agent, robots.txt checked for every URL
  * one request at a time per site with a delay (sites run in parallel)
  * resumable: results are appended to data/raw/scraped.jsonl and URLs already
    in that file are skipped on the next run

Sites dropped on purpose: 196flavors.com (robots.txt disallows all bots),
kaluhiskitchen.com (no schema.org Recipe data), cheflolaskitchen.com and
africanbites.com / seriouseats.com (serve bot challenges).

Only facts are kept (title, ingredient list, cuisine, timings, author, link).
Instructions are NOT stored: we keep a few cooking-method tags derived from them
and always link back to the original page for the full method.

Usage:
    python -m pipeline.scrape                    # all sources
    python -m pipeline.scrape --sources 196flavors,9jafoodie --limit 20
"""

from __future__ import annotations

import argparse
import html
import json
import random
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

from app.africa import find_country, find_region

ROOT = Path(__file__).resolve().parent.parent
OUT_PATH = ROOT / "data" / "raw" / "scraped.jsonl"
USER_AGENT = "AfricanRecipeIndexBot/1.0 (non-commercial recipe recommender; respects robots.txt)"
DELAY = (1.2, 2.2)  # seconds between requests to the same site

# mode "wp-api": list posts through the WordPress REST API by category id.
# mode "html": crawl paginated category pages (used where robots.txt blocks /wp-json/).
SOURCES: list[dict] = [
    {"key": "9jafoodie", "site": "9jafoodie", "domain": "9jafoodie.com", "mode": "wp-api",
     "categories": [687, 684, 693, 143], "limit": 150, "default_country": "Nigeria"},
    {"key": "tasteofmaroc", "site": "Taste of Maroc", "domain": "tasteofmaroc.com", "mode": "wp-api",
     "categories": [5763, 72, 4168, 2552, 418, 1268, 73, 4010, 1460], "limit": 80, "default_country": "Morocco"},
    {"key": "afrolems", "site": "Afrolems", "domain": "www.afrolems.com", "mode": "wp-api",
     "categories": [67, 48, 59, 2993, 6, 79, 2615, 2611, 2617, 2808, 2809, 3516, 2612, 3173, 2522, 33, 39],
     "limit": 150, "default_country": "Nigeria"},
    {"key": "yummymedley", "site": "Yummy Medley", "domain": "www.yummymedley.com", "mode": "wp-api",
     "categories": [11], "limit": 70, "default_region": "West Africa"},
    {"key": "myactivekitchen", "site": "My Active Kitchen", "domain": "www.myactivekitchen.com", "mode": "wp-api",
     "categories": [4478, 94, 25], "limit": 80, "default_country": "Nigeria"},
    {"key": "lowcarbafrica", "site": "Low Carb Africa", "domain": "lowcarbafrica.com", "mode": "wp-api",
     "categories": [2319, 2316, 3334], "limit": 60, "default_region": "West Africa", "tags": ["low-carb"]},
    {"key": "mydiasporakitchen", "site": "My Diaspora Kitchen", "domain": "www.mydiasporakitchen.com",
     "mode": "html", "category_url": "https://www.mydiasporakitchen.com/category/african-recipes/",
     "pages": 6, "limit": 40, "default_country": "Nigeria"},
]

METHOD_WORDS = {
    "fried": r"\b(deep[- ]?fr\w*|fry|fried|frying|pan[- ]fr\w*)\b",
    "stewed": r"\b(stew|stewing|simmer\w*)\b",
    "boiled": r"\b(boil\w*)\b",
    "baked": r"\b(bake|baked|baking|oven)\b",
    "grilled": r"\b(grill\w*|barbecue|bbq|char\w*)\b",
    "roasted": r"\b(roast\w*)\b",
    "steamed": r"\b(steam\w*)\b",
    "braised": r"\b(brais\w*)\b",
    "blended": r"\b(blend\w*|puree\w*|purée\w*)\b",
    "fermented": r"\b(ferment\w*)\b",
    "marinated": r"\b(marinat\w*)\b",
    "pounded": r"\b(pound\w*|mortar)\b",
    "kneaded": r"\b(knead\w*|dough)\b",
}

_session = requests.Session()
_session.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "en"})
_write_lock = threading.Lock()


class Site:
    """Per-domain robots.txt + rate limiting."""

    def __init__(self, domain: str):
        self.domain = domain
        self.robots = RobotFileParser()
        try:
            r = _session.get(f"https://{domain}/robots.txt", timeout=20)
            self.robots.parse(r.text.splitlines() if r.status_code == 200 else [])
        except requests.RequestException:
            self.robots.parse([])
        self.last = 0.0

    def get(self, url: str, **kw) -> requests.Response | None:
        if not self.robots.can_fetch(USER_AGENT, url):
            print(f"  [robots] skip {url}")
            return None
        wait = self.last + random.uniform(*DELAY) - time.time()
        if wait > 0:
            time.sleep(wait)
        for attempt in range(2):
            try:
                self.last = time.time()
                r = _session.get(url, timeout=25, **kw)
                if r.status_code == 429 or r.status_code >= 500:
                    time.sleep(10 * (attempt + 1))
                    continue
                return r
            except requests.RequestException as e:
                print(f"  [net] {url}: {e}")
                time.sleep(5)
        return None


# ---------------------------------------------------------------- listing
def list_wp_api(site: Site, source: dict) -> list[tuple[str, list[str]]]:
    """Return [(post_url, [category slugs])] via the WordPress REST API."""
    cat_slugs: dict[int, str] = {}
    page = 1
    while True:
        r = site.get(f"https://{site.domain}/wp-json/wp/v2/categories",
                     params={"per_page": 100, "page": page, "_fields": "id,slug"})
        if not r or r.status_code != 200 or not r.json():
            break
        cat_slugs.update({c["id"]: c["slug"] for c in r.json()})
        page += 1
        if page > 10:
            break

    out: dict[str, list[str]] = {}
    for cat in source["categories"]:
        page = 1
        while len(out) < source["limit"] * 2:
            r = site.get(f"https://{site.domain}/wp-json/wp/v2/posts",
                         params={"categories": cat, "per_page": 100, "page": page,
                                 "_fields": "link,categories"})
            if not r or r.status_code != 200:
                break
            posts = r.json()
            if not posts:
                break
            for p in posts:
                out.setdefault(p["link"], [cat_slugs.get(c, "") for c in p.get("categories", [])])
            if page >= int(r.headers.get("X-WP-TotalPages", page)):
                break
            page += 1
    return list(out.items())


def list_html(site: Site, source: dict) -> list[tuple[str, list[str]]]:
    base = source["category_url"].rstrip("/") + "/"
    skip = re.compile(r"/(category|tag|page|author|about|contact|privacy|shop|feed|wp-)|#|\?")
    out: dict[str, list[str]] = {}
    for n in range(1, source.get("pages", 1) + 1):
        url = base if n == 1 else f"{base}page/{n}/"
        r = site.get(url)
        if not r or r.status_code != 200:
            break
        soup = BeautifulSoup(r.text, "html.parser")
        scope = soup.select("main article") or soup.select("article") or [soup]
        for node in scope:
            for a in node.select("a[href]"):
                href = urljoin(url, a["href"])
                if urlparse(href).netloc == site.domain and not skip.search(href) and href.rstrip("/") != f"https://{site.domain}":
                    out.setdefault(href, [])
    return list(out.items())


# ---------------------------------------------------------------- parsing
def _find_recipe(obj):
    if isinstance(obj, list):
        for item in obj:
            found = _find_recipe(item)
            if found:
                return found
    elif isinstance(obj, dict):
        t = obj.get("@type")
        if t == "Recipe" or (isinstance(t, list) and "Recipe" in t):
            return obj
        for key in ("@graph", "mainEntity", "mainEntityOfPage"):
            if key in obj:
                found = _find_recipe(obj[key])
                if found:
                    return found
    return None


def _text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        return ", ".join(_text(v) for v in value if v)
    if isinstance(value, dict):
        return _text(value.get("name") or value.get("text") or "")
    return html.unescape(BeautifulSoup(str(value), "html.parser").get_text(" ")).strip()


def _instructions_text(ins) -> str:
    if isinstance(ins, str):
        return ins
    if isinstance(ins, dict):
        return " ".join([_instructions_text(ins.get("itemListElement")), str(ins.get("text") or "")])
    if isinstance(ins, list):
        return " ".join(_instructions_text(i) for i in ins)
    return ""


def parse_recipe_page(text: str) -> dict | None:
    soup = BeautifulSoup(text, "html.parser")
    for script in soup.find_all("script", {"type": "application/ld+json"}):
        raw = script.string or script.get_text()
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        recipe = _find_recipe(data)
        if not recipe:
            continue
        ingredients = [_text(i) for i in (recipe.get("recipeIngredient") or recipe.get("ingredients") or [])]
        ingredients = [i for i in ingredients if i]
        if len(ingredients) < 3:
            continue
        method = _instructions_text(recipe.get("recipeInstructions")).lower()
        author = recipe.get("author")
        if isinstance(author, list):
            author = author[0] if author else None
        return {
            "title": _text(recipe.get("name")),
            "ingredients": ingredients,
            "cuisine": _text(recipe.get("recipeCuisine")),
            "category": _text(recipe.get("recipeCategory")),
            "keywords": _text(recipe.get("keywords")),
            "total_time": _text(recipe.get("totalTime")) or None,
            "yield": _text(recipe.get("recipeYield")) or None,
            "author": _text(author) or None,
            "date_published": _text(recipe.get("datePublished"))[:10] or None,
            "method_tags": [tag for tag, rx in METHOD_WORDS.items() if re.search(rx, method)],
        }
    return parse_recipe_html(soup)


def _list_after(soup: BeautifulSoup, heading_rx: str) -> list[str]:
    content = soup.select_one(".entry-content, article, main") or soup
    for h in content.find_all(re.compile(r"^(h[2-5]|strong|b|p)$")):
        label = h.get_text(" ", strip=True)
        if len(label) < 40 and re.search(heading_rx, label, re.I):
            lst = h.find_next(["ul", "ol"])
            if lst:
                items = [li.get_text(" ", strip=True) for li in lst.find_all("li") if li.get_text(strip=True)]
                if sum(i.lower() in SOCIAL for i in items) < 2:
                    return items
    return []


SOCIAL = {"facebook", "twitter", "pinterest", "linkedin", "tumblr", "email", "print", "whatsapp", "reddit",
          "telegram", "share", "pocket", "x", "messenger"}
STOP_RX = re.compile(r"^(method|directions?|instructions?|preparation|procedure|steps?\b|how to (make|cook)|notes?|"
                     r"you (may|might) also|related|nutrition|watch)", re.I)


END_RX = re.compile(r"^(notes?|you (may|might) also|related|nutrition|watch|tags?|share)\b", re.I)


def _lines_after(soup: BeautifulSoup, heading_rx: str, stop: re.Pattern = STOP_RX, stop_on_colon: bool = True) -> list[str]:
    """Plain-text fallback: lines after an 'Ingredients:' line, up to 'Method:' or similar."""
    content = soup.select_one(".entry-content, article, main") or soup
    lines = [l.strip(" \u00a0•-–*") for l in content.get_text("\n").split("\n")]
    lines = [l for l in lines if l]
    for i, line in enumerate(lines):
        if len(line) < 40 and re.search(heading_rx, line, re.I):
            out = []
            for nxt in lines[i + 1:i + 60]:
                if stop.search(nxt) or (stop_on_colon and nxt.endswith(":") and out):
                    break
                out.append(nxt)
            if len(_clean_items(out)) >= 3 or not stop_on_colon:
                return out
    return []


def _clean_items(items: list[str]) -> list[str]:
    return [i for i in items
            if 1 < len(i) < 200 and i.lower() not in SOCIAL and not re.search(r"9jafoodie|afrolems|subscribe|newsletter", i, re.I)]


def parse_recipe_html(soup: BeautifulSoup) -> dict | None:
    """Fallback for blogs without schema.org data: a list (or lines) under an 'Ingredients' heading."""
    ingredients = _clean_items(_list_after(soup, r"^ingredients?\b"))
    if len(ingredients) < 3:
        ingredients = _clean_items(_lines_after(soup, r"^ingredients?\s*:?$"))
    if len(ingredients) < 3:
        return None
    title_el = soup.find("meta", property="og:title")
    title = title_el["content"] if title_el and title_el.get("content") else (soup.h1.get_text(" ", strip=True) if soup.h1 else "")
    title = re.split(r"\s[|–-]\s(?=[^|–-]*$)", title)[0] if " | " in title else title
    if not title:
        return None
    method = " ".join(_list_after(soup, r"^(method|directions|instructions|preparation|how to (make|cook))")
                      or _lines_after(soup, r"^(method|directions|instructions|preparation)\s*:?$", END_RX, False)).lower()
    author = soup.find("meta", attrs={"name": "author"})
    published = soup.find("meta", property="article:published_time")
    return {
        "title": html.unescape(title),
        "ingredients": ingredients,
        "cuisine": "", "category": "", "keywords": "",
        "total_time": None, "yield": None,
        "author": author["content"] if author and author.get("content") else None,
        "date_published": published["content"][:10] if published and published.get("content") else None,
        "method_tags": [tag for tag, rx in METHOD_WORDS.items() if re.search(rx, method)],
    }


# ---------------------------------------------------------------- driver
def load_seen() -> set[str]:
    if not OUT_PATH.exists():
        return set()
    with OUT_PATH.open(encoding="utf-8") as f:
        rows = [json.loads(line) for line in f if line.strip()]
    # Pages we could not parse are retried on the next run (the parser may have improved).
    return {r["url"] for r in rows if r.get("error") != "no recipe data"}


def compact() -> None:
    """Keep only the latest row per URL (retries append a new row)."""
    if not OUT_PATH.exists():
        return
    rows = {}
    for line in OUT_PATH.read_text(encoding="utf-8").split("\n"):
        if line.strip():
            row = json.loads(line)
            rows[row["url"]] = row
    OUT_PATH.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows.values()), encoding="utf-8")


def append(record: dict) -> None:
    with _write_lock, OUT_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def run_source(source: dict, seen: set[str], limit: int | None) -> int:
    site = Site(source["domain"])
    lister = list_wp_api if source["mode"] == "wp-api" else list_html
    urls = lister(site, source)
    cap = limit or source["limit"]
    print(f"[{source['key']}] {len(urls)} candidate URLs (cap {cap})")
    saved = 0
    for url, cat_slugs in urls:
        if saved >= cap:
            break
        if url in seen:
            continue
        r = site.get(url)
        if not r or r.status_code != 200:
            append({"url": url, "site": source["site"], "error": f"http {getattr(r, 'status_code', 'none')}"})
            continue
        parsed = parse_recipe_page(r.text)
        if not parsed:
            append({"url": url, "site": source["site"], "error": "no recipe data"})
            continue
        slug_text = " ".join(s.replace("-", " ") for s in cat_slugs)
        country = (find_country(parsed["cuisine"], parsed["title"], slug_text, parsed["keywords"])
                   or source.get("default_country"))
        african_signal = bool(find_country(parsed["cuisine"], parsed["title"], slug_text)
                              or find_region(parsed["cuisine"], parsed["title"], slug_text)
                              or "african" in (parsed["cuisine"] + parsed["keywords"]).lower())
        if source.get("require_african_signal") and not african_signal:
            append({"url": url, "site": source["site"], "error": "not clearly African"})
            continue
        append({
            "url": url,
            "site": source["site"],
            **parsed,
            "listing_categories": [s for s in cat_slugs if s],
            "country_hint": country,
            "region_hint": find_region(parsed["cuisine"], slug_text) or source.get("default_region"),
            "tags": source.get("tags", []),
            "retrieved": time.strftime("%Y-%m-%d"),
        })
        saved += 1
        print(f"[{source['key']}] {saved}/{cap} {parsed['title'][:60]}")
    return saved


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sources", help="comma-separated source keys")
    ap.add_argument("--limit", type=int, help="max new recipes per source")
    args = ap.parse_args()

    selected = SOURCES
    if args.sources:
        want = {s.strip() for s in args.sources.split(",")}
        selected = [s for s in SOURCES if s["key"] in want]
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    seen = load_seen()
    with ThreadPoolExecutor(max_workers=len(selected) or 1) as pool:
        totals = dict(zip([s["key"] for s in selected],
                          pool.map(lambda s: run_source(s, seen, args.limit), selected)))
    compact()
    print("New recipes per source:", totals)


if __name__ == "__main__":
    main()
