#!/usr/bin/env python3
"""build_skeleton.py — MIAPPE skeleton assembly (Stage 3 final step).

Reads:  *_llm_study.json, *_llm_obsunits.json, *_ner_entities.json,
        *_ner_phrases.json, *_ner_vectors.json, *_ner_relations.json
Writes: *_skeleton.json
Log:    skeleton_console.txt
"""
import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

try:
    from rapidfuzz import fuzz, process
except ImportError:
    fuzz = None
    process = None


class TeeLogger:
    """Write output to both stdout and a log file."""
    def __init__(self, log_path: Path):
        self.terminal = sys.stdout
        self.log_file = open(log_path, "w", encoding="utf-8")
        self.log_file.write(f"=== Skeleton Builder Log - {datetime.now().isoformat()} ===\n\n")

    def write(self, message):
        self.terminal.write(message)
        self.log_file.write(message)

    def flush(self):
        self.terminal.flush()
        self.log_file.flush()

    def close(self):
        self.log_file.close()


def _ensure_list(val):
    if val is None:
        return []
    if isinstance(val, list):
        return [v for v in val if v is not None]
    return [val]


def _slugify(text: str) -> str:
    import re
    t = text.strip().lower()
    t = re.sub(r"[^a-z0-9]+", "_", t)
    t = re.sub(r"_+", "_", t).strip("_")
    return t or "var"


def _fuzzy_ontology_lookup(name: str, ontology_lookup: dict, score_cutoff: int = 85):
    if not process or not fuzz or not ontology_lookup or not name:
        return None, None, None
    match = process.extractOne(
        name,
        ontology_lookup.keys(),
        scorer=fuzz.token_set_ratio,
        score_cutoff=score_cutoff,
    )
    if not match:
        return None, None, None
    matched_key, score, _ = match
    return ontology_lookup.get(matched_key), matched_key, score


def enrich_with_fuzzy_ontology(observed: list[dict], ontology_lookup: dict, score_cutoff: int = 85) -> int:
    """Post-hoc fuzzy enrichment for observed_variables using ontology_lookup."""
    if not process or not fuzz:
        print("[obsvar] rapidfuzz not available; skipping fuzzy enrichment")
        return 0
    updates = 0
    for ov in observed:
        if ov.get("traitAccessionNumber"):
            continue
        name = str(ov.get("variableName", "")).strip()
        if not name:
            continue
        ont_info, matched_key, _score = _fuzzy_ontology_lookup(name, ontology_lookup, score_cutoff=score_cutoff)
        if not ont_info or not ont_info.get("id"):
            continue
        ov["traitAccessionNumber"] = ont_info.get("id")
        ov["traitOntologySource"] = ont_info.get("source")
        ov["traitDefinition"] = ont_info.get("definition")
        if matched_key and matched_key.lower() != name.lower():
            aliases = {a.lower() for a in ov.get("aliases", [])}
            if matched_key.lower() not in aliases:
                ov["aliases"].append(matched_key)
        updates += 1
    print(f"[obsvar] Fuzzy-enriched {updates} observed_variables with ontology IDs")
    return updates


