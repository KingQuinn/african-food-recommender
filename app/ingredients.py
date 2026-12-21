"""Turn messy ingredient text into canonical ingredient names.

Used in two places so they always agree:
  * the data pipeline, on scraped lines like "1 1/2 lbs boneless chicken thighs, cubed"
  * the API, on what the user typed, like "Chicken" or "scotch bonnets"

Matching works on a vocabulary of canonical names, each with aliases and an
optional parent ("chicken thigh" -> "chicken", "scotch bonnet" -> "chili pepper"
-> "pepper"), so a user who has "chicken" covers a recipe asking for thighs.
"""

from __future__ import annotations

import html
import re
from functools import lru_cache

# canonical name -> aliases (all singular, lowercase). The canonical name is itself an alias.
VOCAB: dict[str, list[str]] = {
    # proteins
    "chicken": ["hen", "poultry", "rotisserie chicken", "whole chicken", "chicken piece"],
    "chicken thigh": ["chicken leg", "chicken drumstick", "drumstick"],
    "chicken breast": [],
    "chicken wing": [],
    "beef": ["stew meat", "beef chuck", "chuck", "sirloin", "steak", "brisket", "oxtail", "beef rib", "short rib", "flank steak"],
    "ground beef": ["minced beef", "beef mince", "minced meat", "ground meat", "mince"],
    "goat": ["goat meat", "mutton"],
    "lamb": ["lamb shoulder", "lamb shank", "leg of lamb", "lamb chop"],
    "ground lamb": ["minced lamb", "lamb mince"],
    "turkey": ["turkey wing", "turkey neck"],
    "guinea fowl": [],
    "pork": ["pork belly", "pork shoulder", "pork chop", "bacon", "ham"],
    "sausage": ["merguez", "boerewors", "chorizo"],
    "offal": ["cow leg", "cow feet", "cow foot", "calves' feet", "calf foot", "sheep brain", "brain", "suet", "caul", "tripe", "shaki", "cowfoot", "cow skin", "kpomo", "ponmo", "pomo", "liver", "kidney", "gizzard", "intestine", "beef tripe"],
    "fish": ["codfish", "white fish", "tilapia", "catfish", "mackerel", "croaker", "snapper", "red snapper", "sea bass", "hake", "cod", "salmon", "sardine", "tuna", "whiting", "fish fillet", "whole fish"],
    "dried fish": ["smoked fish", "stockfish", "stock fish", "okporoko", "panla", "bonga", "smoked mackerel", "smoked catfish", "dry fish", "salted fish"],
    "crayfish": ["ground crayfish", "dried crayfish"],
    "shrimp": ["prawn", "dried shrimp", "king prawn"],
    "seafood": ["oyster", "crab", "periwinkle", "mussel", "squid", "calamari", "octopus", "clam", "lobster"],
    "egg": ["egg yolk", "egg white", "hard boiled egg", "boiled egg"],
    # grains & starches
    "rice": ["white rice", "long grain rice", "parboiled rice", "basmati rice", "jasmine rice", "basmati", "brown rice", "broken rice", "cooked rice", "ofada rice", "short grain rice"],
    "couscous": ["semolina couscous", "moroccan couscous"],
    "semolina": ["fine semolina", "durum semolina", "semovita"],
    "flour": ["all purpose flour", "plain flour", "wheat flour", "self raising flour", "self rising flour", "bread flour", "whole wheat flour", "atta"],
    "cornmeal": ["maize meal", "maize flour", "corn flour", "white cornmeal", "mealie meal", "polenta", "corn meal"],
    "corn": ["maize", "sweet corn", "corn on the cob", "corn kernel"],
    "millet": ["millet flour", "fonio", "sorghum", "acha"],
    "teff": ["teff flour"],
    "freekeh": [],
    "bulgur": ["bulgur wheat", "cracked wheat"],
    "pasta": ["spaghetti", "macaroni", "noodle", "vermicelli", "penne", "elbow macaroni"],
    "bread": ["bread crumb", "breadcrumb", "pita", "pita bread", "baguette", "flatbread", "toast"],
    "oat": ["rolled oat", "oatmeal"],
    "yam": ["white yam", "puna yam", "water yam", "yam flour", "elubo"],
    "cassava": ["cassava flour", "tapioca", "yuca", "manioc", "fufu flour", "lafun"],
    "garri": ["gari", "eba"],
    "plantain": ["ripe plantain", "green plantain", "unripe plantain", "plantain flour"],
    "potato": ["white potato", "russet potato", "irish potato", "baby potato", "yukon gold potato"],
    "sweet potato": [],
    "cocoyam": ["taro", "eddo"],
    "banana": ["green banana", "matoke"],
    # legumes, nuts, seeds
    "black-eyed pea": ["black eyed beans", "black eyed pea", "black eyed bean", "black-eyed bean", "cowpea", "honey bean", "brown bean", "oloyin bean"],
    "kidney bean": ["red kidney bean", "red bean"],
    "white bean": ["cannellini bean", "navy bean", "haricot bean", "butter bean", "lima bean", "great northern bean"],
    "black bean": ["black turtle bean"],
    "fava bean": ["broad bean", "ful", "foul", "dried fava bean", "split fava bean"],
    "chickpea": ["garbanzo", "garbanzo bean", "chick pea"],
    "lentil": ["red lentil", "brown lentil", "green lentil", "yellow lentil", "split pea", "yellow split pea"],
    "peanut": ["groundnut", "roasted peanut", "peanut butter", "groundnut paste", "peanut paste"],
    "egusi": ["melon seed", "ground egusi", "egusi seed", "agushi", "pumpkin seed"],
    "ogbono": ["ogbono seed", "ground ogbono", "bush mango seed"],
    "sesame": ["sesame seed", "tahini", "benne seed"],
    "almond": ["blanched almond", "ground almond", "almond flour"],
    "coconut": ["coconut milk", "coconut cream", "desiccated coconut", "shredded coconut", "coconut flake"],
    "cashew": [],
    "walnut": [],
    "pistachio": [],
    "raisin": ["sultana", "golden raisin"],
    "date": ["medjool date", "pitted date"],
    "prune": [],
    "dried apricot": [],
    # vegetables
    "tomato": ["plum tomato", "roma tomato", "cherry tomato", "fresh tomato", "chopped tomato", "canned tomato", "diced tomato", "crushed tomato", "tinned tomato", "whole tomato", "grape tomato"],
    "tomato paste": ["tomato puree", "tomato purée", "tomato concentrate"],
    "tomato sauce": ["passata", "marinara"],
    "onion": ["red onion", "yellow onion", "white onion", "brown onion", "shallot", "sweet onion", "spanish onion"],
    "green onion": ["spring onion", "scallion"],
    "garlic": ["garlic clove", "clove garlic", "minced garlic", "garlic paste"],
    "ginger": ["fresh ginger", "ginger root", "ground ginger", "ginger paste", "ginger powder"],
    "pepper": [],
    "bell pepper": ["red bell pepper", "green bell pepper", "yellow bell pepper", "sweet pepper", "capsicum", "tatashe", "red pepper", "green pepper"],
    "chili pepper": ["green chily", "chilly", "bird eye chilli", "bird's eye chilli", "chile", "chili", "chilli", "chile pepper", "chilli pepper", "hot pepper", "fresh chili", "jalapeno", "jalapeño", "serrano", "green chili", "red chili", "bird's eye chili", "bird eye chili", "pili pili", "piri piri", "peri peri"],
    "scotch bonnet": ["scotch bonnet pepper", "ata rodo", "rodo", "habanero", "habanero pepper"],
    "dried chili": ["suya spice", "banga spice", "chili flake", "red pepper flake", "crushed red pepper", "cayenne", "cayenne pepper", "dried pepper", "ground chili", "chili powder", "dried chilli", "kanwa pepper", "suya pepper", "yaji"],
    "spinach": ["baby spinach", "efo", "efo shoko", "amaranth", "callaloo", "green amaranth"],
    "leafy greens": ["green vegetable", "green leafy vegetable", "okazi", "afang leaf", "atama", "editan", "greens", "bok choy", "baby bok choy", "kale", "collard", "collard green", "sukuma wiki", "sukuma", "swiss chard", "chard", "mustard green", "cassava leaf", "cassava leave", "pumpkin leaf", "ugu", "fluted pumpkin leaf", "bitter leaf", "bitterleaf", "waterleaf", "water leaf", "ugwu", "uziza leaf", "scent leaf", "utazi", "jute leaf", "ewedu", "molokhia", "mulukhiyah", "sorrel leaf"],
    "cabbage": ["green cabbage", "red cabbage", "white cabbage"],
    "carrot": ["baby carrot"],
    "okra": ["okro", "lady finger"],
    "eggplant": ["aubergine", "garden egg", "african eggplant", "brinjal"],
    "zucchini": ["courgette", "squash", "summer squash"],
    "pumpkin": ["butternut squash", "butternut", "winter squash", "kabocha"],
    "green bean": ["green beans", "string bean", "french bean"],
    "pea": ["green pea", "garden pea", "frozen pea"],
    "cucumber": ["english cucumber", "persian cucumber"],
    "lettuce": ["romaine", "iceberg lettuce"],
    "celery": ["celery stalk", "celery rib"],
    "mushroom": ["button mushroom", "cremini mushroom"],
    "beetroot": ["beet"],
    "turnip": [],
    "avocado": [],
    "mango": [],
    "pineapple": [],
    "apple": [],
    "orange": ["orange juice", "orange zest"],
    "lemon": ["lemon juice", "lemon zest"],
    "lime": ["lime juice", "lime zest"],
    "preserved lemon": [],
    "olive": ["green olive", "black olive", "kalamata olive"],
    "tamarind": [],
    "hibiscus": ["sorrel", "zobo", "bissap", "dried hibiscus", "hibiscus flower"],
    "baobab": [],
    # herbs & spices
    "parsley": ["flat leaf parsley", "italian parsley"],
    "cilantro": ["coriander leaf", "fresh coriander", "coriander leave"],
    "mint": ["fresh mint", "mint leaf"],
    "basil": ["holy basil", "african basil"],
    "thyme": ["dried thyme", "fresh thyme", "thyme leaf"],
    "bay leaf": ["bay leave", "dried bay leaf"],
    "curry powder": ["curry", "madras curry powder"],
    "cumin": ["ground cumin", "cumin seed"],
    "coriander": ["ground coriander", "coriander seed"],
    "paprika": ["smoked paprika", "sweet paprika", "hot paprika"],
    "turmeric": ["ground turmeric", "tumeric"],
    "cinnamon": ["ground cinnamon", "cinnamon stick"],
    "nutmeg": ["ground nutmeg"],
    "clove": ["ground clove", "whole clove"],
    "cardamom": ["cardamom pod", "ground cardamom"],
    "berbere": ["berbere spice", "berberei", "berbere powder"],
    "ras el hanout": [],
    "harissa": ["harissa paste"],
    "saffron": ["saffron thread"],
    "fenugreek": [],
    "shiro": ["shiro powder", "shiro flour", "chickpea flour", "gram flour", "besan"],
    "ogi": ["akamu", "pap", "ogi paste", "akamu paste", "corn pap", "koko", "fermented corn paste"],
    "meat": ["meatball", "meat ball", "assorted meat", "meat of choice", "meat choice", "soup bone", "protein of choice"],
    "chermoula": ["chermoula paste"],
    "za'atar": ["zaatar", "zatar"],
    "marjoram": [],
    "ugba": ["oil bean", "ukpaka", "oil bean seed"],
    "leek": [],
    "cauliflower": [],
    "broccoli": [],
    "pear": [],
    "hazelnut": [],
    "barley": ["barley grit", "pearl barley", "belboula"],
    "snail": ["giant snail", "land snail", "periwinkle snail"],
    "potash": ["akaun", "kaun", "edible potash", "kanwa", "trona", "baking soda potash"],
    "injera": ["leftover injera", "teff bread"],
    "caraway": ["caraway seed"],
    "wine": ["white wine", "red wine", "dry white wine"],
    "allspice": ["allspice berry", "pimento"],
    "sumac": [],
    "oregano": ["dried oregano"],
    "dill": [],
    "sage": [],
    "rosemary": [],
    "garam masala": [],
    "mastic": ["mastic resin", "mastic resin bead", "mastic gum"],
    "anise": ["star anise", "aniseed", "fennel seed"],
    "seasoning cube": ["magi", "maggie", "bouillon", "bullion", "bullion cube", "vegetable bouillon", "seasoning", "all purpose seasoning", "bouillon cube", "stock cube", "maggi", "knorr", "maggi cube", "knorr cube", "bouillon powder", "chicken bouillon", "seasoning powder", "chicken bouillon cube", "beef bouillon cube", "stock powder"],
    "locust bean": ["locust beans", "iru", "dawadawa", "ogiri", "netetou", "soumbala", "fermented locust bean"],
    "uziza": ["uyayak", "aridan", "mbongo spice", "country onion", "ehu", "uziza seed", "ehuru", "calabash nutmeg", "grains of paradise", "alligator pepper", "selim", "grains of selim", "uda", "negro pepper"],
    "black pepper": ["ground black pepper", "freshly ground black pepper", "peppercorn", "white pepper", "ground white pepper", "pepper to taste"],
    "salt": ["sall", "kosher salt", "sea salt", "table salt", "salt to taste", "fine salt"],
    "sugar": ["granulated sugar", "white sugar", "caster sugar", "brown sugar", "powdered sugar", "icing sugar", "confectioners sugar"],
    "honey": [],
    "water": ["warm water", "cold water", "hot water", "boiling water", "lukewarm water", "ice water"],
    # fats & liquids
    "oil": ["vegetable oil", "cooking oil", "canola oil", "sunflower oil", "neutral oil", "groundnut oil", "peanut oil", "corn oil", "frying oil", "oil for frying"],
    "olive oil": ["extra virgin olive oil", "extra-virgin olive oil"],
    "palm oil": ["palmoil", "palm nut", "palm-nut concentrate", "palm nut concentrate", "banga", "red palm oil", "red oil", "palm fruit"],
    "butter": ["unsalted butter", "salted butter", "ghee", "clarified butter", "niter kibbeh", "smen", "margarine"],
    "stock": ["broth", "chicken stock", "beef stock", "vegetable stock", "chicken broth", "beef broth", "vegetable broth", "fish stock", "meat stock"],
    "milk": ["whole milk", "evaporated milk", "condensed milk", "powdered milk", "milk powder", "sweetened condensed milk", "buttermilk"],
    "yogurt": ["plain yogurt", "greek yogurt", "yoghurt", "natural yogurt"],
    "cream": ["heavy cream", "double cream", "whipping cream", "sour cream", "cream cheese"],
    "cheese": ["feta", "mozzarella", "parmesan", "cheddar", "white cheese", "halloumi", "wara", "ricotta"],
    "vinegar": ["white vinegar", "apple cider vinegar", "red wine vinegar"],
    "baking powder": ["baking soda", "bicarbonate of soda"],
    "yeast": ["active dry yeast", "instant yeast", "dry yeast"],
    "cornstarch": ["arrowroot", "arrowroot powder", "cornflour", "corn starch", "custard powder"],
    "pastry": ["filo pastry", "phyllo pastry", "filo", "phyllo", "warqa", "puff pastry", "pastry sheet", "sheet filo pastry", "sheet phyllo pastry", "spring roll wrapper", "samosa wrapper"],
    "vanilla": ["vanilla extract", "vanilla essence", "vanilla bean"],
    "chocolate": ["cocoa", "cocoa powder"],
    "soy sauce": [],
    "mayonnaise": ["mayo"],
    "mustard": ["dijon mustard"],
    "ketchup": [],
    "orange blossom water": ["orange flower water", "rose water"],
}

