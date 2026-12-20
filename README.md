# African Recipe Finder

Tell it what's in your kitchen, and it recommends African dishes you can cook. For each dish it shows
what you already have, what you could swap, and what you'd need to buy. Every recipe links back to
its original author.

- **Hybrid retrieval:** ingredient-coverage scoring combined with semantic search over recipe
  embeddings (`BAAI/bge-small-en-v1.5` via fastembed/ONNX, small enough for free hosting).
- **About 660 recipes from 25+ countries**, cleaned into canonical ingredients, each with a citation.
- **Optional AI cooking tips** from Gemini. They are generated only when the user asks, cached, and
  capped per user and per day.
- **Rate limits, input validation and a strict Content-Security-Policy.** No secrets in the repo.

## How it works

```
data/raw/*.jsonl ──pipeline.clean──▶ data/recipes.json ──pipeline.build_index──▶ data/embeddings.npy
                                              │                                         │
                                              └──────────── app.recommender ◀───────────┘
user ingredients ─▶ canonical names ─▶ lexical score (IDF-weighted coverage + usage)
optional craving  ─▶ query embedding ─▶ semantic score (cosine)      ─▶ blended ranking ─▶ results
                                                                  └─▶ /api/tips (Gemini, cached, budgeted)
```

- `app/ingredients.py` maps messy text ("1½ lbs boneless chicken thighs, cubed", "scotch bonnets",
  "okro") to canonical ingredients. It has a vocabulary of aliases and parent/child links, so
  *chicken* covers *chicken thigh*, and *chicken breast* is offered as a swap for it.
  Pantry staples (salt, oil, water, sugar, stock cubes) never count against a recipe.
- `app/recommender.py` scores each recipe:
  - **lexical** = 0.5 × how much of the recipe you cover (rarer ingredients weigh more, and tiny
    recipes are smoothed down) + 0.5 × how many of your ingredients it uses.
  - **semantic** = similarity between "what you have + what you're craving" and the recipe's embedded
    description (name, origin, course, cooking methods, ingredients).
  - The two are blended 70/30, or 55/45 when you type a craving.
- `app/llm.py` handles the AI tips. Answers are cached by a key-value cache (in memory, or Redis if
  `REDIS_URL` is set) keyed on model + ingredients + recipes, so repeat questions cost nothing. A daily
  budget caps total Gemini calls.

## Data and citations

| Source | Licence / basis | What we keep |
|---|---|---|
| [Wikibooks Cookbook](https://en.wikibooks.org/wiki/Cookbook:African_Cuisine) | CC BY-SA 4.0 | ingredients, cooking-method tags, link |
| Food blogs: 9jafoodie, Afrolems, Low Carb Africa, My Active Kitchen, My Diaspora Kitchen, Taste of Maroc, Yummy Medley | public recipe pages, robots.txt respected | ingredients, facts (time, servings, cuisine), method tags, author, link |
| Serious Eats (original 2025 scrape) | as above | as above |

Full cooking instructions are **not** stored or shown. The app links to the author's page for the method.
Each recipe in `data/recipes.json` carries a `source` block with site, URL, author, licence (if any)
and retrieval date.

Some sites were skipped on purpose: 196flavors.com disallows bots in robots.txt; Chef Lola's Kitchen,
Immaculate Bites and Serious Eats now serve bot challenges; Kaluhi's Kitchen has no structured recipe data.

## Run locally

Needs Python 3.10+.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env          # optional: add GEMINI_API_KEY for AI tips
python wsgi.py                # http://127.0.0.1:5000
```

The first start downloads the embedding model (about 70 MB) into `.cache/`.

Run the tests:

```bash
pytest -q
```

## Refresh the data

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
| POST | `/api/recommend` | `{"ingredients": ["rice","tomato"], "craving": "spicy", "region": "West Africa", "course": "Main", "diet": "vegetarian", "max_missing": 3, "limit": 9}` | 30/min per IP |
| POST | `/api/tips` | `{"ingredients": [...], "recipe_ids": ["id1","id2","id3"]}` | 4/min, 30/day per IP, plus `AI_DAILY_BUDGET` overall |

## Deploy for free

The repo ships a `Dockerfile`, which bakes in the model and the index, and a `render.yaml`.

**Render (simplest)**
1. Push this repo to GitHub.
2. In Render: **New → Blueprint**, then pick the repo. It reads `render.yaml`.
3. Paste your `GEMINI_API_KEY` when asked (optional), then deploy.

The free plan sleeps after about 15 minutes idle, so the first visit after a nap takes 30–60 s.

**Hugging Face Spaces (more memory, sleeps less often)**
Create a Docker Space, push this repo to it, and add `app_port: 7860` to the Space's README header.
Then add `GEMINI_API_KEY` as a Space secret.

**Optional:** create a free [Upstash](https://upstash.com) Redis database and set `REDIS_URL`. The cache,
the rate limits and the daily AI budget then survive restarts and sleeps.

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `GEMINI_API_KEY` | unset | enables AI tips |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | falls back to `gemini-2.5-flash-lite` |
| `AI_DAILY_BUDGET` | `200` | max Gemini calls per UTC day (cache hits are free) |
| `AI_CACHE_TTL` | `604800` | seconds to keep AI answers |
| `REDIS_URL` | unset | shared cache, rate limits and budget |

## Project layout

```
app/            Flask app: API, recommender, ingredient matching, embeddings, AI tips, cache
app/static/     the web UI (plain HTML/CSS/JS, no build step)
pipeline/       scrape.py, wikibooks.py, clean.py, build_index.py
data/           recipes.json (served), embeddings.*, raw/ (scraper output, kept for re-cleaning)
tests/          pytest suite
```