def load_stage2(stage2_path: Path):
    """Load Stage 2 JSON. Returns a normalised dict with consistent keys
    regardless of whether the file uses the old curated_metadata schema or
    the new MIAPPE study_metadata schema."""
    print(f"[stage2] Loading stage2 metadata from {stage2_path}")
    data = json.loads(stage2_path.read_text(encoding="utf-8"))

    # New MIAPPE schema
    sm = data.get("study_metadata")
    if sm:
        print("[stage2] Detected new MIAPPE study_metadata schema")

        def _val(field):
            entry = sm.get(field)
            if not entry:
                return None
            if isinstance(entry, dict):
                return entry.get("value")
            return entry

        def _vals(field):
            v = _val(field)
            if v is None:
                return []
            return v if isinstance(v, list) else [v]

        # Build a normalised dict that the rest of build_skeleton can consume
        normed = {}

        # Scientific name: prefer genus+species, fall back to organism NCBI ID
        genus = _val("genus")
        species = _val("species")
        organism = _val("organism")
        if genus and species:
            normed["Scientific Name"] = {"value": [f"{genus} {species}"]}
        elif organism and not str(organism).startswith("NCBITAXON"):
            normed["Scientific Name"] = {"value": [str(organism)]}

        # Organism NCBI ID
        if organism:
            normed["_organism_id"] = str(organism)

        # Geolocation
        site = _vals("siteName")
        country = _vals("locationCountry")
        geo_vals = site + [c for c in country if c not in site]
        if geo_vals:
            normed["Geolocation"] = {"value": geo_vals}

        # Preserve direct study location fields for downstream MIAPPE mapping
        for field in ("locationCountry", "siteName", "locationLatitude",
                      "locationLongitude", "locationAltitude"):
            v = _val(field)
            if v is not None:
                normed[field] = {"value": v}

        # Material source coordinates
        for field in ("biologicalMaterialLatitude", "biologicalMaterialLongitude",
                      "biologicalMaterialAltitude", "materialSourceInstName",
                      "materialSourceDesc"):
            v = _val(field)
            if v is not None:
                normed[field] = v

        # Traits for observed_variables — use variableName as primary (most specific)
        trait_vals = []
        for field in ("variableName", "traitCharacteristic"):
            trait_vals.extend(_vals(field))
        # Also add high-level traitName if variableName is empty
        if not trait_vals:
            trait_vals.extend(_vals("traitName"))
        if trait_vals:
            normed["Phenotypic Traits"] = {"value": trait_vals}

        env_vals = _vals("envParam") + _vals("envParamValue")
        if env_vals:
            normed["Environmental Traits"] = {"value": env_vals}

        # Pass through additional fields for downstream use
        for field in ("investigationTitle", "investigationDescription",
                      "associatedPublication", "submissionDate",
                      "publicReleaseDate", "license", "miappeVersion",
                      "studyTitle", "studyDescription", "studyStartDate",
                      "studyEndDate", "contactInst", "culturalPractice",
                      "expeDesignDesc", "expeDesignType", "obsUnitType",
                      "spatialDistribution", "methodName", "scaleName",
                      "growthFacilityDesc", "growthFacilityType",
                      "obsUnitLevelHierarchy", "personName", "personAffiliation",
                      "personRole", "envParam", "envParamValue",
                      "analysisMethods"):
            v = _val(field)
            if v is not None:
                normed[field] = {"value": v}

        return normed

    # Legacy curated_metadata schema
    curated = data.get("curated_metadata", {})
    if curated:
        print("[stage2] Detected legacy curated_metadata schema")
    return curated


def load_ontology_lookup(entities_path: Path) -> dict[str, dict]:
    """Load ontology ID lookup from NER entities file.

    Returns dict mapping term_lower -> {id, label, definition, source}
    """
    if not entities_path.exists():
        print(f"[onto] No NER entities file at {entities_path}")
        return {}

    print(f"[onto] Loading ontology lookup from {entities_path}")
    entities = json.loads(entities_path.read_text(encoding="utf-8"))

    lookup = {}
    for ent in entities:
        text = ent.get("text", "").strip()
        if not text:
            continue
        key = text.lower()
        ont_id = ent.get("ontology_id")
        if ont_id and key not in lookup:  # Keep first occurrence (higher priority)
            lookup[key] = {
                "id": ont_id,
                "label": ent.get("label"),
                "definition": ent.get("ont_definition"),
                "source": ent.get("ont_source"),
            }

    ont_with_ids = sum(1 for v in lookup.values() if v.get("id"))
    print(f"[onto] Loaded {len(lookup)} unique terms, {ont_with_ids} with ontology IDs")
    return lookup


def build_biological_materials(curated: dict):
    materials = []
    sci = curated.get("Scientific Name")
    if sci and sci.get("value"):
        values = _ensure_list(sci.get("value"))
        if values:
            primary = str(values[0]).strip()
            parts = primary.split()
            genus = parts[0] if parts else None
            species = parts[1] if len(parts) > 1 else None
            organism_id = curated.get("_organism_id")
            if organism_id and str(organism_id).startswith("NCBITAXON:"):
                organism_display = primary
                ncbi_id = organism_id
            else:
                organism_display = organism_id or primary
                ncbi_id = None
            bm = {
                "biologicalMaterialId": "BM_001",
                "organism": organism_display,
                "ncbiTaxonomyId": ncbi_id,
                "genus": genus,
                "species": species,
                "infraspecificName": None,
                "latitude": curated.get("biologicalMaterialLatitude"),
                "longitude": curated.get("biologicalMaterialLongitude"),
                "altitude": curated.get("biologicalMaterialAltitude"),
                "materialSourceId": curated.get("materialSourceInstName"),
                "materialSourceAccessionNumber": None,
                "notes": None,
            }
            geo = curated.get("Geolocation")
            if geo and geo.get("value"):
                bm["notes"] = " | ".join(str(v) for v in _ensure_list(geo.get("value")))
            materials.append(bm)
    if materials:
        print(f"[bio] Created {len(materials)} biological_materials entries")
    else:
        print("[bio] No Scientific Name found; biological_materials empty")
    return materials


def build_investigation_metadata(curated: dict) -> dict:
    """Build a compact investigation-level section from Stage 2 fields."""
    def _get(field):
        entry = curated.get(field)
        return entry.get("value") if isinstance(entry, dict) else entry

    return {
        "investigationTitle": _get("investigationTitle"),
        "investigationDescription": _get("investigationDescription"),
        "associatedPublication": _get("associatedPublication"),
        "submissionDate": _get("submissionDate"),
        "publicReleaseDate": _get("publicReleaseDate"),
        "license": _get("license"),
        "miappeVersion": _get("miappeVersion"),
    }


