#!/usr/bin/env python3
"""ner.py — Full NER + relation extraction pipeline.

Merges:
  - trait_patterns.py  (pattern library for trait-value-unit extraction)
  - stage3_depparse.py (dependency parsing for trait→value→unit linking)
  - stage3_ner.py      (EntityRuler + PhraseMatcher + vector similarity)

Reads:  *_ingest.json, *_llm_study.json, optional *_llm_file_enrichment.json
Writes: *_ner_text.txt, *_ner_entities.json, *_ner_phrases.json,
        *_ner_phrases_summary.txt, *_ner_phrases_debug.json,
        *_ner_vectors.json, *_ner_vectors_summary.txt,
        *_ner_depparse_ents.json, *_ner_relations.json
"""

# ===========================================================================
# Part 1: trait_patterns — pattern library for trait-value-unit extraction
# ===========================================================================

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


# ===========================================================================
# Part 2: depparse — dependency parsing for trait→value→unit linking
# ===========================================================================

import argparse
import csv
import json
import sys
from datetime import datetime
from pathlib import Path
import spacy
from spacy.matcher import PhraseMatcher
from spacy.tokens import Span
from spacy.util import filter_spans


def load_skeleton(skel_path: Path):
    data = json.loads(skel_path.read_text(encoding="utf-8"))
    return data


def build_entity_ruler(nlp, skeleton: dict):
    """Build EntityRuler from observed_variables in skeleton."""
    ruler = nlp.add_pipe("entity_ruler")
    patterns = []

    observed = skeleton.get("observed_variables", [])
    for ov in observed:
        label = ov.get("source_label") or "TRAIT"
        base_names = set()

        var_name = str(ov.get("variableName") or "").strip()
        trait_name = str(ov.get("traitName") or "").strip()

        if var_name:
            base_names.add(var_name)
        if trait_name:
            base_names.add(trait_name)

        for alias in ov.get("aliases", []):
            a = str(alias).strip()
            if a:
                base_names.add(a)

        for txt in base_names:
            patterns.append({"label": label, "pattern": txt})

    print(f"[ent] Built {len(patterns)} patterns for EntityRuler")

    if patterns:
        ruler.add_patterns(patterns)

    return nlp


def get_sentence_index(sentences, span_start, span_end):
    """Find which sentence contains the given span."""
    for i, s in enumerate(sentences):
        if span_start >= s.start_char and span_end <= s.end_char:
            return i
    return None


def link_trait_to_values_dep(doc, trait_ent):
    """
    Use dependency parsing to find values/units related to a trait entity.

    Traversal strategy:
    1. Find numeric modifiers (nummod) of the trait or its head
    2. Find prepositional phrases (prep→pobj) attached to trait
    3. Find conjuncts that may share the same measurement context
    """
    linked = {
        "trait": trait_ent.text,
        "trait_label": trait_ent.label_,
        "values": [],
        "units": [],
        "methods": [],
    }

    if not trait_ent.root:
        return linked

    trait_root = trait_ent.root

    # Strategy 1: Direct numeric modifiers
    for child in trait_root.children:
        if child.dep_ == "nummod" or child.like_num:
            linked["values"].append({
                "text": child.text,
                "dep": child.dep_,
                "head": child.head.text
            })
            # Check for unit after number
            for subchild in child.rights:
                if subchild.pos_ == "NOUN" and len(subchild.text) <= 8:
                    linked["units"].append(subchild.text)

    # Strategy 2: Prepositional phrases (e.g., "height in cm", "diameter at 10 cm")
    for child in trait_root.children:
        if child.dep_ == "prep":
            for pobj in child.children:
                if pobj.dep_ == "pobj":
                    if pobj.like_num:
                        linked["values"].append({
                            "text": pobj.text,
                            "dep": "prep_pobj",
                            "prep": child.text,
                        })
                    # Check for unit after the number
                    for subchild in pobj.rights:
                        if subchild.is_alpha and len(subchild.text) <= 6:
                            linked["units"].append(subchild.text)

    # Strategy 3: Find passive verb + agent (for methods)
    # "height was measured using X"
    if trait_root.dep_ in ("nsubjpass", "nsubj"):
        verb = trait_root.head
        for child in verb.children:
            if child.dep_ == "agent" or child.text in ("using", "with", "via", "by"):
                for pobj in child.subtree:
                    if pobj.dep_ == "pobj":
                        linked["methods"].append(pobj.text)

    # Strategy 4: Look for amod (adjectival modifier) units nearby
    for child in trait_root.children:
        if child.dep_ == "amod":
            if child.text.lower() in ("cm", "m", "mm", "g", "kg", "°c", "°f", "%"):
                linked["units"].append(child.text)

    return linked


def extract_number_units_enhanced(sent):
    """
    Enhanced number+unit extraction using dependency parsing.

    Handles:
    - "15.2 cm"
    - "15.2 ± 2.1 cm"
    - "15.2 cm²"
    - "15-20 cm"
    """
    results = []
    tokens = list(sent)

    i = 0
    while i < len(tokens):
        tok = tokens[i]

        # Check if token is numeric
        is_num = tok.like_num or (tok.text.replace('.', '').replace('-', '').isdigit())

        if is_num:
            num_text = tok.text
            unit = None
            error = None

            j = i + 1

            # Check for ± error term
            if j < len(tokens) and tokens[j].text in ('±', '+/-', '+-'):
                j += 1
                if j < len(tokens) and (tokens[j].like_num or tokens[j].text.replace('.', '').isdigit()):
                    error = tokens[j].text
                    j += 1

            # Check for unit
            if j < len(tokens):
                next_tok = tokens[j]
                # Unit heuristics: short, alphabetic or contains unit symbols
                if (next_tok.is_alpha and len(next_tok.text) <= 8) or \
                   any(c in next_tok.text for c in '°²³%'):
                    unit = next_tok.text
                    j += 1

                    # Check for squared/cubed
                    if j < len(tokens) and tokens[j].text in ('²', '2', 'squared', 'cubed'):
                        unit += '²'
                        j += 1

            results.append({
                "value": num_text,
                "error": error,
                "unit": normalize_unit(unit),
                "start_char": tok.idx,
                "end_char": tokens[j-1].idx + len(tokens[j-1].text) if unit else tok.idx + len(tok.text),
            })

            i = j
        else:
            i += 1

    return results


def process_sentence_dependencies(doc, sent, trait_ents, pattern_obs: List[TraitObservation]):
    """
    Process a sentence to extract structured observations.

    Combines:
    1. Pattern-based extractions (high confidence)
    2. Dependency parsing linking
    """
    observations = []

    # First, add pattern-based observations (they have high confidence)
    pattern_by_trait = {}
    for pob in pattern_obs:
        key = pob.trait.lower().strip()
        if key not in pattern_by_trait:
            pattern_by_trait[key] = []
        pattern_by_trait[key].append(pob)

    # For each entity from NER, try to link to values via dependency parsing
    for ent in trait_ents:
        if ent.sent != sent:
            continue

        linked = link_trait_to_values_dep(doc, ent)

        # Check if we already have a pattern-based observation for this trait
        ent_key = ent.text.lower().strip()
        if ent_key in pattern_by_trait:
            # Use pattern-based observations, enhance with dependency info
            for pob in pattern_by_trait[ent_key]:
                obs = {
                    "trait": pob.trait,
                    "trait_label": ent.label_,
                    "abbreviation": pob.abbreviation,
                    "value": pob.value,
                    "value_error": pob.value_error,
                    "unit": pob.unit or (linked["units"][0] if linked["units"] else None),
                    "method": pob.method or (linked["methods"][0] if linked["methods"] else None),
                    "location": pob.location,
                    "confidence": pob.confidence,
                    "pattern_name": pob.pattern_name,
                    "source_text": pob.source_text,
                }
                observations.append(obs)
        else:
            # Use dependency-based linking
            if linked["values"] or linked["units"]:
                obs = {
                    "trait": linked["trait"],
                    "trait_label": linked["trait_label"],
                    "abbreviation": None,
                    "value": linked["values"][0]["text"] if linked["values"] else None,
                    "value_error": None,
                    "unit": linked["units"][0] if linked["units"] else None,
                    "method": linked["methods"][0] if linked["methods"] else None,
                    "location": None,
                    "confidence": "medium",
                    "pattern_name": "dependency_parsing",
                    "source_text": ent.text,
                }
                observations.append(obs)

    return observations