PARENTS: dict[str, str] = {
    "chicken thigh": "chicken", "chicken breast": "chicken", "chicken wing": "chicken",
    "ground beef": "beef", "ground lamb": "lamb", "guinea fowl": "chicken", "turkey": "chicken",
    "bell pepper": "pepper", "chili pepper": "pepper", "scotch bonnet": "chili pepper", "dried chili": "chili pepper",
    "dried fish": "fish", "crayfish": "seafood", "shrimp": "seafood",
    "olive oil": "oil", "palm oil": "oil",
    "tomato paste": "tomato", "tomato sauce": "tomato",
    "green onion": "onion", "sweet potato": "potato",
    "spinach": "leafy greens", "cabbage": "leafy greens",
    "kidney bean": "bean", "white bean": "bean", "black bean": "bean", "black-eyed pea": "bean", "fava bean": "bean",
    "couscous": "semolina", "garri": "cassava", "shiro": "chickpea", "ogi": "corn",
}
for _child in ("kidney bean", "white bean", "black bean", "black-eyed pea", "fava bean"):
    VOCAB.setdefault("bean", [])

# Things almost every kitchen has. They are listed but never count against a recipe.
STAPLES = {"salt", "water", "black pepper", "oil", "sugar", "seasoning cube"}

_UNITS = (
    r"cups?|c\.|tablespoons?|tbsps?|tbs|tbl|tb|teaspoons?|tsps?|t\.|ounces?|oz|pounds?|lbs?|lb\.|grams?|g|gr|kgs?|kilograms?|"
    r"kilos?|ml|millilit(?:er|re)s?|lit(?:er|re)s?|l|cl|dl|pints?|quarts?|qt|gallons?|cans?|tins?|packets?|packs?|"
    r"packages?|pkgs?|bunch(?:es)?|handfuls?|pinch(?:es)?|dash(?:es)?|cloves?|heads?|sprigs?|stalks?|sticks?|"
    r"slices?|pieces?|pcs?|knobs?|thumbs?|inch(?:es)?|cm|bottles?|jars?|bags?|cubes?|sachets?|stems?|"
    r"leaves|bulbs?|fillets?|wraps?|ears?|scoops?|drops?|cups?|mugs?|wedges?|(?:cooking |soup |serving )?spoons?(?:ful)?"
)
_DESCRIPTORS = (
    r"fresh(?:ly)?|large|medium|small|big|extra|ripe|unripe|finely|roughly|coarsely|thinly|thickly|chopped|minced|diced|"
    r"sliced|grated|ground|crushed|peeled|seeded|deseeded|cored|trimmed|cubed|halved|quartered|shredded|julienned|"
    r"boneless|skinless|bone[- ]in|skin[- ]on|whole|optional|organic|frozen|canned|tinned|dried|dry|cooked|uncooked|"
    r"raw|toasted|roasted|blanched|washed|rinsed|drained|soaked|softened|melted|room temperature|cold|hot|warm|"
    r"lukewarm|good quality|quality|homemade|store[- ]bought|heaping|heaped|level|scant|about|approximately|approx|"
    r"plus more|more|or more|to taste|as needed|as required|for garnish|for serving|for frying|for deep frying|"
    r"divided|separated|lightly|well|beaten|whisked|mashed|pureed|blended|sifted|packed|loosely|firmly|generous|"
    r"few|some|of|a|an|the|and|each|cut|into|bite[- ]sized|chunks?|strips?|rounds?|pieces?|inch|thin|thick|"
    r"tbsp|tsp|kosher|plain|pure|natural|unsweetened|sweetened|low[- ]sodium|reduced|fat|free|lean|mild|spicy|hot"
)