def build_persons(curated: dict) -> list[dict]:
    """Build person entries from study metadata arrays."""
    def _vals(field):
        entry = curated.get(field)
        value = entry.get("value") if isinstance(entry, dict) else entry
        if value is None:
            return []
        return value if isinstance(value, list) else [value]

    names = _vals("personName")
    affiliations = _vals("personAffiliation")
    roles = _vals("personRole")
    count = max(len(names), len(affiliations), len(roles))
    persons = []
    for i in range(count):
        person = {
            "personName": names[i] if i < len(names) else None,
            "personAffiliation": affiliations[i] if i < len(affiliations) else None,
            "personRole": roles[i] if i < len(roles) else None,
            "personId": None,
            "personEmail": None,
        }
        if any(v not in (None, "", [], {}) for v in person.values()):
            persons.append(person)
    return persons


def build_environment(curated: dict) -> list[dict]:
    """Build environment parameter/value pairs."""
    def _vals(field):
        entry = curated.get(field)
        value = entry.get("value") if isinstance(entry, dict) else entry
        if value is None:
            return []
        return value if isinstance(value, list) else [value]

    params = _vals("envParam")
    values = _vals("envParamValue")
    env = []
    for i, param in enumerate(params):
        env.append({
            "envParam": param,
            "envParamValue": values[i] if i < len(values) else None,
        })
    return env


def decompose_trait_ontology(observed_variables: list[dict], ontology_lookup: dict) -> int:
    """Group 5: decompose traitAccessionNumber into traitEntity (PO) + traitCharacteristic (PATO).

    For each OV that has a CO accession, attempt to split the trait name into:
    - traitEntity: the biological structure (matched against PO terms)
    - traitCharacteristic: the quality being measured (matched against PATO terms)

    Also tries word-level splitting directly on the variableName.
    """
    if not process or not fuzz or not ontology_lookup:
        return 0

    po_lookup = {k: v for k, v in ontology_lookup.items() if str(v.get("id", "")).startswith("PO:")}
    pato_lookup = {k: v for k, v in ontology_lookup.items() if str(v.get("id", "")).startswith("PATO:")}

    if not po_lookup or not pato_lookup:
        return 0

    updated = 0
    for ov in observed_variables:
        # Skip if already decomposed
        if ov.get("traitEntity") and ov.get("traitCharacteristic"):
            continue
        name = str(ov.get("variableName", "")).strip()
        if not name:
            continue

        words = name.lower().split()
        # Try each word (or pair) as entity, rest as characteristic
        best_entity = None
        best_entity_id = None
        best_char = None
        best_char_id = None
        best_score = 0

        for i in range(1, len(words)):
            entity_cand = " ".join(words[:i])
            char_cand = " ".join(words[i:])

            e_info, _, e_score = _fuzzy_ontology_lookup(entity_cand, po_lookup, score_cutoff=80)
            c_info, _, c_score = _fuzzy_ontology_lookup(char_cand, pato_lookup, score_cutoff=80)

            if e_info and c_info:
                combined = (e_score or 0) + (c_score or 0)
                if combined > best_score:
                    best_score = combined
                    best_entity = entity_cand
                    best_entity_id = e_info.get("id")
                    best_char = char_cand
                    best_char_id = c_info.get("id")

        if best_entity:
            ov["traitEntity"] = best_entity
            ov["traitEntityAccessionNumber"] = best_entity_id
            ov["traitCharacteristic"] = best_char
            ov["traitCharacteristicAccessionNumber"] = best_char_id
            updated += 1

    print(f"[trait] Decomposed {updated} observed_variables into entity+characteristic")
    return updated