# spaCy's dependency parser transiently allocates memory ~proportional to the
# token count of a SINGLE doc. Profiling (scripts/profile_ner_mem*.py) showed an
# 800k-char chunk (~260k tokens) peaks ~3-5 GB during nlp(); a 200k-char chunk peaks
# ~1.5 GB. (vector_similarity / the EntityRuler / the old Doc.from_docs concat are NOT
# the hog — the per-chunk parse is.) So the cap that actually bounds peak memory is
# well below spaCy's 1M-char max_length. 200k keeps a typical paper single-chunk while
# capping the parse transient; huge (35M) inputs stay bounded since chunks are freed.
NER_CHUNK_SIZE = 200_000

# Defense-in-depth: if the TOTAL assembled NER text still exceeds this limit after
# the primary analytical-row field strip (F7), truncate hard and warn.  This is NOT
# a current-crash fix — iter_nlp_chunks already streams 200 k-char chunks that keep
# peak spaCy memory bounded; this cap is an upstream guard against future regressions.
NER_MAX_INPUT_CHARS = 5_000_000

# Max file-enrichment terms per NER label. run_vector_similarity is a
# spans x terms cross-product with no result cap, so the TERM COUNT — not the
# input size — is what blows the vector stage up. NER_MAX_INPUT_CHARS above caps
# the text and does not help here. Observed harvests:
#   knoch_2024      51,272  -> NER never completed (rc=1 in both cc and codex runs)
#   le_floch_2026   10,221  -> vector stage killed, ~10.5 GB RSS
#   guerra-2019        447  -> 117,090 candidates / 46 MB ner_vectors.json
#   mckown-2013        368  -> healthy
#   guerra-2019 FINAL   70  ->    376 candidates / 151 KB
# 2000 sits ~4x above the largest healthy study and ~25x below the worst case.
# Exceeding it is announced as a WARNING — the truncation is lossy and a capped
# run must not be mistaken for a complete one.
NER_MAX_TERMS_PER_LABEL = 2_000


def iter_nlp_chunks(nlp_obj, text: str, chunk_size: int = NER_CHUNK_SIZE):
    """Stream text through nlp ONE chunk-Doc at a time (bounded memory).

    Replaces the old _chunked_nlp(), which built every chunk Doc into a list and
    concatenated them via Doc.from_docs() — so peak memory scaled with TOTAL text
    (the combined Doc holds all tokens at once), OOMing on 35M-char codex inputs.
    This yields (doc, char_offset, token_offset) per chunk; the previous Doc is
    freed as the generator advances, so peak memory stays at ~one chunk. Callers
    extract plain results per chunk and shift positions to global via
    _shift_offsets().

    spaCy's default max_length is 1,000,000 chars, so chunk_size must stay under it.
    Splits at a newline within the last 10k of each chunk when possible. Cross-chunk
    dependency relations are lost (acceptable — chunked tail is tabular supplement
    dumps, not narrative prose).
    """
    if len(text) <= chunk_size:
        yield nlp_obj(text), 0, 0
        return

    n_chunks = (len(text) + chunk_size - 1) // chunk_size
    print(f"[ner] streaming nlp: text is {len(text):,} chars > {chunk_size:,} cap; ~{n_chunks} chunks (bounded memory)")

    pos = 0
    token_offset = 0
    while pos < len(text):
        end = min(pos + chunk_size, len(text))
        # Prefer breaking at a newline within the last 10k of the chunk.
        if end < len(text):
            backstop = text.rfind("\n", max(pos, end - 10_000), end)
            if backstop > pos:
                end = backstop + 1
        doc = nlp_obj(text[pos:end])
        yield doc, pos, token_offset
        token_offset += len(doc)
        pos = end


def _shift_offsets(items, char_off: int, token_off: int):
    """Shift chunk-relative char/token positions to global, in place. No-op at (0, 0)."""
    if char_off == 0 and token_off == 0:
        return items
    for it in items:
        if it.get("start_char") is not None:
            it["start_char"] += char_off
        if it.get("end_char") is not None:
            it["end_char"] += char_off
        if it.get("start_token") is not None:
            it["start_token"] += token_off
        if it.get("end_token") is not None:
            it["end_token"] += token_off
    return items


def _phrasematch_doc(matcher, nlp, doc):
    """Run a prebuilt PhraseMatcher over a single doc.

    Returns (matches, label_counts) with chunk-relative offsets; the caller shifts
    them to global via _shift_offsets(). Extracted from run_phrasematcher_on_text so
    the streaming main path can match each chunk Doc without a combined Doc.
    """
    matches = []
    label_counts: dict[str, int] = {}
    for match_id, start, end in matcher(doc):
        label = nlp.vocab.strings[match_id]
        span = doc[start:end]
        ont_info = ONTOLOGY_ID_LOOKUP.get(span.text.lower(), {})
        matches.append({
            "text": span.text,
            "label": label,
            "start_token": start,
            "end_token": end,
            "start_char": span.start_char,
            "end_char": span.end_char,
            "ontology_id": ont_info.get("id"),
            "ont_source": ont_info.get("source"),
        })
        label_counts[label] = label_counts.get(label, 0) + 1
    return matches, label_counts


def process_document_depparse(base_nlp, base: str, input_dir: Path):
    """Process a single document through dependency parsing (Stage 3.3 equivalent)."""
    text_path = input_dir / f"{base}_ner_text.txt"
    skel_path = input_dir / f"{base}_skeleton.json"

    if not text_path.exists():
        print(f"[doc] Missing text file {text_path}, skipping")
        return
    if not skel_path.exists():
        print(f"[doc] Missing skeleton file {skel_path}, skipping")
        return

    print(f"[doc] Processing {base}")

    skeleton = load_skeleton(skel_path)

    # Add a fresh EntityRuler for this document's skeleton terms.
    # We use base_nlp directly (loaded without "ner") to avoid StringStore
    # mismatches that arise from copying components into a blank pipeline.
    if "entity_ruler" in base_nlp.pipe_names:
        base_nlp.remove_pipe("entity_ruler")
    build_entity_ruler(base_nlp, skeleton)

    # Load text and stream one chunk Doc at a time (bounded memory on huge inputs).
    paper_text = text_path.read_text(encoding="utf-8")
    ents_out = []
    relations = []
    sent_base = 0
    for doc, char_off, tok_off in iter_nlp_chunks(base_nlp, paper_text):
        sentences = list(doc.sents)

        # Entities for this chunk; sentence_index made global via sent_base, char via char_off.
        chunk_ents = []
        for ent in doc.ents:
            local_idx = get_sentence_index(sentences, ent.start_char, ent.end_char)
            chunk_ents.append({
                "text": ent.text,
                "label": ent.label_,
                "start_char": ent.start_char,
                "end_char": ent.end_char,
                "sentence_index": (local_idx + sent_base) if isinstance(local_idx, int) and local_idx >= 0 else local_idx,
            })
        _shift_offsets(chunk_ents, char_off, 0)
        ents_out.extend(chunk_ents)

        # Per-sentence relations + observations for this chunk.
        for i, sent in enumerate(sentences):
            global_i = sent_base + i
            sent_ents = [e for e in chunk_ents if e["sentence_index"] == global_i]
            traits = [e for e in sent_ents if e["label"] == "TRAIT"]
            env_vars = [e for e in sent_ents if e["label"] == "ENV_VARIABLE"]

            # Enhanced number extraction
            nums = extract_number_units_enhanced(sent)

            # Pattern-based extraction for this sentence
            pattern_obs = extract_all_patterns(sent.text)

            # Get observations via dependency parsing + pattern matching
            observations = process_sentence_dependencies(doc, sent, doc.ents, pattern_obs)

            # Also include pure pattern observations that didn't match entities
            for pob in pattern_obs:
                pob_trait_lower = pob.trait.lower().strip()
                found_in_ents = any(e["text"].lower().strip() == pob_trait_lower for e in sent_ents)
                if not found_in_ents and pob.confidence == "high":
                    observations.append({
                        "trait": pob.trait,
                        "trait_label": "TRAIT",
                        "abbreviation": pob.abbreviation,
                        "value": pob.value,
                        "value_error": pob.value_error,
                        "unit": pob.unit,
                        "method": pob.method,
                        "location": pob.location,
                        "confidence": pob.confidence,
                        "pattern_name": pob.pattern_name,
                        "source_text": pob.source_text,
                    })

            if not traits and not env_vars and not nums and not observations:
                continue

            relation_entry = {
                "sentence_index": global_i,
                "sentence_text": sent.text,
                "traits": traits,
                "env_variables": env_vars,
                "numbers": nums,
            }
            if observations:
                relation_entry["observations"] = observations
            relations.append(relation_entry)

        sent_base += len(sentences)

    # Write entities
    ents_path = input_dir / f"{base}_ner_depparse_ents.json"
    ents_path.write_text(json.dumps(ents_out, indent=2), encoding="utf-8")
    print(f"[doc] Wrote {len(ents_out)} entities to {ents_path}")

    # Write relations
    rel_path = input_dir / f"{base}_ner_relations.json"
    rel_path.write_text(json.dumps(relations, indent=2), encoding="utf-8")
    obs_count = sum(1 for r in relations if r.get("observations"))
    print(f"[doc] Wrote {len(relations)} sentence groups, {obs_count} with observations to {rel_path}")


