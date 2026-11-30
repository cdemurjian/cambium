"""Variant detection + per-variant extractors for ISA-Tab → gold JSON conversion.

See: docs/superpowers/specs/2026-05-25-gold-standard-phase2-design.md
"""
from __future__ import annotations

import base64
import csv
import datetime
import re
import sys
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Optional


class Variant(str, Enum):
    A_CLASSIC = "classic_miappe"
    B_GENETIC = "genetic_resources"
    C_PACKED = "packed_isatab"
    D_MULTI_SUBSTUDY = "multi_substudy"
    E_XLSX = "isa_xlsx"


@dataclass
class Person:
    last_name: Optional[str] = None
    first_name: Optional[str] = None
    mid_initials: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    address: Optional[str] = None
    affiliation: Optional[str] = None
    roles: Optional[str] = None
    orcid: Optional[str] = None


@dataclass
class Publication:
    doi: Optional[str] = None
    pubmed_id: Optional[str] = None
    title: Optional[str] = None
    author_list: Optional[str] = None
    status: Optional[str] = None


@dataclass
class Study:
    identifier: Optional[str] = None
    title: Optional[str] = None
    description: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    country: Optional[str] = None
    experimental_site: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    growth_facility_desc: Optional[str] = None
    growth_facility_type: Optional[str] = None
    design_type: Optional[str] = None
    design_type_accession: Optional[str] = None
    observation_unit_level_hierarchy: Optional[str] = None
    observation_unit_description: Optional[str] = None
    contact_institution: Optional[str] = None
    factor_names: list[str] = field(default_factory=list)


@dataclass
class BiologicalMaterial:
    organism: Optional[str] = None
    organism_accession: Optional[str] = None
    ncbi_taxonomy_id: Optional[str] = None
    genus: Optional[str] = None
    species: Optional[str] = None
    infraspecific_name: Optional[str] = None
    material_source_id: Optional[str] = None
    material_source_doi: Optional[str] = None
    material_source_inst: Optional[str] = None
    material_source_description: Optional[str] = None
    seed_origin: Optional[str] = None
    seed_production_year: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    altitude: Optional[float] = None
    notes: Optional[str] = None


@dataclass
class ObservationUnit:
    identifier: Optional[str] = None
    type: Optional[str] = None
    description: Optional[str] = None
    external_id: Optional[str] = None
    factor_values: list[dict[str, str]] = field(default_factory=list)
    spatial_distribution: list[str] = field(default_factory=list)


@dataclass
class Sample:
    anatomical_entity: Optional[str] = None
    anatomical_entity_accession: Optional[str] = None
    sample_type: Optional[str] = None
    development_stage: Optional[str] = None


@dataclass
class ObservedVariable:
    variable_name: Optional[str] = None
    variable_db_id: Optional[str] = None
    trait_accession: Optional[str] = None
    trait_entity: Optional[str] = None
    trait_characteristic: Optional[str] = None
    method_name: Optional[str] = None
    method_desc: Optional[str] = None
    scale_name: Optional[str] = None
    scale_type: Optional[str] = None
    unit: Optional[str] = None


@dataclass
class EnvParam:
    name: Optional[str] = None
    value: Optional[str] = None
    unit: Optional[str] = None
    accession: Optional[str] = None


@dataclass
class IntermediateGold:
    source_variant: Variant
    source_files: list[Path] = field(default_factory=list)
    investigation_identifier: Optional[str] = None
    investigation_title: Optional[str] = None
    investigation_description: Optional[str] = None
    submission_date: Optional[str] = None
    public_release_date: Optional[str] = None
    license: Optional[str] = None
    miappe_version: Optional[str] = None
    keywords: Optional[str] = None
    publications: list[Publication] = field(default_factory=list)
    persons: list[Person] = field(default_factory=list)
    studies: list[Study] = field(default_factory=list)
    biological_materials: list[BiologicalMaterial] = field(default_factory=list)
    observation_units: list[ObservationUnit] = field(default_factory=list)
    samples: list[Sample] = field(default_factory=list)
    observed_variables: list[ObservedVariable] = field(default_factory=list)
    environment_params: list[EnvParam] = field(default_factory=list)


HEADER_PARAM_RE = re.compile(r"^(Parameter Value|Characteristics|Characteristic)\s*\[(.+?)\]$")


# --------------------------------------------------------------------------- #
# Phase 1 helpers (migrated from build_gold_from_isatab.py for P2-Task 3)     #
# --------------------------------------------------------------------------- #


def _open_isa_text(path: Path):
    """Open an ISA-Tab text file with UTF-8 preference and Latin-1 fallback.

    Real curator-emitted ISA-Tab files sometimes embed Latin-1 unit glyphs
    (e.g. 0xb0 = `°` for temperature, 0xb5 = `µ` for micro-). We probe only
    the first 64 KB rather than the whole file — that's enough to detect a
    BOM or the kind of byte that breaks UTF-8 decode, while keeping streaming
    cheap on multi-MB phenotyping files.
    """
    PROBE_BYTES = 65536
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as probe:
            probe.read(PROBE_BYTES)
        return path.open("r", encoding="utf-8-sig", newline="")
    except UnicodeDecodeError:
        print(f"  [warn] falling back to latin-1 for {path}", file=sys.stderr)
        return path.open("r", encoding="latin-1", newline="")


