"""
Pattern library for extracting trait-value-unit tuples from scientific text.

This module provides regex-based pattern matching for common scientific writing
patterns where traits, values, and units are expressed.
"""
import re
from dataclasses import dataclass, field
from typing import List, Optional, Tuple


@dataclass
class TraitObservation:
    """Structured observation extracted from text."""
    trait: str
    trait_span: Tuple[int, int] = (0, 0)
    abbreviation: Optional[str] = None
    value: Optional[str] = None
    value_error: Optional[str] = None  # for ± values
    unit: Optional[str] = None
    method: Optional[str] = None
    location: Optional[str] = None
    confidence: str = "medium"
    pattern_name: str = ""
    source_text: str = ""


# Unit normalization map
UNIT_ALIASES = {
    "centimeters": "cm",
    "centimeter": "cm",
    "cms": "cm",
    "meters": "m",
    "meter": "m",
    "mm": "mm",
    "millimeters": "mm",
    "millimeter": "mm",
    "grams": "g",
    "gram": "g",
    "kilograms": "kg",
    "kilogram": "kg",
    "kilograms": "kg",
    "degrees": "°",
    "degree": "°",
    "celsius": "°C",
    "fahrenheit": "°F",
    "percent": "%",
    "percentage": "%",
    "parts per million": "ppm",
    "moles per liter": "mol/L",
    "grams per square meter": "g/m²",
    "grams per meter squared": "g/m²",
}

US_STATE_CODES = {
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA", "HI", "ID",
    "IL", "IN", "IA", "KS", "KY", "LA", "ME", "MD", "MA", "MI", "MN", "MS",
    "MO", "MT", "NE", "NV", "NH", "NJ", "NM", "NY", "NC", "ND", "OH", "OK",
    "OR", "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV",
    "WI", "WY", "DC",
}

LOCATION_UNIT_BLOCKLIST = {
    "USA", "US", "U.S", "U.S.A", "UNITED", "STATES",
    "CANADA", "CAN",
    "UK", "U.K", "UNITED", "KINGDOM",
    "AU", "AUS", "AUSTRALIA",
    "NZ", "NEW", "ZEALAND",
    "IE", "IRELAND",
    "DE", "GERMANY",
    "FR", "FRANCE",
    "ES", "SPAIN",
    "IT", "ITALY",
    "NL", "NETHERLANDS",
    "SE", "SWEDEN",
    "NO", "NORWAY",
    "FI", "FINLAND",
    "CH", "SWITZERLAND",
    "AT", "AUSTRIA",
    "BE", "BELGIUM",
    "DK", "DENMARK",
    "PT", "PORTUGAL",
    "BR", "BRAZIL",
    "MX", "MEXICO",
    "JP", "JAPAN",
    "CN", "CHINA",
    "IN", "INDIA",
    "KR", "KOREA",
    "RU", "RUSSIA",
    "ZA", "SOUTH", "AFRICA",
    "BC", "AB", "MB", "NB", "NL", "NS", "NT", "NU", "ON", "PE", "QC", "SK", "YT",
    "N", "S", "E", "W", "NE", "NW", "SE", "SW",
    "NORTH", "SOUTH", "EAST", "WEST",
}


# Common measurement methods
METHOD_VERBS = {
    "measured", "determined", "calculated", "estimated", "assessed",
    "quantified", "recorded", "obtained", "derived", "computed",
    "was measured", "were measured", "was determined", "were determined",
    "was calculated", "were calculated"
}


# Pattern 1: Parenthetical abbreviation
# "tree height (H; cm)" or "leaf area (LA, cm²)"
# Captures: trait, abbreviation, unit
PATTERN_PAREN_ABBREV = re.compile(
    r'([a-z][\w\s]{2,30}?)\s*'  # trait name
    r'\(\s*'
    r'([A-Z]{1,8})'  # abbreviation
    r'\s*[;,]\s*'
    r'([^)]{1,20})'  # unit
    r'\)',
    re.IGNORECASE
)


# Pattern 2: Value assignment
# "height = 15.2 cm" or "DBH averaged 12.3 ± 2.1 cm"
# Captures: trait, value, error (optional), unit
PATTERN_VALUE_ASSIGN = re.compile(
    r'([a-z][\w\s]{2,25}?)\s*'  # trait
    r'(?:=|was|were|averaged?|measured)\s*'
    r'(\d+\.?\d*)\s*'  # value
    r'(?:[±+\-/]+\s*(\d+\.?\d*))?\s*'  # optional error
    r'([a-zA-Z°²³%/·\-]+)',  # unit
    re.IGNORECASE
)