# ===========================================================================
# Part 3: stage3_ner — EntityRuler + PhraseMatcher + vector similarity
# ===========================================================================

class TeeLogger:
    """Write output to both stdout and a log file."""
    def __init__(self, log_path: Path):
        self.terminal = sys.stdout
        self.log_file = open(log_path, "w", encoding="utf-8")
        self.log_file.write(f"=== NER Log - {datetime.now().isoformat()} ===\n\n")

    def write(self, message):
        self.terminal.write(message)
        self.log_file.write(message)

    def flush(self):
        self.terminal.flush()
        self.log_file.flush()

    def close(self):
        self.log_file.close()


SECTIONS_LIST = [
    "Title",
    "Abstract",
    "Summary",
    "Introduction",
    "Background",
    "Materials and Methods",
    "Methods",
    "Experimental Procedures",
    "Study Design",
    "Results",
    "Findings",
    "Observations",
    "Data Analysis",
    "Experimental Results",
    "Discussion",
    "Analysis and Discussion",
    "Results and Discussion",
    "Conclusion",
    "Conclusions",
    "Acknowledgements",
    "References",
    "Supporting Information",
    "FullText",
]
ALIASES = {
    "Materials & Methods": "Materials and Methods",
    "Experimental Methods": "Materials and Methods",
    "M&M": "Materials and Methods",
    "Methods and Materials": "Materials and Methods",
    "Intro": "Introduction",
    "Background Information": "Background",
    "Results and Discussion": "Discussion",
    "Concluding Remarks": "Conclusions",
}
BIOSAMPLE_SECTIONS = [
    "Materials and Methods",
    "Methods",
    "Study Design",
    "Experimental Procedures",
    "Results",
    "Discussion",
    "Findings",
    "Observations",
    "Data Analysis",
    "Experimental Results",
    "Supporting Information",
]


def normalize_section_name(name: str) -> str:
    name_clean = name.strip()
    return ALIASES.get(name_clean, name_clean)


def get_sections_dict(stage1_data: dict) -> dict:
    if "section_text_plain" in stage1_data and isinstance(stage1_data["section_text_plain"], dict):
        return stage1_data["section_text_plain"]
    if "section_text_markdown" in stage1_data and isinstance(stage1_data["section_text_markdown"], dict):
        return stage1_data["section_text_markdown"]
    if "section_text" in stage1_data and isinstance(stage1_data["section_text"], dict):
        return stage1_data["section_text"]
    if "sections" in stage1_data and isinstance(stage1_data["sections"], dict):
        return stage1_data["sections"]
    return stage1_data


def extract_relevant_text(stage1_data: dict) -> str:
    sections = get_sections_dict(stage1_data)
    parts = []
    print(f"[stage1] Available sections: {list(sections.keys())}")
    named_sections_present = any(
        isinstance(text, str) and text.strip() and normalize_section_name(name) != "FullText"
        for name, text in sections.items()
    )
    for raw_name, text in sections.items():
        if not isinstance(text, str):
            continue
        norm = normalize_section_name(raw_name)
        if norm == "FullText" and named_sections_present:
            print("[stage1] Skipping section: FullText (named sections already selected)")
            continue
        if (norm in BIOSAMPLE_SECTIONS or (norm == "FullText" and not named_sections_present)) and text.strip():
            print(f"[stage1] Including section: {norm}")
            parts.append(f"=== {norm} ===")
            parts.append(text.strip())
        else:
            print(f"[stage1] Skipping section: {norm}")
    return "\n\n".join(parts)


def _normalize_term_key(label: str) -> str:
    if not label:
        return ""
    text = str(label).strip().lower()
    if not text:
        return ""
    text = re.sub(r"\s*\([^)]*\)\s*$", "", text).strip()
    if not text:
        return ""
    parts = text.split()
    if parts:
        last = parts[-1]
        if last.endswith("ies") and len(last) > 4:
            last = f"{last[:-3]}y"
        elif last.endswith("s") and len(last) > 3 and not last.endswith(("ss", "us", "is")):
            last = last[:-1]
        parts[-1] = last
    text = " ".join(p for p in parts if p)
    return text


def load_ontology_csv(path: Path):
    """Load ontology CSV and return dict mapping term -> {id, definition, ...}.

    Supports two formats:
    1. Simple format: Value,ID,Definition[,Synonyms]
    2. Expanded format: Label,ID,PreferredLabel,Scope (includes synonyms as separate rows)
    """
    terms = {}
    if not path or not path.exists():
        print(f"[onto] Ontology file missing or not provided: {path}")
        return terms
    print(f"[onto] Loading ontology from {path}")
    with path.open("r", encoding="utf-8") as f:
        reader = csv.reader(f)
        header = None
        format_type = None  # "simple" or "expanded"
        col_idx = {}
        for row in reader:
            if not row:
                continue
            if header is None:
                lowered = [c.lower().strip() for c in row]
                # Detect format by header columns
                if "label" in lowered and "preferredlabel" in lowered:
                    # Expanded format: Label,ID,PreferredLabel,Scope
                    format_type = "expanded"
                    header = lowered
                    col_idx["label"] = lowered.index("label")
                    col_idx["id"] = lowered.index("id") if "id" in lowered else None
                    col_idx["preferred"] = lowered.index("preferredlabel")
                    col_idx["scope"] = lowered.index("scope") if "scope" in lowered else None
                    print(f"[onto] Detected EXPANDED format: {row}")
                elif "value" in lowered:
                    # Simple format: Value,ID,Definition[,Synonyms]
                    format_type = "simple"
                    header = lowered
                    col_idx["value"] = lowered.index("value")
                    col_idx["id"] = lowered.index("id") if "id" in lowered else None
                    col_idx["definition"] = lowered.index("definition") if "definition" in lowered else None
                    col_idx["synonyms"] = lowered.index("synonyms") if "synonyms" in lowered else None
                    print(f"[onto] Detected SIMPLE format: {row}")
                else:
                    # Fallback: assume simple format without header
                    format_type = "simple"
                    header = ["value", "id", "definition"]
                    col_idx = {"value": 0, "id": 1, "definition": 2}
                continue

            if format_type == "expanded":
                # Expanded format: each row is a term (including synonyms)
                label = row[col_idx["label"]].strip() if col_idx["label"] < len(row) else ""
                ont_id = row[col_idx["id"]].strip() if col_idx["id"] is not None and col_idx["id"] < len(row) else None
                preferred = row[col_idx["preferred"]].strip() if col_idx["preferred"] < len(row) else ""
                scope = row[col_idx["scope"]].strip() if col_idx["scope"] is not None and col_idx["scope"] < len(row) else None
                if label:
                    meta = {
                        "id": ont_id,
                        "definition": None,  # Expanded format doesn't have definitions
                        "preferred_label": preferred,
                        "scope": scope,
                    }
                    terms[label] = meta
                    norm_key = _normalize_term_key(label)
                    if norm_key and norm_key != label:
                        terms.setdefault(norm_key, meta)
            else:
                # Simple format
                value = row[col_idx["value"]].strip() if col_idx["value"] < len(row) else ""
                ont_id = row[col_idx["id"]].strip() if col_idx["id"] is not None and col_idx["id"] < len(row) else None
                definition = row[col_idx["definition"]].strip() if col_idx["definition"] is not None and col_idx["definition"] < len(row) else None
                if value:
                    meta = {"id": ont_id, "definition": definition}
                    terms[value] = meta
                    norm_key = _normalize_term_key(value)
                    if norm_key and norm_key != value:
                        terms.setdefault(norm_key, meta)
    print(f"[onto] Loaded {len(terms)} terms from {path.name} ({format_type} format)")
    return terms