def _parse_investigation(path: Path) -> dict[str, list[str]]:
    """Parse a row-major MIAPPE i_investigation*.txt file.

    Each line is `<property>\t<value1>\t<value2>\t...`. Property names may
    repeat across sections; later occurrences overwrite earlier ones (the
    file format does not nest sections semantically).
    """
    result: dict[str, list[str]] = {}
    with _open_isa_text(path) as fh:
        reader = csv.reader(fh, delimiter="\t", quoting=csv.QUOTE_MINIMAL)
        for row in reader:
            if not row:
                continue
            key = row[0].strip()
            if not key:
                continue
            values = [cell.strip() for cell in row[1:]]
            # Trim trailing empty cells
            while values and values[-1] == "":
                values.pop()
            result[key] = values
    return result


def _first_or_none(values: list[str]) -> str | None:
    """Return the first non-empty stripped value, or None."""
    for v in values:
        if v and v.strip():
            return v.strip()
    return None


def _float_or_none(value: str | None) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except ValueError:
        return None


def _disambiguate_headers(headers: list[str]) -> list[str]:
    seen: dict[str, int] = {}
    out: list[str] = []
    for h in headers:
        if h in seen:
            seen[h] += 1
            out.append(f"{h}__{seen[h]}")
        else:
            seen[h] = 0
            out.append(h)
    return out


def _parse_study_table(path: Path) -> list[dict[str, str]]:
    """Read a column-major s_*.txt or a_*.txt into a list of row dicts.

    When the same header name appears multiple times in a row (e.g.,
    multiple `Term Source REF` columns for different parameters), the
    later occurrences are renamed with a `__<n>` suffix so values aren't
    silently overwritten.
    """
    with _open_isa_text(path) as fh:
        reader = csv.reader(fh, delimiter="\t", quoting=csv.QUOTE_MINIMAL)
        try:
            raw_headers = next(reader)
        except StopIteration:
            return []
        headers = _disambiguate_headers([h.strip() for h in raw_headers])
        rows: list[dict[str, str]] = []
        for row in reader:
            if not row or all((not cell.strip() for cell in row)):
                continue
            rec: dict[str, str] = {}
            for i, header in enumerate(headers):
                if i < len(row):
                    rec[header] = row[i].strip()
                else:
                    rec[header] = ""
            rows.append(rec)
    return rows


def _extract_taxonomy_id_from_study_table(path: Path) -> str | None:
    """Read s_*.txt headers + first data row; return value of Term Accession Number
    column positionally adjacent to Characteristics[Organism].

    Returns None when the column layout doesn't match the expected pattern.
    Position-aware (not dict-key-based) because the dict-based rows from
    _parse_study_table disambiguate duplicate Term Accession Number headers
    with __N suffixes, losing the "immediately following" relationship.
    """
    with _open_isa_text(path) as fh:
        reader = csv.reader(fh, delimiter="\t", quoting=csv.QUOTE_MINIMAL)
        try:
            headers = [h.strip() for h in next(reader)]
            first_row = next(reader)
        except StopIteration:
            return None
    try:
        org_idx = headers.index("Characteristics[Organism]")
    except ValueError:
        return None
    for j in range(org_idx + 1, min(org_idx + 5, len(headers))):
        if headers[j] == "Term Accession Number":
            if j < len(first_row) and first_row[j].strip():
                return first_row[j].strip()
            return None
        if headers[j].startswith("Characteristics[") or headers[j].startswith("Parameter Value["):
            return None
    return None


def _scan_assay_traits(path: Path) -> list[dict[str, str]]:
    """Read the header row of an a_*.txt assay file and extract Parameter Value[*] columns.

    For each Parameter Value[X], look at the very next Term Accession Number
    column on the header; if it's positionally adjacent, accept it as the
    trait accession (but only if its first data row has a non-empty value
    looking like CURIE — `<ns>:<id>`). Otherwise leave accession unset.
    """
    with _open_isa_text(path) as fh:
        reader = csv.reader(fh, delimiter="\t", quoting=csv.QUOTE_MINIMAL)
        try:
            headers = next(reader)
        except StopIteration:
            return []
        # Read first data row for sniffing trait accessions
        try:
            first_row = next(reader)
        except StopIteration:
            first_row = []

    traits: list[dict[str, str]] = []
    seen_names: set[str] = set()
    for i, h in enumerate(headers):
        m = HEADER_PARAM_RE.match(h.strip())
        if not m:
            continue
        kind, name = m.group(1), m.group(2).strip()
        if kind != "Parameter Value":
            continue
        if name in seen_names:
            continue
        seen_names.add(name)
        rec: dict[str, str] = {"variableName": name}
        # Look ahead for an adjacent Term Accession Number column
        for j in range(i + 1, min(i + 5, len(headers))):
            nxt = headers[j].strip()
            if nxt == "Term Accession Number":
                if j < len(first_row) and first_row[j].strip() and ":" in first_row[j]:
                    rec["traitAccessionNumber"] = first_row[j].strip()
                break
            if nxt.startswith("Parameter Value[") or nxt.startswith("Characteristics["):
                break
        traits.append(rec)
    return traits


