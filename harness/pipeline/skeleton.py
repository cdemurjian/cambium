#!/usr/bin/env python3
"""skeleton.py — MIAPPE skeleton assembly (Stage 3 final step).

Reads:  *_llm_study.json, optional *_llm_file_enrichment.json or *_llm_obsunits.json,
        *_ner_entities.json, *_ner_phrases.json, *_ner_vectors.json, *_ner_relations.json
Writes: *_skeleton.json
Log:    skeleton_console.txt
"""
import argparse
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from typing import Optional

from dotenv import load_dotenv

# skeleton.py imports nothing from the pipeline package at module scope, and it
# imports .llm lazily inside the aligner — which is AFTER the OPENAI_API_KEY
# guard in align_observed_variables. Without this call the guard always sees an
# unset key and silently skips the LLM residual OV matcher on every run.
load_dotenv()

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


def _field_value(entry):
    """Unwrap the study-LLM ``{"value": X}`` field form to a plain scalar.

    Joins list values with '; ' (the LLM sometimes returns a list of sources);
    returns None for empty/None. Plain (already-unwrapped) values pass through.
    Used where a wrapped study field is copied into a string-typed skeleton field.
    """
    v = entry.get("value") if isinstance(entry, dict) else entry
    if isinstance(v, list):
        v = "; ".join(str(x) for x in v if x is not None) or None
    return v


# A bare ontology accession (e.g. "PO:0009025", "PATO:0001323"). The LLM
# sometimes drops one of these into a human-LABEL field instead of the paired
# *Accession field; _route_accession_in_label re-homes it.
_ACCESSION_RE = re.compile(r"^[A-Z]{2,}:[0-9]+$")


def _route_accession_in_label(row: dict, label_key: str, accession_key: str) -> bool:
    """Re-home a bare ontology accession found in a LABEL field.

    If ``row[label_key]`` is a bare accession (matches ``_ACCESSION_RE``):
      - move it into ``row[accession_key]`` ONLY if that field is empty/None
        (never overwrite an already-populated accession), and
      - clear the label (set ``row[label_key]`` to None) so a bare accession is
        never left masquerading as a human-readable label.

    Returns True if the label was an accession (and was therefore cleared),
    else False. No-op when the label is a real label, missing, or non-string.
    """
    if not isinstance(row, dict):
        return False
    value = row.get(label_key)
    if not isinstance(value, str) or not _ACCESSION_RE.match(value.strip()):
        return False
    acc = value.strip()
    if not row.get(accession_key):
        row[accession_key] = acc
    row[label_key] = None
    return True


def _build_scientific_names(genus: object, species: object, organism: object) -> list[str]:
    """Normalize scalar or list-valued study taxa into scientific-name strings."""
    genus_list = [str(v).strip() for v in _ensure_list(genus) if str(v).strip()]
    species_list = [str(v).strip() for v in _ensure_list(species) if str(v).strip()]
    organism_list = [str(v).strip() for v in _ensure_list(organism) if str(v).strip()]

    names: list[str] = []
    if genus_list and species_list and len(genus_list) == len(species_list):
        names.extend(
            f"{g} {s}".strip()
            for g, s in zip(genus_list, species_list)
            if g and s
        )
    elif organism_list:
        names.extend(organism_list)
    elif genus_list and species_list:
        names.append(f"{genus_list[0]} {species_list[0]}".strip())

    deduped: list[str] = []
    seen: set[str] = set()
    for name in names:
        key = name.lower()
        if key and key not in seen:
            deduped.append(name)
            seen.add(key)
    return deduped


# NCBI taxonomy IDs for common plant species seen in TreeGenes / TPPS papers.
# Used as deterministic backfill before the (network-dependent) NCBI API fallback.
_NCBI_TAXID_BY_ORGANISM: dict[str, str] = {
    "populus trichocarpa": "3694",
    "populus balsamifera": "73824",
    "populus tremula": "3693",
    "populus tremuloides": "3696",
    "populus alba": "43335",
    "populus deltoides": "3696",  # tentative; commonly 3696 collides
    "populus nigra": "3691",
    # Eucalyptus species present in this corpus. Resolved against NCBI eutils
    # (throttled — the live helper silently returns None when rate-limited);
    # "populus trichocarpa" was re-resolved the same way and agreed with the
    # 3694 already here, which cross-validates both sources.
    "eucalyptus caesia": "592793",
    "eucalyptus moluccana": "468242",
    "eucalyptus microcarpa": "648813",
    "eucalyptus grandis": "71139",
    "eucalyptus urophylla": "99020",
    "arabidopsis thaliana": "3702",
    "zea mays": "4577",
    "triticum aestivum": "4565",
    "oryza sativa": "4530",
    "glycine max": "3847",
    "brassica napus": "3708",
    "hordeum vulgare": "4513",
    "solanum lycopersicum": "4081",
    "solanum tuberosum": "4113",
    "vitis vinifera": "29760",
    "eucalyptus grandis": "71139",
    "eucalyptus globulus": "71271",
    "pinus taeda": "3352",
    "pinus radiata": "3347",
    "picea abies": "3329",
    "picea glauca": "3330",
    "medicago truncatula": "3880",
}


def _lookup_ncbi_taxid(organism: object, genus: object = None, species: object = None) -> str | None:
    """Return an NCBI taxonomy ID from the local dictionary if the organism is known."""
    candidates: list[str] = []
    if organism:
        candidates.append(str(organism).strip().lower())
    if genus and species:
        candidates.append(f"{str(genus).strip()} {str(species).strip()}".lower())
    for key in candidates:
        if key in _NCBI_TAXID_BY_ORGANISM:
            return _NCBI_TAXID_BY_ORGANISM[key]
    return None


_HYBRID_MARKERS = ("\u00d7", " x ", " X ")


def _unambiguous_study_organism(study_organism) -> Optional[str]:
    """The study-level organism, but only when it identifies ONE species.

    Returns None for a list (mckown-2017 declares both P. trichocarpa and
    P. balsamifera) and for a hybrid cross (resende-2017 is E. grandis x
    E. urophylla). Stamping one taxid across every row in those cases would be
    fabricating provenance the study never asserted.
    """
    if not study_organism or not isinstance(study_organism, str):
        return None
    if any(m in study_organism for m in _HYBRID_MARKERS):
        return None
    # _field_value joins a multi-organism list with "; ", so mckown-2017 arrives
    # as "Populus trichocarpa; Populus balsamifera". The lookup would miss it
    # anyway, but reject it explicitly rather than relying on that.
    if ";" in study_organism or "," in study_organism:
        return None
    return study_organism


def backfill_ncbi_taxonomy_ids(biological_materials: list[dict],
                               study_organism=None) -> int:
    """Populate biological_material.ncbiTaxonomyId from the local lookup when missing.

    The file-enrichment subagent populates per-row organism inconsistently, so a row
    often has no organism/genus/species to key on. `study_organism` (from
    study_metadata) is used as a fallback for those rows only — a row that carries
    its own organism always wins, so a mixed-species table stays correct.
    """
    if not biological_materials:
        return 0
    fallback = _unambiguous_study_organism(study_organism)
    updates = 0
    from_study = 0
    for bm in biological_materials:
        if bm.get("ncbiTaxonomyId"):
            continue
        taxid = _lookup_ncbi_taxid(bm.get("organism"), bm.get("genus"), bm.get("species"))
        if not taxid and fallback:
            taxid = _lookup_ncbi_taxid(fallback, None, None)
            if taxid:
                from_study += 1
        if taxid:
            bm["ncbiTaxonomyId"] = taxid
            updates += 1
    if from_study:
        print(f"[bio] {from_study} taxonomy ID(s) backfilled from study_metadata "
              f"organism {fallback!r} (row-level organism was absent)")
    if updates:
        print(f"[bio] Backfilled NCBI taxonomy ID on {updates} biological_materials")
    return updates


def _canonical_doi(doi: str | None) -> str:
    """Return a normalised DOI string for comparison: lowercased, doi:-prefix stripped."""
    if not doi:
        return ""
    s = doi.strip().lower()
    if s.startswith("doi:"):
        s = s[4:]
    return s


def attach_publication_as_material_source(
    biological_materials: list[dict],
    associated_publication: str | None,
) -> int:
    """Ensure materialSourceDoi is never self-referential to the publication DOI.

    A biological material's source is a germplasm/data repository, not the
    paper itself.  This function:
      1. Nulls any pre-existing ``materialSourceDoi`` that equals
         ``associated_publication`` (after canonical normalisation: lowercase,
         ``doi:``-prefix stripped).  This handles values arriving from upstream
         LLM output.
      2. Does NOT backfill the pub DOI when ``materialSourceDoi`` is absent —
         the pub DOI is semantically wrong as a material source.

    Mutates ``biological_materials`` in place.  Returns the number of rows
    where a self-referential DOI was cleared.
    """
    if not associated_publication or not biological_materials:
        return 0
    canon_pub = _canonical_doi(associated_publication)
    cleared = 0
    for bm in biological_materials:
        existing = bm.get("materialSourceDoi")
        if existing is not None and _canonical_doi(str(existing)) == canon_pub:
            bm["materialSourceDoi"] = None
            cleared += 1
    if cleared:
        print(
            f"[skeleton] F10: cleared {cleared} self-referential materialSourceDoi "
            f"(was == associatedPublication)"
        )
    return cleared


def _slugify(text: str) -> str:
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
            aliases_list = ov.setdefault("aliases", [])
            aliases = {a.lower() for a in aliases_list}
            if matched_key.lower() not in aliases:
                aliases_list.append(matched_key)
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
        scientific_names = _build_scientific_names(genus, species, organism)
        if scientific_names:
            normed["Scientific Name"] = {"value": scientific_names}

        # Organism NCBI ID
        if organism:
            normed["_organism_id"] = organism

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
                      "obsUnitDesc", "spatialDistribution", "methodName",
                      "scaleName", "growthFacilityDesc", "growthFacilityType",
                      "obsUnitLevelHierarchy", "personName", "personAffiliation",
                      "personRole", "personId", "envParam", "envParamValue",
                      "analysisMethods", "infraspecificName", "variableName",
                      "traitName", "methodRef",
                      "biologicalMaterialPreprocessing", "materialSourceDoi",
                      "materialSourceAccName",
                      "materialSourceLatitude", "materialSourceLongitude",
                      "materialSourceAltitude"):
            # NOTE: materialSourceInstName, materialSourceDesc and the three
            # biologicalMaterial*itude fields are deliberately ABSENT here. They
            # are written unwrapped by the "Material source coordinates" block
            # above; listing them again would rewrap them as {"value": X} and the
            # second write would win. Consumers declare these as scalars
            # (build_biological_materials reads latitude/longitude/altitude raw),
            # so a dict here is what produced the TypeError in
            # relink_observations_from_excerpt. Do not re-add them.
            v = _val(field)
            if v is not None:
                normed[field] = {"value": v}

        # Preserve structured top-level blocks emitted by the new merged
        # CombinedStudyLLMOutput schema so downstream consumers (e.g.
        # build_experimental_design, derive_env_params_from_factors, and the
        # Phase 2 harness-anchor matcher in align_observed_variables) can
        # access them directly. These are passed through unwrapped (not under
        # {"value": ...}) to match downstream consumer expectations.
        for block_field in ("experimental_design", "experimental_factors",
                            "observed_variables"):
            block = data.get(block_field)
            if block:
                normed[block_field] = block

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


def load_seed_ontologies() -> dict[str, dict]:
    """Load seed ontology lookups (M22).

    Returns a dict shaped like load_ontology_lookup's output so
    enrich_with_fuzzy_ontology + decompose_trait_ontology can consume it.
    The key for the accession value is "id" (not "accession") to match
    the existing consumers that call v.get("id").
    """
    from pathlib import Path as _Path

    seed_dir = _Path(__file__).resolve().parent.parent / "resources" / "ontologies"
    lookup: dict[str, dict] = {}
    for filename, ontology_label in (("po_tissues.json", "PO"), ("pato_characteristics.json", "PATO")):
        path = seed_dir / filename
        if not path.exists():
            continue
        data = json.loads(path.read_text())
        for term, accession in data.items():
            lookup[term.lower()] = {
                "id": accession,        # matches load_ontology_lookup shape; consumers use .get("id")
                "accession": accession, # plan M22 alias for forward-compat tests
                "label": term,
                "definition": None,
                "source": "seed",
            }
    return lookup


