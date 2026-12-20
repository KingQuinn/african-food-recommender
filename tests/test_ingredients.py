import pytest

from app.ingredients import canonical, match, parse_line


@pytest.mark.parametrize("line, expected", [
    ("1 1/2 pounds boneless chicken thighs, cut into chunks", "chicken thigh"),
    ("2 1/2 pounds (1.13 Kg) skin-on, bone-in chicken thighs", "chicken thigh"),
    ("½ cup red palm oil", "palm oil"),
    ("3 cooking spoons palm oil", "palm oil"),
    ("1 habanero pepper, whole (optional)", "scotch bonnet"),
    ("2 Maggi cubes", "seasoning cube"),
    ("Kosher or sea salt", "salt"),
    ("Salt and pepper to taste", "salt"),
    ("1 cup egusi (ground melon seeds)", "egusi"),
    ("2 wraps ponmo", "offal"),
    ("1 medium plantain, ripe", "plantain"),
    ("1 1/2 tablespoons (22g) Nigerian/Caribbean-style curry powder", "curry powder"),
    ("For the sauce:", None),
])
def test_parse_line(line, expected):
    assert parse_line(line) == expected


@pytest.mark.parametrize("typed, expected", [
    ("Tomatoes", "tomato"), ("scotch bonnets", "scotch bonnet"), ("okro", "okra"),
    ("cowpeas", "black-eyed pea"), ("beans", "bean"), ("stock fish", "dried fish"), ("garri", "garri"),
])
def test_canonical(typed, expected):
    assert canonical(typed) == expected


def test_match_hierarchy():
    assert match("chicken", "chicken thigh") == 1.0        # generic covers specific
    assert match("chicken thigh", "chicken") == 1.0        # specific satisfies generic
    assert match("chicken breast", "chicken thigh") == 0.6  # a swap
    assert match("beef", "meat") == 1.0                    # "meat of choice"
    assert match("rice", "licorice") == 0.0                # no substring accidents
    assert match("oil", "boiled egg") == 0.0


@pytest.mark.parametrize("line", ["4 cloves of garlic, minced", "3 cloves garlic", "2 garlic cloves", "1 clove garlic"])
def test_garlic_cloves_are_garlic(line):
    assert parse_line(line) == "garlic"


def test_spice_cloves_still_work():
    assert parse_line("4 whole cloves") == "clove"