def _scan_assay_distinct(path: Path, column: str, cap: int = 100_000) -> list[str]:
    """Stream an a_*.txt file and return distinct non-empty values for `column`.

    Stops after `cap` rows to bound memory + time on the huge phenotyping files.
    """
    distinct: list[str] = []
    seen: set[str] = set()
    with _open_isa_text(path) as fh:
        reader = csv.reader(fh, delimiter="\t", quoting=csv.QUOTE_MINIMAL)
        try:
            raw_headers = next(reader)
        except StopIteration:
            return []
        headers = _disambiguate_headers([h.strip() for h in raw_headers])
        try:
            col_idx = headers.index(column)
        except ValueError:
            return []
        for n, row in enumerate(reader):
            if n >= cap:
                break
            if col_idx >= len(row):
                continue
            v = row[col_idx].strip()
            if v and v not in seen:
                seen.add(v)
                distinct.append(v)
    return distinct


def detect_variant(study_dir: Path) -> Variant:
    """Detect ISA-Tab variant from directory structure + content signatures.

    Detection order (first match wins):
      E: any .xlsx under isa_tab/
      D: isa_tab/files/d_*_virtual_trial.txt OR isa_tab/files/t_*.txt OR
         isa_tab/files/ contains >=10 s_*.txt files
      C: isa_tab/**/ISATab.txt exists AND no top-level i_*/s_*/a_* in isa_tab/
      B: any i_*.txt at any depth has a row starting with 'Comment[Person ID]\\t'
      A: otherwise (default)
    """
    isa_dir = study_dir / "isa_tab"
    if not isa_dir.is_dir():
        raise FileNotFoundError(f"missing isa_tab/ in {study_dir}")

    # E: xlsx present
    if any(isa_dir.rglob("*.xlsx")):
        return Variant.E_XLSX

    # D: multi-substudy signatures
    files_dir = isa_dir / "files"
    if files_dir.is_dir():
        d_files = list(files_dir.glob("d_*_virtual_trial.txt"))
        t_files = list(files_dir.glob("t_*.txt"))
        s_files_inner = list(files_dir.glob("s_*.txt"))
        if d_files or t_files or len(s_files_inner) >= 10:
            return Variant.D_MULTI_SUBSTUDY

    # C: packed ISATab.txt with no peer i_/s_/a_ at the top level
    packed = list(isa_dir.rglob("ISATab.txt"))
    if packed:
        top_i = list(isa_dir.glob("i_*.txt"))
        top_s = list(isa_dir.glob("s_*.txt"))
        top_a = list(isa_dir.glob("a_*.txt"))
        if not (top_i or top_s or top_a):
            return Variant.C_PACKED

    # B: genetic-resources signature — Comment[Person ID] row in any i_*.txt
    for i_file in isa_dir.rglob("i_*.txt"):
        try:
            with i_file.open("r", encoding="utf-8-sig", errors="replace") as fh:
                for line in fh:
                    if line.startswith("Comment[Person ID]\t"):
                        return Variant.B_GENETIC
        except OSError:
            continue

    # A: default
    return Variant.A_CLASSIC


# --------------------------------------------------------------------------- #
# Variant A: classic MIAPPE ISA-Tab (heuermann, hobby, knoch, shi)            #
# --------------------------------------------------------------------------- #


def _find_isa_files_in_dir(isa_subdir: Path) -> tuple[list[Path], list[Path], list[Path]]:
    """Find i_*/s_*/a_* files recursively within isa_subdir."""
    i_files = sorted(isa_subdir.rglob("i_*.txt"))
    s_files = sorted(isa_subdir.rglob("s_*.txt"))
    a_files = sorted(isa_subdir.rglob("a_*.txt"))
    return i_files, s_files, a_files


def _row_persons(inv: dict[str, list[str]]) -> list[Person]:
    cols = [
        ("last_name",   "Investigation Person Last Name"),
        ("first_name",  "Investigation Person First Name"),
        ("mid_initials","Investigation Person Mid Initials"),
        ("email",       "Investigation Person Email"),
        ("phone",       "Investigation Person Phone"),
        ("address",     "Investigation Person Address"),
        ("affiliation", "Investigation Person Affiliation"),
        ("roles",       "Investigation Person Roles"),
    ]
    n = max((len(inv.get(k, [])) for _, k in cols), default=0)
    orcid_row = inv.get("Comment[Investigation Person ORCID]") or inv.get("Comment[Person ID]") or []
    out = []
    for i in range(n):
        rec = Person()
        for attr, key in cols:
            vals = inv.get(key, [])
            if i < len(vals) and vals[i]:
                setattr(rec, attr, vals[i])
        if i < len(orcid_row) and orcid_row[i]:
            rec.orcid = orcid_row[i]
        if any(getattr(rec, f.name) for f in rec.__dataclass_fields__.values()):
            out.append(rec)
    return out


