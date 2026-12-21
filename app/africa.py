"""African countries, demonyms and regions, used to label recipes by origin."""

from __future__ import annotations

import re

# country -> (region, extra aliases / demonyms)
COUNTRIES: dict[str, tuple[str, list[str]]] = {
    "Algeria": ("North Africa", ["algerian"]),
    "Angola": ("Southern Africa", ["angolan"]),
    "Benin": ("West Africa", ["beninese", "beninois"]),
    "Botswana": ("Southern Africa", ["botswanan", "motswana"]),
    "Burkina Faso": ("West Africa", ["burkinabe", "burkinabè", "burkina"]),
    "Burundi": ("East Africa", ["burundian"]),
    "Cameroon": ("Central Africa", ["cameroonian"]),
    "Cape Verde": ("West Africa", ["cape verdean", "cabo verde"]),
    "Central African Republic": ("Central Africa", ["centrafrican"]),
    "Chad": ("Central Africa", ["chadian"]),
    "Comoros": ("East Africa", ["comorian"]),
    "Congo": ("Central Africa", ["congolese", "democratic republic of the congo", "drc"]),
    "Côte d'Ivoire": ("West Africa", ["ivorian", "ivory coast", "cote divoire", "cote d'ivoire", "côte d’ivoire"]),
    "Djibouti": ("East Africa", ["djiboutian"]),
    "Egypt": ("North Africa", ["egyptian"]),
    "Equatorial Guinea": ("Central Africa", ["equatoguinean"]),
    "Eritrea": ("East Africa", ["eritrean"]),
    "Eswatini": ("Southern Africa", ["swazi", "swaziland"]),
    "Ethiopia": ("East Africa", ["ethiopian", "habesha"]),
    "Gabon": ("Central Africa", ["gabonese"]),
    "Gambia": ("West Africa", ["gambian"]),
    "Ghana": ("West Africa", ["ghanaian", "ghanian"]),
    "Guinea": ("West Africa", ["guinean"]),
    "Guinea-Bissau": ("West Africa", ["bissau-guinean", "guinea bissau"]),
    "Kenya": ("East Africa", ["kenyan"]),
    "Lesotho": ("Southern Africa", ["basotho", "mosotho"]),
    "Liberia": ("West Africa", ["liberian"]),
    "Libya": ("North Africa", ["libyan"]),
    "Madagascar": ("East Africa", ["malagasy"]),
    "Malawi": ("Southern Africa", ["malawian"]),
    "Mali": ("West Africa", ["malian"]),
    "Mauritania": ("West Africa", ["mauritanian"]),
    "Mauritius": ("East Africa", ["mauritian"]),
    "Morocco": ("North Africa", ["moroccan"]),
    "Mozambique": ("Southern Africa", ["mozambican"]),
    "Namibia": ("Southern Africa", ["namibian"]),
    "Niger": ("West Africa", ["nigerien"]),
    "Nigeria": ("West Africa", ["nigerian", "naija", "yoruba", "igbo", "hausa", "9ja"]),
    "Rwanda": ("East Africa", ["rwandan"]),
    "Senegal": ("West Africa", ["senegalese"]),
    "Seychelles": ("East Africa", ["seychellois"]),
    "Sierra Leone": ("West Africa", ["sierra leonean"]),
    "Somalia": ("East Africa", ["somali"]),
    "South Africa": ("Southern Africa", ["south african", "cape malay"]),
    "South Sudan": ("East Africa", ["south sudanese"]),
    "Sudan": ("North Africa", ["sudanese"]),
    "Tanzania": ("East Africa", ["tanzanian", "zanzibar", "zanzibari"]),
    "Togo": ("West Africa", ["togolese"]),
    "Tunisia": ("North Africa", ["tunisian"]),
    "Uganda": ("East Africa", ["ugandan"]),
    "Zambia": ("Southern Africa", ["zambian"]),
    "Zimbabwe": ("Southern Africa", ["zimbabwean"]),
}

REGIONS = ["West Africa", "East Africa", "North Africa", "Central Africa", "Southern Africa"]

_REGION_ALIASES = {
    "west african": "West Africa",
    "east african": "East Africa",
    "north african": "North Africa",
    "maghreb": "North Africa",
    "central african": "Central Africa",
    "southern african": "Southern Africa",
}


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower().replace("’", "'")).strip()


# Longest aliases first so "south sudanese" wins over "sudanese", "guinea bissau" over "guinea".
_ALIASES: list[tuple[str, str]] = sorted(
    [(_slug(c), c) for c in COUNTRIES]
    + [(_slug(a), c) for c, (_, aliases) in COUNTRIES.items() for a in aliases],
    key=lambda x: -len(x[0]),
)


def find_country(*texts: str | None) -> str | None:
    """Return the first African country mentioned in the given texts, if any."""
    for text in texts:
        if not text:
            continue
        hay = f" {_slug(text)} "
        for alias, country in _ALIASES:
            if f" {alias} " in hay:
                return country
    return None