def build_observed_variables(curated: dict, ontology_lookup: dict = None):
    """Build observed_variables from Stage 2, enriched with ontology IDs."""
    print("[obsvar] Building observed_variables from Stage 2")
    ontology_lookup = ontology_lookup or {}
    observed = []
    term_index = {}
    field_label_map = {
        "Phenotypic Traits": "TRAIT",
        "Environmental Traits": "ENV_VARIABLE",
        "Genetic Traits": "GENE"
    }
    for field_name, label in field_label_map.items():
        entry = curated.get(field_name)
        if not entry:
            print(f"[obsvar] No entry for {field_name}")
            continue
        values = _ensure_list(entry.get("value"))
        if not values:
            print(f"[obsvar] No values for {field_name}")
            continue
        for v in values:
            name = str(v).strip()
            if not name:
                continue
            key = name.lower()
            if key in term_index:
                continue

            # Lookup ontology accession number
            ont_info = ontology_lookup.get(key, {})
            trait_accession = ont_info.get("id")
            matched_key = None
            if not trait_accession:
                fuzzy_info, matched_key, _score = _fuzzy_ontology_lookup(name, ontology_lookup, score_cutoff=85)
                if fuzzy_info:
                    ont_info = fuzzy_info
                    trait_accession = fuzzy_info.get("id")

            var_id = f"V_{_slugify(name)}"
            ov = {
                "variableId": var_id,
                "variableName": name,
                "traitName": name,
                "traitAccessionNumber": trait_accession,
                "traitOntologySource": ont_info.get("source"),
                "traitDefinition": ont_info.get("definition"),
                "methodName": None,
                "methodAccessionNumber": None,
                "scaleName": None,
                "scaleType": None,
                "scaleAccessionNumber": None,
                "source_label": label,
                "source_field": field_name,
                "text_mentions": [],
                "aliases": []
            }
            if matched_key and matched_key.lower() != name.lower():
                ov["aliases"].append(matched_key)
            observed.append(ov)
            term_index[key] = ov

    # Count variables with ontology IDs
    with_ids = sum(1 for ov in observed if ov.get("traitAccessionNumber"))
    print(f"[obsvar] Created {len(observed)} observed_variables, {with_ids} with ontology accession numbers")
    return observed, term_index


def attach_phrasematches(observed, term_index, pm_path: Path | None):
    if pm_path is None or not pm_path.exists():
        print(f"[pm] No PhraseMatcher file at {pm_path}")
        return
    print(f"[pm] Attaching matches from {pm_path}")
    matches = json.loads(pm_path.read_text(encoding="utf-8"))
    count = 0
    ont_updates = 0
    for m in matches:
        text = str(m.get("text", "")).strip()
        if not text:
            continue
        key = text.lower()
        ov = term_index.get(key)
        if not ov:
            continue
        mention = {
            "source": "phrasematcher",
            "label": m.get("label"),
            "span_text": text,
            "start_char": m.get("start_char"),
            "end_char": m.get("end_char"),
            "start_token": m.get("start_token"),
            "end_token": m.get("end_token"),
            "ontology_id": m.get("ontology_id"),
        }
        ov["text_mentions"].append(mention)
        count += 1

        # Update trait accession if not already set and match has ontology ID
        if not ov.get("traitAccessionNumber") and m.get("ontology_id"):
            ov["traitAccessionNumber"] = m.get("ontology_id")
            ov["traitOntologySource"] = m.get("ont_source")
            ont_updates += 1

    print(f"[pm] Attached {count} PhraseMatcher mentions, updated {ont_updates} accession numbers")


def attach_vectors(observed, term_index, vec_path: Path | None, sim_threshold: float = 0.7, alias_threshold: float = 0.8):
    if vec_path is None or not vec_path.exists():
        print(f"[vec] No vector similarity file at {vec_path}")
        return
    print(f"[vec] Attaching vectors from {vec_path}")
    vectors = json.loads(vec_path.read_text(encoding="utf-8"))
    count = 0
    alias_count = 0
    for v in vectors:
        term = str(v.get("term", "")).strip()
        span = str(v.get("span_text", "")).strip()
        sim = float(v.get("similarity", 0.0))
        if not term or not span or sim < sim_threshold:
            continue
        key = term.lower()
        ov = term_index.get(key)
        if not ov:
            continue
        mention = {
            "source": "vector_similarity",
            "label": v.get("label"),
            "term": term,
            "span_text": span,
            "similarity": sim,
            "start_char": v.get("start_char"),
            "end_char": v.get("end_char"),
            "sentence": v.get("sentence")
        }
        ov["text_mentions"].append(mention)
        count += 1
        if sim >= alias_threshold and span.lower() != term.lower():
            aliases = {a.lower() for a in ov.get("aliases", [])}
            if span.lower() not in aliases:
                ov["aliases"].append(span)
                alias_count += 1
    print(f"[vec] Attached {count} vector mentions; added {alias_count} aliases")