def _row_publications(inv: dict[str, list[str]]) -> list[Publication]:
    cols = [
        ("doi",        "Investigation Publication DOI"),
        ("pubmed_id",  "Investigation PubMed ID"),
        ("title",      "Investigation Publication Title"),
        ("author_list","Investigation Publication Author List"),
        ("status",     "Investigation Publication Status"),
    ]
    n = max((len(inv.get(k, [])) for _, k in cols), default=0)
    out = []
    for i in range(n):
        rec = Publication()
        for attr, key in cols:
            vals = inv.get(key, [])
            if i < len(vals) and vals[i]:
                setattr(rec, attr, vals[i])
        if any(getattr(rec, f.name) for f in rec.__dataclass_fields__.values()):
            out.append(rec)
    return out


def _row_studies(inv: dict[str, list[str]]) -> list[Study]:
    cols = [
        ("identifier",                       "Study Identifier"),
        ("title",                            "Study Title"),
        ("description",                      "Study Description"),
        ("start_date",                       "Comment[Study Start Date]"),
        ("end_date",                         "Comment[Study End Date]"),
        ("country",                          "Comment[Study Country]"),
        ("experimental_site",                "Comment[Study Experimental Site]"),
        ("growth_facility_desc",             "Comment[Description of Growth Facility]"),
        ("growth_facility_type",             "Comment[Type of Growth Facility]"),
        ("observation_unit_level_hierarchy", "Comment[Observation Unit Level Hierarchy]"),
        ("observation_unit_description",     "Comment[Observation Unit Description]"),
        ("contact_institution",              "Comment[Study Contact Institution]"),
        ("design_type",                      "Study Design Type"),
        ("design_type_accession",            "Study Design Type Term Accession Number"),
    ]
    lat_row = inv.get("Comment[Study Latitude]", [])
    lon_row = inv.get("Comment[Study Longitude]", [])
    n = max((len(inv.get(k, [])) for _, k in cols), default=0)
    out = []
    for i in range(n):
        rec = Study()
        for attr, key in cols:
            vals = inv.get(key, [])
            if i < len(vals) and vals[i]:
                setattr(rec, attr, vals[i])
        if i < len(lat_row) and lat_row[i]:
            try:
                rec.latitude = float(lat_row[i])
            except ValueError:
                pass
        if i < len(lon_row) and lon_row[i]:
            try:
                rec.longitude = float(lon_row[i])
            except ValueError:
                pass
        if any(getattr(rec, f.name) for f in rec.__dataclass_fields__.values()):
            out.append(rec)
    return out


def _biological_materials_from_study_rows(study_rows: list[dict[str, str]]) -> list[BiologicalMaterial]:
    seen: set = set()
    out = []
    for r in study_rows:
        organism = r.get("Characteristics[Organism]", "").strip()
        genus = r.get("Characteristics[Genus]", "").strip()
        species = r.get("Characteristics[Species]", "").strip()
        infra = r.get("Characteristics[Infraspecific name]", r.get("Characteristics[Infraspecific Name]", "")).strip()
        if not (organism or genus or species):
            continue
        key = (organism, genus, species, infra)
        if key in seen:
            continue
        seen.add(key)
        rec = BiologicalMaterial(
            organism=organism or None,
            genus=genus or None,
            species=species or None,
            infraspecific_name=infra or None,
            material_source_id=r.get("Characteristics[Material Source ID]") or None,
            material_source_inst=r.get("Characteristics[Material Source Institute]") or None,
            material_source_doi=r.get("Characteristics[Material Source DOI]") or None,
            seed_origin=r.get("Characteristics[Seed origin]") or None,
            seed_production_year=r.get("Characteristics[Seed production year]") or None,
        )
        out.append(rec)
    return out


def _factor_values_from_study_rows(study_rows: list[dict[str, str]]) -> list[dict[str, str]]:
    if not study_rows:
        return []
    factor_cols = [k for k in study_rows[0].keys() if k.startswith("Factor Value[")]
    if not factor_cols:
        return []
    seen: set = set()
    out = []
    for r in study_rows:
        rec = {}
        for col in factor_cols:
            name = col[len("Factor Value["):-1]
            val = r.get(col, "").strip()
            if val:
                rec[name] = val
        if rec and tuple(sorted(rec.items())) not in seen:
            seen.add(tuple(sorted(rec.items())))
            out.append(rec)
    return out