_FRACTIONS = {"½": " 1/2", "⅓": " 1/3", "⅔": " 2/3", "¼": " 1/4", "¾": " 3/4", "⅛": " 1/8", "⅕": " 1/5", "⅙": " 1/6"}
_NUM = r"(?:\d+(?:[.,]\d+)?(?:\s*/\s*\d+)?|\d+\s+\d+\s*/\s*\d+|one|two|three|four|five|six|seven|eight|nine|ten|twelve|dozen|half|quarter)"
_QTY_RE = re.compile(rf"\b{_NUM}(?:\s*(?:-|–|to|or)\s*{_NUM})?\s*(?:{_UNITS})?\b\.?", re.I)
_UNIT_RE = re.compile(rf"\b(?:{_UNITS})\b\.?", re.I)
_DESC_RE = re.compile(rf"\b(?:{_DESCRIPTORS})\b", re.I)
_HEADER_RE = re.compile(r"^\s*(?:for (?:the )?[\w\s]+|[\w\s]+ ingredients?|[\w\s]{0,30}):\s*$", re.I)


def singular(word: str) -> str:
    if len(word) <= 3 or word.endswith(("ss", "us", "is", "ous")) or word in {"couscous", "hummus", "molasses", "greens"}:
        return word
    if word.endswith("ies"):
        return word[:-3] + "y"
    if word.endswith(("oes", "ches", "shes", "xes", "sses")):
        return word[:-2]
    if word.endswith("ves") and word not in {"cloves", "olives", "chives"}:
        return word[:-3] + "f"
    if word.endswith("s"):
        return word[:-1]
    return word


