"""Collect openly licensed African recipes from the Wikibooks Cookbook (CC BY-SA 4.0).

Walks Category:African recipes (and its country subcategories) through the
MediaWiki API, fetching page text in batches of 50 to keep the request count low.
Results are appended to data/raw/wikibooks.jsonl in the same shape as pipeline.scrape.

Usage:  python -m pipeline.wikibooks
"""

from __future__ import annotations

import json
import re
import time

import requests

from app.africa import find_country, find_region
from pipeline.scrape import METHOD_WORDS, ROOT

API = "https://en.wikibooks.org/w/api.php"
ROOT_CATEGORY = "Category:African recipes"
HEADERS = {"User-Agent": "AfricanRecipeIndexBot/1.0 (non-commercial recipe recommender; low-volume batch requests)"}
PAUSE = 4.0

OUT_PATH = ROOT / "data" / "raw" / "wikibooks.jsonl"

_session = requests.Session()
_session.headers.update(HEADERS)


def api(**params) -> dict:
    params = {"format": "json", "formatversion": 2, "maxlag": 5, **params}
    for attempt in range(6):
        time.sleep(PAUSE)
        r = _session.get(API, params=params, timeout=30)
        if r.status_code == 429 or "maxlag" in r.text[:200]:
            wait = int(r.headers.get("Retry-After", 30 * (attempt + 1)))
            print(f"  rate limited, waiting {wait}s")
            time.sleep(wait)
            continue
        r.raise_for_status()
        return r.json()
    raise RuntimeError("Wikibooks API kept rate limiting; try again later")


def load_seen() -> set[str]:
    if not OUT_PATH.exists():
        return set()
    return {json.loads(l)["url"] for l in OUT_PATH.read_text(encoding="utf-8").split("\n") if l.strip()}


def append(record: dict) -> None:
    with OUT_PATH.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def members(category: str, kind: str) -> list[str]:
    out, cont = [], {}
    while True:
        data = api(action="query", list="categorymembers", cmtitle=category, cmtype=kind, cmlimit=500, **cont)
        out += [m["title"] for m in data["query"]["categorymembers"]]
        if "continue" not in data:
            return out
        cont = data["continue"]


def strip_markup(text: str) -> str:
    text = re.sub(r"<ref[^>]*>.*?</ref>|<ref[^>]*/>|<!--.*?-->", " ", text, flags=re.S)
    text = re.sub(r"\{\{convert\|([\d./]+)\|([^|}]+)[^}]*\}\}", r"\1 \2", text, flags=re.I)
    text = re.sub(r"\{\{[^{}]*\}\}", " ", text)
    text = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]+)\]\]", r"\1", text)
    text = re.sub(r"\[https?://\S+\s*([^\]]*)\]", r"\1", text)
    text = re.sub(r"'{2,}|<[^>]+>", "", text)
    return " ".join(text.split())


def section(wikitext: str, names: str) -> str:
    m = re.search(rf"^(=+)\s*(?:{names})[^=\n]*\1\s*$", wikitext, re.I | re.M)
    if not m:
        return ""
    level = len(m.group(1))
    rest = wikitext[m.end():]
    end = re.search(rf"^={{1,{level}}}[^=].*?={{1,{level}}}\s*$", rest, re.M)
    return rest[: end.start()] if end else rest


def parse(title: str, wikitext: str, from_category: str) -> dict | None:
    if re.match(r"#redirect", wikitext, re.I):
        return None
    ing_block = section(wikitext, "ingredients?")
    lines = [strip_markup(l.lstrip("*#: ")) for l in ing_block.splitlines() if l.strip().startswith(("*", "#"))]
    lines = [l for l in lines if 2 < len(l) < 200]
    if len(lines) < 3:
        return None
    method = strip_markup(section(wikitext, "procedure|method|directions|instructions|preparation")).lower()
    cats = " ".join(re.findall(r"\[\[Category:([^\]|]+)", wikitext))
    name = title.removeprefix("Cookbook:")
    return {
        "title": name,
        "ingredients": lines,
        "cuisine": from_category.removeprefix("Category:").replace(" recipes", ""),
        "category": "",
        "keywords": cats,
        "total_time": None,
        "yield": None,
        "author": "Wikibooks contributors",
        "date_published": None,
        "license": "CC BY-SA 4.0",
        "method_tags": [tag for tag, rx in METHOD_WORDS.items() if re.search(rx, method)],
        "listing_categories": [from_category],
        "country_hint": find_country(from_category, name, cats),
        "region_hint": find_region(from_category, cats),
    }


def main() -> None:
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    seen = load_seen()
    categories = [ROOT_CATEGORY] + members(ROOT_CATEGORY, "subcat")
    page_cat: dict[str, str] = {}
    for cat in categories:
        for title in members(cat, "page"):
            if title.startswith("Cookbook:") and (title not in page_cat or cat != ROOT_CATEGORY):
                page_cat[title] = cat
    print(f"{len(page_cat)} recipe pages in {len(categories)} categories")

    titles = [t for t in page_cat if f"https://en.wikibooks.org/wiki/{t.replace(' ', '_')}" not in seen]
    saved = 0
    for i in range(0, len(titles), 50):
        batch = titles[i:i + 50]
        data = api(action="query", prop="revisions", rvprop="content", rvslots="main", titles="|".join(batch))
        for page in data["query"]["pages"]:
            url = f"https://en.wikibooks.org/wiki/{page['title'].replace(' ', '_')}"
            revs = page.get("revisions")
            parsed = parse(page["title"], revs[0]["slots"]["main"]["content"], page_cat.get(page["title"], ROOT_CATEGORY)) if revs else None
            if not parsed:
                append({"url": url, "site": "Wikibooks Cookbook", "error": "no ingredient list"})
                continue
            append({"url": url, "site": "Wikibooks Cookbook", **parsed, "tags": [],
                    "retrieved": time.strftime("%Y-%m-%d")})
            saved += 1
        print(f"  {min(i + 50, len(titles))}/{len(titles)} pages read, {saved} recipes saved")
    print(json.dumps({"wikibooks_saved": saved}))


if __name__ == "__main__":
    main()
