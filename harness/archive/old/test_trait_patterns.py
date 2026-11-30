import pytest

from trait_patterns import (
    extract_pattern_parenthetical,
    extract_pattern_value_assign,
    extract_pattern_range,
    extract_pattern_at_location,
    extract_pattern_method,
    extract_pattern_simple_unit,
)


@pytest.mark.parametrize(
    "text, expected",
    [
        (
            "tree height (H; cm)",
            {
                "trait": "tree height",
                "abbreviation": "H",
                "unit": "cm",
                "pattern_name": "parenthetical_abbrev",
            },
        ),
        (
            "mean annual temperature (MAT; °C)",
            {
                "trait": "mean annual temperature",
                "abbreviation": "MAT",
                "unit": "°C",
                "pattern_name": "parenthetical_abbrev",
            },
        ),
    ],
)
def test_parenthetical_abbrev_positive(text, expected):
    results = extract_pattern_parenthetical(text)
    assert len(results) == 1
    obs = results[0]
    assert obs.trait == expected["trait"]
    assert obs.abbreviation == expected["abbreviation"]
    assert obs.unit == expected["unit"]
    assert obs.pattern_name == expected["pattern_name"]
    assert obs.source_text in text


@pytest.mark.parametrize(
    "text",
    [
        "GreenWood Resources (Portland, OR, USA)",
        "Boise Cascade (BC, Canada)",
        "University of British Columbia (UBC; Canada)",
    ],
)
def test_parenthetical_abbrev_negative_location_false_positive(text):
    assert extract_pattern_parenthetical(text) == []


@pytest.mark.parametrize(
    "text, expected",
    [
        (
            "height = 15.2 cm",
            {
                "trait": "height",
                "value": "15.2",
                "value_error": None,
                "unit": "cm",
                "pattern_name": "value_assignment",
            },
        ),
        (
            "DBH averaged 12.3 ± 2.1 cm",
            {
                "trait": "DBH",
                "value": "12.3",
                "value_error": "2.1",
                "unit": "cm",
                "pattern_name": "value_assignment",
            },
        ),
    ],
)
def test_value_assign_positive(text, expected):
    results = extract_pattern_value_assign(text)
    assert len(results) == 1
    obs = results[0]
    assert obs.trait == expected["trait"]
    assert obs.value == expected["value"]
    assert obs.value_error == expected["value_error"]
    assert obs.unit == expected["unit"]
    assert obs.pattern_name == expected["pattern_name"]


@pytest.mark.parametrize(
    "text",
    [
        "height is about 15.2 cm",
        "height = fifteen cm",
    ],
)
def test_value_assign_negative(text):
    assert extract_pattern_value_assign(text) == []


@pytest.mark.parametrize(
    "text, expected",
    [
        (
            "height ranged from 5.2 to 8.1 m",
            {
                "trait": "height",
                "value": "5.2-8.1",
                "unit": "m",
                "pattern_name": "range",
            },
        ),
        (
            "leaf area between 1.0 and 2.5 cm²",
            {
                "trait": "leaf area",
                "value": "1.0-2.5",
                "unit": "cm²",
                "pattern_name": "range",
            },
        ),
    ],
)
def test_range_positive(text, expected):
    results = extract_pattern_range(text)
    assert len(results) == 1
    obs = results[0]
    assert obs.trait == expected["trait"]
    assert obs.value == expected["value"]
    assert obs.unit == expected["unit"]
    assert obs.pattern_name == expected["pattern_name"]


@pytest.mark.parametrize(
    "text",
    [
        "height ranged from five to eight meters",
        "height between 5 and 8",
    ],
)
def test_range_negative(text):
    assert extract_pattern_range(text) == []


@pytest.mark.parametrize(
    "text, expected",
    [
        (
            "diameter at 10 cm from the ground",
            {
                "trait": "diameter",
                "value": "10",
                "unit": "cm",
                "location": "ground",
                "pattern_name": "at_location",
            },
        ),
        (
            "crown height at 1.3 m breast height",
            {
                "trait": "crown height",
                "value": "1.3",
                "unit": "m",
                "location": "breast height",
                "pattern_name": "at_location",
            },
        ),
    ],
)
def test_at_location_positive(text, expected):
    results = extract_pattern_at_location(text)
    assert len(results) == 1
    obs = results[0]
    assert obs.trait == expected["trait"]
    assert obs.value == expected["value"]
    assert obs.unit == expected["unit"]
    assert obs.location == expected["location"]
    assert obs.pattern_name == expected["pattern_name"]


@pytest.mark.parametrize(
    "text",
    [
        "diameter in 10 cm from the ground",
        "diameter at ten cm from the ground",
    ],
)
def test_at_location_negative(text):
    assert extract_pattern_at_location(text) == []


@pytest.mark.parametrize(
    "text, expected",
    [
        (
            "Height was measured using a laser hypsometer",
            {
                "trait": "Height",
                "method": "a laser hypsometer",
                "pattern_name": "method_description",
            },
        ),
        (
            "leaf area was determined via planimeter",
            {
                "trait": "leaf area",
                "method": "planimeter",
                "pattern_name": "method_description",
            },
        ),
    ],
)
def test_method_positive(text, expected):
    results = extract_pattern_method(text)
    assert len(results) == 1
    obs = results[0]
    assert obs.trait == expected["trait"]
    assert obs.method == expected["method"]
    assert obs.pattern_name == expected["pattern_name"]


@pytest.mark.parametrize(
    "text",
    [
        "Height was estimated.",
        "Height measured using a laser hypsometer",
    ],
)
def test_method_negative(text):
    assert extract_pattern_method(text) == []


@pytest.mark.parametrize(
    "text, expected",
    [
        (
            "Height (cm)",
            {
                "trait": "Height",
                "unit": "cm",
                "pattern_name": "simple_unit",
            },
        ),
        (
            "Leaf area (cm²)",
            {
                "trait": "Leaf area",
                "unit": "cm²",
                "pattern_name": "simple_unit",
            },
        ),
    ],
)
def test_simple_unit_positive(text, expected):
    results = extract_pattern_simple_unit(text)
    assert len(results) == 1
    obs = results[0]
    assert obs.trait == expected["trait"]
    assert obs.unit == expected["unit"]
    assert obs.pattern_name == expected["pattern_name"]


@pytest.mark.parametrize(
    "text",
    [
        "GreenWood Resources (Portland, OR, USA)",
        "Boise Cascade (BC, Canada)",
        "University of British Columbia (UBC; Canada)",
    ],
)
def test_simple_unit_negative_location_false_positive(text):
    assert extract_pattern_simple_unit(text) == []