def _env_params_from_study_rows(study_rows: list[dict[str, str]]) -> list[EnvParam]:
    if not study_rows:
        return []
    headers = list(study_rows[0].keys())
    pv_cols = [(i, h) for i, h in enumerate(headers) if h.startswith("Parameter Value[")]
    seen: set = set()
    out = []
    for col_idx, header in pv_cols:
        name = header[len("Parameter Value["):-1]
        if name in seen:
            continue
        seen.add(name)
        value = None
        for r in study_rows:
            v = r.get(header, "").strip()
            if v:
                value = v
                break
        unit = None
        # Unit may be the next column header (could be 'Unit' or 'Unit__N')
        if col_idx + 1 < len(headers):
            next_h = headers[col_idx + 1]
            if next_h == "Unit" or next_h.startswith("Unit__"):
                for r in study_rows:
                    u = r.get(next_h, "").strip()
                    if u:
                        unit = u
                        break
        out.append(EnvParam(name=name, value=value, unit=unit))
    return out


def _samples_from_assays(a_files: list[Path]) -> list[Sample]:
    seen: dict = {}
    for path in a_files:
        with _open_isa_text(path) as fh:
            reader = csv.reader(fh, delimiter="\t", quoting=csv.QUOTE_MINIMAL)
            try:
                raw_headers = next(reader)
            except StopIteration:
                continue
            headers = _disambiguate_headers([h.strip() for h in raw_headers])
            try:
                ent_idx = headers.index("Characteristics[Organism part]")
            except ValueError:
                continue
            acc_idx = None
            for j in range(ent_idx + 1, min(ent_idx + 5, len(headers))):
                if headers[j] == "Term Accession Number":
                    acc_idx = j
                    break
                if headers[j].startswith(("Parameter Value[", "Characteristics[")):
                    break
            for n, row in enumerate(reader):
                if n >= 100_000:
                    break
                if ent_idx >= len(row):
                    continue
                ent = row[ent_idx].strip()
                if not ent or ent in seen:
                    continue
                rec = Sample(anatomical_entity=ent)
                if acc_idx is not None and acc_idx < len(row):
                    acc = row[acc_idx].strip()
                    if acc and ":" in acc:
                        rec.anatomical_entity_accession = acc
                seen[ent] = rec
    return list(seen.values())


def _observed_variables_from_assays(a_files: list[Path]) -> list[ObservedVariable]:
    by_name: dict[str, ObservedVariable] = {}
    for p in a_files:
        for rec in _scan_assay_traits(p):
            name = rec["variableName"]
            if name not in by_name:
                ov = ObservedVariable(variable_name=name)
                if "traitAccessionNumber" in rec:
                    ov.trait_accession = rec["traitAccessionNumber"]
                by_name[name] = ov
    return list(by_name.values())


def _observation_units_from_studies(s_files: list[Path], studies: list[Study],
                                    factor_values: list[dict[str, str]]) -> list[ObservationUnit]:
    out = []
    for i, path in enumerate(s_files):
        ident = studies[i].identifier if i < len(studies) and studies[i].identifier else path.stem.removeprefix("s_")
        out.append(ObservationUnit(
            identifier=ident,
            factor_values=factor_values,
        ))
    return out


def extract_variant_a(study_dir: Path) -> IntermediateGold:
    """Extract a classic MIAPPE ISA-Tab study (heuermann, hobby, knoch, shi)."""
    isa_dir = study_dir / "isa_tab"
    i_files, s_files, a_files = _find_isa_files_in_dir(isa_dir)
    if not i_files:
        raise FileNotFoundError(f"no i_*.txt under {isa_dir}")

    inv = _parse_investigation(i_files[0])

    g = IntermediateGold(
        source_variant=Variant.A_CLASSIC,
        source_files=i_files + s_files + a_files,
        investigation_identifier=_first_or_none(inv.get("Investigation Identifier", [])),
        investigation_title=_first_or_none(inv.get("Investigation Title", [])),
        investigation_description=_first_or_none(inv.get("Investigation Description", [])),
        submission_date=_first_or_none(inv.get("Investigation Submission Date", [])),
        public_release_date=_first_or_none(inv.get("Investigation Public Release Date", [])),
        license=_first_or_none(inv.get("Comment[License]", [])),
        miappe_version=_first_or_none(inv.get("Comment[MIAPPE version]", [])),
        keywords=_first_or_none(inv.get("Comment[Investigation Keywords]", [])),
        persons=_row_persons(inv),
        publications=_row_publications(inv),
        studies=_row_studies(inv),
    )

    study_rows = []
    for s in s_files:
        study_rows.extend(_parse_study_table(s))
    g.biological_materials = _biological_materials_from_study_rows(study_rows)

    # NCBI tax ID
    for s in s_files:
        tax_id = _extract_taxonomy_id_from_study_table(s)
        if tax_id and g.biological_materials:
            g.biological_materials[0].ncbi_taxonomy_id = tax_id
            break

    factor_values = _factor_values_from_study_rows(study_rows)
    g.environment_params = _env_params_from_study_rows(study_rows)
    g.observation_units = _observation_units_from_studies(s_files, g.studies, factor_values)

    g.samples = _samples_from_assays(a_files)
    g.observed_variables = _observed_variables_from_assays(a_files)

    return g


# --------------------------------------------------------------------------- #
# Variant B: genetic-resources lean ISA (schulthess yellow_rust)              #
# --------------------------------------------------------------------------- #