def _tokens(text: str) -> list[str]:
    text = text.lower().replace("’", "'").replace("-", " ")
    return [singular(w) for w in re.findall(r"[a-zà-ÿ']+", text)]


# alias token tuple -> canonical, longest first
_ALIAS_INDEX: list[tuple[tuple[str, ...], str]] = sorted(
    {tuple(_tokens(alias)): canon for canon, aliases in VOCAB.items() for alias in [canon, *aliases]}.items(),
    key=lambda kv: -len(kv[0]),
)
_MAX_ALIAS = max(len(k) for k, _ in _ALIAS_INDEX)
_ALIAS_DICT = dict(_ALIAS_INDEX)


def _find_known(tokens: list[str]) -> list[tuple[int, str]]:
    """All vocabulary hits as (position, canonical), longest match at each position."""
    hits = []
    i = 0
    while i < len(tokens):
        for n in range(min(_MAX_ALIAS, len(tokens) - i), 0, -1):
            canon = _ALIAS_DICT.get(tuple(tokens[i:i + n]))
            if canon:
                hits.append((i, canon, n))
                i += n
                break
        else:
            i += 1
    return [(pos, canon) for pos, canon, _ in hits]


def _pick(hits: list[tuple[int, str]]) -> str | None:
    """Choose the head ingredient from several hits in one line.

    "chicken stock" is matched as one alias already. For lines like
    "kosher or sea salt" or "red pepper flakes" there is one hit. For lines with
    several items ("salt and pepper") prefer the first non-staple.
    """
    if not hits:
        return None
    for _, canon in hits:
        if canon not in STAPLES:
            return canon
    return hits[0][1]