def attach_observations(observed, term_index, obs_path: Path | None) -> int:
    """
    Attach structured observations from dependency parsing.

    The observations contain trait-value-unit-method linkages extracted via
    pattern matching and dependency parsing.
    """
    if obs_path is None or not obs_path.exists():
        print(f"[obs] No observations file at {obs_path}")
        return 0

    print(f"[obs] Attaching observations from {obs_path}")

    relations = json.loads(obs_path.read_text(encoding="utf-8"))

    count = 0
    for rel in relations:
        observations = rel.get("observations", [])
        if not observations:
            continue

        for obs in observations:
            trait_text = obs.get("trait", "").strip()
            if not trait_text:
                continue
            trait_key = trait_text.lower()

            # Find matching observed variable
            ov = term_index.get(trait_key)

            # Try partial match if exact not found
            if not ov:
                for key, v in term_index.items():
                    if trait_key in key or key in trait_key:
                        ov = v
                        break

            # Try fuzzy match if still not found
            if not ov and process and fuzz:
                match = process.extractOne(
                    trait_key,
                    term_index.keys(),
                    scorer=fuzz.token_set_ratio,
                    score_cutoff=80,
                )
                if match:
                    matched_key, _score, _idx = match
                    ov = term_index.get(matched_key)

            if ov:
                if "observations" not in ov:
                    ov["observations"] = []

                # Add the observation
                ov["observations"].append({
                    "value": obs.get("value"),
                    "error": obs.get("value_error"),
                    "unit": obs.get("unit"),
                    "method": obs.get("method"),
                    "location": obs.get("location"),
                    "abbreviation": obs.get("abbreviation"),
                    "confidence": obs.get("confidence"),
                    "pattern_name": obs.get("pattern_name", "dependency_parsing"),
                    "sentence": rel.get("sentence_text", "")[:200],
                })
                count += 1

    print(f"[obs] Attached {count} observations to observed_variables")
    return count


def load_obsunit_data(obsunit_path: Path) -> dict:
    """Load obsunits/samples LLM data."""
    if not obsunit_path.exists():
        print(f"[obsunit] No obsunits file at {obsunit_path}")
        return {}

    print(f"[obsunit] Loading observation units/samples from {obsunit_path}")
    return json.loads(obsunit_path.read_text(encoding="utf-8"))


def build_observation_units(obsunit_data: dict) -> list:
    """Build observation_units array from obsunits LLM extraction."""
    units = []
    raw_units = obsunit_data.get("observation_units", [])

    for i, raw in enumerate(raw_units):
        unit = {
            "observationUnitId": f"OU_{i+1:03d}",
            "observationUnitType": raw.get("unit_type"),
            "observationUnitDescription": raw.get("unit_type_definition"),
            "externalId": None,
            "totalCount": raw.get("total_count"),
            "identifierPattern": raw.get("identifier_pattern"),
            "spatialDistribution": raw.get("spatial_info"),
            "factorValues": [],
            "evidence_text": raw.get("evidence_text"),
            "confidence": raw.get("confidence"),
            "notes": raw.get("notes"),
        }

        # Extract factor values from experimental design
        exp_design = obsunit_data.get("experimental_design", {})
        for factor in exp_design.get("factors", []):
            unit["factorValues"].append({
                "factor": factor.get("name"),
                "value": str(factor.get("levels")),
            })

        units.append(unit)

    if units:
        print(f"[obsunit] Created {len(units)} observation units")
    return units


def build_samples(obsunit_data: dict, ontology_lookup: dict = None) -> list:
    """Build samples array from obsunits LLM extraction."""
    ontology_lookup = ontology_lookup or {}
    samples = []
    raw_samples = obsunit_data.get("samples", [])

    for i, raw in enumerate(raw_samples):
        anat_entity = raw.get("anatomical_entity", "")
        anat_accession = raw.get("anatomical_entity_accession")

        if not anat_accession and anat_entity:
            ont_info = ontology_lookup.get(anat_entity.lower(), {})
            if ont_info.get("label") == "PLANT_STRUCTURE":
                anat_accession = ont_info.get("id")

        sample = {
            "sampleId": f"S_{i+1:03d}",
            "sampleType": raw.get("sample_type"),
            "observationUnitId": None,
            "anatomicalEntity": anat_entity,
            "anatomicalEntityAccession": anat_accession,
            "developmentStage": raw.get("development_stage"),
            "developmentStageAccession": None,
            "collectionDate": raw.get("collection_date"),
            "collectionMethod": raw.get("collection_method"),
            "sampleDescription": raw.get("purpose"),
            "samplesPerUnit": raw.get("samples_per_unit"),
            "totalSamples": raw.get("total_samples"),
            "storageMethod": raw.get("storage_method"),
            "externalId": None,
            "evidence_text": raw.get("evidence_text"),
            "confidence": raw.get("confidence", "Medium"),
        }
        samples.append(sample)

    if samples:
        print(f"[samples] Created {len(samples)} samples")
    return samples


def ground_sample_anatomy(samples: list, ontology_lookup: dict) -> int:
    """Post-hoc PO accession grounding for sample anatomicalEntity values."""
    if not samples or not ontology_lookup:
        return 0
    updated = 0
    po_lookup = {
        key: val
        for key, val in ontology_lookup.items()
        if str(val.get("id", "")).startswith("PO:")
    }
    for sample in samples:
        if sample.get("anatomicalEntityAccession"):
            continue
        anat = str(sample.get("anatomicalEntity", "")).strip()
        if not anat:
            continue
        key = anat.lower()
        exact = po_lookup.get(key)
        if exact and exact.get("id"):
            sample["anatomicalEntityAccession"] = exact.get("id")
            updated += 1
            continue
        ont_info, _matched_key, _score = _fuzzy_ontology_lookup(key, po_lookup, score_cutoff=85)
        if ont_info and ont_info.get("id"):
            sample["anatomicalEntityAccession"] = ont_info.get("id")
            updated += 1
    print(f"[samples] Grounded {updated} samples with PO accessions")
    return updated