# Pattern 3: Range
# "height ranged from 5.2 to 8.1 m"
# Captures: trait, value (range), unit
PATTERN_RANGE = re.compile(
    r'([a-z][\w\s]{2,25}?)\s*'
    r'(?:ranged?\s+from|between)\s*'
    r'(\d+\.?\d*)\s*'
    r'(?:to|and|-)\s*'
    r'(\d+\.?\d*)\s*'
    r'([a-zA-Z°²³%]+)',
    re.IGNORECASE
)


# Pattern 4: Measurement at location
# "diameter at 10 cm from the ground"
# Captures: trait, value, unit, location
PATTERN_AT_LOCATION = re.compile(
    r'([a-z][\w\s]{2,20}?)\s+'
    r'at\s+'
    r'(\d+\.?\d*)\s*'
    r'([a-zA-Z]+)\s+'
    r'(?:from\s+)?'
    r'(the\s+)?([\w\s]+?)(?=,|\.|$)',
    re.IGNORECASE
)


# Pattern 5: Simple parenthetical unit (no abbreviation)
# "Height (cm)" or "Leaf Area (cm²)"
# Captures: trait, unit
PATTERN_SIMPLE_UNIT = re.compile(
    r'\b([A-Z][a-z]+(?:\s+[a-z]+)?)\s*'  # Capitalized trait
    r'\(\s*([^)]{1,15})\s*\)',  # unit in parens
)


# Pattern 6: Method description
# "Height was measured using a laser hypsometer"
# Captures: trait, method
PATTERN_METHOD = re.compile(
    r'\b([a-z][\w\s]{2,25}?)\s+'
    r'(?:was|were)\s+'
    r'(measured|determined|calculated|estimated|assessed|quantified)\s+'
    r'(?:using|via|with|by)\s+'
    r'([^.,;]{3,50})',
    re.IGNORECASE
)


# Pattern 7: Simple numeric with trait
# "15.2 cm" near a trait mention (for dependency parsing enhancement)
PATTERN_NUMERIC_UNIT = re.compile(
    r'(\d+\.?\d*)\s*'
    r'(±|\+\/-|\+\-)?\s*'
    r'(\d+\.?\d*)?\s*'
    r'(cm|m|mm|g|kg|°C|%|ppm|mol/L|g/m²)',
    re.IGNORECASE
)


def normalize_unit(unit: str) -> str:
    """Normalize unit string to standard form."""
    if not unit:
        return None
    unit_lower = unit.lower().strip()
    # Remove superscript modifiers
    unit_lower = unit_lower.replace('²', '^2').replace('³', '^3')
    return UNIT_ALIASES.get(unit_lower, unit)


def _is_location_false_positive(trait: str, abbreviation: str, unit: str) -> bool:
    """Heuristic filter for geographic address-like parentheticals."""
    if not unit:
        return False

    if abbreviation:
        abbrev_token = re.sub(r"[^A-Za-z]", "", abbreviation).upper()
        if abbrev_token in US_STATE_CODES or abbrev_token in LOCATION_UNIT_BLOCKLIST:
            return True

    unit_clean = unit.replace(".", " ")
    unit_tokens = [t for t in re.split(r"[^A-Za-z]+", unit_clean.upper()) if t]
    for token in unit_tokens:
        if token in US_STATE_CODES or token in LOCATION_UNIT_BLOCKLIST:
            return True
    return False


def extract_pattern_parenthetical(text: str, offset: int = 0) -> List[TraitObservation]:
    """Extract trait (ABBREV; unit) patterns."""
    observations = []
    for match in PATTERN_PAREN_ABBREV.finditer(text):
        if _is_location_false_positive(
            trait=match.group(1).strip(),
            abbreviation=match.group(2).strip(),
            unit=match.group(3).strip(),
        ):
            continue
        obs = TraitObservation(
            trait=match.group(1).strip(),
            trait_span=(match.start(1) + offset, match.end(1) + offset),
            abbreviation=match.group(2).strip(),
            unit=normalize_unit(match.group(3).strip()),
            confidence="high",
            pattern_name="parenthetical_abbrev",
            source_text=match.group(0)
        )
        observations.append(obs)
    return observations


