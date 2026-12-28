"""Allergen and diet checks that don't depend on the AI model behaving.

* `read_restrictions` spots things like "allergic to peanuts" or "no dairy" typed into the
  ingredient box, so they are avoided instead of being treated as food the user has.
* `make_safe` checks every AI tip in code: advice that breaks a restriction is removed, and
  advice that brings in a new allergen gets a "(contains milk)" label.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

ALLERGENS: dict[str, str] = {
    "milk": r"milk|cream|butter|ghee|cheese|feta|mozzarella|parmesan|cheddar|halloumi|ricotta|paneer|wara|yogurt|yoghurt|"
            r"buttermilk|dairy|lactose|smen|niter kibbeh|kefir|creme fraiche|crème fraîche|whey|custard|margarine",
    "egg": r"egg|mayonnaise|mayo|meringue",
    "fish": r"fish|stockfish|codfish|catfish|cod|tuna|salmon|sardine|mackerel|tilapia|hake|snapper|croaker|anchovy|anchovies|"
            r"bonga|panla|okporoko|worcestershire|bonito",
    "shellfish": r"shellfish|shrimp|prawn|crayfish|crab|lobster|oyster|mussel|clam|squid|calamari|octopus|periwinkle|snail|scallop|seafood",
    "tree nuts": r"nut|almond|cashew|walnut|pistachio|hazelnut|pecan|macadamia|brazil nut|pine nut",
    "peanut": r"peanut|groundnut|suya spice|suya pepper|yaji",
    "wheat": r"wheat|gluten|flour|bread|breadcrumb|crouton|pasta|spaghetti|macaroni|noodle|vermicelli|couscous|semolina|semovita|bulgur|"
             r"freekeh|barley|rye|pita|baguette|flatbread|tortilla|cracker|naan|roti|chapati|filo|phyllo|pastry|seitan|soy sauce|toast|sourdough",
    "soy": r"soy|soya|soybean|tofu|tempeh|miso|tamari|edamame",
    "sesame": r"sesame|tahini|benne",
}
_MEAT = (r"meat|chicken|beef|lamb|mutton|goat|pork|bacon|ham|sausage|merguez|chorizo|turkey|duck|guinea fowl|veal|mince|offal|"
         r"tripe|oxtail|liver|gizzard|kpomo|ponmo|suet|lard|gelatin|gelatine|bone broth")
_VEGETARIAN = "|".join([_MEAT, ALLERGENS["fish"], ALLERGENS["shellfish"]])
DIETS = {
    "vegetarian": _VEGETARIAN,
    "vegan": "|".join([_VEGETARIAN, ALLERGENS["milk"], ALLERGENS["egg"], "honey"]),
}

# Names that contain an allergen or meat word but aren't one.
_LOOKALIKES = [
    (r"coconut (?:milk|cream|butter|yogh?urt)", "coconut"),
    (r"(?:oat|rice) (?:milk|cream)", "oat"),
    (r"(almond|cashew|hazelnut|soy|soya|peanut|groundnut|nut) (?:milk|cream|butter|yogh?urt|cheese|flour)", r"\1"),
    (r"(?:vegan|vegetarian|plant[- ]based|dairy[- ]free|egg[- ]free|meat[- ]free|non[- ]dairy) (?:\w+)", "alternative"),
    (r"gluten[- ]free \w+", "alternative"),
    (r"(?:rice|corn|maize|cassava|chickpea|gram|teff|millet|sorghum|plantain|yam|potato|tapioca|bean|fonio|buckwheat|coconut|fufu) "
     r"(?:flour|noodles?|tortillas?|bread|vermicelli)", "starch"),
    (r"butter ?beans?|butternut|(?:cocoa|shea) butter|cream of tartar|garden eggs?|eggplants?|(?:palm|tiger) nuts?|nutmeg|coconuts?|"
     r"doughnuts?|buckwheat", "plant"),
]


def _clean(text: str) -> str:
    text = text.lower().replace("’", "'")
    for pattern, repl in _LOOKALIKES:
        text = re.sub(rf"\b(?:{pattern})\b", repl, text)
    return text


def _has(words: str, text: str) -> bool:
    return bool(re.search(rf"\b(?:{words})(?:s|es)?\b", text))


def allergens_in(text: str) -> set[str]:
    text = _clean(text)
    return {name for name, words in ALLERGENS.items() if _has(words, text)}


def breaks_diet(text: str, diet: str | None) -> bool:
    return diet in DIETS and _has(DIETS[diet], _clean(text))


@dataclass
class Restrictions:
    allergens: set[str] = field(default_factory=set)
    foods: set[str] = field(default_factory=set)  # anything else, e.g. "no beef"
    diet: str | None = None

    def broken_by(self, text: str) -> bool:
        if self.allergens & allergens_in(text) or breaks_diet(text, self.diet):
            return True
        return any(_has(re.escape(f), text.lower()) for f in self.foods)

    def names(self) -> list[str]:
        return sorted(self.allergens | self.foods)


_AVOID = re.compile(
    r"\b(?:allerg\w*|intoleran\w*|can'?t (?:eat|have)|cannot (?:eat|have)|don'?t (?:eat|like)|do not eat|avoid\w*)\b"
    r"|^(?:no|not|non|without)\b"
    r"|\b(?:gluten|wheat|dairy|lactose|milk|egg|nut|peanut|fish|shellfish|soy|sesame|meat)[\s-]free$", re.I)
_FILLER = re.compile(
    r"\b(?:i|am|i'?m|we|have|has|an?|the|to|of|any|and|or|please|severe|severely|very|my|is|are|kid|child|allerg\w*|intoleran\w*|"
    r"can'?t|cannot|don'?t|do|not|no|non|eat|like|avoid\w*|without|free|food|products?)\b", re.I)


def read_restrictions(items: list[str], diet: str | None = None) -> tuple[list[str], Restrictions]:
    """Split typed items into real ingredients and things to avoid."""
    keep, r = [], Restrictions(diet=diet if diet in DIETS else None)
    for item in items:
        text = item.replace("’", "'").strip()
        if text.lower() in DIETS:
            r.diet = "vegan" if "vegan" in (r.diet, text.lower()) else text.lower()
        elif _AVOID.search(text):
            found = allergens_in(text)
            if re.search(r"\bnuts?\b", text, re.I) and not re.search(r"tree nut", text, re.I):
                found |= {"peanut", "tree nuts"}  # "nut allergy": play safe
            r.allergens |= found
            if not found:
                left = re.sub(r"[^a-z ]", " ", _FILLER.sub(" ", text).lower()).split()
                if left:
                    word = " ".join(left)
                    r.foods.add(word[:-1] if word.endswith("s") and not word.endswith("ss") else word)
        else:
            keep.append(item)
    return keep, r


def recipe_text(recipe: dict) -> str:
    return "; ".join([recipe["name"], *(f"{i['name']}, {i['text']}" for i in recipe["ingredients"])])


def recipe_allergens(recipe: dict) -> set[str]:
    return set(recipe.get("allergens", ())) | allergens_in(recipe_text(recipe))


def _label(text: str, already_present: set[str]) -> str:
    said = " ".join(re.findall(r"contains [^).;]*", text.lower()))  # the model may have labelled it already
    new = allergens_in(text) - already_present - allergens_in(said)
    names = ", ".join("wheat/gluten" if a == "wheat" else a for a in sorted(new))
    return f"{text.rstrip()} (contains {names})" if new else text


def make_safe(notes: dict, recipes: dict[str, dict], ingredients: list[str], limits: Restrictions) -> dict:
    """Remove advice that breaks a restriction; label advice that adds an allergen."""
    own = allergens_in(", ".join(ingredients))
    every = set(own)
    out = []
    for note in notes.get("recipes", []):
        present = own | recipe_allergens(recipes[note["id"]])
        every |= present
        fields = {k: "" if limits.broken_by(note.get(k, "")) else _label(note.get(k, ""), present) for k in ("why", "tip")}
        swaps = [_label(s, present) for s in note.get("substitutions", []) if not limits.broken_by(s)]
        out.append({"id": note["id"], **fields, "substitutions": swaps})
    summary = notes.get("summary", "")
    if limits.broken_by(summary):
        summary = "Tips for your dishes are below."
    return {"summary": _label(summary, every), "recipes": out}
