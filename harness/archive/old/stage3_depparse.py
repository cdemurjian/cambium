"""
Stage 3.3: Dependency parsing for trait→value→unit linking

This module extends the basic sentence-level grouping with:
1. Pattern-based trait-value extraction (via trait_patterns.py)
2. Dependency parsing to link traits with their values/units
3. Enhanced number+unit extraction using spaCy dependency trees
"""
import argparse
import json
import sys
from pathlib import Path
import spacy
from typing import List

# Ensure the code/ directory is on the path so trait_patterns can be imported
# regardless of working directory
sys.path.insert(0, str(Path(__file__).resolve().parent))

from trait_patterns import (
    extract_all_patterns,
    TraitObservation,
    normalize_unit
)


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


def process_document(base_nlp, base: str, input_dir: Path):
    """Process a single document through Stage 3.3."""
    text_path = input_dir / f"{base}_spacy_text.txt"
    skel_path = input_dir / f"{base}_stage3_miappe_skeleton.json"
    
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

    # Load text
    paper_text = text_path.read_text(encoding="utf-8")
    doc = base_nlp(paper_text)
    sentences = list(doc.sents)
    
    # Extract entities
    ents_out = []
    for ent in doc.ents:
        sent_idx = get_sentence_index(sentences, ent.start_char, ent.end_char)
        ents_out.append({
            "text": ent.text,
            "label": ent.label_,
            "start_char": ent.start_char,
            "end_char": ent.end_char,
            "sentence_index": sent_idx
        })
    
    # Write entities
    ents_path = input_dir / f"{base}_stage3.3_ents.json"
    ents_path.write_text(json.dumps(ents_out, indent=2), encoding="utf-8")
    print(f"[doc] Wrote {len(ents_out)} entities to {ents_path}")
    
    # Process sentences for relations + observations
    relations = []
    
    for i, sent in enumerate(sentences):
        sent_ents = [e for e in ents_out if e["sentence_index"] == i]
        traits = [e for e in sent_ents if e["label"] == "TRAIT"]
        env_vars = [e for e in sent_ents if e["label"] == "ENV_VARIABLE"]
        
        # Enhanced number extraction
        nums = extract_number_units_enhanced(sent)
        
        # Pattern-based extraction for this sentence
        pattern_obs = extract_all_patterns(sent.text)
        
        # Create spaCy span for dependency parsing
        sent_span = doc[sent.start:sent.end]
        
        # Get observations via dependency parsing + pattern matching
        observations = process_sentence_dependencies(doc, sent, doc.ents, pattern_obs)
        
        # Also include pure pattern observations that didn't match entities
        for pob in pattern_obs:
            # Check if this pattern's trait is in our entities
            pob_trait_lower = pob.trait.lower().strip()
            found_in_ents = any(e["text"].lower().strip() == pob_trait_lower for e in sent_ents)
            if not found_in_ents and pob.confidence == "high":
                # High confidence pattern not in entities - add it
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
            "sentence_index": i,
            "sentence_text": sent.text,
            "traits": traits,
            "env_variables": env_vars,
            "numbers": nums,
        }
        
        # Add observations if we found any
        if observations:
            relation_entry["observations"] = observations
        
        relations.append(relation_entry)
    
    rel_path = input_dir / f"{base}_stage3.3_relations.json"
    rel_path.write_text(json.dumps(relations, indent=2), encoding="utf-8")
    
    # Count observations
    obs_count = sum(1 for r in relations if r.get("observations"))
    print(f"[doc] Wrote {len(relations)} sentence groups, {obs_count} with observations to {rel_path}")


def process_directory(input_dir: Path):
    """Process all documents in a directory."""
    print(f"[main] Stage 3.3 dependency pass over {input_dir}")
    
    skel_files = sorted(input_dir.glob("*_stage3_miappe_skeleton.json"))
    if not skel_files:
        print("[main] No skeleton files found, nothing to do")
        return
    
    print("[main] Loading spaCy model en_core_web_md (excluding ner)")
    base_nlp = spacy.load("en_core_web_md", exclude=["ner"])
    
    for skel_path in skel_files:
        base = skel_path.name.replace("_stage3_miappe_skeleton.json", "")
        process_document(base_nlp, base, input_dir)


def main():
    parser = argparse.ArgumentParser(
        description="Stage 3.3: EntityRuler from MIAPPE skeleton + sentence-level trait/env/number groups via dependency parsing + pattern matching."
    )
    parser.add_argument("--input", "-i", required=True, help="Input directory containing *_spacy_text.txt and *_stage3_miappe_skeleton.json.")
    args = parser.parse_args()
    
    input_dir = Path(args.input).expanduser().resolve()
    if not input_dir.is_dir():
        raise SystemExit(f"Input path is not a directory: {input_dir}")
    
    print(f"[cli] INPUT_DIR={input_dir}")
    process_directory(input_dir)


if __name__ == "__main__":
    main()