def extract_pattern_value_assign(text: str, offset: int = 0) -> List[TraitObservation]:
    """Extract trait = value unit patterns."""
    observations = []
    for match in PATTERN_VALUE_ASSIGN.finditer(text):
        obs = TraitObservation(
            trait=match.group(1).strip(),
            trait_span=(match.start(1) + offset, match.end(1) + offset),
            value=match.group(2).strip(),
            value_error=match.group(3).strip() if match.group(3) else None,
            unit=normalize_unit(match.group(4).strip()),
            confidence="high",
            pattern_name="value_assignment",
            source_text=match.group(0)
        )
        observations.append(obs)
    return observations


def extract_pattern_range(text: str, offset: int = 0) -> List[TraitObservation]:
    """Extract trait ranged from X to Y unit patterns."""
    observations = []
    for match in PATTERN_RANGE.finditer(text):
        obs = TraitObservation(
            trait=match.group(1).strip(),
            trait_span=(match.start(1) + offset, match.end(1) + offset),
            value=f"{match.group(2).strip()}-{match.group(3).strip()}",  # range as string
            unit=normalize_unit(match.group(4).strip()),
            confidence="high",
            pattern_name="range",
            source_text=match.group(0)
        )
        observations.append(obs)
    return observations


def extract_pattern_method(text: str, offset: int = 0) -> List[TraitObservation]:
    """Extract trait was measured using METHOD patterns."""
    observations = []
    for match in PATTERN_METHOD.finditer(text):
        obs = TraitObservation(
            trait=match.group(1).strip(),
            trait_span=(match.start(1) + offset, match.end(1) + offset),
            method=match.group(3).strip(),
            confidence="medium",
            pattern_name="method_description",
            source_text=match.group(0)
        )
        observations.append(obs)
    return observations


def extract_pattern_at_location(text: str, offset: int = 0) -> List[TraitObservation]:
    """Extract trait at X unit from location patterns."""
    observations = []
    for match in PATTERN_AT_LOCATION.finditer(text):
        obs = TraitObservation(
            trait=match.group(1).strip(),
            trait_span=(match.start(1) + offset, match.end(1) + offset),
            value=match.group(2).strip(),
            unit=normalize_unit(match.group(3).strip()),
            location=match.group(5).strip() if match.group(5) else None,
            confidence="medium",
            pattern_name="at_location",
            source_text=match.group(0)
        )
        observations.append(obs)
    return observations


def extract_pattern_simple_unit(text: str, offset: int = 0) -> List[TraitObservation]:
    """Extract trait (unit) patterns without abbreviation."""
    observations = []
    for match in PATTERN_SIMPLE_UNIT.finditer(text):
        if _is_location_false_positive(
            trait=match.group(1).strip(),
            abbreviation=None,
            unit=match.group(2).strip(),
        ):
            continue
        unit = normalize_unit(match.group(2).strip())
        if unit:  # Only include if it looks like a unit
            obs = TraitObservation(
                trait=match.group(1).strip(),
                trait_span=(match.start(1) + offset, match.end(1) + offset),
                unit=unit,
                confidence="low",  # Lower confidence - could be anything in parens
                pattern_name="simple_unit",
                source_text=match.group(0)
            )
            observations.append(obs)
    return observations


def extract_all_patterns(text: str, offset: int = 0) -> List[TraitObservation]:
    """Run all pattern extractors on text."""
    all_obs = []
    all_obs.extend(extract_pattern_parenthetical(text, offset))
    all_obs.extend(extract_pattern_value_assign(text, offset))
    all_obs.extend(extract_pattern_range(text, offset))
    all_obs.extend(extract_pattern_method(text, offset))
    all_obs.extend(extract_pattern_at_location(text, offset))
    all_obs.extend(extract_pattern_simple_unit(text, offset))
    return all_obs


# Standalone execution for testing
if __name__ == "__main__":
    test_sentences = [
        "tree height (H; cm)",
        "mean annual temperature (MAT; °C)",
        "DBH averaged 12.3 ± 2.1 cm",
        "height = 15.2 cm",
        "height ranged from 5.2 to 8.1 m",
        "diameter at 10 cm from the ground",
        "Height was measured using a laser hypsometer",
        "leaf area (LA)",
        "GreenWood Resources (Portland, OR, USA)",
        "Boise Cascade (BC, Canada)",
        "University of British Columbia (UBC; Canada)",
    ]

    print("Testing pattern extraction:")
    print("=" * 60)
    for sent in test_sentences:
        results = extract_all_patterns(sent)
        print(f"\nInput: {sent}")
        for r in results:
            print(f"  → {r.pattern_name}: trait={r.trait}, value={r.value}, unit={r.unit}, abbrev={r.abbreviation}")