def clean_text(line: str) -> str:
    """Strip quantities, units, notes and descriptors; keep the ingredient words."""
    t = html.unescape(line).lower()
    for k, v in _FRACTIONS.items():
        t = t.replace(k, v)
    t = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", t)  # parentheticals
    t = re.sub(r"\b(?:optional|to taste|for garnish(?:ing)?|for serving|as needed|or more|plus more)\b", " ", t)
    t = t.split(",")[0] if not re.fullmatch(r"[\d\s/.,-]*", t.split(",")[0]) else t
    t = t.split(";")[0]
    t = _QTY_RE.sub(" ", t)
    t = _UNIT_RE.sub(" ", t)
    t = _DESC_RE.sub(" ", t)
    t = re.sub(r"[^a-zà-ÿ' -]", " ", t)
    t = re.sub(r"\s+-\s+|^-|-$", " ", t)
    return " ".join(t.split()).strip(" -'")


def parse_line(line: str) -> str | None:
    """Raw recipe ingredient line -> canonical ingredient (or a cleaned fallback)."""
    if not line or _HEADER_RE.match(line) or len(line) > 250:
        return None
    raw = html.unescape(line).lower()
    raw = re.sub(r"\bcloves?\b(?=.*\bgarlic\b)", " ", raw)  # "4 cloves of garlic" is garlic, not the spice
    if re.search(r"\b(?:salt and (?:black )?pepper|salt & pepper)\b", raw):
        return "salt"
    # Look for known ingredients before the first comma first (avoids "cut into chicken-size pieces" noise).
    head = raw.split(",")[0]
    head = re.sub(r"\([^)]*\)", " ", head)
    found = (_pick(_find_known(_tokens(head)))
             or _pick(_find_known(_tokens(clean_text(raw))))
             or _pick(_find_known(_tokens(re.sub(r"\([^)]*\)", " ", raw)))))
    if found:
        return found
    cleaned = clean_text(line)
    words = [singular(w) for w in cleaned.split()]
    if not words or len(" ".join(words)) < 3:
        return None
    return " ".join(words[-3:]) if len(words) > 3 else " ".join(words)