def _ensure_list(val):
    if val is None:
        return []
    if isinstance(val, list):
        return [str(v) for v in val if v]
    return [str(val)]


def normalize_env_variable_strings(values: list[str]) -> list[str]:
    normalized = []
    for v in values:
        if not v:
            continue
        s = str(v).strip()
        if not s:
            continue
        base = s
        paren_idx = s.find("(")
        abbrevs = []
        if paren_idx > 0:
            base = s[:paren_idx].strip()
            rest = s[paren_idx + 1 :]
            if ")" in rest:
                rest = rest.split(")", 1)[0]
            rest = rest.replace("–", "-").replace("—", "-")
            for token in rest.replace("/", " ").replace("=", " ").replace("+", " ").replace("×", " ").split():
                tok = token.strip().strip(",;")
                if tok.isupper() and 2 <= len(tok) <= 8:
                    abbrevs.append(tok)
        if base:
            normalized.append(base)
        for a in abbrevs:
            normalized.append(a)
    return normalized


def load_stage2_terms(stage2_path: Path):
    if not stage2_path.exists():
        print(f"[stage2] No stage2 file found at {stage2_path}")
        return {}
    print(f"[stage2] Loading stage2 metadata from {stage2_path}")
    data = json.loads(stage2_path.read_text(encoding="utf-8"))
    terms_by_label: dict[str, list[str]] = {}

    def _add(label: str, vals: list[str]):
        if not vals:
            return
        cleaned = [str(v).strip() for v in vals if str(v).strip()]
        if label == "ENV_VARIABLE":
            cleaned = normalize_env_variable_strings(cleaned)
        if cleaned:
            terms_by_label.setdefault(label, []).extend(cleaned)
            print(f"[stage2] Loaded {len(cleaned)} terms for {label}")

    # --- New MIAPPE schema (study_metadata) ---
    sm = data.get("study_metadata", {})
    if sm:
        print("[stage2] Detected new MIAPPE study_metadata schema")

        def _vals(field: str) -> list:
            entry = sm.get(field)
            if not entry:
                return []
            if isinstance(entry, dict):
                return _ensure_list(entry.get("value"))
            return _ensure_list(entry)

        # Traits: variableName has the full list (e.g. 40 traits in mckown-2013)
        _add("TRAIT", _vals("variableName"))
        _add("TRAIT", _vals("traitName"))
        _add("TRAIT", _vals("traitCharacteristic"))
        # Plant anatomical entities
        _add("PLANT_STRUCTURE", _vals("traitEntity"))
        # Environmental parameters
        _add("ENV_VARIABLE", _vals("envParam"))
        _add("ENV_VARIABLE", _vals("envParamValue"))
        # Geographic locations
        _add("GEO", _vals("siteName"))
        _add("GEO", _vals("locationCountry"))
        # Methods
        _add("TRAIT", _vals("methodName"))

    # --- Legacy curated_metadata schema (backward compat) ---
    curated = data.get("curated_metadata", {})
    if curated:
        print("[stage2] Detected legacy curated_metadata schema")
        legacy_map = {
            "Phenotypic Traits": "TRAIT",
            "Environmental Traits": "ENV_VARIABLE",
            "Genetic Traits": "GENE",
            "Geolocation": "GEO",
            "Environment Description": "ENV_DESCRIPTION",
        }
        for field_name, label in legacy_map.items():
            entry = curated.get(field_name)
            if not entry:
                continue
            raw_vals = _ensure_list(entry.get("value"))
            _add(label, raw_vals)

    if not terms_by_label:
        print("[stage2] No Stage 2 terms loaded for any label")
    else:
        total = sum(len(v) for v in terms_by_label.values())
        print(f"[stage2] Total: {total} terms across {len(terms_by_label)} labels")
    return terms_by_label


def merge_terms_by_label(*term_maps: dict[str, list[str]]) -> dict[str, list[str]]:
    merged: dict[str, list[str]] = {}
    seen: dict[str, set[str]] = {}
    for term_map in term_maps:
        if not term_map:
            continue
        for label, values in term_map.items():
            bucket = merged.setdefault(label, [])
            seen_bucket = seen.setdefault(label, set())
            for value in values:
                text = str(value).strip()
                if not text:
                    continue
                key = text.lower()
                if key in seen_bucket:
                    continue
                seen_bucket.add(key)
                bucket.append(text)
    return merged


def load_file_enrichment_terms(file_enrichment_path: Path) -> dict[str, list[str]]:
    if not file_enrichment_path.exists():
        print(f"[file] No file-enrichment JSON found at {file_enrichment_path}")
        return {}
    print(f"[file] Loading file-enrichment terms from {file_enrichment_path}")
    data = json.loads(file_enrichment_path.read_text(encoding="utf-8"))
    terms_by_label: dict[str, list[str]] = {}
    _seen_by_label: dict[str, set[str]] = {}

    def _add(label: str, values: list[object]):
        # `if str(v).strip()` alone lets a Python None through as the literal
        # string "None" (str(None) == "None", which is truthy and non-empty).
        # Callers pass row.get(...) for optional fields, so every row missing
        # traitName/statisticName/etc. contributed one bogus "None" term — and
        # before dedupe that was one per row, not one per label.
        cleaned = [str(v).strip() for v in values if v is not None and str(v).strip()]
        if label == "ENV_VARIABLE":
            cleaned = normalize_env_variable_strings(cleaned)
        if not cleaned:
            return
        # Dedupe case-insensitively, keeping first-seen spelling and order. The
        # four TRAIT sources overlap heavily (variableName/traitName/
        # traitCharacteristic/methodName), and run_vector_similarity is a
        # spans x terms cross-product — duplicate terms multiply it for nothing.
        seen = _seen_by_label.setdefault(label, set())
        fresh = []
        for term in cleaned:
            key = term.casefold()
            if key in seen:
                continue
            seen.add(key)
            fresh.append(term)
        if fresh:
            terms_by_label.setdefault(label, []).extend(fresh)
            dropped = len(cleaned) - len(fresh)
            suffix = f" ({dropped} duplicate(s) dropped)" if dropped else ""
            print(f"[file] Loaded {len(fresh)} terms for {label}{suffix}")

    ovs = data.get("observed_variables", []) or []
    _add("TRAIT", [row.get("variableName") for row in ovs])
    _add("TRAIT", [row.get("traitName") for row in ovs])
    _add("TRAIT", [row.get("traitCharacteristic") for row in ovs])
    _add("TRAIT", [row.get("methodName") for row in ovs])
    _add("PLANT_STRUCTURE", [row.get("traitEntity") for row in ovs])

    samples = data.get("samples", []) or []
    _add("PLANT_STRUCTURE", [row.get("anatomicalEntity") for row in samples])

    materials = data.get("biological_materials", []) or []
    _add("GEO", [row.get("materialSourceInstName") for row in materials])
    _add("GEO", [row.get("materialSourceDesc") for row in materials])

    analytical = data.get("analytical_summaries", []) or []
    _add("TRAIT", [row.get("variableName") for row in analytical])
    _add("TRAIT", [row.get("statisticName") for row in analytical])

    # Bound each label. run_vector_similarity is O(sentences x candidate_spans x
    # terms) with no result cap, so the term count — not the input size — is what
    # blows it up: knoch-2024 harvested 51,272 terms and its NER stage has never
    # completed. This truncation is LOSSY, so it is announced loudly rather than
    # applied silently; a capped run must never look like a complete one.
    for label, terms in list(terms_by_label.items()):
        if len(terms) > NER_MAX_TERMS_PER_LABEL:
            print(
                f"[file] WARNING: {label} term harvest CAPPED at "
                f"{NER_MAX_TERMS_PER_LABEL} of {len(terms)} terms "
                f"(dropped {len(terms) - NER_MAX_TERMS_PER_LABEL}). Vector "
                f"similarity for {label} is therefore INCOMPLETE for this study."
            )
            terms_by_label[label] = terms[:NER_MAX_TERMS_PER_LABEL]

    if not terms_by_label:
        print("[file] No file-enrichment terms loaded for any label")
    else:
        total = sum(len(v) for v in terms_by_label.values())
        print(f"[file] Total: {total} terms across {len(terms_by_label)} labels")
    return terms_by_label