def find_region(*texts: str | None) -> str | None:
    for text in texts:
        if not text:
            continue
        hay = f" {_slug(text)} "
        for alias, region in _REGION_ALIASES.items():
            if f" {alias} " in hay:
                return region
        for region in REGIONS:
            if f" {_slug(region)} " in hay:
                return region
    return None


def region_of(country: str | None) -> str | None:
    return COUNTRIES[country][0] if country in COUNTRIES else None


# Signature dishes -> country, for recipes whose source doesn't say where they're from.
DISHES: dict[str, str] = {
    "bobotie": "South Africa", "bunny chow": "South Africa", "sosatie": "South Africa", "chakalaka": "South Africa",
    "bredie": "South Africa", "koeksister": "South Africa", "malva": "South Africa", "melktert": "South Africa",
    "saka saka": "Congo", "moambe": "Congo", "liboke": "Congo", "fumbwa": "Congo", "pondu": "Congo",
    "kedjenou": "Côte d'Ivoire", "attieke": "Côte d'Ivoire", "alloco": "Côte d'Ivoire", "garba": "Côte d'Ivoire",
    "chipsi mayai": "Tanzania", "mchemsha": "Tanzania", "ndizi": "Tanzania",
    "kachumbari": "Kenya", "ugali": "Kenya", "sukuma wiki": "Kenya", "nyama choma": "Kenya", "githeri": "Kenya",
    "mukimo": "Kenya", "mandazi": "Kenya", "pilau": "Kenya",
    "peri peri": "Mozambique", "piri piri": "Mozambique", "matapa": "Mozambique",
    "injera": "Ethiopia", "doro wat": "Ethiopia", "wat": "Ethiopia", "wot": "Ethiopia", "tibs": "Ethiopia",
    "kitfo": "Ethiopia", "shiro": "Ethiopia", "misir": "Ethiopia", "gomen": "Ethiopia", "berbere": "Ethiopia",
    "tagine": "Morocco", "tajine": "Morocco", "harira": "Morocco", "bastila": "Morocco", "pastilla": "Morocco",
    "m qualli": "Morocco", "msemen": "Morocco", "rfissa": "Morocco", "zaalouk": "Morocco", "tanjia": "Morocco",
    "koshari": "Egypt", "kushari": "Egypt", "ful medames": "Egypt", "molokhia": "Egypt", "mulukhiyah": "Egypt",
    "basbousa": "Egypt", "fatta": "Egypt", "feteer": "Egypt", "taameya": "Egypt", "mahshi": "Egypt",
    "om ali": "Egypt", "roz bil laban": "Egypt",
    "chorba": "Algeria", "chakhchoukha": "Algeria", "rechta": "Algeria",
    "brik": "Tunisia", "lablabi": "Tunisia", "ojja": "Tunisia", "mechouia": "Tunisia",
    "bazeen": "Libya", "mbakbaka": "Libya",
    "thieboudienne": "Senegal", "ceebu jen": "Senegal", "yassa": "Senegal", "mafe": "Senegal", "maafe": "Senegal",
    "thiakry": "Senegal", "dibi": "Senegal",
    "banku": "Ghana", "kenkey": "Ghana", "waakye": "Ghana", "kelewele": "Ghana", "omo tuo": "Ghana",
    "omu tuo": "Ghana", "red red": "Ghana", "shito": "Ghana", "dokunu": "Ghana", "kontomire": "Ghana",
    "ndole": "Cameroon", "ndolé": "Cameroon", "eru": "Cameroon", "kwacoco": "Cameroon", "achu": "Cameroon",
    "koki": "Cameroon", "puff puff": "Nigeria", "egusi": "Nigeria", "efo riro": "Nigeria", "ofe": "Nigeria",
    "moi moi": "Nigeria", "moin moin": "Nigeria", "akara": "Nigeria", "suya": "Nigeria", "chin chin": "Nigeria",
    "amala": "Nigeria", "ewedu": "Nigeria", "ogbono": "Nigeria", "edikang": "Nigeria", "afang": "Nigeria",
    "banga": "Nigeria", "nkwobi": "Nigeria", "abacha": "Nigeria", "dodo": "Nigeria", "akamu": "Nigeria",
    "matoke": "Uganda", "rolex": "Uganda", "luwombo": "Uganda",
    "nshima": "Zambia", "ifisashi": "Zambia", "sadza": "Zimbabwe", "romazava": "Madagascar",
    "kanda": "Central African Republic",  # jollof deliberately left out: claimed by several countries
}
_DISH_KEYS = sorted(((_slug(k), v) for k, v in DISHES.items()), key=lambda x: -len(x[0]))


def dish_country(name: str | None) -> str | None:
    if not name:
        return None
    hay = f" {_slug(name)} "
    for key, country in _DISH_KEYS:
        if f" {key} " in hay:
            return country
    return None
