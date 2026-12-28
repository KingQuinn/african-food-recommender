"""Flask app: serves the UI and the JSON API."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, jsonify, request, send_from_directory
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

from app.cache import make_cache
from app.embeddings import Embedder, load_or_build
from app.llm import AIUnavailable, BudgetExceeded, CookingAssistant
from app.recommender import Query, Recommender
from app.safety import make_safe, read_restrictions

ROOT = Path(__file__).resolve().parent.parent
log = logging.getLogger("app")

MAX_INGREDIENTS = 20
MAX_TEXT = 60


class BadInput(ValueError):
    pass


def _str_list(value, field: str, max_items: int, max_len: int = MAX_TEXT) -> list[str]:
    if not isinstance(value, list):
        raise BadInput(f"'{field}' must be a list of strings")
    items = []
    for v in value:
        if not isinstance(v, str):
            raise BadInput(f"'{field}' must be a list of strings")
        v = " ".join(v.split())
        if v:
            items.append(v[:max_len])
    if len(items) > max_items:
        raise BadInput(f"Please send at most {max_items} {field}")
    return items


def _opt_str(data: dict, field: str, max_len: int = MAX_TEXT) -> str | None:
    v = data.get(field)
    if v in (None, ""):
        return None
    if not isinstance(v, str):
        raise BadInput(f"'{field}' must be a string")
    return " ".join(v.split())[:max_len] or None


def create_app(config: dict | None = None) -> Flask:
    load_dotenv(ROOT / ".env")
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(levelname)s %(name)s: %(message)s")

    app = Flask(__name__, static_folder="static", static_url_path="/static")
    app.config.update(
        DATA_DIR=Path(os.getenv("DATA_DIR", ROOT / "data")),
        GEMINI_API_KEY=(os.getenv("GEMINI_API_KEY") or "").strip() or None,
        GEMINI_MODEL=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"),
        AI_DAILY_BUDGET=int(os.getenv("AI_DAILY_BUDGET", "200")),
        AI_CACHE_TTL=int(os.getenv("AI_CACHE_TTL", str(7 * 24 * 3600))),
        REDIS_URL=os.getenv("REDIS_URL") or None,
        RATELIMIT_STORAGE_URI=os.getenv("REDIS_URL") or "memory://",
        RATELIMIT_HEADERS_ENABLED=True,
        EMBED_CACHE_DIR=os.getenv("FASTEMBED_CACHE_PATH", str(ROOT / ".cache" / "fastembed")),
        JSON_SORT_KEYS=False,
        MAX_CONTENT_LENGTH=16 * 1024,
    )
    if config:
        app.config.update(config)

    # Vercel, Render etc. sit behind one proxy; trust it for the client IP.
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)

    limiter = Limiter(get_remote_address, app=app, default_limits=["120 per minute"],
                      storage_uri=app.config["RATELIMIT_STORAGE_URI"])

    data = json.loads((app.config["DATA_DIR"] / "recipes.json").read_text(encoding="utf-8"))
    embedder = Embedder(app.config["EMBED_CACHE_DIR"])
    vectors = load_or_build(data["recipes"], app.config["DATA_DIR"], embedder)
    recommender = Recommender(data["recipes"], vectors, embedder)
    cache = make_cache(app.config["REDIS_URL"])
    assistant = CookingAssistant(app.config["GEMINI_API_KEY"], app.config["GEMINI_MODEL"], cache,
                                 app.config["AI_DAILY_BUDGET"], app.config["AI_CACHE_TTL"])
    embedder.embed_query("warm up")  # load the model at boot, not on the first visitor's request
    app.extensions.update(recommender=recommender, assistant=assistant, cache=cache)
    log.info("loaded %d recipes; AI tips %s", len(data["recipes"]), "on" if assistant.enabled else "off")

    @app.after_request
    def security_headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
            "connect-src 'self'; base-uri 'none'; frame-ancestors 'none'",
        )
        return resp

    @app.errorhandler(BadInput)
    def bad_input(e):
        return jsonify(error=str(e)), 400

    @app.errorhandler(HTTPException)
    def http_error(e):
        if request.path.startswith("/api/"):
            msg = "Too many requests. Please slow down and try again shortly." if e.code == 429 else e.description
            return jsonify(error=msg), e.code
        return e

    @app.errorhandler(Exception)
    def server_error(e):
        log.exception("unhandled error")
        return jsonify(error="Something went wrong on our side."), 500

    @app.get("/")
    def index():
        return send_from_directory(app.static_folder, "index.html")

    @app.get("/api/health")
    @limiter.exempt
    def health():
        return jsonify(status="ok", recipes=len(recommender.recipes))

    @app.get("/api/meta")
    def meta():
        return jsonify(
            **recommender.facets(),
            sources=data["sources"],
            notes=data["notes"],
            generated=data["generated"],
            ai_enabled=assistant.enabled,
        )

    @app.post("/api/recommend")
    @limiter.limit("30 per minute")
    def recommend():
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            raise BadInput("Send a JSON object like {\"ingredients\": [\"rice\", \"tomato\"]}")
        ingredients = _str_list(body.get("ingredients", []), "ingredients", MAX_INGREDIENTS)
        ingredients, avoid = read_restrictions(ingredients, _opt_str(body, "diet"))
        if not ingredients:
            raise BadInput("Add at least one ingredient you have.")
        max_missing = body.get("max_missing")
        if max_missing is not None and (not isinstance(max_missing, int) or not 0 <= max_missing <= 50):
            raise BadInput("'max_missing' must be a whole number between 0 and 50")
        limit = body.get("limit", 4)
        if not isinstance(limit, int) or not 1 <= limit <= 20:
            raise BadInput("'limit' must be between 1 and 20")
        q = Query(
            ingredients=ingredients,
            region=_opt_str(body, "region"), country=_opt_str(body, "country"),
            course=_opt_str(body, "course"), diet=avoid.diet or _opt_str(body, "diet"),
            max_missing=max_missing, limit=limit, avoid=avoid,
        )
        return jsonify(**recommender.recommend(q), avoiding=avoid.names(), diet=avoid.diet)

    @app.post("/api/tips")
    @limiter.limit("4 per minute; 30 per day")
    def tips():
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            raise BadInput("Send a JSON object")
        ingredients = _str_list(body.get("ingredients", []), "ingredients", MAX_INGREDIENTS)
        ids = _str_list(body.get("recipe_ids", []), "recipe_ids", 4, max_len=100)
        recipes_by_id = recommender.by_id
        if not ids or any(i not in recipes_by_id for i in ids):
            raise BadInput("Pick one to four recipes from the results")
        ingredients, avoid = read_restrictions(ingredients, _opt_str(body, "diet"))
        # Only recognised foods reach the AI, so typed instructions never do.
        names = [n for n in recommender.normalise(ingredients)[0] if recommender.is_food(n)]
        chosen = [recommender.card_for(i, ingredients) for i in ids]
        try:
            notes, cached = assistant.notes(names, chosen, avoid)
        except BudgetExceeded as e:
            return jsonify(error=str(e)), 429
        except AIUnavailable as e:
            return jsonify(error=str(e)), 503
        notes = make_safe(notes, {i: recipes_by_id[i] for i in ids}, names, avoid)
        return jsonify(notes=notes, cached=cached, model=assistant.model)

    return app
