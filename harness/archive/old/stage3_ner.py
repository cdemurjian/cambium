import argparse
import csv
import json
import re
import sys
from datetime import datetime
from pathlib import Path
import spacy
from spacy.matcher import PhraseMatcher
from spacy.tokens import Span
from spacy.util import filter_spans


class TeeLogger:
    """Write output to both stdout and a log file."""
    def __init__(self, log_path: Path):
        self.terminal = sys.stdout
        self.log_file = open(log_path, "w", encoding="utf-8")
        self.log_file.write(f"=== Stage 3 NER Log - {datetime.now().isoformat()} ===\n\n")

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
    "FullText",
]
def normalize_section_name(name: str) -> str:
    name_clean = name.strip()
    return ALIASES.get(name_clean, name_clean)
def get_sections_dict(stage1_data: dict) -> dict:
    if "section_text" in stage1_data and isinstance(stage1_data["section_text"], dict):
        return stage1_data["section_text"]
    if "sections" in stage1_data and isinstance(stage1_data["sections"], dict):
        return stage1_data["sections"]
    return stage1_data
def extract_relevant_text(stage1_data: dict) -> str:
    sections = get_sections_dict(stage1_data)
    parts = []
    print(f"[stage1] Available sections: {list(sections.keys())}")
    for raw_name, text in sections.items():
        if not isinstance(text, str):
            continue
        norm = normalize_section_name(raw_name)
        if norm in BIOSAMPLE_SECTIONS and text.strip():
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

    # Use provided doc or create new one
    if doc is None:
        doc = nlp(paper_text)
    print(f"[pm] spaCy doc has {len(doc)} tokens")
    matches_raw = matcher(doc)
    print(f"[pm] Total matches found: {len(matches_raw)}")
    matches = []
    label_counts: dict[str, int] = {}
    for match_id, start, end in matches_raw:
        label = nlp.vocab.strings[match_id]
        span = doc[start:end]
        text_lower = span.text.lower()

        # Lookup ontology ID if available
        ont_info = ONTOLOGY_ID_LOOKUP.get(text_lower, {})
        ont_id = ont_info.get("id")
        ont_source = ont_info.get("source")

        matches.append(
            {
                "text": span.text,
                "label": label,
                "start_token": start,
                "end_token": end,
                "start_char": span.start_char,
                "end_char": span.end_char,
                "ontology_id": ont_id,
                "ont_source": ont_source,
            }
        )
        label_counts[label] = label_counts.get(label, 0) + 1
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
def run_vector_similarity(nlp,doc,stage2_terms: dict,phrase_matches: list,sim_threshold: float=0.75,high_conf_threshold: float=0.9,max_span_len: int=120):
    print("[vec] Running vector similarity search (Stage 3.2)")
    import re
    boilerplate_tokens=["downloaded from","wiley","springer","all rights reserved","www.","http","doi","license","copyright"]
    stopwords={"the","and","for","with","from","into","over","under","using","this","that","these","those","of","in","on","at","by","to","as","is","are","was","were","be","been","being","or","an","a"}
    term_docs: dict[str,dict[str,object]]={}
    fallback_terms: dict[str,dict[str,list[tuple[str,object]]]]={}
    total_terms_processed = 0
    total_terms_with_vectors = 0
    total_terms_without_vectors = 0
    for label,terms in stage2_terms.items():
        term_docs[label]={}
        fallback_terms[label]={}
        label_no_vector = 0
        for term in terms:
            t_clean=term.strip()
            if not t_clean:
                continue
            total_terms_processed += 1
            td=nlp(t_clean)
            if not td.has_vector or td.vector_norm==0:
                label_no_vector += 1
                total_terms_without_vectors += 1
                raw_tokens=re.split(r"[^a-zA-Z0-9]+",t_clean.lower())
                term_tokens=[t for t in raw_tokens if len(t)>=3 and t not in stopwords]
                if len(term_tokens) >= 2:
                    token_docs=[]
                    for token in term_tokens:
                        tok_doc=nlp(token)
                        if tok_doc.has_vector and tok_doc.vector_norm!=0:
                            token_docs.append((token,tok_doc))
                    if token_docs:
                        fallback_terms[label][t_clean]=token_docs
                continue
            term_docs[label][t_clean]=td
            total_terms_with_vectors += 1
        print(f"[vec] Prepared {len(term_docs[label])} term vectors for label {label}")
        print(f"[vec] Filtered {label_no_vector} Stage 2 terms without vectors for label {label}")
    pm_spans=set()
    for m in phrase_matches:
        pm_spans.add((m["start_char"],m["end_char"],m["label"]))
    results=[]
    stats: dict[str,dict[str,int]]={}
    for sent in doc.sents:
        sent_span=sent
        candidate_spans=list(sent.noun_chunks)
        candidate_spans.append(sent_span)
        sent_lower=sent_span.text.lower()
        for span in candidate_spans:
            if not span.has_vector or span.vector_norm==0:
                continue
            span_text=span.text
            if not span_text:
                continue
            if len(span_text)>max_span_len:
                continue
            span_lower=span_text.lower()
            if any(tok in span_lower or tok in sent_lower for tok in boilerplate_tokens):
                continue
            start_char=span.start_char
            end_char=span.end_char
            for label,td_map in term_docs.items():
                for term,term_doc in td_map.items():
                    sim=span.similarity(term_doc)
                    if sim<sim_threshold:
                        continue
                    if (start_char,end_char,label) in pm_spans:
                        continue
                    raw_tokens=re.split(r"[^a-zA-Z0-9]+",term.lower())
                    term_tokens=[t for t in raw_tokens if len(t)>=3 and t not in stopwords]
                    if term_tokens and not any(t in span_lower for t in term_tokens):
                        continue
                    entry={
                        "label":label,
                        "term":term,
                        "span_text":span_text,
                        "similarity":float(sim),
                        "start_char":start_char,
                        "end_char":end_char,
                        "sentence":sent_span.text
                    }
                    results.append(entry)
                    if label not in stats:
                        stats[label]={"candidates":0,"high_conf":0}
                    stats[label]["candidates"]+=1
                    if sim>=high_conf_threshold:
                        stats[label]["high_conf"]+=1
            for label,fb_map in fallback_terms.items():
                for term,token_docs in fb_map.items():
                    sims=[]
                    for _,tok_doc in token_docs:
                        sims.append(span.similarity(tok_doc))
                    if not sims:
                        continue
                    sim=sum(sims)/len(sims)
                    if sim<sim_threshold:
                        continue
                    if (start_char,end_char,label) in pm_spans:
                        continue
                    term_tokens=[t for t,_ in token_docs]
                    if term_tokens and not any(t in span_lower for t in term_tokens):
                        continue
                    entry={
                        "label":label,
                        "term":term,
                        "span_text":span_text,
                        "similarity":float(sim),
                        "start_char":start_char,
                        "end_char":end_char,
                        "sentence":sent_span.text
                    }
                    results.append(entry)
                    if label not in stats:
                        stats[label]={"candidates":0,"high_conf":0}
                    stats[label]["candidates"]+=1
                    if sim>=high_conf_threshold:
                        stats[label]["high_conf"]+=1
    print(f"[vec] Total vector candidates kept after filtering: {len(results)}")
    print(
        "[vec] Summary: "
        f"total_terms_processed={total_terms_processed}, "
        f"terms_with_vectors={total_terms_with_vectors}, "
        f"terms_without_vectors={total_terms_without_vectors}, "
        f"total_matches_found={len(results)}"
    )
    for label,s in stats.items():
        print(f"[vec]  - {label}: {s['candidates']} candidates, {s['high_conf']} high-confidence (>={high_conf_threshold})")
    return results,stats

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