def link_samples_to_observation_units(samples: list, observation_units: list) -> int:
    """Link samples to observation unit IDs."""
    if not samples or not observation_units:
        return 0
    linked = 0
    ou_types = {
        (ou.get("observationUnitType") or "").strip().lower()
        for ou in observation_units
        if ou.get("observationUnitType")
    }
    if len(ou_types) <= 1:
        ou_id = observation_units[0].get("observationUnitId")
        for sample in samples:
            if not sample.get("observationUnitId"):
                sample["observationUnitId"] = ou_id
                linked += 1
        print(f"[samples] Linked {linked} samples to observation units")
        return linked
    for sample in samples:
        if sample.get("observationUnitId"):
            continue
        desc = (sample.get("sampleDescription") or "").lower()
        anat = (sample.get("anatomicalEntity") or "").lower()
        candidate = f"{desc} {anat}".strip()
        if not candidate:
            continue
        for ou in observation_units:
            ou_type = (ou.get("observationUnitType") or "").lower()
            if not ou_type:
                continue
            if any(word in candidate for word in ou_type.split() if len(word) > 3):
                sample["observationUnitId"] = ou.get("observationUnitId")
                linked += 1
                break
    print(f"[samples] Linked {linked} samples to observation units")
    return linked


def build_experimental_design(obsunit_data: dict) -> dict | None:
    """Extract experimental design info from obsunits data."""
    exp_design = obsunit_data.get("experimental_design")
    if not exp_design:
        return None

    return {
        "design_type": exp_design.get("design_type"),
        "design_type_accession": exp_design.get("design_type_accession"),
        "total_observation_units": exp_design.get("total_observation_units"),
        "replication": exp_design.get("replication"),
        "blocking": exp_design.get("blocking"),
        "factors": exp_design.get("factors"),
        "evidence_text": exp_design.get("evidence_text"),
        "confidence": exp_design.get("confidence"),
    }


def merge_trait_methods(observed_variables: list[dict], term_index: dict, obsunit_data: dict) -> int:
    """Merge methodName/methodDesc/scaleName/scaleType from obsunits LLM into observed_variables."""
    trait_methods = obsunit_data.get("trait_methods", [])
    if not trait_methods:
        return 0
    merged = 0
    for tm in trait_methods:
        trait_name = str(tm.get("traitName", "")).strip()
        if not trait_name:
            continue
        key = trait_name.lower()
        ov = term_index.get(key)
        if not ov and process and fuzz:
            match = process.extractOne(key, term_index.keys(), scorer=fuzz.token_set_ratio, score_cutoff=75)
            if match:
                ov = term_index.get(match[0])
        if not ov:
            continue
        if tm.get("methodName") and not ov.get("methodName"):
            ov["methodName"] = tm["methodName"]
        if tm.get("methodDesc"):
            ov["methodDesc"] = tm["methodDesc"]
        if tm.get("scaleName") and not ov.get("scaleName"):
            ov["scaleName"] = tm["scaleName"]
        if tm.get("scaleType") and not ov.get("scaleType"):
            ov["scaleType"] = tm["scaleType"]
        merged += 1
    print(f"[methods] Merged method/scale data into {merged} observed_variables")
    return merged


def load_ingest_authors(ingest_path: Path | None) -> list[dict]:
    """Load CrossRef author details from ingest JSON (name, affiliations, orcid)."""
    if ingest_path is None or not ingest_path.exists():
        return []
    try:
        data = json.loads(ingest_path.read_text(encoding="utf-8"))
        return data.get("metadata", {}).get("crossref_author_details", [])
    except Exception:
        return []