def extract_file_enrichment_text(file_enrichment_path: Path) -> str:
    if not file_enrichment_path.exists():
        return ""
    try:
        data = json.loads(file_enrichment_path.read_text(encoding="utf-8"))
    except Exception as exc:
        print(f"[file] Failed to load file-enrichment text from {file_enrichment_path}: {exc}")
        return ""

    sections: list[str] = []

    def _collect_rows(title: str, rows: list[dict], keys: list[str]) -> None:
        snippets: list[str] = []
        seen: set[str] = set()
        for row in rows:
            for key in keys:
                value = row.get(key)
                if value in (None, "", [], {}):
                    continue
                if isinstance(value, list):
                    values = value
                else:
                    values = [value]
                for item in values:
                    text = str(item).strip()
                    if not text:
                        continue
                    if text in seen:
                        continue
                    seen.add(text)
                    snippets.append(text)
        if snippets:
            sections.append(f"=== {title} ===")
            sections.extend(snippets)

    _collect_rows(
        "FileEnrichment Biological Materials",
        data.get("biological_materials", []) or [],
        ["organism", "genus", "species", "biologicalMaterialPreprocessing", "materialSourceDesc", "evidence_text", "notes"],
    )
    _collect_rows(
        "FileEnrichment Observation Units",
        data.get("observation_units", []) or [],
        ["obsUnitType", "spatialDistribution", "evidence_text", "notes"],
    )
    _collect_rows(
        "FileEnrichment Samples",
        data.get("samples", []) or [],
        ["anatomicalEntity", "sampleDesc", "developmentStage", "evidence_text", "notes"],
    )
    _collect_rows(
        "FileEnrichment Observed Variables",
        data.get("observed_variables", []) or [],
        ["variableName", "traitName", "traitEntity", "traitCharacteristic", "methodName", "methodDesc", "scaleName", "evidence_text", "notes"],
    )
    _collect_rows(
        "FileEnrichment Analytical Summaries",
        data.get("analytical_summaries", []) or [],
        # "context" and "raw_row_excerpt" deliberately excluded: they are multi-KB tabular
        # excerpts that carry no entity signal and bloat NER input by ~26 MB on large docs
        # (F7). Only short semantic fields are kept.
        ["variableName", "statisticName", "evidence_text", "notes"],
    )
    return "\n\n".join(sections)


def load_ontology_terms(onto_dir: Path | None):
    """Load ontology terms with IDs. Returns dict[label, dict[term, {id, definition}]]."""
    if onto_dir is None:
        print("[onto] No ontology directory provided, skipping ontology terms")
        return {}
    print(f"[onto] Reading ontologies from {onto_dir}")

    # Map ontology files to entity labels
    # Use expanded versions (include synonyms) where available for better matching
    ontology_files = {
        "ENV_TERM": "envo_expanded.csv",
        "TRAIT_QUALITY": "pato_expanded.csv",
        "PLANT_STRUCTURE": "po_expanded.csv",
        "UNIT": "uo_expanded.csv",
        "CROP_TRAIT": "crop_traits_simple.csv",  # Crop Ontology (CO_320 Rice traits)
    }

    terms_by_label: dict[str, dict[str, dict]] = {}
    for label, filename in ontology_files.items():
        csv_path = onto_dir / filename
        if csv_path.exists():
            terms = load_ontology_csv(csv_path)
            if terms:
                terms_by_label[label] = terms
                print(f"[onto] {label}: {len(terms)} terms with IDs")
        else:
            print(f"[onto] {label}: file not found ({filename})")

    if not terms_by_label:
        print("[onto] No ontology terms loaded")
    return terms_by_label


# Global lookup for ontology IDs (populated during build)
ONTOLOGY_ID_LOOKUP: dict[str, dict] = {}  # term_lower -> {id, label, definition}


def build_phrasematcher(nlp, ontology_terms: dict, stage2_terms: dict):
    """Build PhraseMatcher and populate ONTOLOGY_ID_LOOKUP for accession numbers."""
    global ONTOLOGY_ID_LOOKUP
    ONTOLOGY_ID_LOOKUP = {}

    print("[pm] Building PhraseMatcher")
    matcher = PhraseMatcher(nlp.vocab, attr="LOWER")
    combined: dict[str, set[str]] = {}

    # Add ontology terms (dict format: term -> {id, definition})
    for label, terms_dict in ontology_terms.items():
        bucket = combined.setdefault(label, set())
        for term, meta in terms_dict.items():
            t_clean = term.strip()
            if t_clean:
                bucket.add(t_clean)
                # Store ontology ID lookup (lowercase for matching)
                ONTOLOGY_ID_LOOKUP[t_clean.lower()] = {
                    "id": meta.get("id"),
                    "label": label,
                    "definition": meta.get("definition"),
                    "source": "ontology",
                }

    print("[pm] Stage 2 term summary (before combining with ontologies):")
    for label, terms in stage2_terms.items():
        print(f"[pm]  - {label}: {len(terms)} terms from Stage 2")

    # Add Stage 2 terms (list format - no ontology IDs)
    for label, terms in stage2_terms.items():
        bucket = combined.setdefault(label, set())
        for t in terms:
            t_clean = t.strip()
            if t_clean:
                bucket.add(t_clean)
                # Only add to lookup if not already present from ontology
                t_lower = t_clean.lower()
                if t_lower not in ONTOLOGY_ID_LOOKUP:
                    ONTOLOGY_ID_LOOKUP[t_lower] = {
                        "id": None,
                        "label": label,
                        "definition": None,
                        "source": "stage2",
                    }

    for label, phrases in combined.items():
        docs = [nlp.make_doc(p) for p in phrases]
        if docs:
            matcher.add(label, docs)
        print(f"[pm] Added {len(docs)} patterns for label {label}")

    if not combined:
        print("[pm] Warning: no terms found to add to PhraseMatcher")

    print(f"[pm] ONTOLOGY_ID_LOOKUP populated with {len(ONTOLOGY_ID_LOOKUP)} terms")
    ont_with_ids = sum(1 for v in ONTOLOGY_ID_LOOKUP.values() if v.get("id"))
    print(f"[pm]   - {ont_with_ids} terms have ontology accession numbers")

    return matcher


def build_phrasematcher_only(nlp, ontology_terms: dict, stage2_terms: dict):
    """Build PhraseMatcher without modifying ONTOLOGY_ID_LOOKUP."""
    print("[pm] Building PhraseMatcher (using existing lookup)")
    matcher = PhraseMatcher(nlp.vocab, attr="LOWER")
    combined: dict[str, set[str]] = {}

    # Add ontology terms (dict format: term -> {id, definition})
    for label, terms_dict in ontology_terms.items():
        bucket = combined.setdefault(label, set())
        for term in terms_dict.keys():
            t_clean = term.strip()
            if t_clean:
                bucket.add(t_clean)

    # Add Stage 2 terms (list format)
    for label, terms in stage2_terms.items():
        bucket = combined.setdefault(label, set())
        for t in terms:
            t_clean = t.strip()
            if t_clean:
                bucket.add(t_clean)

    for label, phrases in combined.items():
        docs = [nlp.make_doc(p) for p in phrases]
        if docs:
            matcher.add(label, docs)
        print(f"[pm] Added {len(docs)} patterns for label {label}")

    return matcher