def build_biological_materials(curated: dict):
    materials = []
    sci = curated.get("Scientific Name")
    if sci and sci.get("value"):
        values = _ensure_list(sci.get("value"))
        organism_ids = _ensure_list(curated.get("_organism_id"))
        ncbi_ids = [str(v).strip() for v in organism_ids if str(v).strip().startswith("NCBITAXON:")]
        for idx, value in enumerate(values, start=1):
            primary = str(value).strip()
            parts = primary.split()
            genus = parts[0] if parts else None
            species = parts[1] if len(parts) > 1 else None
            ncbi_id = ncbi_ids[idx - 1] if idx - 1 < len(ncbi_ids) else (ncbi_ids[0] if len(ncbi_ids) == 1 else None)
            bm = {
                "biologicalMaterialId": f"BM_{idx:03d}",
                "organism": primary,
                "ncbiTaxonomyId": ncbi_id,
                "genus": genus,
                "species": species,
                "infraspecificName": None,
                "latitude": curated.get("biologicalMaterialLatitude"),
                "longitude": curated.get("biologicalMaterialLongitude"),
                "altitude": curated.get("biologicalMaterialAltitude"),
                "materialSourceId": _field_value(curated.get("materialSourceInstName")),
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


def build_investigation_metadata(curated: dict, associated_publication_override: str | None = None) -> dict:
    """Build a compact investigation-level section from Stage 2 fields.

    `associated_publication_override` lets the caller inject the DOI
    already resolved (with ingest fallback) elsewhere in
    build_miappe_skeleton — see M2 in the Phase 2.5c spec.
    """
    def _get(field):
        entry = curated.get(field)
        return entry.get("value") if isinstance(entry, dict) else entry

    return {
        "investigationTitle": _get("investigationTitle"),
        "investigationDescription": _get("investigationDescription"),
        "associatedPublication": associated_publication_override or _get("associatedPublication"),
        "submissionDate": _get("submissionDate"),
        "publicReleaseDate": _get("publicReleaseDate"),
        "license": _get("license"),
        "miappeVersion": _get("miappeVersion") or "1.1",  # M1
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
    ids = _vals("personId")
    count = max(len(names), len(affiliations), len(roles), len(ids))
    persons = []
    for i in range(count):
        person = {
            "personName": names[i] if i < len(names) else None,
            "personAffiliation": affiliations[i] if i < len(affiliations) else None,
            "personRole": roles[i] if i < len(roles) else None,
            "personId": ids[i] if i < len(ids) else None,
            "personEmail": None,
        }
        # Require a name to keep an entry. The LLM frequently emits a flat list of
        # role labels (e.g. ["author", "conceived study", "performed measurements"])
        # that are NOT per-author aligned; without a name we cannot attach them to
        # a real person, so the role-only ghost entry would just produce duplicates
        # alongside CrossRef. The raw role list is still preserved in study_metadata.
        if person.get("personName"):
            persons.append(person)
    return persons


def build_environment(curated: dict) -> list[dict]:
    """Build environment parameter/value pairs.

    Precedence (F4):
    1. Object form (preferred): curated["environment"] list of dicts with an
       "envParam" key — used directly, no zip required.
    2. Derive from experimental_factors: env-typed factors with expeFactorDesc +
       expeFactorValues → one object per (factor, value) pair (param repeated).
    3. Flat fallback (guarded): legacy envParam/envParamValue flat lists — safe
       only when lengths match. When lengths differ, emit each param with
       envParamValue=None rather than pairing a param with the wrong value.

    Composition note: every emitted dict preserves the "envParam" key so that
    _environment_has_real_entries (at the skeleton assembly site) and the
    study_metadata suppression logic keep working unchanged.
    """
    def _vals(field):
        entry = curated.get(field)
        value = entry.get("value") if isinstance(entry, dict) else entry
        if value is None:
            return []
        return value if isinstance(value, list) else [value]

    # --- Path 1: object form ---
    env_objects = curated.get("environment")
    if isinstance(env_objects, list) and env_objects and isinstance(env_objects[0], dict) and "envParam" in env_objects[0]:
        return list(env_objects)

    # --- Path 2: derive from experimental_factors ---
    factors = curated.get("experimental_factors")
    if isinstance(factors, list) and factors:
        derived: list[dict] = []
        for factor in factors:
            if not isinstance(factor, dict):
                continue
            if (factor.get("expeFactorType") or "").strip().lower() != "environment":
                continue
            desc = factor.get("expeFactorDesc")
            if not desc:
                continue
            factor_values = factor.get("expeFactorValues") or []
            if not isinstance(factor_values, list):
                factor_values = [factor_values] if factor_values else []
            if factor_values:
                for v in factor_values:
                    derived.append({"envParam": str(desc), "envParamValue": str(v) if v is not None else None})
            else:
                derived.append({"envParam": str(desc), "envParamValue": None})
        if derived:
            return derived

    # --- Path 3: flat fallback (guarded) ---
    params = _vals("envParam")
    values = _vals("envParamValue")
    env: list[dict] = []
    if len(params) == len(values):
        # Equal lengths → positional pairing is safe (back-compat).
        for param, val in zip(params, values):
            env.append({"envParam": param, "envParamValue": val})
    else:
        # Mismatched lengths → cannot safely pair; emit each param with null
        # value rather than emit a confidently-wrong (param, value) pair.
        for param in params:
            env.append({"envParam": param, "envParamValue": None})
    return env


def derive_env_params_from_factors(experimental_factors: list[dict]) -> tuple[list[str], list[str]]:
    """Recover envParam/envParamValue lists from experimental_factors[type==environment].

    Closes the audit's envParam regression: when the merged study LLM populates
    experimental_factors (structured) but leaves the flat envParam/envParamValue
    catalog fields null, this helper rebuilds them from the structured factors.
    """
    params: list[str] = []
    values: list[str] = []
    for factor in experimental_factors or []:
        if (factor.get("expeFactorType") or "").strip().lower() != "environment":
            continue
        desc = factor.get("expeFactorDesc")
        if desc:
            params.append(str(desc))
        for v in factor.get("expeFactorValues") or []:
            if v:
                values.append(str(v))
    return params, values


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

    # F9(b): justification gate. The fuzzy split at score_cutoff=80 happily maps
    # an OV name onto loosely-related NER-derived terms (e.g. 'thousand kernel
    # weight' -> NER 'kernel'/PO:0030104), inventing semantically-invalid trait
    # accessions. We accept a fuzzy match ONLY when the matched ontology *key*
    # is an EXACT seed-table term — the curated seed lookup is the trustworthy
    # source; NER-derived keys are not. This keeps real seed grounding (e.g.
    # 'leaf'->PO:0025034) while dropping invented guesses.
    #
    # We additionally refuse to re-use the same *generic* (non-seed) accession
    # across distinct variableNames within one call (the suarez 'PATO:0000025
    # twice' pattern). Seed-grounded accessions are exempt from this guard: a
    # real plant part such as 'leaf' legitimately recurs across many traits.
    seed_keys = set(load_seed_ontologies().keys())

    def _is_seed(matched_key) -> bool:
        return bool(matched_key) and str(matched_key).strip().lower() in seed_keys

    assigned_entity_ids: set[str] = set()
    assigned_char_ids: set[str] = set()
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
        best_entity_key = None
        best_char = None
        best_char_id = None
        best_char_key = None
        best_score = 0

        for i in range(1, len(words)):
            entity_cand = " ".join(words[:i])
            char_cand = " ".join(words[i:])

            e_info, e_key, e_score = _fuzzy_ontology_lookup(entity_cand, po_lookup, score_cutoff=80)
            c_info, c_key, c_score = _fuzzy_ontology_lookup(char_cand, pato_lookup, score_cutoff=80)

            if e_info and c_info:
                combined = (e_score or 0) + (c_score or 0)
                if combined > best_score:
                    best_score = combined
                    best_entity = entity_cand
                    best_entity_id = e_info.get("id")
                    best_entity_key = e_key
                    best_char = char_cand
                    best_char_id = c_info.get("id")
                    best_char_key = c_key

        if not best_entity:
            continue

        assigned = False
        # Entity: keep only if the matched key is a seed term (justified). The
        # generic no-reuse guard only blocks non-seed ids — seed parts like
        # 'leaf' may recur freely across distinct traits.
        if (
            _is_seed(best_entity_key)
            and best_entity_id
            and best_entity_id not in assigned_entity_ids
        ):
            ov["traitEntity"] = best_entity
            ov["traitEntityAccessionNumber"] = best_entity_id
            assigned = True
        elif best_entity_id and not _is_seed(best_entity_key):
            # record the unjustified id so a later distinct name can't reuse it
            assigned_entity_ids.add(best_entity_id)
        # Characteristic: same gate, independent of the entity outcome.
        if (
            _is_seed(best_char_key)
            and best_char_id
            and best_char_id not in assigned_char_ids
        ):
            ov["traitCharacteristic"] = best_char
            ov["traitCharacteristicAccessionNumber"] = best_char_id
            assigned = True
        elif best_char_id and not _is_seed(best_char_key):
            assigned_char_ids.add(best_char_id)
        if assigned:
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


def load_file_enrichment_data(file_enrichment_path: Path | None) -> dict:
    """Load supplemental file-enrichment JSON."""
    if file_enrichment_path is None or not file_enrichment_path.exists():
        if file_enrichment_path is not None:
            print(f"[file] No file-enrichment file at {file_enrichment_path}")
        return {}
    print(f"[file] Loading supplemental file enrichment from {file_enrichment_path}")
    return json.loads(file_enrichment_path.read_text(encoding="utf-8"))


def build_biological_materials_from_file_enrichment(file_data: dict) -> list[dict]:
    materials = []
    for row in file_data.get("biological_materials", []) or []:
        materials.append({
            "biologicalMaterialId": row.get("biologicalMaterialId"),
            "organism": row.get("organism"),
            "ncbiTaxonomyId": None,
            "genus": row.get("genus"),
            "species": row.get("species"),
            "infraspecificName": row.get("infraspecificName"),
            "latitude": row.get("biologicalMaterialLatitude"),
            "longitude": row.get("biologicalMaterialLongitude"),
            "altitude": row.get("biologicalMaterialAltitude"),
            # Provenance: where the accession came from. Kept apart from latitude/
            # longitude above (the studied material itself, e.g. the common-garden
            # planting site), as MIAPPE separates them. Previously never read, so
            # 4,179 corpus rows lost coordinates the enrichment had extracted.
            "materialSourceLatitude": row.get("materialSourceLatitude"),
            "materialSourceLongitude": row.get("materialSourceLongitude"),
            "materialSourceAltitude": row.get("materialSourceAltitude"),
            "materialSourceId": row.get("materialSourceInstName") or row.get("materialSourceId"),
            "materialSourceAccessionNumber": row.get("materialSourceAccNumber"),
            "notes": row.get("notes") or row.get("materialSourceDesc"),
            "externalId": row.get("biologicalMaterialExtId") or [],
            "linkedObservationUnitIds": row.get("linkedObservationUnitIds") or [],
            "linkedSampleIds": row.get("linkedSampleIds") or [],
            "evidence_text": row.get("evidence_text"),
            "confidence": row.get("confidence"),
            "source_file": row.get("source_file"),
            "source_sheet": row.get("source_sheet"),
            "row_number": row.get("row_number"),
        })
    if materials:
        print(f"[file] Created {len(materials)} biological_materials from file enrichment")
    return materials


def build_observation_units_from_file_enrichment(file_data: dict) -> list[dict]:
    units = []
    for row in file_data.get("observation_units", []) or []:
        units.append({
            "observationUnitId": row.get("obsUnitId"),
            "observationUnitType": row.get("obsUnitType"),
            "observationUnitDescription": None,
            "externalId": row.get("externalId"),
            "totalCount": None,
            "identifierPattern": None,
            "spatialDistribution": row.get("spatialDistribution"),
            "factorValues": row.get("obsUnitFactorValue") or [],
            "evidence_text": row.get("evidence_text"),
            "confidence": row.get("confidence"),
            "notes": row.get("notes"),
            "linkedBiologicalMaterialIds": row.get("linkedBiologicalMaterialIds") or [],
            "linkedSampleIds": row.get("linkedSampleIds") or [],
            "linkedDataFiles": row.get("linkedDataFiles") or [],
            "source_file": row.get("source_file"),
            "source_sheet": row.get("source_sheet"),
            "row_number": row.get("row_number"),
        })
    if units:
        print(f"[file] Created {len(units)} observation_units from file enrichment")
    return units


def build_samples_from_file_enrichment(file_data: dict) -> list[dict]:
    samples = []
    for row in file_data.get("samples", []) or []:
        linked_ous = row.get("linkedObservationUnitIds") or []
        sample = {
            "sampleId": row.get("sampleId"),
            "sampleType": None,
            "observationUnitId": linked_ous[0] if linked_ous else None,
            "anatomicalEntity": row.get("anatomicalEntity"),
            "anatomicalEntityAccession": None,
            "developmentStage": row.get("developmentStage"),
            "developmentStageAccession": None,
            "collectionDate": row.get("collectionDate"),
            "collectionMethod": None,
            "sampleDescription": row.get("sampleDesc"),
            "samplesPerUnit": None,
            "totalSamples": None,
            "storageMethod": None,
            "externalId": row.get("externalId") or [],
            "evidence_text": row.get("evidence_text"),
            "confidence": row.get("confidence", "Medium"),
            "notes": row.get("notes"),
            "linkedObservationUnitIds": linked_ous,
            "linkedBiologicalMaterialIds": row.get("linkedBiologicalMaterialIds") or [],
            "linkedDataFiles": row.get("linkedDataFiles") or [],
            "source_file": row.get("source_file"),
            "source_sheet": row.get("source_sheet"),
            "row_number": row.get("row_number"),
        }
        # F9(a): re-home a bare ontology accession the LLM put in the
        # anatomicalEntity LABEL into anatomicalEntityAccession; clear the label.
        _route_accession_in_label(sample, "anatomicalEntity", "anatomicalEntityAccession")
        samples.append(sample)
    if samples:
        print(f"[file] Created {len(samples)} samples from file enrichment")
    return samples


def build_observed_variables_from_file_enrichment(file_data: dict) -> tuple[list[dict], dict[str, dict]]:
    observed = []
    term_index = {}
    for row in file_data.get("observed_variables", []) or []:
        name = row.get("variableName") or row.get("traitName")
        if not name:
            continue
        ov = {
            "variableId": row.get("variableId") or f"V_{_slugify(str(name))}",
            "variableName": name,
            "narrative_variableId": row.get("narrative_variableId"),
            "traitName": row.get("traitName") or name,
            "traitAccessionNumber": row.get("traitAccNumber"),
            "traitOntologySource": None,
            "traitDefinition": None,
            "traitEntity": row.get("traitEntity"),
            "traitEntityAccessionNumber": row.get("traitEntityAccessionNumber"),
            "traitCharacteristic": row.get("traitCharacteristic"),
            "traitCharacteristicAccessionNumber": row.get("traitCharacteristicAccessionNumber"),
            "methodName": row.get("methodName"),
            "methodAccessionNumber": row.get("methodAccNumber"),
            "methodDesc": row.get("methodDesc"),
            "scaleName": row.get("scaleName"),
            "scaleType": None,
            "scaleAccessionNumber": row.get("scaleAccNumber"),
            "source_label": "TRAIT",
            "source_field": "file_enrichment",
            "text_mentions": [],
            "aliases": [],
            "linkedObservationUnitIds": row.get("linkedObservationUnitIds") or [],
            "linkedSampleIds": row.get("linkedSampleIds") or [],
            "evidence_text": row.get("evidence_text"),
            "confidence": row.get("confidence"),
            "notes": row.get("notes"),
            "source_file": row.get("source_file"),
            "source_sheet": row.get("source_sheet"),
            "row_number": row.get("row_number"),
        }
        # F9(a): if the LLM put a bare ontology accession in a LABEL field,
        # re-home it into the paired *Accession field and clear the label.
        _route_accession_in_label(ov, "traitEntity", "traitEntityAccessionNumber")
        _route_accession_in_label(ov, "traitCharacteristic", "traitCharacteristicAccessionNumber")
        observed.append(ov)
        term_index[str(name).strip().lower()] = ov
    if observed:
        print(f"[file] Created {len(observed)} observed_variables from file enrichment")
    return observed, term_index


def attach_file_enrichment_observations(observed_variables: list[dict], file_data: dict) -> int:
    """Count file-enrichment observations that match an existing OV.

    File-enrichment observations are the canonical top-level `observations` array; we no
    longer push duplicates under each OV's `observations` field. The per-OV
    `linkedObservationUnitIds` back-reference is populated later by
    `reverse_index_observation_unit_links`.
    """
    if not observed_variables:
        return 0
    term_index = {}
    id_index = {}
    for ov in observed_variables:
        if ov.get("variableId"):
            id_index[str(ov["variableId"]).strip()] = ov
        name = str(ov.get("variableName", "")).strip().lower()
        if name:
            term_index[name] = ov

    count = 0
    for row in file_data.get("observations", []) or []:
        variable_id = row.get("variableId")
        variable_name = str(row.get("variableName", "")).strip().lower()
        target = id_index.get(str(variable_id).strip()) if variable_id else None
        if target is None and variable_name:
            target = term_index.get(variable_name)
        if target is not None:
            count += 1
    if count:
        print(f"[file] Matched {count} file-enrichment observations to observed_variables (top-level canonical)")
    return count


def build_observation_units(obsunit_data: dict) -> list:
    """Build observation_units array from obsunits LLM extraction."""
    units = []
    raw_units = obsunit_data.get("observation_units", [])

    for i, raw in enumerate(raw_units):
        unit = {
            "observationUnitId": f"OU_{i+1:03d}",
            # The obsunit LLM model (ObservationUnitRow) emits camelCase keys;
            # fall back to legacy snake_case for older outputs.
            "observationUnitType": raw.get("obsUnitType", raw.get("unit_type")),
            "observationUnitDescription": raw.get("obsUnitDescription", raw.get("unit_type_definition")),
            "externalId": None,
            "totalCount": raw.get("totalCount", raw.get("total_count")),
            "identifierPattern": raw.get("identifierPattern", raw.get("identifier_pattern")),
            "spatialDistribution": raw.get("spatialDistribution", raw.get("spatial_info")),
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

    def _field(raw: dict, camel: str, snake: str):
        # SampleRow (llm.py) emits camelCase; these reads were snake_case, left over from
        # the pre-F-obs1 prompt. Every read missed, so all 58 obsunit-path samples in the
        # corpus lost sampleType, collectionMethod, developmentStage, samplesPerUnit and
        # totalSamples. build_observation_units got this camelCase-first fix in 6d8e0d2;
        # this function was left behind. snake_case stays as a legacy fallback.
        value = raw.get(camel)
        return value if value is not None else raw.get(snake)

    for i, raw in enumerate(raw_samples):
        anat_entity = _field(raw, "anatomicalEntity", "anatomical_entity") or ""
        anat_accession = _field(raw, "anatomicalEntityAccession", "anatomical_entity_accession")

        if not anat_accession and anat_entity:
            ont_info = ontology_lookup.get(anat_entity.lower(), {})
            if ont_info.get("label") == "PLANT_STRUCTURE":
                anat_accession = ont_info.get("id")

        sample = {
            "sampleId": f"S_{i+1:03d}",
            "sampleType": _field(raw, "sampleType", "sample_type"),
            "observationUnitId": None,
            "anatomicalEntity": anat_entity,
            "anatomicalEntityAccession": anat_accession,
            "developmentStage": _field(raw, "developmentStage", "development_stage"),
            "developmentStageAccession": _field(raw, "developmentStageAccession", "development_stage_accession"),
            "collectionDate": _field(raw, "collectionDate", "collection_date"),
            "collectionMethod": _field(raw, "collectionMethod", "collection_method"),
            "sampleDescription": _field(raw, "sampleDesc", "sample_desc") or raw.get("purpose"),
            "samplesPerUnit": _field(raw, "samplesPerUnit", "samples_per_unit"),
            "totalSamples": _field(raw, "totalSamples", "total_samples"),
            "storageMethod": _field(raw, "storageMethod", "storage_method"),
            "externalId": None,
            "evidence_text": raw.get("evidence_text"),
            "confidence": raw.get("confidence", "Medium"),
            # Transient: consumed and removed by link_samples_by_source_observation_unit.
            "_source_observation_unit": _field(raw, "sourceObservationUnit", "source_observation_unit"),
        }
        samples.append(sample)

    if samples:
        print(f"[samples] Created {len(samples)} samples")
    return samples


def infer_storage_method(*texts: object) -> str | None:
    """Infer a compact storage method from sample/study evidence text."""
    combined = " ".join(str(t) for t in texts if not _is_missing(t)).lower()
    if not combined:
        return None
    if "stored at −10" in combined or "stored at -10" in combined:
        return "frozen"
    if "liquid n2" in combined or "liquid nitrogen" in combined:
        return "frozen"
    if "silica" in combined and "dry" in combined:
        return "silica-dried"
    if "ethanol" in combined:
        return "preserved in ethanol"
    if "buffer" in combined and "preserv" in combined:
        return "preserved in buffer"
    if "cold room" in combined or "4°c" in combined or "4 c" in combined or "refrigerat" in combined:
        return "refrigerated"
    if "on ice" in combined:
        return "on ice"
    if "frozen" in combined or "-80" in combined or "-20" in combined:
        return "frozen"
    if "mounted on slides" in combined:
        return "slide-mounted"
    if "oven-dried" in combined or ("oven" in combined and "dried" in combined):
        return "oven-dried"
    if "dried" in combined:
        return "dried"
    return None


def infer_collection_date(*texts: object) -> str | None:
    """Extract a coarse collection date from sample evidence when present."""
    combined = " ".join(str(t) for t in texts if not _is_missing(t))
    if not combined:
        return None
    explicit_markers = (
        "collected",
        "sampled",
        "harvested",
        "taken",
        "measured",
        "measurement",
        "isolated",
        "rna was isolated",
        "leaves were collected",
        "samples were taken",
    )
    lowered = combined.lower()
    if not any(marker in lowered for marker in explicit_markers):
        return None
    patterns = [
        r"\b(spring|summer|autumn|fall|winter)\s+\d{4}(?:\s*[-–]\s*\d{4})?\b",
        r"\b(January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{4}\b",
        r"\b(first|second|third|fourth)\s+week\s+of\s+(January|February|March|April|May|June|July|August|September|October|November|December)\b",
        r"\b\d{4}(?:\s*[-–]\s*\d{4})\b",
    ]
    for pattern in patterns:
        match = re.search(pattern, combined, flags=re.IGNORECASE)
        if match:
            return match.group(0)
    return None


def enrich_samples_from_study_metadata(samples: list[dict], curated: dict) -> int:
    """Fill missing sample date/storage fields from broader study metadata evidence."""
    if not samples:
        return 0

    def _sv(field):
        e = curated.get(field)
        return e.get("value") if isinstance(e, dict) else e

    preprocessing = _sv("biologicalMaterialPreprocessing")
    start_date = _sv("studyStartDate")
    updates = 0
    for sample in samples:
        if not sample.get("collectionDate"):
            inferred_date = infer_collection_date(
                sample.get("evidence_text"),
                sample.get("collectionMethod"),
                preprocessing,
                start_date,
            )
            if inferred_date:
                sample["collectionDate"] = inferred_date
                updates += 1
        if not sample.get("storageMethod"):
            inferred_storage = infer_storage_method(
                sample.get("evidence_text"),
                sample.get("collectionMethod"),
                preprocessing,
            )
            if inferred_storage:
                sample["storageMethod"] = inferred_storage
                updates += 1
    return updates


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


def infer_samples_from_study_metadata(curated: dict, observation_units: list) -> list[dict]:
    """Synthesize a minimal sample when study metadata clearly implies tissue collection."""
    def _sv(field):
        e = curated.get(field)
        return e.get("value") if isinstance(e, dict) else e

    preprocessing = _sv("biologicalMaterialPreprocessing")
    if _is_missing(preprocessing):
        return []
    text = str(preprocessing)
    lowered = text.lower()

    evidence_markers = (
        "dna extract",
        "dna extraction",
        "rna isolat",
        "rna-seq",
        "rt-pcr",
        "qpcr",
        "sequenc",
        "library",
        "genotyp",
        "leaf tissue",
        "xylem",
        "cambium",
        "wood",
        "leaf samples",
    )
    if not any(marker in lowered for marker in evidence_markers):
        return []
    explicit_collection_markers = (
        "collected",
        "sampled",
        "isolated",
        "extracted",
        "sequenced",
        "library",
    )
    if not any(marker in lowered for marker in explicit_collection_markers):
        return []

    sample_type = "biological material"
    anatomical_entity = None
    anatomical_accession = None
    if "leaf" in lowered:
        sample_type = "leaf tissue"
        anatomical_entity = "vascular leaf"
        anatomical_accession = "PO:0009025"
    elif "xylem" in lowered or "wood" in lowered:
        sample_type = "xylem / wood tissue"
        anatomical_entity = "wood (secondary xylem)"
        anatomical_accession = "PO:0005848"
    elif "root" in lowered:
        sample_type = "root tissue"
        anatomical_entity = "root"
        anatomical_accession = "PO:0009005"

    purpose = None
    if "rna" in lowered:
        purpose = "RNA extraction / sequencing"
    elif "dna" in lowered or "genotyp" in lowered:
        purpose = "DNA extraction / genotyping"
    elif "sequenc" in lowered or "library" in lowered:
        purpose = "sequencing input material"

    return [{
        "sampleId": "S_001",
        "sampleType": sample_type,
        "observationUnitId": observation_units[0].get("observationUnitId") if observation_units else None,
        "anatomicalEntity": anatomical_entity,
        "anatomicalEntityAccession": anatomical_accession,
        "developmentStage": None,
        "developmentStageAccession": None,
        "collectionDate": None,
        "collectionMethod": None,
        "sampleDescription": purpose,
        "samplesPerUnit": None,
        "totalSamples": None,
        "storageMethod": None,
        "externalId": None,
        "evidence_text": text,
        "confidence": "Low",
    }]


_TRAILING_QUALIFIER = re.compile(r"\s*\([^()]*\)\s*$")


def _norm_unit_label(value) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip().lower()


def link_samples_by_source_observation_unit(samples: list, observation_units: list) -> int:
    """Link obsunit-path samples to the unit the model said they came from.

    SampleRow.sourceObservationUnit names the observation unit's TYPE (e.g. "plant (field
    tree / ramet)"), not its generated OU_### id, and it was never read. The fallback
    heuristic then attached every wieghill-2018 sample to OU_001, including the sequencing
    sample (a genotype-unit record) and the RNA-seq samples (potted cuttings).

    Matching, in order, UNIQUE MATCH ONLY: exact type; the same after dropping one trailing
    parenthetical qualifier ("... (implied)"); then a prefix match in either direction.
    Anything ambiguous is left for link_samples_to_observation_units, because a wrong link is
    worse than none. Never overwrites an existing link. Always removes the transient
    `_source_observation_unit` key so it cannot reach the output.
    """
    linked = 0
    units = [
        (ou.get("observationUnitId"), _norm_unit_label(ou.get("observationUnitType")))
        for ou in (observation_units or [])
        if ou.get("observationUnitType")
    ]
    for sample in samples or []:
        source = sample.pop("_source_observation_unit", None)
        if not units or sample.get("observationUnitId") or _is_missing(source):
            continue
        want = _norm_unit_label(source)
        stripped = _norm_unit_label(_TRAILING_QUALIFIER.sub("", want))
        rules = (
            lambda t: t == want,
            lambda t: t == stripped,
            lambda t: t.startswith(want) or want.startswith(t),
        )
        for rule in rules:
            hits = [ou_id for ou_id, label in units if label and rule(label)]
            if len(hits) == 1:
                sample["observationUnitId"] = hits[0]
                linked += 1
                break
            if len(hits) > 1:
                break  # ambiguous at this level: do not fall through to a looser rule
    if linked:
        print(f"[samples] Linked {linked} sample(s) to their source observation unit")
    return linked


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
        sample_type = (sample.get("sampleType") or "").lower()
        candidate = f"{sample_type} {desc} {anat}".strip()
        # Prefer physical plant/tree units for tissue samples
        if any(term in candidate for term in ("leaf", "xylem", "wood", "root", "stem", "tissue", "rna", "dna")):
            for ou in observation_units:
                ou_text = " ".join(
                    str(ou.get(k, "")).lower()
                    for k in ("observationUnitType", "observationUnitDescription", "notes")
                )
                if any(term in ou_text for term in ("plant", "tree", "ramet", "individual", "single-tree")):
                    sample["observationUnitId"] = ou.get("observationUnitId")
                    linked += 1
                    break
        if sample.get("observationUnitId"):
            continue
        # Prefer genotype/accession units for abstract sequencing/genotype records
        if any(term in candidate for term in ("genotype", "library", "sequencing", "snp", "genomic dna", "amplicon")):
            for ou in observation_units:
                ou_text = " ".join(
                    str(ou.get(k, "")).lower()
                    for k in ("observationUnitType", "observationUnitDescription", "notes")
                )
                if any(term in ou_text for term in ("genotype", "clone", "accession", "analytical")):
                    sample["observationUnitId"] = ou.get("observationUnitId")
                    linked += 1
                    break
        if sample.get("observationUnitId"):
            continue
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
        if not sample.get("observationUnitId") and observation_units:
            sample["observationUnitId"] = observation_units[0].get("observationUnitId")
            linked += 1
    print(f"[samples] Linked {linked} samples to observation units")
    return linked


def backfill_observations(observed_variables: list[dict]) -> int:
    """Create minimal observation placeholders when method/scale metadata exists but no observations were linked.

    Skip file-enrichment OVs — their real observations live in the top-level skeleton
    `observations` array, and adding a placeholder here would be misleading.
    """
    if not observed_variables:
        return 0
    updates = 0
    for ov in observed_variables:
        if ov.get("source_field") == "file_enrichment":
            continue
        if ov.get("observations"):
            continue
        method = ov.get("methodName") or ov.get("methodDesc")
        scale = ov.get("scaleName")
        if not method and not scale:
            continue
        ov["observations"] = [{
            "value": None,
            "error": None,
            "unit": scale,
            "method": ov.get("methodName"),
            "location": None,
            "abbreviation": None,
            "confidence": "Low",
            "pattern_name": "skeleton_backfill",
            "sentence": (ov.get("methodDesc") or ov.get("variableName") or "")[:200],
        }]
        updates += 1
    if updates:
        print(f"[obs] Backfilled {updates} minimal observation placeholders from observed variable metadata")
    return updates


def build_experimental_design(obsunit_data: dict) -> dict | None:
    """Build experimental design metadata for the skeleton.

    Accepts both shapes:
    - New CombinedStudyLLMOutput (MIAPPE camelCase): expeDesignType,
      expeDesignTypeAccession, totalObservationUnits, obsUnitLevelHierarchy,
      expeDesignDesc, plus nested blocking/replication objects.
    - Legacy obsunit JSON (snake_case): design_type, design_type_accession,
      total_observation_units, etc.
    """
    if not obsunit_data:
        return None
    ed = obsunit_data.get("experimental_design") or {}
    if not ed:
        return None
    design_type = ed.get("expeDesignType") or ed.get("design_type")
    design_acc = ed.get("expeDesignTypeAccession") or ed.get("design_type_accession")
    total_units = ed.get("totalObservationUnits") or ed.get("total_observation_units")
    return {
        "design_type": design_type,
        "design_type_accession": design_acc,
        "total_observation_units": total_units,
        "obs_unit_level_hierarchy": ed.get("obsUnitLevelHierarchy") or ed.get("obs_unit_level_hierarchy"),
        "exp_design_desc": ed.get("expeDesignDesc") or ed.get("exp_design_desc"),
        "blocking": ed.get("blocking"),
        "replication": ed.get("replication"),
        "factors": ed.get("factors") or obsunit_data.get("experimental_factors") or [],
        "evidence_text": ed.get("evidence_text"),
        "confidence": ed.get("confidence"),
        "notes": ed.get("notes"),
    }


def reconcile_observation_unit_counts(
    experimental_design: "dict | None",
    observation_units: list,
    linkage_notes: list,
) -> None:
    """F5-counts: append one linkage_notes entry comparing expected vs enumerated OUs.

    Appended only when both ``experimental_design.total_observation_units`` and a
    non-empty ``observation_units`` list are available.  Never drops or fabricates
    rows — this is a coverage NOTE only.

    Args:
        experimental_design: skeleton's experimental_design dict (may be None).
        observation_units: the assembled observation_units list.
        linkage_notes: the live ``_file_enrichment_linkage_notes`` list; mutated.
    """
    if not experimental_design:
        return
    expected = experimental_design.get("total_observation_units")
    if expected is None:
        return
    enumerated = len(observation_units) if observation_units else 0
    if enumerated == 0:
        return
    try:
        expected_int = int(float(str(expected).replace(",", "").strip()))
    except (ValueError, TypeError):
        return
    gap = expected_int - enumerated
    linkage_notes.append({
        "scope": "observation_units",
        "note": (
            f"F5-counts: expected {expected_int} total observation units; "
            f"enumerated {enumerated}; gap={gap}"
        ),
        "confidence": "Medium",
    })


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


_NA_VALUE_STRINGS = {"na", "n/a", "nan", "null", "none", "", "-"}

# Regex matches literal placeholder substrings inside parentheses on the
# variableName/traitName/variableId/notes fields. Word-boundary aware
# (requires the parens) so it won't match e.g. "etcetera-trait" or
# "uses e.g. as an abbreviation" without parens.
_HALLUCINATION_TOKENS = re.compile(r"\((example|e\.g\.|etc\.|tbd|placeholder)\)", re.IGNORECASE)


def _is_hallucinated_ov(ov: dict) -> bool:
    """Return True if any OV-name-like field contains a placeholder pattern."""
    for field in ("variableName", "traitName", "variableId", "notes"):
        value = ov.get(field)
        if value and _HALLUCINATION_TOKENS.search(str(value)):
            return True
    return False


# Alias table for normalized OV-name keys. Add an entry ONLY when a new study
# introduces a mismatch class the normalizer can't catch on its own (e.g.
# "h" -> "height", Greek-character substitutions, paper-specific abbreviations
# that don't survive token normalization). Keep this lean; the goal is to
# avoid false alignments from over-broad aliases.
_OV_NAME_ALIASES: dict[str, str] = {
    "h": "height",
    "dbh": "diameteratbreastheight",
    "deltac": "delta13c",       # carbon isotope discrimination
    "d13c": "delta13c",
    "d15n": "delta15n",
    "cn": "cnratio",
    "sg": "sgratio",
    "sla": "specificleafarea",
}


def _normalize_ov_key(name: object) -> str:
    """Lowercase, strip whitespace+punctuation+underscores, then optional alias substitution."""
    if not name:
        return ""
    base = re.sub(r"[\s\W_]+", "", str(name).lower())
    return _OV_NAME_ALIASES.get(base, base)


def dedupe_data_files(rows: list[dict] | None) -> list[dict]:
    """Collapse rows with the same (dataFileLink, file_name) into one row.

    Multi-sheet workbooks (e.g. a single .xlsx with 9 sheets) are sometimes
    emitted as one row per sheet by the harness subagent. Downstream
    consumers expect one row per WORKBOOK, with sheet inventory carried in
    `sheet_names`. This helper merges sheet_names across duplicate rows;
    other fields are taken from the first occurrence.
    """
    if not rows:
        return []
    by_key: dict[tuple, dict] = {}
    pass_through: list[dict] = []
    for row in rows:
        key = (row.get("dataFileLink") or "", row.get("file_name") or "")
        if not any(key):
            pass_through.append(dict(row))
            continue
        existing = by_key.get(key)
        if existing is None:
            merged = dict(row)
            merged["sheet_names"] = list(row.get("sheet_names") or [])
            by_key[key] = merged
            continue
        existing_sheets = set(existing.get("sheet_names") or [])
        new_sheets = set(row.get("sheet_names") or [])
        existing["sheet_names"] = sorted(existing_sheets | new_sheets)
    return list(by_key.values()) + pass_through


_CANONICAL_SOURCE_EXTENSIONS = (".ped", ".map", ".vcf", ".vcf.gz", ".bcf")
_DERIVED_SOURCE_EXTENSIONS = (".meg", ".fasta", ".fas", ".fa", ".nwk", ".tree", ".newick")


ANALYTICAL_SUMMARY_ROLLUP_THRESHOLD = 500


def _coerce_rollup_float(value: object) -> "float | None":
    """Return ``value`` parsed as a finite float, or ``None`` if it cannot be."""
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    # Reject NaN / +-inf without importing math (NaN != NaN; inf is unbounded).
    if parsed != parsed or parsed in (float("inf"), float("-inf")):
        return None
    return parsed


def collapse_oversized_summaries(
    rows: list[dict],
    linkage_notes: list[dict],
    threshold: int = ANALYTICAL_SUMMARY_ROLLUP_THRESHOLD,
) -> list[dict]:
    """Roll up oversized ``analytical_summaries`` groups by ``summaryType`` alone.

    The supplemental file-enrichment stage can pass raw per-cell aggregate
    statistics (heritabilities, pairwise correlations, GWAS p-values, prediction
    accuracies, ...) straight into the skeleton's top-level
    ``analytical_summaries`` array byte-identically. For large studies this
    inflates the skeleton past 100 MB and silently crashes downstream NER.

    These rows are aggregate statistics, not per-individual MIAPPE observations,
    so they are safe to summarize. For each ``summaryType`` group whose size
    exceeds ``threshold`` we emit a single roll-up row (count + numeric
    min/max/mean over parseable values) and record an ``analytical_summaries``
    linkage note. Groups at or under the threshold pass through unchanged.
    First-seen ordering is preserved.

    NOTE: This operates ONLY on analytical_summaries. The ``observations`` array
    (real per-individual data, ``variableName=None``) is never passed here and
    must never be collapsed.
    """
    if len(rows) <= threshold:
        return rows

    # Group by summaryType alone, preserving first-seen order.
    groups: dict[object, list[dict]] = {}
    order: list[object] = []
    for row in rows:
        stype = row.get("summaryType")
        if stype not in groups:
            groups[stype] = []
            order.append(stype)
        groups[stype].append(row)

    collapsed: list[dict] = []
    for stype in order:
        group = groups[stype]
        if len(group) <= threshold:
            collapsed.extend(group)
            continue

        numeric: list[float] = []
        for row in group:
            parsed = _coerce_rollup_float(row.get("value"))
            if parsed is not None:
                numeric.append(parsed)

        value_min = min(numeric) if numeric else None
        value_max = max(numeric) if numeric else None
        value_mean = (sum(numeric) / len(numeric)) if numeric else None

        n_distinct = len({row.get("variableName") for row in group})
        source_file = group[0].get("source_file")

        collapsed.append({
            "summaryType": stype,
            "variableName": f"<rolled up: {n_distinct} variables>",
            "statisticName": "rollup_count",
            "value": len(group),
            "valueMin": value_min,
            "valueMax": value_max,
            "valueMean": value_mean,
            "source_file": source_file,
            "notes": f"collapsed {len(group)} raw rows (audit F1)",
        })
        linkage_notes.append({
            "scope": "analytical_summaries",
            "note": (
                f"F1 roll-up: collapsed {len(group)} '{stype}' rows from "
                f"{source_file!r} into one summary row to prevent skeleton bloat"
            ),
            "confidence": "High",
        })

    return collapsed


def demote_environment_ovs(ovs: list[dict], notes: list[dict]) -> list[dict]:
    """Drop ENV_VARIABLE OVs from narrative_ovs before alignment (F3).

    Environment/management facts (soil type, irrigation regime, trial location,
    etc.) are emitted by ``build_observed_variables`` with
    ``source_label='ENV_VARIABLE'`` because they come from the
    ``'Environmental Traits'`` curated field.  They are not measured variables
    and must not appear in the final ``observed_variables`` array.

    Rules applied in order:
    1. **Primary (safe):** drop any OV whose ``source_label == 'ENV_VARIABLE'``.
       This alone removes all known leaking env rows (guerra: 8/8).
    2. **Fallback rule 2 (belt-and-suspenders):** deliberately NOT implemented.
       Dropping rows where methodName/scaleName/traitEntity are all null would
       over-reach on real-but-unenriched traits that legitimately lack ontology
       grounding at this stage.  Rule 1 is sufficient and safe; rule 2 is
       omitted to avoid false-positive demotion.
    3. **Param/value dedupe:** both param-name rows and their value-string twins
       share ``source_label='ENV_VARIABLE'`` and are therefore both removed by
       rule 1; no additional de-dup step is needed.

    For every dropped row, an audit note is appended to ``notes`` so the
    demotion is traceable in ``linkage_notes``.
    """
    kept: list[dict] = []
    for ov in ovs:
        if ov.get("source_label") == "ENV_VARIABLE":
            notes.append({
                "note": (
                    f"F3: demoted env/factor OV {ov.get('variableId')!r} "
                    f"({ov.get('variableName')!r}) from observed_variables"
                ),
                "source": "skeleton.py:demote_environment_ovs",
            })
        else:
            kept.append(ov)
    return kept


def dedupe_haplotype_bms_when_canonical_present(
    biological_materials: list[dict],
    observation_units: list[dict],
    analytical_summaries: list[dict],
    data_files: list[dict],
    linkage_notes: list[dict],
) -> tuple[list[dict], list[dict], list[dict]]:
    """Demote MEGA/FASTA/Newick-sourced BMs+OUs to analytical_summaries
    when a canonical PLINK/VCF source exists in the same study.

    M21 (F15) defense-in-depth against codex's F4 substring-match escape
    clause. Returns (biological_materials, observation_units,
    analytical_summaries) after demotion; mutates `linkage_notes` in
    place with the dedupe decision.
    """
    has_canonical = any(
        any((df.get("file_name") or "").lower().endswith(ext) for ext in _CANONICAL_SOURCE_EXTENSIONS)
        for df in data_files or []
    )
    if not has_canonical:
        return biological_materials, observation_units, analytical_summaries

    def _is_derived(row: dict) -> bool:
        src = (row.get("source_file") or "").lower()
        return any(src.endswith(ext) for ext in _DERIVED_SOURCE_EXTENSIONS)

    kept_bms = [bm for bm in biological_materials if not _is_derived(bm)]
    demoted_bms = [bm for bm in biological_materials if _is_derived(bm)]
    kept_ous = [ou for ou in observation_units if not _is_derived(ou)]
    demoted_ous = [ou for ou in observation_units if _is_derived(ou)]

    for row in demoted_bms + demoted_ous:
        analytical_summaries.append({
            "summaryType": "other",
            "variableId": "haplotype_sequence_demoted",
            "variableName": "Haplotype sequence (demoted from BM/OU per M21)",
            "value": row.get("biologicalMaterialId") or row.get("obsUnitId"),
            "context": f"demoted from {row.get('source_file')!r}; canonical PLINK/VCF source present",
            "source_file": row.get("source_file"),
            "raw_row_excerpt": row.get("evidence_text"),
        })

    if demoted_bms or demoted_ous:
        linkage_notes.append({
            "scope": "biological_materials",
            "note": f"M21 dedupe: demoted {len(demoted_bms)} BMs + {len(demoted_ous)} OUs sourced from MEGA/FASTA/Newick files to analytical_summaries because a canonical PLINK/VCF source exists in this study",
            "confidence": "High",
        })

    return kept_bms, kept_ous, analytical_summaries


# F6a: full-accession token — captures multi-segment accessions like BESC-15 or CA-01-02
# in their entirety so that CA-01-02 never false-matches a BM keyed on CA-01-01.
_ACCESSION_TOKEN_RE = re.compile(r"[A-Z]{2,}(?:-\d+)+")


def relink_observations_from_excerpt(
    observations: list[dict],
    biological_materials: list[dict],
    linkage_notes: list,
) -> int:
    """Deterministically fill `biologicalMaterialId` on observations where ALL
    link fields (obsUnitId, sampleId, biologicalMaterialId) are null, by
    matching a structured accession token found in `raw_row_excerpt` against
    the enumerated BM table.

    Rules:
    - Build an accession-token → BM-id index from `biologicalMaterialId`,
      `materialSourceId`, and `materialSourceAccessionNumber` (NOT
      `biologicalMaterialExtId` / external JGI IDs which produce 0 matches).
    - For each fully-unlinked observation, regex its `raw_row_excerpt` for
      the first accession token.  If the token maps to EXACTLY ONE distinct
      BM id, set `observation["biologicalMaterialId"]`.  Otherwise leave null.
    - Never drops, collapses, or reorders observations — only fills one field
      on uniquely-matched rows.
    - Appends exactly one entry to `linkage_notes` summarising recovered count
      and residue.
    - Returns the number of observations recovered (may be 0 when BM table
      does not contain the panel individuals referenced in excerpts).
    """
    # --- Build token → BM-id index (keyed on non-external accession fields) ---
    accession_index: dict[str, set[str]] = {}
    for bm in biological_materials:
        bm_id = bm.get("biologicalMaterialId")
        if not bm_id:
            continue
        for field in ("biologicalMaterialId", "materialSourceId", "materialSourceAccessionNumber"):
            val = bm.get(field)
            if not isinstance(val, str):  # defense: a wrapped {"value":...} dict/list must not crash relink
                continue
            m = _ACCESSION_TOKEN_RE.search(val)
            if m:
                accession_index.setdefault(m.group(), set()).add(bm_id)

    # Count all-null obs up front for the warning/note
    all_null_obs = [
        o for o in observations
        if not (o.get("obsUnitId") or o.get("sampleId") or o.get("biologicalMaterialId"))
    ]
    all_null_count = len(all_null_obs)
    if all_null_count:
        print(
            f"[F6a] {all_null_count} observations have obsUnitId/sampleId/biologicalMaterialId "
            f"ALL null — attempting deterministic relink from raw_row_excerpt."
        )

    # --- Relink pass ---
    recovered = 0
    for obs in observations:
        # Skip rows that already carry at least one link
        if obs.get("obsUnitId") or obs.get("sampleId") or obs.get("biologicalMaterialId"):
            continue
        excerpt = obs.get("raw_row_excerpt")
        if not isinstance(excerpt, str):  # defense: non-string excerpt must not crash relink
            continue
        m = _ACCESSION_TOKEN_RE.search(excerpt)
        if not m:
            continue
        token = m.group()
        bm_ids = accession_index.get(token, set())
        if len(bm_ids) == 1:
            obs["biologicalMaterialId"] = next(iter(bm_ids))
            recovered += 1

    residue = all_null_count - recovered
    linkage_notes.append({
        "scope": "observations",
        "note": (
            f"F6a relink: recovered {recovered} observations' biologicalMaterialId from "
            f"raw_row_excerpt; {residue} still unlinked "
            f"(no unique matching BM row in the enumerated table)"
        ),
        "confidence": "High",
    })
    return recovered


def attach_narrative_variableId_deterministically(
    narrative_ovs: list[dict] | None,
    supplemental_ovs: list[dict] | None,
) -> int:
    """Backfill `narrative_variableId` on supplemental OVs where a
    deterministic match against narrative anchors exists.

    Used when a subagent (notably codex) emits supplemental OVs without
    setting `narrative_variableId`. Mutates `supplemental_ovs` in place
    using the same `_normalize_ov_key` + `_OV_NAME_ALIASES` logic as
    `_match_ovs_deterministic`. Returns the number of rows backfilled.
    """
    if not narrative_ovs or not supplemental_ovs:
        return 0

    nar_by_normalized: dict[str, dict] = {}
    for ov in narrative_ovs:
        for src in (ov.get("variableId"), ov.get("variableName")):
            k = _normalize_ov_key(src)
            if k:
                nar_by_normalized.setdefault(k, ov)

    backfilled = 0
    for sov in supplemental_ovs:
        if sov.get("narrative_variableId"):
            continue
        for src in (sov.get("variableId"), sov.get("variableName")):
            k = _normalize_ov_key(src)
            target = nar_by_normalized.get(k)
            if target is not None and target.get("variableId"):
                sov["narrative_variableId"] = target["variableId"]
                backfilled += 1
                break
    if backfilled:
        print(f"[align] Deterministic narrative_variableId backfill: {backfilled} supplemental OVs")
    return backfilled


def _match_ovs_harness_anchor(
    narrative_ovs: list[dict],
    supplemental_ovs: list[dict],
) -> tuple[list[tuple[dict, dict, str]], list[dict], list[dict]]:
    """Layer-0 OV alignment: honor the harness's pre-computed narrative_variableId.

    The Phase 2 file_enrichment harness skill instructs the subagent to set
    `narrative_variableId` on each supplemental observed_variables row when it
    aligns to a narrative anchor in the study JSON. We trust the harness's
    decision and emit each aligned pair as alignment_method="exact_match".

    Lookup strategy for matching the supplemental row's `narrative_variableId`
    string against narrative-side OVs (tried in order, case-insensitive):
    1. Narrative `variableId` exact match.
    2. Narrative `variableName` exact match.
    3. Trailing parenthetical abbreviation inside `variableName`, e.g.
       variableName='Diameter at breast height (DBH)' yields the lookup key
       'DBH'. This is the canonical convention enforced by Phase 1 Tweak 2 in
       `llm_api_prompt.md` and is the path that catches V_*-slugified narrative
       OVs produced by `build_observed_variables`.
    4. Trailing underscore-segment of `variableId`, e.g.
       variableId='V_diameter_at_breast_height_dbh' yields 'dbh'. Backstop for
       narrative OVs without the parenthetical convention.

    Many-to-one is supported (multiple supplementals may anchor on one
    narrative variableId, e.g. evans-2014's 3 site-trait OVs per phenotype
    family).

    Returns (matches, unmatched_narrative, unmatched_supplemental).
    Each match is (narrative_ov, supplemental_ov, "exact_match").
    """
    def _trailing_paren_abbrev(name: object) -> str | None:
        if not name:
            return None
        m = re.search(r"\(([^()]+)\)\s*$", str(name).strip())
        return m.group(1) if m else None

    def _trailing_id_segment(vid: object) -> str | None:
        if not vid:
            return None
        s = str(vid).strip()
        if "_" not in s:
            return None
        return s.rsplit("_", 1)[-1] or None

    def _key(s: object) -> str:
        return str(s).strip().lower() if s else ""

    nar_by_id: dict[str, dict] = {}
    nar_by_name: dict[str, dict] = {}
    nar_by_abbrev: dict[str, dict] = {}
    nar_by_id_tail: dict[str, dict] = {}
    for ov in narrative_ovs or []:
        if ov.get("variableId"):
            nar_by_id.setdefault(_key(ov["variableId"]), ov)
        if ov.get("variableName"):
            nar_by_name.setdefault(_key(ov["variableName"]), ov)
            abbrev = _trailing_paren_abbrev(ov["variableName"])
            if abbrev:
                nar_by_abbrev.setdefault(_key(abbrev), ov)
        id_tail = _trailing_id_segment(ov.get("variableId"))
        if id_tail:
            nar_by_id_tail.setdefault(_key(id_tail), ov)

    matches: list[tuple[dict, dict, str]] = []
    unmatched_sup: list[dict] = []
    matched_nar_ids: set[int] = set()
    for sov in supplemental_ovs or []:
        nvid = sov.get("narrative_variableId")
        if not nvid:
            unmatched_sup.append(sov)
            continue
        k = _key(nvid)
        target = (
            nar_by_id.get(k)
            or nar_by_name.get(k)
            or nar_by_abbrev.get(k)
            or nar_by_id_tail.get(k)
        )
        if target is None:
            # Harness named a narrative anchor we can't resolve. Fall through
            # to later layers rather than discarding the supplemental row.
            unmatched_sup.append(sov)
            continue
        matches.append((target, sov, "exact_match"))
        matched_nar_ids.add(id(target))
    unmatched_nar = [ov for ov in (narrative_ovs or []) if id(ov) not in matched_nar_ids]
    return matches, unmatched_nar, unmatched_sup


def _match_ovs_deterministic(
    narrative_ovs: list[dict],
    supplemental_ovs: list[dict],
) -> tuple[list[tuple[dict, dict, str]], list[dict], list[dict]]:
    """Match OVs by normalized token + alias table.

    Returns (matches, unmatched_narrative, unmatched_supplemental).
    Each match is a tuple (narrative_ov, supplemental_ov, "normalized_token").
    """
    nar_by_key: dict[str, dict] = {}
    for ov in narrative_ovs or []:
        for key_source in (ov.get("variableId"), ov.get("variableName")):
            k = _normalize_ov_key(key_source)
            if k and k not in nar_by_key:
                nar_by_key[k] = ov
    matches: list[tuple[dict, dict, str]] = []
    unmatched_sup: list[dict] = []
    matched_nar_ids: set[int] = set()
    for sov in supplemental_ovs or []:
        target = None
        for key_source in (sov.get("variableId"), sov.get("variableName")):
            k = _normalize_ov_key(key_source)
            target = nar_by_key.get(k)
            if target is not None:
                break
        if target is not None:
            matches.append((target, sov, "normalized_token"))
            matched_nar_ids.add(id(target))
        else:
            unmatched_sup.append(sov)
    unmatched_nar = [ov for ov in (narrative_ovs or []) if id(ov) not in matched_nar_ids]
    return matches, unmatched_nar, unmatched_sup


def _match_ovs_llm_residual(
    unmatched_narrative: list[dict],
    unmatched_supplemental: list[dict],
    model: str = "gpt-5-mini",
) -> list[tuple[dict, dict, str]]:
    """Layer 2 OV alignment: small LLM call for semantic residuals the deterministic matcher missed.

    Sends only OV variableId + variableName (no values), returns alignment list.
    Cost: ~$0.001/skeleton with gpt-5-mini. Defensive: on any error returns [].
    """
    if not unmatched_narrative or not unmatched_supplemental:
        return []
    if not os.environ.get("OPENAI_API_KEY"):
        print("[align] OPENAI_API_KEY not set; skipping LLM residual matcher")
        return []

    # Build compact name/id lists for the LLM
    nar_payload = [
        {"id": ov.get("variableId") or "", "name": ov.get("variableName") or ""}
        for ov in unmatched_narrative
    ]
    sup_payload = [
        {"id": ov.get("variableId") or "", "name": ov.get("variableName") or ""}
        for ov in unmatched_supplemental
    ]

    user_msg = (
        "You will receive two lists of plant-science observed_variables — one "
        "from narrative extraction (List A), one from supplemental-file "
        "extraction (List B). They describe overlapping but differently-named "
        "traits. Return alignment pairs where the two list entries clearly "
        "refer to the SAME measured biological/genomic/genetic trait.\n\n"
        f"List A (narrative):\n{json.dumps(nar_payload, ensure_ascii=False)}\n\n"
        f"List B (supplemental):\n{json.dumps(sup_payload, ensure_ascii=False)}\n\n"
        "Return JSON: {\"alignments\": [{\"narrative_id\": \"...\", "
        "\"supplemental_id\": \"...\", \"confidence\": \"High|Medium|Low\"}]}. "
        "Only emit alignments with confidence Medium or higher. Empty alignments "
        "list is acceptable if nothing is a confident match."
    )
    system_msg = (
        "You are a plant-science metadata curator. You align trait names across "
        "narrative and supplemental-file sources. Respond ONLY with valid JSON."
    )

    try:
        # Lazy import to avoid circular dependency at module load.
        try:
            from .llm import call_openai_structured, OVAlignmentOutput
        except ImportError:
            from llm import call_openai_structured, OVAlignmentOutput

        result = call_openai_structured(
            [
                {"role": "system", "content": system_msg},
                {"role": "user", "content": user_msg},
            ],
            model=model,
            schema=OVAlignmentOutput,
        )
    except Exception as exc:
        print(f"[align] LLM residual matcher failed (returning empty): {exc}")
        return []

    nar_by_id = {ov.get("variableId"): ov for ov in unmatched_narrative if ov.get("variableId")}
    sup_by_id = {ov.get("variableId"): ov for ov in unmatched_supplemental if ov.get("variableId")}
    matches: list[tuple[dict, dict, str]] = []
    for pair in result.alignments:
        if pair.confidence == "Low":
            continue
        nar_ov = nar_by_id.get(pair.narrative_id)
        sup_ov = sup_by_id.get(pair.supplemental_id)
        if nar_ov is None or sup_ov is None:
            continue
        matches.append((nar_ov, sup_ov, "llm_residual"))
    if matches:
        print(f"[align] LLM residual matcher aligned {len(matches)} residual pair(s)")
    return matches


def align_observed_variables(
    narrative_ovs: list[dict],
    supplemental_ovs: list[dict],
) -> tuple[list[tuple[dict, dict, str]], list[dict], list[dict]]:
    """Three-layer alignment: harness anchor → deterministic → LLM residual.

    Layer 0 (harness anchor, Phase 2) consumes the subagent's pre-computed
    narrative_variableId. Residuals fall through to the deterministic
    normalized-token matcher, then to the LLM residual matcher.

    Returns (matches, unmatched_narrative, unmatched_supplemental).
    """
    matches, un_nar, un_sup = _match_ovs_harness_anchor(narrative_ovs, supplemental_ovs)
    if un_nar and un_sup:
        det_matches, un_nar, un_sup = _match_ovs_deterministic(un_nar, un_sup)
        matches.extend(det_matches)
    if un_nar and un_sup:
        residual_matches = _match_ovs_llm_residual(un_nar, un_sup)
        if residual_matches:
            matched_nar_ids = {id(n) for n, _, _ in residual_matches}
            matched_sup_ids = {id(s) for _, s, _ in residual_matches}
            un_nar = [ov for ov in un_nar if id(ov) not in matched_nar_ids]
            un_sup = [ov for ov in un_sup if id(ov) not in matched_sup_ids]
            matches.extend(residual_matches)
    if matches:
        method_counts: dict[str, int] = {}
        for _, _, method in matches:
            method_counts[method] = method_counts.get(method, 0) + 1
        summary = ", ".join(f"{k}={v}" for k, v in sorted(method_counts.items()))
        print(f"[align] Total aligned OV pairs: {len(matches)} ({summary}); "
              f"unmatched narrative={len(un_nar)} supplemental={len(un_sup)}")
    return matches, un_nar, un_sup


def _round_float(value: float) -> object:
    import math
    if math.isnan(value) or math.isinf(value):
        return None
    if value == 0:
        return 0.0
    return float(f"{value:.6g}")


def _sanitize_observation_value(value: object) -> object:
    """Normalize observation values.

    - 'NA'-like strings → None
    - native floats → rounded to 6 sig figs
    - numeric-looking strings (the LLM commonly quotes values like '-0.293113...')
      → parsed and rounded to 6 sig figs as a float
    - other strings → preserved
    """
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        text = value.strip()
        if text.lower() in _NA_VALUE_STRINGS:
            return None
        try:
            num = float(text)
        except ValueError:
            return value
        return _round_float(num)
    if isinstance(value, float):
        return _round_float(value)
    return value


def _sanitize_observations_inplace(observations: list[dict]) -> None:
    """Apply value/error sanitization to every observation row in place."""
    if not observations:
        return
    for obs in observations:
        if not isinstance(obs, dict):
            continue
        if "value" in obs:
            obs["value"] = _sanitize_observation_value(obs["value"])
        if "error" in obs:
            obs["error"] = _sanitize_observation_value(obs["error"])


def reverse_index_observation_unit_links(observed_variables: list[dict], observations: list[dict]) -> int:
    """Populate each OV's linkedObservationUnitIds by reverse-indexing the top-level observations.

    Walks the observations list, groups obsUnitId values per variableId / variableName, and
    merges them into each OV's linkedObservationUnitIds (deduped, sorted, preserving any IDs
    the LLM already supplied).
    """
    if not observed_variables or not observations:
        return 0

    id_index: dict[str, dict] = {}
    name_index: dict[str, dict] = {}
    for ov in observed_variables:
        vid = ov.get("variableId")
        if vid:
            id_index[str(vid).strip()] = ov
        vname = ov.get("variableName")
        if vname:
            name_index[str(vname).strip().lower()] = ov

    buckets: dict[int, set[str]] = {}
    for obs in observations:
        obs_unit = obs.get("obsUnitId")
        if not obs_unit:
            continue
        target = None
        vid = obs.get("variableId")
        if vid:
            target = id_index.get(str(vid).strip())
        if target is None:
            vname = obs.get("variableName")
            if vname:
                target = name_index.get(str(vname).strip().lower())
        if target is None:
            continue
        buckets.setdefault(id(target), set()).add(str(obs_unit).strip())

    updated = 0
    for ov in observed_variables:
        bucket = buckets.get(id(ov))
        if not bucket:
            continue
        existing = ov.get("linkedObservationUnitIds") or []
        seen = {str(v).strip() for v in existing if str(v).strip()}
        added = sorted(bucket - seen)
        if added:
            ov["linkedObservationUnitIds"] = list(existing) + added
            updated += 1
    if updated:
        print(f"[obs] Reverse-indexed observation_unit links onto {updated} observed_variables")
    return updated


def _normalize_author_name(name: object) -> str:
    """Lowercase, drop middle initials, collapse whitespace for fuzzy author matching."""
    if not name:
        return ""
    text = str(name).strip().lower()
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\b[a-z]\.\s*", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _collapse_affiliations(affs: object) -> object:
    """Collapse a CrossRef affiliations list to string when single, drop when empty."""
    if not affs:
        return None
    if isinstance(affs, list):
        cleaned = [a for a in affs if a]
        if not cleaned:
            return None
        return cleaned[0] if len(cleaned) == 1 else cleaned
    return affs


def merge_persons(llm_persons: list[dict], crossref_authors: list[dict]) -> list[dict]:
    """Merge LLM-extracted persons with CrossRef authors by normalized name.

    - LLM persons are kept; matched CrossRef records fill missing personAffiliation / personId.
    - CrossRef authors not matched to any LLM person are appended at the end.
    """
    crossref_idx: dict[str, dict] = {}
    for author in crossref_authors or []:
        key = _normalize_author_name(author.get("name"))
        if key and key not in crossref_idx:
            crossref_idx[key] = author

    matched_keys: set[str] = set()
    merged: list[dict] = []
    for person in llm_persons or []:
        key = _normalize_author_name(person.get("personName"))
        cr = crossref_idx.get(key) if key else None
        if cr:
            matched_keys.add(key)
            if person.get("personAffiliation") in (None, "", [], {}):
                aff = _collapse_affiliations(cr.get("affiliations"))
                if aff is not None:
                    person["personAffiliation"] = aff
            if person.get("personId") in (None, "", [], {}) and cr.get("orcid"):
                person["personId"] = cr["orcid"]
        merged.append(person)

    for key, cr in crossref_idx.items():
        if key in matched_keys:
            continue
        merged.append({
            "personName": cr.get("name"),
            "personAffiliation": _collapse_affiliations(cr.get("affiliations")),
            "personRole": None,
            "personId": cr.get("orcid"),
            "personEmail": None,
        })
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


def extract_crossref_person_ids(crossref_authors: list[dict]) -> list[str]:
    """Extract ORCID-like person identifiers from CrossRef author details."""
    ids = []
    seen = set()
    for author in crossref_authors:
        orcid = author.get("orcid")
        if not orcid:
            continue
        value = str(orcid).strip()
        if not value or value in seen:
            continue
        seen.add(value)
        ids.append(value)
    return ids


def load_ingest_metadata(ingest_path: Path | None) -> dict:
    """Load top-level ingest metadata for deterministic skeleton fallbacks."""
    if ingest_path is None or not ingest_path.exists():
        return {}
    try:
        data = json.loads(ingest_path.read_text(encoding="utf-8"))
        meta = data.get("metadata", {})
        return meta if isinstance(meta, dict) else {}
    except Exception:
        return {}


def load_discovered_links(ingest_path: Path | None) -> list[dict]:
    """Return data["files"]["discovered_links"] from an ingest JSON, or [].

    Does NOT change the return shape of load_ingest_metadata — this is a
    sibling loader that exposes the links array for F10(b) fallback logic.
    """
    if ingest_path is None or not ingest_path.exists():
        return []
    try:
        data = json.loads(ingest_path.read_text(encoding="utf-8"))
        links = data.get("files", {}).get("discovered_links", [])
        return links if isinstance(links, list) else []
    except Exception:
        return []


def fill_data_file_links_from_discovered(
    data_files: list[dict],
    discovered_links: list[dict],
    notes: list | None = None,
) -> int:
    """Fallback: fill null dataFileLink entries from repo data deposits.

    For each ``data_files`` row whose ``dataFileLink`` is None/empty, this
    function looks for a matching repo data deposit in ``discovered_links``
    (those with ``category == "data"``).

    Matching heuristic:
    - If exactly ONE data deposit exists, ALL null rows are filled with it.
    - If MULTIPLE data deposits exist, prefer one whose ``accession`` or
      ``repository`` appears as a substring in the row's ``file_name`` or
      ``source_file``; otherwise use the first data deposit and append a
      ``linkage_note`` documenting the heuristic choice.

    Pre-existing non-null ``dataFileLink`` values are NEVER overwritten.

    Args:
        data_files: list of data-file rows to fill (mutated in place).
        discovered_links: repo deposit records from the ingest JSON.
        notes: optional canonical audit list; when provided, ambiguous
            multi-deposit heuristic fills append a structured entry here
            (in addition to the per-row ``linkage_note`` convenience field).

    Returns the number of rows filled.
    """
    if not data_files or not discovered_links:
        return 0

    data_deposits = [
        lnk for lnk in discovered_links
        if (lnk.get("category") == "data") and (lnk.get("url") or lnk.get("accession"))
    ]
    if not data_deposits:
        return 0

    def _deposit_link(deposit: dict) -> str:
        """Return the canonical URL for a deposit: prefer url, else build from accession."""
        url = deposit.get("url") or ""
        if url:
            return url
        acc = deposit.get("accession") or ""
        return f"https://doi.org/{acc}" if acc else ""

    def _best_deposit(row: dict) -> tuple[dict, str | None]:
        """Return (deposit, heuristic_note) for a null dataFileLink row."""
        if len(data_deposits) == 1:
            return data_deposits[0], None
        # Try substring match on file_name / source_file
        fname = (row.get("file_name") or "").lower()
        sfname = (row.get("source_file") or "").lower()
        for dep in data_deposits:
            acc = (dep.get("accession") or "").lower()
            repo = (dep.get("repository") or "").lower()
            if acc and (acc in fname or acc in sfname):
                return dep, None
            if repo and (repo in fname or repo in sfname):
                return dep, None
        # Fall back to first deposit with a note
        note = (
            f"dataFileLink filled from first of {len(data_deposits)} data deposits "
            f"(no filename/accession substring match); "
            f"deposit url={data_deposits[0].get('url') or data_deposits[0].get('accession')}"
        )
        return data_deposits[0], note

    filled = 0
    for row in data_files:
        if row.get("dataFileLink"):
            continue  # never overwrite
        deposit, note = _best_deposit(row)
        link = _deposit_link(deposit)
        if not link:
            continue
        row["dataFileLink"] = link
        if note:
            file_name = row.get("file_name") or row.get("source_file") or "<unknown>"
            row.setdefault("linkage_note", note)
            # I1: also route the audit note to the canonical channel when provided.
            if notes is not None:
                notes.append({
                    "note": (
                        f"F10: dataFileLink for '{file_name}' attached study-level from "
                        f"{len(data_deposits)} candidate deposits (heuristic)"
                    ),
                    "source": "skeleton.py:fill_data_file_links_from_discovered",
                })
        filled += 1

    if filled:
        print(f"[skeleton] F10: filled {filled} null dataFileLink(s) from discovered_links")
    return filled


def normalize_associated_publication(doi: object) -> str | None:
    """Return DOI in MIAPPE-friendly associatedPublication format."""
    if doi in (None, "", [], {}):
        return None
    text = str(doi).strip()
    if not text:
        return None
    if text.lower().startswith("doi:"):
        return text
    return f"doi:{text}"


def _is_missing(value: object) -> bool:
    return value in (None, "", [], {})


def should_geocode(latitude: object, longitude: object, geocode_enabled: bool = True) -> bool:
    """Gate the (network) Nominatim geocoding hop.

    Geocode only when enabled AND at least one coordinate is missing. Skip entirely
    when both coordinates are already present (no need) or when geocoding is disabled
    (e.g. ``--no-geocode``), avoiding an unnecessary network round-trip. Note 0.0 is a
    valid coordinate (not missing) per ``_is_missing``.
    """
    if not geocode_enabled:
        return False
    return _is_missing(latitude) or _is_missing(longitude)


def _looks_like_range(text: str) -> bool:
    lowered = text.lower()
    return any(token in lowered for token in (" to ", "–", "—", " - ", "range", "between"))


def _single_location_value(*candidates: object) -> object:
    """Pick the first unambiguous location candidate from study/material fields."""
    for candidate in candidates:
        if _is_missing(candidate):
            continue
        if isinstance(candidate, list):
            if len(candidate) != 1:
                continue
            candidate = candidate[0]
            if _is_missing(candidate):
                continue
        if isinstance(candidate, str):
            text = candidate.strip()
            if not text or _looks_like_range(text):
                continue
            return text
        return candidate
    return None


def infer_growth_facility_type(growth_desc: object, design_type: object) -> str | None:
    """Normalize a primary growth facility type from free-text study evidence."""
    parts = []
    if not _is_missing(growth_desc):
        parts.append(str(growth_desc))
    if not _is_missing(design_type):
        parts.append(str(design_type))
    if not parts:
        return None
    text = " ".join(parts).lower()

    if any(term in text for term in ("greenhouse", "glasshouse", "polytunnel")):
        return "greenhouse"
    if any(term in text for term in ("growth chamber", "climate chamber", "controlled environment chamber")):
        return "growth chamber"
    if any(term in text for term in ("laboratory", "lab assay", "petri", "falcon tube", "incubat", "imaged on felt")):
        return "laboratory"
    if any(term in text for term in (
        "common garden",
        "field",
        "field-grown",
        "field grown",
        "plantation",
        "provenance trial",
        "in situ",
        "natural population",
        "natural stand",
        "outdoor",
    )):
        return "field"
    return None


COUNTRY_CODE_LOOKUP = {
    "US": "United States",
    "CA": "Canada",
    "AU": "Australia",
    "CN": "China",
    "FR": "France",
}


GEOCODE_CACHE: dict[tuple[str, str], tuple[float, float] | None] = {}


def normalize_country_for_geocode(country: object) -> str | None:
    if _is_missing(country):
        return None
    text = str(country).strip()
    if not text:
        return None
    return COUNTRY_CODE_LOOKUP.get(text.upper(), text)


def normalize_site_name_for_geocode(site_name: object) -> str | None:
    """Extract a geocodeable place string from a noisy study site description."""
    if _is_missing(site_name):
        return None
    text = str(site_name).strip()
    if not text:
        return None

    lowered = text.lower()
    vague_markers = (
        "unspecified location",
        "multiple sites",
        "various sites",
        "across much of",
        "associated greenhouse population",
        "university of",
        "common garden at the university",
        "ubc",
    )
    if any(marker in lowered for marker in vague_markers):
        return None

    paren_places = re.findall(r"\(([^)]*)\)", text)
    for candidate in paren_places:
        if "," in candidate and len(candidate.split()) <= 8:
            return candidate.strip()

    patterns = [
        r"^([A-Z][A-Za-z.\- ]+,\s*[A-Z]{2,})(?:\b|,)",
        r"\bin\s+([A-Z][A-Za-z.\- ]+(?:,\s*[A-Z][A-Za-z.\- ]+)+)",
        r"\bat\s+([A-Z][A-Za-z.\- ]+(?:,\s*[A-Z][A-Za-z.\- ]+)+)",
    ]
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            return match.group(1).strip()

    cleaned = re.sub(r"\([^)]*\)", "", text)
    cleaned = re.sub(
        r"\b(field replicate of|field locations in|field location in|field-grown|field grown|common garden|outdoor experimental plantation|clone bank|greenhouse|glasshouse|growth chamber|natural field site on|natural field site|natural population|plantation|population)\b",
        " ",
        cleaned,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ,;:-")
    if not cleaned:
        return None
    if any(term in cleaned.lower() for term in ("university", "common garden", "field replicate", "trial site")) and "," not in cleaned:
        return None
    if " and " in cleaned.lower() and "," not in cleaned:
        return None
    if len(cleaned.split()) <= 1 and "," not in cleaned:
        return None
    return cleaned


def geocode_site(site_name: object, country: object) -> tuple[float, float] | None:
    """Geocode a cleaned site/country pair via Nominatim."""
    site = normalize_site_name_for_geocode(site_name)
    country_text = normalize_country_for_geocode(country)
    if not site and not country_text:
        print(f"[geocode] skipped: no usable site_name or country (site={site_name!r}, country={country!r})")
        return None
    if not site or not country_text:
        return None

    key = (site, country_text)
    if key in GEOCODE_CACHE:
        return GEOCODE_CACHE[key]

    query = f"{site}, {country_text}"
    url = "https://nominatim.openstreetmap.org/search?" + urlencode({
        "q": query,
        "format": "jsonv2",
        "limit": 1,
    })
    req = Request(
        url,
        headers={"User-Agent": "ai-metadata-extraction/1.0 (study-metadata-geocoder)"},
    )
    try:
        with urlopen(req, timeout=10) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        if not payload:
            GEOCODE_CACHE[key] = None
            print(f"[geocode] no match: site={site!r}, country={country_text!r}")
            return None
        first = payload[0]
        display = str(first.get("display_name", "")).lower()
        if any(marker in display for marker in ("university", "campus")) and "common garden" in str(site_name).lower():
            GEOCODE_CACHE[key] = None
            return None
        lat = float(first["lat"])
        lon = float(first["lon"])
        GEOCODE_CACHE[key] = (lat, lon)
        return lat, lon
    except Exception as exc:
        print(f"[geocode] error querying Nominatim (site={site!r}, country={country_text!r}): {exc}")
        GEOCODE_CACHE[key] = None
        return None


# Descriptive observed-variable fields. The narrative (paper-derived) side wins when it
# has a value; the supplemental side fills blanks.
_OV_DESCRIPTIVE_FIELDS = (
    "methodName", "methodDesc", "methodRef", "methodAccessionNumber",
    "scaleName", "scaleType", "scaleAccessionNumber",
    "traitEntity", "traitEntityAccessionNumber",
    "traitCharacteristic", "traitCharacteristicAccessionNumber",
)


def _ov_first(*values):
    for value in values:
        if not _is_missing(value):
            return value
    return None


def _ov_trait_name(*ovs: dict) -> Optional[str]:
    """First explicit traitName across the given sides, skipping defaulted copies.

    build_observed_variables_from_file_enrichment defaults traitName to the variable name
    (`row.get("traitName") or name`); 61 of the 471 corpus values are such copies. A copied
    name asserts a trait the source never named, so it is not surfaced.
    """
    names = {str(o.get("variableName") or "").strip().lower() for o in ovs if o}
    for ov in ovs:
        if not ov:
            continue
        trait = ov.get("traitName")
        if _is_missing(trait) or str(trait).strip().lower() in names:
            continue
        return trait
    return None


def _ov_aligned_entry(narrative_ov: dict, supplemental_ov: dict, method: str) -> dict:
    """Merge a narrative observed variable with its aligned supplemental counterpart.

    Previously nested inside build_miappe_skeleton, where it copied every descriptive field
    from the narrative side only and never emitted traitName or the trait/method/scale
    accession numbers. The 2026-09-14 completeness reviews found traitName empty on 471 of
    491 corpus observed variables while the value sat in sources.supplemental, and
    resende-2017 losing method and scale for its deposited traits. The narrative side still
    wins when it has a value; the supplemental side now fills blanks.
    """
    entry = {
        "variableId": supplemental_ov.get("variableId") or narrative_ov.get("variableId"),
        "variableName": narrative_ov.get("variableName") or supplemental_ov.get("variableName"),
        "narrative_variableId": (
            supplemental_ov.get("narrative_variableId") or narrative_ov.get("variableId")
        ),
        "traitName": _ov_trait_name(narrative_ov, supplemental_ov),
    }
    for field in _OV_DESCRIPTIVE_FIELDS:
        entry[field] = _ov_first(narrative_ov.get(field), supplemental_ov.get(field))
    # traitAccessionNumber: EXTRACTED values only (the supplemental side). The narrative
    # side's value is skeleton's own fuzzy ontology guess on the variable name
    # (_fuzzy_ontology_lookup / NER mention matching) -- all 272 corpus values came from
    # there, none from extraction, and re-scoring found half of those checked wrong
    # (screened pulp yield -> a GRAPEVINE yield term, wood density -> an anatomy term).
    # The guess stays in sources.narrative for audit; it is not surfaced as an accession.
    entry["traitAccessionNumber"] = _ov_first(supplemental_ov.get("traitAccessionNumber"))
    entry.update({
        "linkedObservationUnitIds": supplemental_ov.get("linkedObservationUnitIds") or [],
        "linkedSampleIds": supplemental_ov.get("linkedSampleIds") or [],
        "source_file": supplemental_ov.get("source_file"),
        "source_sheet": supplemental_ov.get("source_sheet"),
        "row_number": supplemental_ov.get("row_number"),
        "alignment_method": method,
        "sources": {"narrative": narrative_ov, "supplemental": supplemental_ov},
    })
    return entry


def _ov_solo_entry(ov: dict, side: str) -> dict:
    """An observed variable present on one side only. See _ov_aligned_entry."""
    entry = {
        "variableId": ov.get("variableId"),
        "variableName": ov.get("variableName"),
        "narrative_variableId": (
            ov.get("variableId") if side == "narrative" else ov.get("narrative_variableId")
        ),
        "traitName": _ov_trait_name(ov),
    }
    for field in _OV_DESCRIPTIVE_FIELDS:
        entry[field] = ov.get(field)
    # See _ov_aligned_entry: only an extracted (supplemental) accession is surfaced.
    entry["traitAccessionNumber"] = (
        _ov_first(ov.get("traitAccessionNumber")) if side == "supplemental" else None
    )
    entry.update({
        "linkedObservationUnitIds": ov.get("linkedObservationUnitIds") or [],
        "linkedSampleIds": ov.get("linkedSampleIds") or [],
        "source_file": ov.get("source_file"),
        "source_sheet": ov.get("source_sheet"),
        "row_number": ov.get("row_number"),
        "alignment_method": f"{side}_only",
        "sources": {
            "narrative": ov if side == "narrative" else None,
            "supplemental": ov if side == "supplemental" else None,
        },
    })
    return entry


def build_miappe_skeleton(stage2_path: Path, pm_path: Path | None, vec_path: Path | None, entities_path: Path | None = None, obs_path: Path | None = None, obsunit_path: Path | None = None, ingest_path: Path | None = None, file_enrichment_path: Path | None = None, geocode_enabled: bool = True):
    """Build MIAPPE skeleton with ontology accession numbers from NER entities.

    Args:
        stage2_path: Path to llm_study JSON file
        pm_path: Path to NER phrases JSON
        vec_path: Path to NER vectors JSON
        entities_path: Path to NER entities JSON (with ontology IDs)
        obs_path: Path to NER relations JSON (from dependency parsing)
        obsunit_path: Path to llm_obsunits JSON
        ingest_path: Path to ingest JSON (for CrossRef author details)
        file_enrichment_path: Path to llm_file_enrichment JSON
    """
    curated = load_stage2(stage2_path)
    file_enrichment_data = load_file_enrichment_data(file_enrichment_path)

    # Load ontology lookup: seed tables first (M22), then NER-derived entries override/supplement
    ontology_lookup = load_seed_ontologies()
    if entities_path:
        # NER-derived ontology entries override / supplement the seed lookups
        ontology_lookup.update(load_ontology_lookup(entities_path))

    biological_materials = build_biological_materials_from_file_enrichment(file_enrichment_data)
    if not biological_materials:
        biological_materials = build_biological_materials(curated)
    # Pass the study-level organism as a fallback: the file-enrichment subagent
    # populates per-row organism inconsistently (present on mckown-2013/-2017/-2018,
    # absent on geraldes-2013/-2014, jordan-2017, bezemer-2016...), and without it
    # the lookup has nothing to key on. Rows carrying their own organism still win.
    # NOTE: load_stage2 stores the organism under "_organism_id", NOT "organism"
    # (the key name is a misnomer — it holds the name, e.g. "Populus trichocarpa").
    # Reading curated["organism"] silently yields None for every study.
    backfill_ncbi_taxonomy_ids(
        biological_materials,
        study_organism=_field_value(curated.get("_organism_id")),
    )
    persons = build_persons(curated)
    environment = build_environment(curated)
    # Build the two OV sources independently and align them via the
    # three-layer pipeline (deterministic + LLM-residual). The Option B
    # nested-sources shape is emitted at the end of this block.
    narrative_ovs_raw, term_index = build_observed_variables(curated, ontology_lookup)
    # The merged study LLM may also populate a structured `observed_variables`
    # key directly. Append any extras not already covered by build_observed_variables.
    extra_narrative = curated.get("observed_variables") or []
    if isinstance(extra_narrative, list):
        seen_names = {str(ov.get("variableName") or "").strip().lower() for ov in narrative_ovs_raw if ov.get("variableName")}
        seen_ids = {str(ov.get("variableId") or "").strip().lower() for ov in narrative_ovs_raw if ov.get("variableId")}
        for ov in extra_narrative:
            if not isinstance(ov, dict):
                continue
            name_key = str(ov.get("variableName") or "").strip().lower()
            id_key = str(ov.get("variableId") or "").strip().lower()
            if name_key and name_key in seen_names:
                continue
            if id_key and id_key in seen_ids:
                continue
            if name_key or id_key:
                narrative_ovs_raw.append(ov)
                if name_key:
                    seen_names.add(name_key)
                if id_key:
                    seen_ids.add(id_key)
            else:
                # OV has neither variableName nor variableId — record the drop instead of silently skipping
                file_enrichment_data.setdefault("linkage_notes", []).append({
                    "note": "dropped: merged study OV had neither variableName nor variableId",
                    "source": "skeleton.py:build_miappe_skeleton narrative-append",
                })
    supplemental_ovs_raw, _file_ov_term_index = build_observed_variables_from_file_enrichment(file_enrichment_data)

    # Hallucination guard — drop placeholder OVs and record in linkage_notes.
    _file_enrichment_linkage_notes = list(file_enrichment_data.get("linkage_notes") or [])
    narrative_ovs: list[dict] = []
    for ov in narrative_ovs_raw:
        if isinstance(ov, dict) and _is_hallucinated_ov(ov):
            _file_enrichment_linkage_notes.append({
                "note": f"dropped: hallucination guard matched in narrative OV variableName={ov.get('variableName')!r}",
                "source": "skeleton.py:_is_hallucinated_ov",
            })
            continue
        if isinstance(ov, dict):
            narrative_ovs.append(ov)
    supplemental_ovs: list[dict] = []
    for ov in supplemental_ovs_raw:
        if isinstance(ov, dict) and _is_hallucinated_ov(ov):
            _file_enrichment_linkage_notes.append({
                "note": f"dropped: hallucination guard matched in supplemental OV variableName={ov.get('variableName')!r}",
                "source": "skeleton.py:_is_hallucinated_ov",
            })
            continue
        if isinstance(ov, dict):
            supplemental_ovs.append(ov)

    # F3: Demote ENV_VARIABLE OVs (Environmental Traits leaking as fake
    # observed_variables) BEFORE enrichment/decomposition/alignment so they
    # never appear in the final skeleton.
    narrative_ovs = demote_environment_ovs(narrative_ovs, _file_enrichment_linkage_notes)

    # Build NER side helpers (phrasematch, vector, observations, fuzzy
    # ontology, trait decomposition) on the narrative OVs so we don't lose
    # the existing ontology enrichment behavior. The narrative side is the
    # primary place ontology grounding flows through.
    attach_phrasematches(narrative_ovs, term_index, pm_path)
    attach_vectors(narrative_ovs, term_index, vec_path)
    obs_count = attach_observations(narrative_ovs, term_index, obs_path)
    ont_updates = enrich_with_fuzzy_ontology(narrative_ovs, ontology_lookup, score_cutoff=85)
    print(f"[obs] Attached {obs_count} observations; added {ont_updates} ontology accessions")
    # Group 5: decompose traits into entity + characteristic.
    decompose_trait_ontology(narrative_ovs, ontology_lookup)
    # Attach file-enrichment observations to the supplemental side as well so
    # supplemental_ov.observations is populated before alignment.
    attach_file_enrichment_observations(supplemental_ovs, file_enrichment_data)

    # Deterministic narrative_variableId backfill — needed for codex subagent
    # outputs which never set this field, regardless of model version.
    attach_narrative_variableId_deterministically(narrative_ovs, supplemental_ovs)

    # Align narrative <-> supplemental.
    aligned_pairs, unmatched_narrative, unmatched_supplemental = align_observed_variables(
        narrative_ovs, supplemental_ovs
    )

    # Emit Option B shape: one observed_variables array. Each aligned entry
    # has top-level fields chosen by precedence (narrative for method/scale/
    # trait ontology, supplemental for variableId/linkage/source-provenance)
    # and preserves both source views under `sources.narrative` /
    # `sources.supplemental` so no evidence is lost.
    final_observed_variables: list[dict] = []

    for nar, sup, method in aligned_pairs:
        final_observed_variables.append(_ov_aligned_entry(nar, sup, method))
    for ov in unmatched_narrative:
        final_observed_variables.append(_ov_solo_entry(ov, "narrative"))
    for ov in unmatched_supplemental:
        final_observed_variables.append(_ov_solo_entry(ov, "supplemental"))

    observed_variables = final_observed_variables

    # Handle obsunits/samples
    observation_units = build_observation_units_from_file_enrichment(file_enrichment_data)
    samples = build_samples_from_file_enrichment(file_enrichment_data)
    experimental_design = None
    obsunit_data = {}

    if obsunit_path and (not observation_units or not samples):
        obsunit_data = load_obsunit_data(obsunit_path)
        if obsunit_data:
            if not observation_units:
                observation_units = build_observation_units(obsunit_data)
            if not samples:
                samples = build_samples(obsunit_data, ontology_lookup)
            if not samples:
                samples = infer_samples_from_study_metadata(curated, observation_units)
                if samples:
                    print(f"[samples] Synthesized {len(samples)} fallback sample(s) from study metadata")
            # Prefer the merged study JSON's experimental_design + experimental_factors
            # (the new CombinedStudyLLMOutput shape) when present; fall back to legacy obsunit JSON.
            if curated.get("experimental_design") or curated.get("experimental_factors"):
                experimental_design = build_experimental_design(curated)
            else:
                experimental_design = build_experimental_design(obsunit_data)
            if samples and ontology_lookup:
                ground_sample_anatomy(samples, ontology_lookup)
            if samples:
                enriched = enrich_samples_from_study_metadata(samples, curated)
                if enriched:
                    print(f"[samples] Enriched {enriched} sample date/storage field(s) from study metadata")
            if samples:
                # The model's own sample->unit link first (unique match only); the
                # heuristic below then fills whatever is still unlinked. Called whenever
                # samples exist so the transient source key is always stripped.
                link_samples_by_source_observation_unit(samples, observation_units)
            if samples and observation_units:
                link_samples_to_observation_units(samples, observation_units)

    # Fallback for the new pipeline (no obsunit file): pull experimental_design
    # from the merged study JSON's top-level shape when it's populated.
    if experimental_design is None and (
        curated.get("experimental_design") or curated.get("experimental_factors")
    ):
        experimental_design = build_experimental_design(curated)

    # Merge method/scale from obsunits into observed_variables (Group 4)
    if obsunit_data:
        merge_trait_methods(observed_variables, term_index, obsunit_data)
        backfill_observations(observed_variables)

    def _sv(field):
        e = curated.get(field)
        return e.get("value") if isinstance(e, dict) else e

    def _svlist(field):
        v = _sv(field)
        if v is None:
            return None
        return v if isinstance(v, list) else [v]

    # Group 1: merge LLM persons with CrossRef author details by normalized name + ORCID.
    ingest_metadata = load_ingest_metadata(ingest_path)
    crossref_authors = load_ingest_authors(ingest_path)
    if crossref_authors:
        print(f"[authors] Loaded {len(crossref_authors)} CrossRef authors; "
              f"{sum(1 for a in crossref_authors if a.get('affiliations'))} with affiliations")

    persons = merge_persons(persons, crossref_authors)

    # Re-aggregate names/affiliations/ids from merged persons for study_metadata fields.
    person_names = [p["personName"] for p in persons if p.get("personName")] or None
    affiliations_flat: list[str] = []
    seen_affs: set[str] = set()
    for p in persons:
        aff = p.get("personAffiliation")
        candidates = aff if isinstance(aff, list) else ([aff] if aff else [])
        for item in candidates:
            text = str(item).strip()
            if text and text not in seen_affs:
                seen_affs.add(text)
                affiliations_flat.append(item)
    person_affiliations = affiliations_flat or None
    person_ids = [p["personId"] for p in persons if p.get("personId")] or None
    contact_inst = _sv("contactInst") or (person_affiliations[0] if person_affiliations else None)

    associated_publication = _sv("associatedPublication") or normalize_associated_publication(ingest_metadata.get("doi"))
    # Moved from earlier in the function (M2: thread ingest-DOI fallback into investigation block):
    investigation_metadata = build_investigation_metadata(
        curated,
        associated_publication_override=associated_publication,
    )
    # M6: backfill materialSourceDoi for BMs introduced by this paper
    attach_publication_as_material_source(biological_materials, associated_publication)
    location_latitude = _single_location_value(
        _sv("locationLatitude"),
        _sv("materialSourceLatitude"),
        _sv("biologicalMaterialLatitude"),
    )
    location_longitude = _single_location_value(
        _sv("locationLongitude"),
        _sv("materialSourceLongitude"),
        _sv("biologicalMaterialLongitude"),
    )
    location_altitude = _single_location_value(
        _sv("locationAltitude"),
        _sv("materialSourceAltitude"),
        _sv("biologicalMaterialAltitude"),
    )
    if should_geocode(location_latitude, location_longitude, geocode_enabled):
        geocoded = geocode_site(_sv("siteName"), _sv("locationCountry"))
        if geocoded:
            if _is_missing(location_latitude):
                location_latitude = geocoded[0]
            if _is_missing(location_longitude):
                location_longitude = geocoded[1]
    growth_facility_desc = _sv("growthFacilityDesc")
    growth_facility_type = _sv("growthFacilityType") or infer_growth_facility_type(
        growth_facility_desc,
        experimental_design.get("design_type") if experimental_design else None,
    )

    organism_values = sorted({bm.get("organism") for bm in biological_materials if bm.get("organism")})
    genus_values = sorted({bm.get("genus") for bm in biological_materials if bm.get("genus")})
    species_values = sorted({bm.get("species") for bm in biological_materials if bm.get("species")})
    ncbi_values = sorted({bm.get("ncbiTaxonomyId") for bm in biological_materials if bm.get("ncbiTaxonomyId")}, key=str)

    # Recover envParam / envParamValue from experimental_factors when the LLM
    # left the flat catalog fields null but populated the structured block.
    experimental_factors = curated.get("experimental_factors") or []
    if not isinstance(experimental_factors, list):
        experimental_factors = []
    _derived_env_params, _derived_env_values = derive_env_params_from_factors(experimental_factors)
    if _derived_env_params:
        print(f"[env] Derived {len(_derived_env_params)} envParam entries from experimental_factors")

    _environment_has_real_entries = any(
        (e.get("envParam") or "").strip() for e in (environment or [])
    )

    study_metadata = {
        "investigationTitle": _sv("investigationTitle"),
        "investigationDescription": _sv("investigationDescription"),
        "associatedPublication": associated_publication,
        "submissionDate": _sv("submissionDate"),
        "publicReleaseDate": _sv("publicReleaseDate"),
        "license": _sv("license"),
        "miappeVersion": _sv("miappeVersion") or "1.1",
        "studyTitle": _sv("studyTitle"),
        "studyDescription": _sv("studyDescription"),
        "studyStartDate": _sv("studyStartDate"),
        "studyEndDate": _sv("studyEndDate"),
        "contactInst": contact_inst,
        "personId": person_ids,
        "locationCountry": _sv("locationCountry"),
        "siteName": _sv("siteName"),
        "locationLatitude": location_latitude,
        "locationLongitude": location_longitude,
        "locationAltitude": location_altitude,
        "expeDesignDesc": _sv("expeDesignDesc") or (experimental_design.get("evidence_text") if experimental_design else None),
        "obsUnitDesc": _sv("obsUnitDesc"),
        "organism": organism_values if len(organism_values) > 1 else (organism_values[0] if organism_values else None),
        "genus": genus_values if len(genus_values) > 1 else (genus_values[0] if genus_values else None),
        "species": species_values if len(species_values) > 1 else (species_values[0] if species_values else None),
        "infraspecificName": _sv("infraspecificName"),
        "ncbiTaxonomyId": ncbi_values if len(ncbi_values) > 1 else (ncbi_values[0] if ncbi_values else None),
        "biologicalMaterialLatitude": _sv("biologicalMaterialLatitude"),
        "biologicalMaterialLongitude": _sv("biologicalMaterialLongitude"),
        "biologicalMaterialAltitude": _sv("biologicalMaterialAltitude"),
        "biologicalMaterialPreprocessing": _sv("biologicalMaterialPreprocessing"),
        "materialSourceDoi": _sv("materialSourceDoi"),
        "materialSourceAccName": _sv("materialSourceAccName"),
        "materialSourceInstName": _sv("materialSourceInstName"),
        "materialSourceLatitude": _sv("materialSourceLatitude"),
        "materialSourceLongitude": _sv("materialSourceLongitude"),
        "materialSourceAltitude": _sv("materialSourceAltitude"),
        "materialSourceDesc": _sv("materialSourceDesc"),
        "analysisMethods": _sv("analysisMethods"),
        "variableName": _sv("variableName"),
        "traitName": _sv("traitName"),
        "methodRef": _sv("methodRef"),
        "expeDesignType": experimental_design.get("design_type") if experimental_design else None,
        "expeDesignTypeAccession": experimental_design.get("design_type_accession") if experimental_design else None,
        # Group 1: person metadata
        "personName": person_names,
        "personAffiliation": person_affiliations,
        "personRole": _sv("personRole"),
        # Group 3: facility/timing/cultural practice
        "growthFacilityDesc": growth_facility_desc,
        "growthFacilityType": growth_facility_type,
        "culturalPractice": _sv("culturalPractice"),
        "obsUnitLevelHierarchy": _sv("obsUnitLevelHierarchy"),
        # M4: suppress flat envParam/envParamValue in study_metadata when the
        # structured environment array has at least one real (non-empty) entry
        # (avoid double-emission; empty-string placeholders from build_environment
        # do NOT count as real entries)
        "envParam": None if _environment_has_real_entries else (_sv("envParam") or (_derived_env_params or None)),
        "envParamValue": None if _environment_has_real_entries else (_sv("envParamValue") or (_derived_env_values or None)),
    }

    top_level_observations = list(file_enrichment_data.get("observations", []) or [])
    _sanitize_observations_inplace(top_level_observations)
    for ov in observed_variables:
        if ov.get("observations"):
            _sanitize_observations_inplace(ov["observations"])

    # M21 (F15): defense-in-depth haplotype/canonical dedupe
    top_level_data_files = dedupe_data_files(file_enrichment_data.get("data_files", []) or [])

    # F10(b): fill null dataFileLink from repo data deposits in discovered_links.
    discovered_links = load_discovered_links(ingest_path)
    fill_data_file_links_from_discovered(
        top_level_data_files, discovered_links, notes=_file_enrichment_linkage_notes
    )

    top_level_analytical_summaries = list(file_enrichment_data.get("analytical_summaries", []) or [])
    biological_materials, observation_units, top_level_analytical_summaries = dedupe_haplotype_bms_when_canonical_present(
        biological_materials,
        observation_units,
        top_level_analytical_summaries,
        top_level_data_files,
        _file_enrichment_linkage_notes,
    )

    # F6a: relink after haplotype dedup so every filled biologicalMaterialId
    # references a BM that actually ships in the final biological_materials list
    # (referential integrity: indexing pre-dedup BMs risks dangling references).
    relink_observations_from_excerpt(
        top_level_observations,
        biological_materials,
        _file_enrichment_linkage_notes,
    )

    # F1: roll up oversized analytical_summaries by summaryType to prevent
    # skeleton bloat (analytical_summaries ONLY; observations untouched).
    top_level_analytical_summaries = collapse_oversized_summaries(
        top_level_analytical_summaries,
        _file_enrichment_linkage_notes,
    )

    # F8: reverse-index top-level observations onto each OV's linkedObservationUnitIds.
    # Pass top_level_observations (the canonical list) — per-OV observations fields
    # are not populated in this pipeline, so passing the wrong list would be a silent no-op.
    reverse_index_observation_unit_links(observed_variables, top_level_observations)

    # F5-counts: coverage note comparing expected vs enumerated observation units.
    reconcile_observation_unit_counts(
        experimental_design,
        observation_units,
        _file_enrichment_linkage_notes,
    )

    skeleton = {
        "investigation": investigation_metadata,
        "study_metadata": study_metadata,
        "persons": persons,
        "biological_materials": biological_materials,
        "environment": environment,
        "observation_units": observation_units,
        "samples": samples,
        "observed_variables": observed_variables,
        "data_files": top_level_data_files,
        "observations": top_level_observations,
        "analytical_summaries": top_level_analytical_summaries,
        "linkage_notes": _file_enrichment_linkage_notes,
        "unresolved_questions": file_enrichment_data.get("unresolved_questions", []) or [],
        "experimental_design": experimental_design,
    }

    # Deterministic question-quality annotation. Annotates only — never drops.
    # Lazy dual-pattern import (same idiom as the .llm import above): skeleton.py
    # imports nothing from the pipeline package at module scope, and this keeps
    # the module runnable both as `python -m harness.pipeline.skeleton` (relative
    # import resolves) and as a bare script `python harness/pipeline/skeleton.py`
    # (falls back to the sibling import since there is no parent package).
    try:
        from .question_quality import annotate_question_quality
    except ImportError:
        from question_quality import annotate_question_quality
    annotate_question_quality(skeleton)
    return skeleton


def process_directory(input_dir: Path, geocode_enabled: bool = True):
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

        # Look for supplemental file-enrichment output first
        file_enrichment_path = input_dir / f"{base}_llm_file_enrichment.json"
        if not file_enrichment_path.exists():
            file_enrichment_path = None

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

        skeleton = build_miappe_skeleton(
            stage2_path,
            pm_path,
            vec_path,
            entities_path,
            obs_path,
            obsunit_path,
            ingest_path,
            file_enrichment_path,
            geocode_enabled=geocode_enabled,
        )
        out_path = input_dir / f"{base}_stage3_miappe_skeleton.json" if legacy_mode else input_dir / f"{base}_skeleton.json"
        out_path.write_text(json.dumps(skeleton, indent=2), encoding="utf-8")
        print(f"[main] Wrote MIAPPE skeleton to {out_path}")


def main():
    parser = argparse.ArgumentParser(description="skeleton.py — MIAPPE skeleton builder.")
    parser.add_argument("--input", "-i", required=True, help="Directory containing llm_study + optional llm_file_enrichment/llm_obsunits + ner_* files")
    parser.add_argument("--no-log", action="store_true", help="Disable logging to console.txt")
    parser.add_argument("--no-geocode", action="store_true", help="Skip the Nominatim geocoding hop (no network); leave missing coordinates blank")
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
        process_directory(input_dir, geocode_enabled=not args.no_geocode)
    finally:
        if logger:
            sys.stdout = logger.terminal
            logger.close()
            print(f"[cli] Console log saved to {input_dir / 'skeleton_console.txt'}")


if __name__ == "__main__":
    main()