def build_miappe_skeleton(stage2_path: Path, pm_path: Path | None, vec_path: Path | None, entities_path: Path | None = None, obs_path: Path | None = None, obsunit_path: Path | None = None, ingest_path: Path | None = None):
    """Build MIAPPE skeleton with ontology accession numbers from NER entities.

    Args:
        stage2_path: Path to llm_study JSON file
        pm_path: Path to NER phrases JSON
        vec_path: Path to NER vectors JSON
        entities_path: Path to NER entities JSON (with ontology IDs)
        obs_path: Path to NER relations JSON (from dependency parsing)
        obsunit_path: Path to llm_obsunits JSON
        ingest_path: Path to ingest JSON (for CrossRef author details)
    """
    curated = load_stage2(stage2_path)

    # Load ontology lookup from NER entities
    ontology_lookup = {}
    if entities_path:
        ontology_lookup = load_ontology_lookup(entities_path)

    biological_materials = build_biological_materials(curated)
    investigation_metadata = build_investigation_metadata(curated)
    persons = build_persons(curated)
    environment = build_environment(curated)
    observed_variables, term_index = build_observed_variables(curated, ontology_lookup)
    attach_phrasematches(observed_variables, term_index, pm_path)
    attach_vectors(observed_variables, term_index, vec_path)

    # Attach observations from dependency parsing
    obs_count = attach_observations(observed_variables, term_index, obs_path)
    ont_updates = enrich_with_fuzzy_ontology(observed_variables, ontology_lookup, score_cutoff=85)
    print(f"[obs] Attached {obs_count} observations; added {ont_updates} ontology accessions")

    # Group 5: decompose traits into entity + characteristic
    decompose_trait_ontology(observed_variables, ontology_lookup)

    # Handle obsunits/samples
    observation_units = []
    samples = []
    experimental_design = None
    obsunit_data = {}

    if obsunit_path:
        obsunit_data = load_obsunit_data(obsunit_path)
        if obsunit_data:
            observation_units = build_observation_units(obsunit_data)
            samples = build_samples(obsunit_data, ontology_lookup)
            experimental_design = build_experimental_design(obsunit_data)
            if samples and ontology_lookup:
                ground_sample_anatomy(samples, ontology_lookup)
            if samples and observation_units:
                link_samples_to_observation_units(samples, observation_units)

    # Merge method/scale from obsunits into observed_variables (Group 4)
    if obsunit_data:
        merge_trait_methods(observed_variables, term_index, obsunit_data)

    def _sv(field):
        e = curated.get(field)
        return e.get("value") if isinstance(e, dict) else e

    def _svlist(field):
        v = _sv(field)
        if v is None:
            return None
        return v if isinstance(v, list) else [v]

    # Group 1: CrossRef author details as fallback for personName/personAffiliation
    crossref_authors = load_ingest_authors(ingest_path)
    llm_person_names = _svlist("personName")
    llm_person_affiliations = _svlist("personAffiliation")

    # Prefer LLM-extracted names; fall back to CrossRef
    person_names = llm_person_names or ([a["name"] for a in crossref_authors if a.get("name")] or None)
    # Collect affiliations: LLM first, then CrossRef (flatten per-author affiliation lists)
    crossref_affiliations = list({aff for a in crossref_authors for aff in (a.get("affiliations") or []) if aff})
    person_affiliations = llm_person_affiliations or (crossref_affiliations or None)
    # contactInst: LLM value, or first CrossRef affiliation as fallback
    contact_inst = _sv("contactInst") or (crossref_affiliations[0] if crossref_affiliations else None)

    if crossref_authors:
        print(f"[authors] Loaded {len(crossref_authors)} CrossRef authors; "
              f"{sum(1 for a in crossref_authors if a.get('affiliations'))} with affiliations")

    study_metadata = {
        "investigationTitle": _sv("investigationTitle"),
        "investigationDescription": _sv("investigationDescription"),
        "associatedPublication": _sv("associatedPublication"),
        "submissionDate": _sv("submissionDate"),
        "publicReleaseDate": _sv("publicReleaseDate"),
        "license": _sv("license"),
        "miappeVersion": _sv("miappeVersion"),
        "studyTitle": _sv("studyTitle"),
        "studyDescription": _sv("studyDescription"),
        "studyStartDate": _sv("studyStartDate"),
        "studyEndDate": _sv("studyEndDate"),
        "contactInst": contact_inst,
        "locationCountry": _sv("locationCountry"),
        "siteName": _sv("siteName"),
        "locationLatitude": _sv("locationLatitude"),
        "locationLongitude": _sv("locationLongitude"),
        "locationAltitude": _sv("locationAltitude"),
        "expeDesignDesc": _sv("expeDesignDesc") or (experimental_design.get("evidence_text") if experimental_design else None),
        "organism": biological_materials[0]["organism"] if biological_materials else None,
        "genus": biological_materials[0]["genus"] if biological_materials else None,
        "species": biological_materials[0]["species"] if biological_materials else None,
        "ncbiTaxonomyId": biological_materials[0].get("ncbiTaxonomyId") if biological_materials else None,
        "analysisMethods": _sv("analysisMethods"),
        "expeDesignType": experimental_design.get("design_type") if experimental_design else None,
        "expeDesignTypeAccession": experimental_design.get("design_type_accession") if experimental_design else None,
        # Group 1: person metadata
        "personName": person_names,
        "personAffiliation": person_affiliations,
        "personRole": _sv("personRole"),
        # Group 3: facility/timing/cultural practice
        "growthFacilityDesc": _sv("growthFacilityDesc"),
        "growthFacilityType": _sv("growthFacilityType"),
        "culturalPractice": _sv("culturalPractice"),
        "obsUnitLevelHierarchy": _sv("obsUnitLevelHierarchy"),
        "envParam": _sv("envParam"),
        "envParamValue": _sv("envParamValue"),
    }

    return {
        "investigation": investigation_metadata,
        "study_metadata": study_metadata,
        "persons": persons,
        "biological_materials": biological_materials,
        "environment": environment,
        "observation_units": observation_units,
        "samples": samples,
        "observed_variables": observed_variables,
        "experimental_design": experimental_design,
    }