def setup_entity_ruler(nlp, ontology_terms: dict, stage2_terms: dict):
    """Build EntityRuler with merged dictionary from ontology + Stage 2 terms.

    This creates proper spaCy entities (doc.ents) with label taxonomy:
    - ENV_TERM: ENVO environment terms
    - TRAIT_QUALITY: PATO quality/phenotype terms
    - PLANT_STRUCTURE: PO plant anatomy terms
    - CROP_TRAIT: CO crop trait terms
    - TRAIT: Phenotypic traits from Stage 2
    - ENV_VARIABLE: Environmental variables from Stage 2
    - GENE: Genetic traits from Stage 2
    - GEO: Geographic locations from Stage 2
    """
    global ONTOLOGY_ID_LOOKUP
    ONTOLOGY_ID_LOOKUP = {}

    # Register custom extension for ontology ID on Span if not already set
    if not Span.has_extension("ontology_id"):
        Span.set_extension("ontology_id", default=None)
    if not Span.has_extension("ontology_source"):
        Span.set_extension("ontology_source", default=None)

    print("[ruler] Building EntityRuler")
    patterns = []

    # Add ontology terms (dict format: term -> {id, definition})
    for label, terms_dict in ontology_terms.items():
        for term, meta in terms_dict.items():
            t_clean = term.strip()
            if not t_clean or len(t_clean) < 2:
                continue
            patterns.append({"label": label, "pattern": t_clean.lower()})
            # Store ontology ID lookup
            ONTOLOGY_ID_LOOKUP[t_clean.lower()] = {
                "id": meta.get("id"),
                "label": label,
                "definition": meta.get("definition"),
                "source": "ontology",
            }

    # Add Stage 2 terms (list format)
    for label, terms in stage2_terms.items():
        for t in terms:
            t_clean = t.strip()
            if not t_clean or len(t_clean) < 2:
                continue
            patterns.append({"label": label, "pattern": t_clean.lower()})
            t_lower = t_clean.lower()
            if t_lower not in ONTOLOGY_ID_LOOKUP:
                ONTOLOGY_ID_LOOKUP[t_lower] = {
                    "id": None,
                    "label": label,
                    "definition": None,
                    "source": "stage2",
                }

    print(f"[ruler] Created {len(patterns)} patterns")
    print(f"[ruler] ONTOLOGY_ID_LOOKUP has {len(ONTOLOGY_ID_LOOKUP)} entries")
    ont_with_ids = sum(1 for v in ONTOLOGY_ID_LOOKUP.values() if v.get("id"))
    print(f"[ruler]   - {ont_with_ids} have ontology accession numbers")

    # Create EntityRuler and add patterns
    # Use phrase_matcher_attr="LOWER" for case-insensitive matching
    ruler = nlp.add_pipe("entity_ruler", before="ner", config={"phrase_matcher_attr": "LOWER", "overwrite_ents": True})
    ruler.add_patterns(patterns)

    return ruler


def run_phrasematcher_on_text(nlp, text_path: Path, stage2_terms: dict, ontology_terms: dict, doc=None):
    """Run PhraseMatcher on text. Uses pre-loaded terms and optionally pre-processed doc."""
    print(f"[pm] Running PhraseMatcher on {text_path.name}")
    paper_text = text_path.read_text(encoding="utf-8")
    paper_text_lower = paper_text.lower()
    print(f"[pm] Text length: {len(paper_text)} characters")

    # Build PhraseMatcher (but don't reset ONTOLOGY_ID_LOOKUP if already populated)
    matcher = build_phrasematcher_only(nlp, ontology_terms, stage2_terms)

    matches = []
    label_counts: dict[str, int] = {}
    if doc is not None:
        # Caller supplied a single Doc — match it directly.
        matches, label_counts = _phrasematch_doc(matcher, nlp, doc)
    else:
        # Stream one chunk Doc at a time (bounded memory), shifting to global offsets.
        for cdoc, char_off, tok_off in iter_nlp_chunks(nlp, paper_text):
            chunk_matches, chunk_lc = _phrasematch_doc(matcher, nlp, cdoc)
            _shift_offsets(chunk_matches, char_off, tok_off)
            matches.extend(chunk_matches)
            for lbl, c in chunk_lc.items():
                label_counts[lbl] = label_counts.get(lbl, 0) + c
    print(f"[pm] Total matches found: {len(matches)}")
    print("[pm] Match counts by label:")
    if not label_counts:
        print("[pm]  (no matches for any label)")
    else:
        for label, count in label_counts.items():
            print(f"[pm]  - {label}: {count} matches")
    print("[pm] Debugging Stage 2 labels with zero matches:")
    for label, terms in stage2_terms.items():
        count = label_counts.get(label, 0)
        if count > 0:
            print(f"[pm]  - {label}: OK ({count} matches)")
            continue
        print(f"[pm]  - {label}: 0 matches, checking first few Stage 2 terms against raw text")
        for term in terms[:10]:
            t_clean = term.strip()
            if not t_clean:
                continue
            in_text = t_clean.lower() in paper_text_lower
            status = "FOUND in text (substring) but not matched" if in_text else "NOT FOUND in text"
            print(f"[pm]    * '{t_clean}': {status}")
    debug_json = {
        "stage2_terms": {label: {"count": len(vals), "examples": vals[:10]} for label, vals in stage2_terms.items()},
        "ontology_terms": {label: {"count": len(vals)} for label, vals in ontology_terms.items()},
        "matches": {
            "total": len(matches),
            "by_label": label_counts,
        },
    }
    return matches, label_counts, stage2_terms, ontology_terms, debug_json, doc


# Vector results store the containing sentence as context. On concatenated tabular
# file_enrichment dumps spaCy finds no sentence boundary, so sent_span.text can be many
# KB; storing it raw on every result ballooned ner_vectors.json to ~2.7 GB and RSS to
# ~5-6 GB (the dominant NER OOM cause). skeleton.attach_vectors uses it only as short
# context, and sibling sentence fields in skeleton.py are already capped at 200 chars.
VECTOR_SENTENCE_MAX_CHARS = 200


def _vector_result(label, term, span_text, similarity, start_char, end_char, sentence):
    """Build one vector-similarity result dict, truncating the context sentence."""
    return {
        "label": label,
        "term": term,
        "span_text": span_text,
        "similarity": float(similarity),
        "start_char": start_char,
        "end_char": end_char,
        "sentence": (sentence or "")[:VECTOR_SENTENCE_MAX_CHARS],
    }


