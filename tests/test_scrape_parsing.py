"""Offline tests for the scraper's page parsers (no network)."""

import json

from pipeline.clean import clean_title, iso_minutes
from pipeline.scrape import parse_recipe_page

JSON_LD_PAGE = """<html><head><script type="application/ld+json">%s</script></head><body></body></html>""" % json.dumps({
    "@context": "https://schema.org",
    "@graph": [{"@type": "WebPage"}, {
        "@type": "Recipe", "name": "Efo Riro", "recipeCuisine": "Nigerian",
        "recipeIngredient": ["2 bunches spinach", "1/2 cup palm oil", "2 tbsp ground crayfish"],
        "recipeInstructions": [{"@type": "HowToStep", "text": "Blanch the spinach, then simmer the stew."}],
        "totalTime": "PT45M", "author": {"@type": "Person", "name": "A. Cook"},
    }],
})

SHARE_THEN_LINES_PAGE = """<html><body><h1>Fish Yassa</h1><article class="entry-content">
<p><strong>Ingredients:</strong></p>
<ul><li>Facebook</li><li>Twitter</li><li>Pinterest</li></ul>
<p>Ingredients:<br>1 big fish<br>4 onions, sliced<br>1 tablespoon mustard<br>Juice of one lemon</p>
<p>Method:<br>Step 1:<br>Marinate the fish, then fry it.</p>
</article></body></html>"""


def test_json_ld_recipe():
    r = parse_recipe_page(JSON_LD_PAGE)
    assert r["title"] == "Efo Riro"
    assert r["cuisine"] == "Nigerian"
    assert r["author"] == "A. Cook"
    assert "stewed" in r["method_tags"]
    assert len(r["ingredients"]) == 3


def test_html_fallback_skips_share_buttons():
    r = parse_recipe_page(SHARE_THEN_LINES_PAGE)
    assert r is not None
    assert r["ingredients"][:2] == ["1 big fish", "4 onions, sliced"]
    assert not any(i.lower() in ("facebook", "twitter") for i in r["ingredients"])
    assert {"fried", "marinated"} <= set(r["method_tags"])


def test_clean_title():
    assert clean_title("Moroccan Bessara Recipe - Dried Fava Bean Dip or Soup", "Taste of Maroc") == ("Moroccan Bessara", "Dried Fava Bean Dip or Soup")
    assert clean_title("Ukana Sauce - Afrolems Nigerian Food Blog", "Afrolems") == ("Ukana Sauce", None)
    assert clean_title("Nigerian Peanut Stew\n", "Serious Eats")[0] == "Nigerian Peanut Stew"


def test_iso_minutes():
    assert iso_minutes("PT1H30M") == 90
    assert iso_minutes("PT45M") == 45
    assert iso_minutes(None) is None and iso_minutes("garbage") is None


def test_clean_title_strips_site_suffixes():
    assert clean_title("Kantun Ridi - Beniseed Candy - Afrolems Nigerian Food Blog", "Afrolems") == ("Kantun Ridi", "Beniseed Candy")
    assert clean_title("Nkwobi Recipe from Afrolems - Afrolems Nigerian Food Blog", "Afrolems")[0] == "Nkwobi"