def process_directory(input_dir: Path):
    print(f"[main] Processing directory {input_dir}")
    stage2_files = sorted(input_dir.glob("*_llm_study.json"))
    legacy_mode = False
    if not stage2_files:
        stage2_files = sorted(input_dir.glob("*_stage2_study_metadata.json"))
        legacy_mode = bool(stage2_files)
    if not stage2_files:
        print(f"[main] No llm_study files in {input_dir}")
        return
    print(f"[main] Found {len(stage2_files)} llm_study files")
    for stage2_path in stage2_files:
        if stage2_path.name.endswith("_llm_study.json"):
            base = stage2_path.name.replace("_llm_study.json", "")
        else:
            base = stage2_path.name.replace("_stage2_study_metadata.json", "")
        print(f"\n[main] Building skeleton for {base}")
        print("=" * 50)

        # Look for NER entities (with ontology IDs)
        entities_path = input_dir / f"{base}_ner_entities.json"
        if not entities_path.exists():
            legacy_entities = input_dir / f"{base}_stage3.0_entities.json"
            if legacy_entities.exists():
                entities_path = legacy_entities
            else:
                print(f"[main] No NER entities file found at {entities_path}")
                entities_path = None

        pm_path = input_dir / f"{base}_ner_phrases.json"
        if not pm_path.exists():
            legacy_pm = input_dir / f"{base}_stage3.1_phrasematches.json"
            pm_path = legacy_pm if legacy_pm.exists() else pm_path
        vec_path = input_dir / f"{base}_ner_vectors.json"
        if not vec_path.exists():
            legacy_vec = input_dir / f"{base}_stage3.2_vectors.json"
            vec_path = legacy_vec if legacy_vec.exists() else vec_path

        # Look for relations from dependency parsing
        obs_path = input_dir / f"{base}_ner_relations.json"
        if not obs_path.exists():
            legacy_obs = input_dir / f"{base}_stage3.3_relations.json"
            obs_path = legacy_obs if legacy_obs.exists() else obs_path

        # Look for obsunits/samples
        obsunit_path = input_dir / f"{base}_llm_obsunits.json"
        if not obsunit_path.exists():
            legacy_obsunit = input_dir / f"{base}_stage2.5_obsunits_samples.json"
            obsunit_path = legacy_obsunit if legacy_obsunit.exists() else None

        # Look for ingest JSON (for CrossRef author details)
        ingest_path = input_dir / f"{base}_ingest.json"
        if not ingest_path.exists():
            legacy_ingest = input_dir / f"{base}_stage1.json"
            ingest_path = legacy_ingest if legacy_ingest.exists() else None

        skeleton = build_miappe_skeleton(stage2_path, pm_path, vec_path, entities_path, obs_path, obsunit_path, ingest_path)
        out_path = input_dir / f"{base}_stage3_miappe_skeleton.json" if legacy_mode else input_dir / f"{base}_skeleton.json"
        out_path.write_text(json.dumps(skeleton, indent=2), encoding="utf-8")
        print(f"[main] Wrote MIAPPE skeleton to {out_path}")


def main():
    parser = argparse.ArgumentParser(description="build_skeleton.py — MIAPPE skeleton builder.")
    parser.add_argument("--input", "-i", required=True, help="Directory containing llm_study + llm_obsunits + ner_* files")
    parser.add_argument("--no-log", action="store_true", help="Disable logging to console.txt")
    args = parser.parse_args()
    input_dir = Path(args.input).expanduser().resolve()
    if not input_dir.is_dir():
        raise SystemExit(f"Input is not a directory: {input_dir}")

    # Setup console logging to file
    logger = None
    if not args.no_log:
        log_path = input_dir / "skeleton_console.txt"
        logger = TeeLogger(log_path)
        sys.stdout = logger

    try:
        print(f"[cli] INPUT_DIR={input_dir}")
        process_directory(input_dir)
    finally:
        if logger:
            sys.stdout = logger.terminal
            logger.close()
            print(f"[cli] Console log saved to {input_dir / 'skeleton_console.txt'}")


if __name__ == "__main__":
    main()