def run_vector_similarity(nlp, doc, stage2_terms: dict, phrase_matches: list, sim_threshold: float = 0.75, high_conf_threshold: float = 0.9, max_span_len: int = 120):
    print("[vec] Running vector similarity search (Stage 3.2)")
    import re
    boilerplate_tokens = ["downloaded from", "wiley", "springer", "all rights reserved", "www.", "http", "doi", "license", "copyright"]
    stopwords = {"the", "and", "for", "with", "from", "into", "over", "under", "using", "this", "that", "these", "those", "of", "in", "on", "at", "by", "to", "as", "is", "are", "was", "were", "be", "been", "being", "or", "an", "a"}
    term_docs: dict[str, dict[str, object]] = {}
    fallback_terms: dict[str, dict[str, list[tuple[str, object]]]] = {}
    total_terms_processed = 0
    total_terms_with_vectors = 0
    total_terms_without_vectors = 0
    for label, terms in stage2_terms.items():
        term_docs[label] = {}
        fallback_terms[label] = {}
        label_no_vector = 0
        for term in terms:
            t_clean = term.strip()
            if not t_clean:
                continue
            total_terms_processed += 1
            td = nlp(t_clean)
            if not td.has_vector or td.vector_norm == 0:
                label_no_vector += 1
                total_terms_without_vectors += 1
                raw_tokens = re.split(r"[^a-zA-Z0-9]+", t_clean.lower())
                term_tokens = [t for t in raw_tokens if len(t) >= 3 and t not in stopwords]
                if len(term_tokens) >= 2:
                    token_docs = []
                    for token in term_tokens:
                        tok_doc = nlp(token)
                        if tok_doc.has_vector and tok_doc.vector_norm != 0:
                            token_docs.append((token, tok_doc))
                    if token_docs:
                        fallback_terms[label][t_clean] = token_docs
                continue
            term_docs[label][t_clean] = td
            total_terms_with_vectors += 1
        print(f"[vec] Prepared {len(term_docs[label])} term vectors for label {label}")
        print(f"[vec] Filtered {label_no_vector} Stage 2 terms without vectors for label {label}")
    pm_spans = set()
    for m in phrase_matches:
        pm_spans.add((m["start_char"], m["end_char"], m["label"]))
    results = []
    stats: dict[str, dict[str, int]] = {}
    for sent in doc.sents:
        sent_span = sent
        candidate_spans = list(sent.noun_chunks)
        candidate_spans.append(sent_span)
        sent_lower = sent_span.text.lower()
        for span in candidate_spans:
            if not span.has_vector or span.vector_norm == 0:
                continue
            span_text = span.text
            if not span_text:
                continue
            if len(span_text) > max_span_len:
                continue
            span_lower = span_text.lower()
            if any(tok in span_lower or tok in sent_lower for tok in boilerplate_tokens):
                continue
            start_char = span.start_char
            end_char = span.end_char
            for label, td_map in term_docs.items():
                for term, term_doc in td_map.items():
                    sim = span.similarity(term_doc)
                    if sim < sim_threshold:
                        continue
                    if (start_char, end_char, label) in pm_spans:
                        continue
                    raw_tokens = re.split(r"[^a-zA-Z0-9]+", term.lower())
                    term_tokens = [t for t in raw_tokens if len(t) >= 3 and t not in stopwords]
                    if term_tokens and not any(t in span_lower for t in term_tokens):
                        continue
                    results.append(_vector_result(label, term, span_text, sim, start_char, end_char, sent_span.text))
                    if label not in stats:
                        stats[label] = {"candidates": 0, "high_conf": 0}
                    stats[label]["candidates"] += 1
                    if sim >= high_conf_threshold:
                        stats[label]["high_conf"] += 1
            for label, fb_map in fallback_terms.items():
                for term, token_docs in fb_map.items():
                    sims = []
                    for _, tok_doc in token_docs:
                        sims.append(span.similarity(tok_doc))
                    if not sims:
                        continue
                    sim = sum(sims) / len(sims)
                    if sim < sim_threshold:
                        continue
                    if (start_char, end_char, label) in pm_spans:
                        continue
                    term_tokens = [t for t, _ in token_docs]
                    if term_tokens and not any(t in span_lower for t in term_tokens):
                        continue
                    results.append(_vector_result(label, term, span_text, sim, start_char, end_char, sent_span.text))
                    if label not in stats:
                        stats[label] = {"candidates": 0, "high_conf": 0}
                    stats[label]["candidates"] += 1
                    if sim >= high_conf_threshold:
                        stats[label]["high_conf"] += 1
    print(f"[vec] Total vector candidates kept after filtering: {len(results)}")
    print(
        "[vec] Summary: "
        f"total_terms_processed={total_terms_processed}, "
        f"terms_with_vectors={total_terms_with_vectors}, "
        f"terms_without_vectors={total_terms_without_vectors}, "
        f"total_matches_found={len(results)}"
    )
    for label, s in stats.items():
        print(f"[vec]  - {label}: {s['candidates']} candidates, {s['high_conf']} high-confidence (>={high_conf_threshold})")
    return results, stats


def extract_entities_from_doc(doc):
    """Extract entities from doc.ents with ontology IDs from lookup.

    Returns list of entity dicts with ontology accession numbers.
    Handles overlapping spans using spaCy's filter_spans (longest span wins).
    """
    # filter_spans resolves overlapping spans by keeping the longest
    filtered_ents = filter_spans(list(doc.ents))

    entities = []
    label_counts: dict[str, int] = {}
    seen_spans: set[tuple[int, int]] = set()  # Deduplicate by char position

    for ent in filtered_ents:
        # Skip duplicate spans
        span_key = (ent.start_char, ent.end_char)
        if span_key in seen_spans:
            continue
        seen_spans.add(span_key)

        text_lower = ent.text.lower()
        ont_info = ONTOLOGY_ID_LOOKUP.get(text_lower, {})

        entity = {
            "text": ent.text,
            "label": ent.label_,
            "start_char": ent.start_char,
            "end_char": ent.end_char,
            "start_token": ent.start,
            "end_token": ent.end,
            "ontology_id": ont_info.get("id"),
            "ont_source": ont_info.get("source"),
            "ont_definition": ont_info.get("definition"),
        }
        entities.append(entity)
        label_counts[ent.label_] = label_counts.get(ent.label_, 0) + 1

    print(f"[ent] Extracted {len(entities)} entities from doc.ents (after overlap resolution)")
    for label, count in sorted(label_counts.items()):
        print(f"[ent]   - {label}: {count}")

    # Count how many have ontology IDs
    with_ids = sum(1 for e in entities if e.get("ontology_id"))
    print(f"[ent]   - {with_ids} entities have ontology accession numbers")

    return entities, label_counts


def write_ner_phrases_summary(base: str, out_dir: Path, label_counts: dict, stage2_terms: dict, ontology_terms: dict, debug_json: dict):
    debug_path = out_dir / f"{base}_ner_phrases_debug.json"
    debug_path.write_text(json.dumps(debug_json, indent=2), encoding="utf-8")
    print(f"[summary] Wrote debug JSON to {debug_path}")
    summary_path = out_dir / f"{base}_ner_phrases_summary.txt"
    lines = []
    lines.append(f"NER PhraseMatcher summary for {base}")
    lines.append("")
    total_stage2_terms = sum(len(v) for v in stage2_terms.values())
    total_onto_terms = sum(len(v) for v in ontology_terms.values())
    total_matches = sum(label_counts.values())
    lines.append(f"Total Stage 2 terms loaded: {total_stage2_terms}")
    for label, vals in stage2_terms.items():
        matched = label_counts.get(label, 0)
        lines.append(f"  - {label}: {len(vals)} terms ({matched} matches)")
    lines.append("")
    lines.append(f"Total ontology terms loaded: {total_onto_terms}")
    for label, vals in ontology_terms.items():
        matched = label_counts.get(label, 0)
        lines.append(f"  - {label}: {len(vals)} terms ({matched} matches)")
    lines.append("")
    lines.append(f"Total matches across all labels: {total_matches}")
    lines.append("")
    lines.append("Match counts by label:")
    if not label_counts:
        lines.append("  (no matches for any label)")
    else:
        for label, count in label_counts.items():
            lines.append(f"  - {label}: {count}")
    summary_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"[summary] Wrote text summary to {summary_path}")


def write_ner_vectors_summary(base: str, out_dir: Path, vector_results: list, vector_stats: dict):
    summary_path = out_dir / f"{base}_ner_vectors_summary.txt"
    lines = []
    lines.append(f"NER Vector Similarity summary for {base}")
    lines.append("")
    total_candidates = len(vector_results)
    lines.append(f"Total vector similarity candidates: {total_candidates}")
    lines.append("")
    lines.append("Per-label vector similarity stats (Stage 2 terms only):")
    if not vector_stats:
        lines.append("  (no vector candidates for any label)")
    else:
        for label, s in vector_stats.items():
            lines.append(f"  - {label}: {s['candidates']} candidates, {s['high_conf']} high-confidence (>=0.80)")
    summary_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"[summary] Wrote vector similarity summary to {summary_path}")


