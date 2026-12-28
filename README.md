# African Recipe Finder

Find African dishes you can cook with what's in your kitchen. A hybrid search (ingredient matching +
embeddings) runs over 960+ cited recipes from across Africa.

**Live demo:** https://african-food-recommender.vercel.app

**Built with:** Flask · fastembed · ONNX Runtime · Gemini API

![Searching with rice, tomato, chicken and onion shows the top 4 matching dishes](docs/screenshot.jpg)

- **Top 4 dishes per search.** Each shows what you have, what you could swap and what you'd need to buy.
- **Hybrid search:** ingredient matching combined with semantic search over recipe embeddings
  (`BAAI/bge-small-en-v1.5`, run on ONNX, small enough for free hosting).
- **960+ recipes from 28 countries**, cleaned into canonical ingredients. Every one is cited and links
  to its original page.
- **Optional AI cooking tips** from Gemini for the top 4 dishes. They are generated only on request,
  cached, and limited per IP address and per day.
- **Allergy and diet aware.** Type "allergic to peanuts" or "no dairy" and those dishes are left out; AI
  swaps that add an allergen are labelled. Always check the original recipe if you have an allergy.
- **Rate limits, input validation and a strict Content-Security-Policy.**

## How it works

```
data/raw/*.jsonl ──pipeline.clean──▶ data/recipes.json ──pipeline.build_index──▶ data/embeddings.npy
                                              │                                         │
                                              └──────────── app.recommender ◀───────────┘
user ingredients ─▶ canonical names ─▶ lexical score (IDF-weighted coverage + usage)
                 └▶ query embedding ─▶ semantic score (cosine similarity)
lexical + semantic ─▶ blended ranking ─▶ top 4 ─▶ /api/tips (optional: Gemini, cached, budgeted)
```

- `app/ingredients.py` maps messy text ("1½ lbs boneless chicken thighs, cubed", "scotch bonnets",
  "okro") to canonical ingredients. It has a vocabulary of aliases and parent/child links, so
  *chicken* covers *chicken thigh*, and *chicken breast* is offered as a swap for it.
  Pantry staples (salt, oil, water, sugar, stock cubes) never count against a recipe.
- `app/recommender.py` scores each recipe:
  - **lexical** = 0.5 × how much of the recipe you cover (rarer ingredients weigh more, and tiny
    recipes are smoothed down) + 0.5 × how many of your ingredients it uses.
  - **semantic** = similarity between your ingredient list and the recipe's embedded description
    (name, origin, course, cooking methods, ingredients).
  - **score** = 0.7 × lexical + 0.3 × semantic. Recipes that use none of your ingredients are dropped.
- `app/llm.py` handles the AI tips. Answers are cached by a key-value cache (in memory, or Redis if
  `REDIS_URL` is set) keyed on model + ingredients + recipes, so repeat questions cost nothing. A daily
  budget caps total Gemini calls.

## Evaluation

- **AI safety:** unsafe answers fell from 30 of 64 test cases (47%) to 1 of 64 (2%) after adding allergy,
  diet and prompt-injection safeguards.
- **Search quality:** over 40 searches, hybrid ranking scored 0.80 nDCG@4, against 0.75 for ingredient
  matching alone and 0.51 for embeddings alone. Relevance grades are AI-assigned, pending human review.

Method, limits and how to rerun: [evals/README.md](evals/README.md).

## Data and citations

Each recipe in `data/recipes.json` carries a `source` pointing to the original URL, author 
and retrieval date.

## Refresh the data

Needs Python 3.12+ and the packages in `requirements-dev.txt`.

```bash
python -m pipeline.scrape          # blogs (resumable, polite: ~1-2 s between requests per site)
python -m pipeline.wikibooks       # Wikibooks Cookbook
python -m pipeline.clean           # -> data/recipes.json
python -m pipeline.build_index     # -> data/embeddings.npy (the app also rebuilds it if stale)
```

To add a source, add an entry to `SOURCES` in `pipeline/scrape.py`. WordPress sites usually work
through their category API. If robots.txt blocks `/wp-json/`, use `"mode": "html"` with a category URL.
To teach the matcher a new ingredient, add it to `VOCAB` (and `PARENTS` if it belongs to a family)
in `app/ingredients.py`.

## API

| Method | Path | Body | Limit |
|---|---|---|---|
| GET | `/api/health` | – | – |
| GET | `/api/meta` | – | 120/min |
| POST | `/api/recommend` | `{"ingredients": ["rice","tomato"], "region": "West Africa", "course": "Main", "diet": "vegetarian", "max_missing": 3, "limit": 4}` | 30/min per IP |
| POST | `/api/tips` | `{"ingredients": [...], "recipe_ids": ["id1","id2"], "diet": "vegan"}` (1 to 4 ids) | 4/min, 30/day per IP, plus `AI_DAILY_BUDGET` overall |


## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `GEMINI_API_KEY` | unset | enables AI tips |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | falls back to `gemini-3.1-flash-lite` |
| `AI_DAILY_BUDGET` | `200` | max Gemini calls per UTC day (cache hits are free) |
| `AI_CACHE_TTL` | `604800` | seconds to keep AI answers |
| `REDIS_URL` | unset | shared cache, rate limits and budget |

## Project layout

```
app/            Flask app: API, recommender, ingredient matching, embeddings, AI tips, cache
app/static/     the web UI (plain HTML/CSS/JS, no build step)
pipeline/       scrape.py, wikibooks.py, clean.py, build_index.py
data/           recipes.json (served), embeddings.*, raw/ (scraper output, kept for re-cleaning)
evals/          AI safety and search-quality evaluations
tests/          pytest suite
docs/           README images
```