def extract_variant_b(study_dir: Path) -> IntermediateGold:
    """Extract a genetic-resources lean ISA (schulthess yellow_rust).

    Differences from Variant A:
      - ORCID lives in Comment[Person ID] (handled by _row_persons fallback)
      - s_*.txt has Characteristics[Material], [Panel], [Scientific_name],
        [GENEBANK_PARENT_DOI], [GBIS_Donor_number] instead of [Genus]/[Species]
      - No Characteristics[Organism part] in a_*.txt (samples list will be empty)
    """
    isa_dir = study_dir / "isa_tab"
    i_files, s_files, a_files = _find_isa_files_in_dir(isa_dir)
    if not i_files:
        raise FileNotFoundError(f"no i_*.txt under {isa_dir}")

    inv = _parse_investigation(i_files[0])

    g = IntermediateGold(
        source_variant=Variant.B_GENETIC,
        source_files=i_files + s_files + a_files,
        investigation_identifier=_first_or_none(inv.get("Investigation Identifier", [])),
        investigation_title=_first_or_none(inv.get("Investigation Title", [])),
        investigation_description=_first_or_none(inv.get("Investigation Description", [])),
        license=_first_or_none(inv.get("Comment[License]", [])),
        miappe_version=_first_or_none(inv.get("Comment[MIAPPE version]", [])),
        persons=_row_persons(inv),
        publications=_row_publications(inv),
        studies=_row_studies(inv),
    )

    # Biological materials — Variant B uses Material/Panel/Scientific_name columns
    study_rows = []
    for s in s_files:
        study_rows.extend(_parse_study_table(s))

    seen: set = set()
    for r in study_rows:
        sci_name = r.get("Characteristics[Scientific_name]", "").strip()
        material = r.get("Characteristics[Material]", "").strip()
        panel = r.get("Characteristics[Panel]", "").strip()
        donor = r.get("Characteristics[Name_or_GBIS_Donor_number]", "").strip()
        doi = r.get("Characteristics[GENEBANK_PARENT_DOI]", "").strip()
        if not (sci_name or material):
            continue
        key = (sci_name, material, donor)
        if key in seen:
            continue
        seen.add(key)
        genus, species = None, None
        if sci_name:
            parts = sci_name.split(maxsplit=1)
            if len(parts) >= 1:
                genus = parts[0]
            if len(parts) >= 2:
                species = parts[1]
        g.biological_materials.append(BiologicalMaterial(
            organism=sci_name or None,
            genus=genus,
            species=species,
            material_source_id=material or None,
            material_source_doi=doi or None,
            notes=(f"panel={panel}, donor={donor}" if panel or donor else None),
        ))

    factor_values = _factor_values_from_study_rows(study_rows)
    g.observation_units = _observation_units_from_studies(s_files, g.studies, factor_values)

    g.observed_variables = _observed_variables_from_assays(a_files)
    g.samples = []  # No Characteristics[Organism part] in Variant B

    return g


# --------------------------------------------------------------------------- #
# Variant C: packed ISATab.txt (schulthess yield_prebreeding)                 #
# --------------------------------------------------------------------------- #


def extract_variant_c(study_dir: Path) -> IntermediateGold:
    """Extract a packed ISATab.txt (schulthess yield_prebreeding).

    The packed file has all MIAPPE sections row-major in one file. No separate
    s_/a_ tables. Extract investigation/study/persons/publications. Leave
    materials/observation_units/samples/observed_variables empty.
    """
    isa_dir = study_dir / "isa_tab"
    packed_files = list(isa_dir.rglob("ISATab.txt"))
    if not packed_files:
        raise FileNotFoundError(f"no ISATab.txt under {isa_dir}")

    # _parse_investigation works on any row-major TSV
    inv = _parse_investigation(packed_files[0])

    return IntermediateGold(
        source_variant=Variant.C_PACKED,
        source_files=packed_files,
        investigation_identifier=_first_or_none(inv.get("Investigation Identifier", [])),
        investigation_title=_first_or_none(inv.get("Investigation Title", [])),
        investigation_description=_first_or_none(inv.get("Investigation Description", [])),
        submission_date=_first_or_none(inv.get("Investigation Submission Date", [])),
        license=_first_or_none(inv.get("Comment[License]", [])),
        miappe_version=_first_or_none(inv.get("Comment[MIAPPE version]", [])),
        persons=_row_persons(inv),
        publications=_row_publications(inv),
        studies=_row_studies(inv),
    )


# --------------------------------------------------------------------------- #
# Variant D: multi-substudy ISA-Tab (papoutsoglou)                            #
# --------------------------------------------------------------------------- #


# Columns in d_*_virtual_trial.txt that are identifier/metadata, NOT trait values
_VIRTUAL_TRIAL_NON_TRAIT_COLS = {
    "observationUnitName", "observationUnitXref", "X", "Y",
    "germplasmDbId", "germplasmName", "accessionNumber",
    "season", "observationTimeStamp",
}