def process_directory(input_dir: Path, onto_dir: Path | None, *, depparse_only: bool = False):
    print(f"[main] Processing input directory: {input_dir}")
    if not depparse_only:
        ingest_files = sorted(input_dir.glob("*_ingest.json"))
        if not ingest_files:
            print(f"[main] No ingest JSON files found in {input_dir}")
            return
        print(f"[main] Found {len(ingest_files)} ingest files")
        print("[main] Loading spaCy model en_core_web_md")
        nlp = spacy.load("en_core_web_md")

        # Load ontology terms once (shared across documents)
        ontology_terms = load_ontology_terms(onto_dir)

        for ingest_path in ingest_files:
            base = ingest_path.name.replace("_ingest.json", "")
            print(f"\n[main] Processing document_id base: {base}")
            print("=" * 60)

            try:
                data = json.loads(ingest_path.read_text(encoding="utf-8"))
            except Exception as e:
                print(f"[main] Skipping {ingest_path}: failed to load JSON ({e})")
                continue

            plain_text = extract_relevant_text(data)
            text_out = input_dir / f"{base}_ner_text.txt"
            file_enrichment_path = input_dir / f"{base}_llm_file_enrichment.json"
            file_text = extract_file_enrichment_text(file_enrichment_path)
            if file_text:
                plain_text = f"{plain_text}\n\n{file_text}" if plain_text else file_text
            # Defense-in-depth: cap total NER input so a future regression cannot
            # re-introduce multi-GB text blobs.  iter_nlp_chunks already bounds peak
            # spaCy memory to one 200 k-char chunk, so this is NOT a current-crash fix.
            if len(plain_text) > NER_MAX_INPUT_CHARS:
                print(
                    f"[main] WARNING: NER input for {base} is {len(plain_text):,} chars "
                    f"(> NER_MAX_INPUT_CHARS={NER_MAX_INPUT_CHARS:,}); truncating. "
                    "Investigate large analytical_summaries or file_enrichment blobs."
                )
                plain_text = plain_text[:NER_MAX_INPUT_CHARS]
            text_out.write_text(plain_text, encoding="utf-8")
            print(f"[main] Wrote NER text to {text_out}")

            stage2_path = input_dir / f"{base}_llm_study.json"
            if not stage2_path.exists():
                print(f"[main] Warning: no llm_study metadata found for {base} at {stage2_path}")
                continue

            # Load Stage 2 terms for this document
            stage2_terms = load_stage2_terms(stage2_path)
            file_terms = load_file_enrichment_terms(file_enrichment_path) if file_enrichment_path.exists() else {}
            stage2_terms = merge_terms_by_label(stage2_terms, file_terms)

            # Setup EntityRuler with combined ontology + Stage 2 terms
            # Remove existing entity_ruler if present (for re-processing)
            if "entity_ruler" in nlp.pipe_names:
                nlp.remove_pipe("entity_ruler")

            setup_entity_ruler(nlp, ontology_terms, stage2_terms)

            # Process the text with the pipeline (includes EntityRuler), streaming one
            # chunk Doc at a time so peak memory stays bounded on huge (35M-char) inputs.
            paper_text = text_out.read_text(encoding="utf-8")
            matcher = build_phrasematcher_only(nlp, ontology_terms, stage2_terms)

            entities = []
            entity_label_counts: dict[str, int] = {}
            matches = []
            label_counts: dict[str, int] = {}
            vector_results = []
            vector_stats: dict[str, dict[str, int]] = {}
            total_tokens = 0
            for doc, char_off, tok_off in iter_nlp_chunks(nlp, paper_text):
                total_tokens += len(doc)
                chunk_ents, chunk_elc = extract_entities_from_doc(doc)
                # PhraseMatcher + vector similarity use chunk-LOCAL coords (vector sim
                # dedups against the phrase matches by char span), so run them on the
                # chunk doc with local offsets, THEN shift everything to global.
                chunk_matches, chunk_lc = _phrasematch_doc(matcher, nlp, doc)
                chunk_vecs, chunk_vstats = run_vector_similarity(nlp, doc, stage2_terms, chunk_matches)
                _shift_offsets(chunk_ents, char_off, tok_off)
                _shift_offsets(chunk_matches, char_off, tok_off)
                _shift_offsets(chunk_vecs, char_off, tok_off)
                entities.extend(chunk_ents)
                matches.extend(chunk_matches)
                vector_results.extend(chunk_vecs)
                for lbl, c in chunk_elc.items():
                    entity_label_counts[lbl] = entity_label_counts.get(lbl, 0) + c
                for lbl, c in chunk_lc.items():
                    label_counts[lbl] = label_counts.get(lbl, 0) + c
                for lbl, s in chunk_vstats.items():
                    agg = vector_stats.setdefault(lbl, {"candidates": 0, "high_conf": 0})
                    agg["candidates"] += s.get("candidates", 0)
                    agg["high_conf"] += s.get("high_conf", 0)
            print(f"[main] spaCy processed {total_tokens} tokens; {len(entities)} entities")

            # Write NER EntityRuler output
            ent_out = input_dir / f"{base}_ner_entities.json"
            ent_out.write_text(json.dumps(entities, indent=2), encoding="utf-8")
            print(f"[main] Wrote {len(entities)} EntityRuler entities to {ent_out}")

            # PhraseMatcher output + summary (debug_json rebuilt from merged matches)
            pm_out = input_dir / f"{base}_ner_phrases.json"
            pm_out.write_text(json.dumps(matches, indent=2), encoding="utf-8")
            print(f"[main] Wrote {len(matches)} PhraseMatcher results to {pm_out}")
            debug_json = {
                "stage2_terms": {label: {"count": len(vals), "examples": vals[:10]} for label, vals in stage2_terms.items()},
                "ontology_terms": {label: {"count": len(vals)} for label, vals in ontology_terms.items()},
                "matches": {"total": len(matches), "by_label": label_counts},
            }
            write_ner_phrases_summary(base, input_dir, label_counts, stage2_terms, ontology_terms, debug_json)

            # Vector similarity output
            vec_out = input_dir / f"{base}_ner_vectors.json"
            vec_out.write_text(json.dumps(vector_results, indent=2), encoding="utf-8")
            print(f"[main] Wrote {len(vector_results)} vector similarity results to {vec_out}")
            write_ner_vectors_summary(base, input_dir, vector_results, vector_stats)

    # Run dependency parsing pass (requires skeleton files to already exist)
    # Skeleton files are built by skeleton.py; depparse runs after.
    skel_files = sorted(input_dir.glob("*_skeleton.json"))
    if skel_files:
        print(f"\n[main] Running dependency parsing pass over {len(skel_files)} skeleton(s)")
        print("[main] Loading spaCy model en_core_web_md (excluding ner)")
        base_nlp = spacy.load("en_core_web_md", exclude=["ner"])
        for skel_path in skel_files:
            base = skel_path.name.replace("_skeleton.json", "")
            process_document_depparse(base_nlp, base, input_dir)
    else:
        print("[main] No skeleton files found; skipping dependency parsing pass")


def main():
    parser = argparse.ArgumentParser(description="ner.py: Full NER + relation extraction pipeline (EntityRuler + PhraseMatcher + vector similarity + dependency parsing).")
    parser.add_argument("--input", "-i", required=True, help="Input directory containing *_ingest.json and *_llm_study.json.")
    parser.add_argument("--onto", "-o", required=False, default=str(Path(__file__).resolve().parent.parent / "resources" / "ontologies"), help="Directory containing ontology CSVs (default: code/resources/ontologies).")
    parser.add_argument("--no-log", action="store_true", help="Disable logging to console.txt")
    parser.add_argument("--depparse-only", action="store_true", help="Skip entity/matcher/vector passes and run only dependency parsing using existing skeleton files.")
    args = parser.parse_args()
    input_dir = Path(args.input).expanduser().resolve()
    if not input_dir.is_dir():
        raise SystemExit(f"Input path is not a directory: {input_dir}")
    onto_dir = Path(args.onto).expanduser().resolve() if args.onto else None
    if onto_dir is not None and not onto_dir.is_dir():
        raise SystemExit(f"Ontology path is not a directory: {onto_dir}")

    # Setup console logging to file
    logger = None
    if not args.no_log:
        log_name = "depparse_console.txt" if args.depparse_only else "ner_console.txt"
        log_path = input_dir / log_name
        logger = TeeLogger(log_path)
        sys.stdout = logger

    try:
        print(f"[cli] INPUT_DIR={input_dir}")
        if onto_dir:
            print(f"[cli] ONTO_DIR={onto_dir}")
        else:
            print("[cli] ONTO_DIR=None (no ontologies will be used)")
        process_directory(input_dir, onto_dir, depparse_only=args.depparse_only)
    finally:
        if logger:
            sys.stdout = logger.terminal
            logger.close()
            log_name = "depparse_console.txt" if args.depparse_only else "ner_console.txt"
            print(f"[cli] Console log saved to {input_dir / log_name}")


if __name__ == "__main__":
    main()