@lru_cache(maxsize=4096)
def canonical(user_text: str) -> str | None:
    """What the user typed -> canonical ingredient."""
    text = " ".join(user_text.strip().lower().split())
    if not text:
        return None
    if text in ("pepper", "peppers"):
        return "pepper"
    if text in ("beans", "bean"):
        return "bean"
    return parse_line(text)


def ancestors(name: str) -> list[str]:
    out = []
    while name in PARENTS:
        name = PARENTS[name]
        out.append(name)
    return out


MEATS = {"chicken", "chicken thigh", "chicken breast", "chicken wing", "beef", "ground beef", "goat", "lamb",
         "ground lamb", "turkey", "guinea fowl", "pork", "sausage", "offal", "meat"}


def match(user: str, recipe: str) -> float:
    """How well one user ingredient covers one recipe ingredient (0, 0.6 swap, 1)."""
    if user == recipe:
        return 1.0
    if recipe == "meat" and user in MEATS:
        return 1.0  # "meat of choice"
    if user in ancestors(recipe) or recipe in ancestors(user):
        return 1.0
    up, rp = PARENTS.get(user), PARENTS.get(recipe)
    if up and up == rp:
        return 0.6  # siblings make a swap: chicken breast for thigh, olive oil for palm oil
    return 0.0


def is_staple(name: str) -> bool:
    return name in STAPLES


def known(name: str) -> bool:
    return name in VOCAB or name in PARENTS.values()


def suggestions() -> list[str]:
    """Canonical names for the UI's autocomplete."""
    return sorted(set(VOCAB) - STAPLES)