def _decode_urn_from_filename(fname: str) -> Optional[str]:
    """Decode the base64-URN that papoutsoglou encodes into s_/a_/d_/t_ filenames."""
    stem = fname
    for prefix in ("s_", "a_", "d_", "t_"):
        if stem.startswith(prefix):
            stem = stem[len(prefix):]
            break
    for suffix in ("_Biological_material.txt", "_virtual_trial.txt", ".txt"):
        if stem.endswith(suffix):
            stem = stem[:-len(suffix)]
            break
    try:
        padded = stem + "=" * ((4 - len(stem) % 4) % 4)
        decoded = base64.urlsafe_b64decode(padded).decode("utf-8", errors="replace")
        return decoded
    except Exception:
        return None


def _read_trait_definitions(t_file: Path) -> dict[str, dict[str, str]]:
    """Read t_*.txt trait definition file into {variable_name: {Variable ID, Trait, Method, Method Description, Scale}}."""
    out: dict[str, dict[str, str]] = {}
    with _open_isa_text(t_file) as fh:
        reader = csv.reader(fh, delimiter="\t", quoting=csv.QUOTE_MINIMAL)
        try:
            headers = [h.strip() for h in next(reader)]
        except StopIteration:
            return out
        col_idx = {h: i for i, h in enumerate(headers)}
        name_col = col_idx.get("Variable Name")
        if name_col is None:
            return out
        for row in reader:
            if name_col >= len(row):
                continue
            name = row[name_col].strip()
            if not name:
                continue
            rec = {}
            for k in ("Variable ID", "Trait", "Method", "Method Description", "Scale"):
                idx = col_idx.get(k)
                if idx is not None and idx < len(row):
                    val = row[idx].strip()
                    if val and val != "NA":
                        rec[k] = val
            out[name] = rec
    return out


def extract_variant_d(study_dir: Path) -> IntermediateGold:
    """Extract a multi-substudy ISA-Tab (papoutsoglou)."""
    isa_files_dir = study_dir / "isa_tab" / "files"
    if not isa_files_dir.is_dir():
        raise FileNotFoundError(f"no isa_tab/files/ under {study_dir}")

    i_files = list(isa_files_dir.glob("i_*.txt"))
    s_files = sorted(isa_files_dir.glob("s_*.txt"))
    d_files = sorted(isa_files_dir.glob("d_*_virtual_trial.txt"))
    t_files = sorted(isa_files_dir.glob("t_*.txt"))

    if not i_files:
        raise FileNotFoundError(f"no i_*.txt under {isa_files_dir}")

    inv = _parse_investigation(i_files[0])

    g = IntermediateGold(
        source_variant=Variant.D_MULTI_SUBSTUDY,
        source_files=i_files + s_files + d_files + t_files,
        investigation_identifier=_first_or_none(inv.get("Investigation Identifier", [])),
        investigation_title=_first_or_none(inv.get("Investigation Title", [])),
        investigation_description=_first_or_none(inv.get("Investigation Description", [])),
        license=_first_or_none(inv.get("Comment[License]", [])),
        miappe_version=_first_or_none(inv.get("Comment[MIAPPE version]", [])),
        persons=_row_persons(inv),
        publications=_row_publications(inv),
        studies=_row_studies(inv),
    )

    # Union biological materials across all s_*.txt
    seen: set = set()
    for s in s_files:
        for r in _parse_study_table(s):
            organism = r.get("Characteristics[Organism]", "").strip()
            genus = r.get("Characteristics[Genus]", "").strip()
            species = r.get("Characteristics[Species]", "").strip()
            infra = r.get("Characteristics[Infraspecific Name]", r.get("Characteristics[Infraspecific name]", "")).strip()
            mat_id = r.get("Characteristics[Material Source ID]", "").strip()
            mat_doi = r.get("Characteristics[Material Source DOI]", "").strip()
            key = (genus, species, mat_id)
            if not (organism or genus or species or mat_id) or key in seen:
                continue
            seen.add(key)
            g.biological_materials.append(BiologicalMaterial(
                organism=organism or None,
                genus=genus or None,
                species=species or None,
                infraspecific_name=infra or None,
                material_source_id=mat_id or None,
                material_source_doi=mat_doi or None,
            ))

    # Observation units: one per s_*.txt with URN-decoded externalId
    for s in s_files:
        urn = _decode_urn_from_filename(s.name)
        rows = _parse_study_table(s)
        ou_type = None
        if rows:
            ou_type = rows[0].get("Characteristics[Observation Unit Type]", "").strip() or None
        g.observation_units.append(ObservationUnit(
            identifier=s.stem.removeprefix("s_"),
            external_id=urn,
            type=ou_type,
        ))

    # Merge t_*.txt trait definitions into a lookup
    trait_defs: dict[str, dict[str, str]] = {}
    for t in t_files:
        trait_defs.update(_read_trait_definitions(t))

    # Observed variables from d_*.txt headers (excluding identifier cols), enriched
    seen_names: set = set()
    for d in d_files:
        with _open_isa_text(d) as fh:
            reader = csv.reader(fh, delimiter="\t", quoting=csv.QUOTE_MINIMAL)
            try:
                headers = [h.strip() for h in next(reader)]
            except StopIteration:
                continue
            for h in headers:
                if h in _VIRTUAL_TRIAL_NON_TRAIT_COLS or not h:
                    continue
                if h in seen_names:
                    continue
                seen_names.add(h)
                ov = ObservedVariable(variable_name=h)
                tdef = trait_defs.get(h, {})
                if tdef.get("Variable ID"):
                    ov.variable_db_id = tdef["Variable ID"]
                if tdef.get("Method"):
                    ov.method_name = tdef["Method"]
                if tdef.get("Method Description"):
                    ov.method_desc = tdef["Method Description"]
                if tdef.get("Scale"):
                    ov.scale_name = tdef["Scale"]
                if tdef.get("Trait"):
                    ov.trait_entity = tdef["Trait"]
                g.observed_variables.append(ov)

    g.samples = []  # No Characteristics[Organism part]

    return g


