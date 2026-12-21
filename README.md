# African Recipe Finder

Find African dishes you can cook with what's in your kitchen. A hybrid search (ingredient matching +
embeddings) runs over 960+ cited recipes from across Africa.

**Built with:** Flask · fastembed · ONNX Runtime · Gemini API

![Searching with rice, tomato, chicken and onion shows the top 4 matching dishes](docs/screenshot.jpg)

- **Top 4 dishes per search.** Each shows what you have, what you could swap and what you'd need to buy.
- **Hybrid search:** ingredient matching combined with semantic search over recipe embeddings
  (`BAAI/bge-small-en-v1.5`, run on ONNX, small enough for free hosting).
- **960+ recipes from 28 countries**, cleaned into canonical ingredients. Every one is cited and links
  to its original page.
- **Optional AI cooking tips** from Gemini for the top 4 dishes. They are generated only on request,
  cached, and limited per IP address and per day.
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

## Data and citations

| Source | Licence / basis | What we keep |
|---|---|---|
| [Wikibooks Cookbook](https://en.wikibooks.org/wiki/Cookbook:African_Cuisine) | CC BY-SA 4.0 | ingredients, cooking-method tags, link |
| Food blogs: 9jafoodie, Afrolems, Low Carb Africa, My Active Kitchen, My Diaspora Kitchen, Taste of Maroc, Yummy Medley | public recipe pages, robots.txt respected | ingredients, facts (time, servings, cuisine), method tags, author, link |
| Serious Eats (original 2025 scrape) | public recipe pages | as above |

Full cooking instructions are **not** stored or shown. The app links to the author's page for the method.
Each recipe in `data/recipes.json` carries a `source` block with site, URL, author, licence (if any)
and retrieval date.

Some sites were skipped on purpose: 196flavors.com disallows bots in robots.txt; Chef Lola's Kitchen,
Immaculate Bites and Serious Eats now serve bot challenges; Kaluhi's Kitchen has no structured recipe data.

## Run locally

Needs Python 3.12+. With [uv](https://docs.astral.sh/uv/):

```bash
uv venv .venv --python 3.12 --python-preference only-managed
source .venv/bin/activate
uv pip install -r requirements-dev.txt
cp .env.example .env          # optional: add GEMINI_API_KEY for AI tips
PORT=8000 python wsgi.py      # http://localhost:8000
```

Notes for macOS:
- `only-managed` makes uv use its own Python. Anaconda's Python on Intel Macs can't install `onnxruntime`.
- The default port is 5000, which AirPlay Receiver often uses, hence `PORT=8000`.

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
| POST | `/api/recommend` | `{"ingredients": ["rice","tomato"], "region": "West Africa", "course": "Main", "diet": "vegetarian", "max_missing": 3, "limit": 4}` | 30/min per IP |
| POST | `/api/tips` | `{"ingredients": [...], "recipe_ids": ["id1","id2"]}` (1 to 4 ids) | 4/min, 30/day per IP, plus `AI_DAILY_BUDGET` overall |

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
docs/           README images
```

## Licence

- **Recipe data from Wikibooks** is under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).
  If you share it or an adapted version, credit Wikibooks contributors, note your changes and keep the
  same licence.
- **Data from the food blogs and Serious Eats** belongs to its authors. No open licence is implied;
  check with the source before reusing it.
- **Code:** no licence has been chosen yet, so default copyright applies.