def write_stage3_summary(base: str, out_dir: Path, label_counts: dict, stage2_terms: dict, ontology_terms: dict, debug_json: dict):
    debug_path = out_dir / f"{base}_stage3.1_debug.json"
    debug_path.write_text(json.dumps(debug_json, indent=2), encoding="utf-8")
    print(f"[summary] Wrote debug JSON to {debug_path}")
    summary_path = out_dir / f"{base}_stage3.1_summary.txt"
    lines = []
    lines.append(f"Stage 3.1 PhraseMatcher summary for {base}")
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
def write_stage3_vector_summary(base: str, out_dir: Path, vector_results: list, vector_stats: dict):
    summary_path = out_dir / f"{base}_stage3.2_summary.txt"
    lines = []
    lines.append(f"Stage 3.2 Vector Similarity summary for {base}")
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
def process_directory(input_dir: Path, onto_dir: Path | None):
    print(f"[main] Processing input directory: {input_dir}")
    stage1_files = sorted(input_dir.glob("*_stage1.json"))
    if not stage1_files:
        print(f"[main] No stage1 JSON files found in {input_dir}")
        return
    print(f"[main] Found {len(stage1_files)} stage1 files")
    print("[main] Loading spaCy model en_core_web_md")
    nlp = spacy.load("en_core_web_md")

    # Load ontology terms once (shared across documents)
    ontology_terms = load_ontology_terms(onto_dir)

    for stage1_path in stage1_files:
        base = stage1_path.name.replace("_stage1.json", "")
        print(f"\n[main] Processing document_id base: {base}")
        print("=" * 60)

        try:
            data = json.loads(stage1_path.read_text(encoding="utf-8"))
        except Exception as e:
            print(f"[main] Skipping {stage1_path}: failed to load JSON ({e})")
            continue

        plain_text = extract_relevant_text(data)
        text_out = input_dir / f"{base}_spacy_text.txt"
        text_out.write_text(plain_text, encoding="utf-8")
        print(f"[main] Wrote spaCy text to {text_out}")

        stage2_path = input_dir / f"{base}_stage2_study_metadata.json"
        if not stage2_path.exists():
            print(f"[main] Warning: no stage2 metadata found for {base} at {stage2_path}")
            continue

        # Load Stage 2 terms for this document
        stage2_terms = load_stage2_terms(stage2_path)

        # Setup EntityRuler with combined ontology + Stage 2 terms
        # Remove existing entity_ruler if present (for re-processing)
        if "entity_ruler" in nlp.pipe_names:
            nlp.remove_pipe("entity_ruler")

        setup_entity_ruler(nlp, ontology_terms, stage2_terms)

        # Process the text with the pipeline (includes EntityRuler)
        paper_text = text_out.read_text(encoding="utf-8")
        doc = nlp(paper_text)
        print(f"[main] spaCy doc has {len(doc)} tokens, {len(doc.ents)} entities")

        # Extract entities with ontology IDs
        entities, entity_label_counts = extract_entities_from_doc(doc)

        # Write Stage 3.0 EntityRuler output
        ent_out = input_dir / f"{base}_stage3.0_entities.json"
        ent_out.write_text(json.dumps(entities, indent=2), encoding="utf-8")
        print(f"[main] Wrote {len(entities)} EntityRuler entities to {ent_out}")

        # Also run PhraseMatcher for backward compatibility
        matches, label_counts, _, _, debug_json, _ = run_phrasematcher_on_text(
            nlp, text_out, stage2_terms, ontology_terms, doc=doc
        )
        pm_out = input_dir / f"{base}_stage3.1_phrasematches.json"
        pm_out.write_text(json.dumps(matches, indent=2), encoding="utf-8")
        print(f"[main] Wrote {len(matches)} PhraseMatcher results to {pm_out}")
        write_stage3_summary(base, input_dir, label_counts, stage2_terms, ontology_terms, debug_json)

        # Vector similarity
        vector_results, vector_stats = run_vector_similarity(nlp, doc, stage2_terms, matches)
        vec_out = input_dir / f"{base}_stage3.2_vectors.json"
        vec_out.write_text(json.dumps(vector_results, indent=2), encoding="utf-8")
        print(f"[main] Wrote {len(vector_results)} vector similarity results to {vec_out}")
        write_stage3_vector_summary(base, input_dir, vector_results, vector_stats)
def main():
    parser = argparse.ArgumentParser(description="Stage 3: build spaCy-ready text from Stage 1 JSON and run PhraseMatcher + vector similarity using Stage 2 metadata + ENVO/PATO/PO ontologies.")
    parser.add_argument("--input", "-i", required=True, help="Input directory containing *_stage1.json and *_stage2_study_metadata.json.")
    parser.add_argument("--onto", "-o", required=False, default=str(Path(__file__).resolve().parent / "ontologies"), help="Directory containing ontology CSVs (default: <script_dir>/ontologies).")
    parser.add_argument("--no-log", action="store_true", help="Disable logging to console.txt")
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
        log_path = input_dir / "stage3_ner_console.txt"
        logger = TeeLogger(log_path)
        sys.stdout = logger

    try:
        print(f"[cli] INPUT_DIR={input_dir}")
        if onto_dir:
            print(f"[cli] ONTO_DIR={onto_dir}")
        else:
            print("[cli] ONTO_DIR=None (no ontologies will be used)")
        process_directory(input_dir, onto_dir)
    finally:
        if logger:
            sys.stdout = logger.terminal
            logger.close()
            print(f"[cli] Console log saved to {input_dir / 'stage3_ner_console.txt'}")


if __name__ == "__main__":
    main()