# --------------------------------------------------------------------------- #
# Variant E: ISA-Tab xlsx (le_floch isa.study.xlsx)                           #
# --------------------------------------------------------------------------- #


def _normalize_xlsx_header(h: str) -> str:
    """Normalize 'Characteristic [Organism]' → 'Characteristics[Organism]' and strip MIAPPE accession suffixes."""
    h = h.strip()
    if h.startswith("Characteristic [") and h.endswith("]"):
        return "Characteristics[" + h[len("Characteristic ["):-1] + "]"
    if h.startswith("Input [") and h.endswith("]"):
        return h[len("Input ["):-1]
    if h.startswith("Output [") and h.endswith("]"):
        return h[len("Output ["):-1]
    m = re.match(r"^(Term Source REF|Term Accession Number)\s*\(MIAPPE:\d+\)\s*$", h)
    if m:
        return m.group(1)
    return h


def extract_variant_e(study_dir: Path) -> IntermediateGold:
    """Extract a le_floch-style isa.study.xlsx file."""
    isa_dir = study_dir / "isa_tab"
    xlsx_files = list(isa_dir.rglob("*.xlsx"))
    if not xlsx_files:
        raise FileNotFoundError(f"no .xlsx under {isa_dir}")

    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise RuntimeError("openpyxl not installed — required for Variant E") from exc

    g = IntermediateGold(source_variant=Variant.E_XLSX, source_files=xlsx_files)

    wb = load_workbook(xlsx_files[0], read_only=True, data_only=True)

    # isa_study sheet — row-major investigation metadata
    if "isa_study" in wb.sheetnames:
        ws = wb["isa_study"]
        for row in ws.iter_rows(values_only=True):
            if not row or not row[0]:
                continue
            key = str(row[0]).strip()
            val = str(row[1]).strip() if len(row) > 1 and row[1] is not None else ""
            if not val:
                continue
            if key == "Investigation Title":
                g.investigation_title = val
            elif key == "Investigation Identifier":
                g.investigation_identifier = val
            elif key == "Investigation Description":
                g.investigation_description = val
            elif key == "Comment[License]":
                g.license = val
            elif key == "Comment[MIAPPE version]":
                g.miappe_version = val

    # Material sheet — column-major biological materials table
    if "Material" in wb.sheetnames:
        ws = wb["Material"]
        rows_iter = ws.iter_rows(values_only=True)
        try:
            raw_headers = next(rows_iter)
        except StopIteration:
            raw_headers = ()
        headers = [_normalize_xlsx_header(str(h) if h is not None else "") for h in raw_headers]

        seen: set = set()
        for row in rows_iter:
            r = {h: (str(v).strip() if v is not None else "") for h, v in zip(headers, row)}
            organism = r.get("Characteristics[Organism]", "")
            genus = r.get("Characteristics[Genus]", "")
            species = r.get("Characteristics[Species]", "")
            infra = r.get("Characteristics[Infraspecific name]", "")
            if not (organism or genus or species):
                continue
            key = (organism, genus, species, infra)
            if key in seen:
                continue
            seen.add(key)
            m = BiologicalMaterial(
                organism=organism or None,
                genus=genus or None,
                species=species or None,
                infraspecific_name=infra or None,
                material_source_doi=r.get("Characteristics[Material source DOI]") or r.get("Characteristics[Material Source DOI]") or None,
            )
            tax = r.get("Term Accession Number", "")
            if tax:
                m.ncbi_taxonomy_id = tax
            try:
                lat = r.get("Characteristics[Biological material latitude]", "")
                if lat:
                    m.latitude = float(lat)
            except ValueError:
                pass
            try:
                lon = r.get("Characteristics[Biological material longitude]", "")
                if lon:
                    m.longitude = float(lon)
            except ValueError:
                pass
            try:
                alt = r.get("Characteristics[Biological material altitude]", "")
                if alt:
                    m.altitude = float(alt)
            except ValueError:
                pass
            g.biological_materials.append(m)

    return g
