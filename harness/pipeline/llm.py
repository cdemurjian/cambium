from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from textwrap import dedent
from typing import Dict, List, Literal, Optional, Sequence, Tuple, Type, TypeVar, Union

import requests  # type: ignore
from dotenv import load_dotenv
from openai import OpenAI  # type: ignore
from pydantic import BaseModel, ConfigDict, field_validator, model_validator

load_dotenv()


try:
    from .config import (
        DEFAULT_FILE_EVIDENCE_MODEL,
        DEFAULT_OBSUNIT_MODEL,
        MAX_FILE_EVIDENCE_PROMPT_TOKENS,
        MAX_OBSUNIT_PROMPT_TOKENS,
        MIAPPE_JSON_PATH,
        MIAPPE_TSV_PATH,
        OBSUNIT_PROMPT_PATH,
        STAGE2_PROMPT_PATH,
        STUDY_STAGES,
    )
    from .helpers import (
        clean_llm_json_text as base_clean_llm_json_text,
        ensure_directory,
        format_validation_errors,
        load_json,
        token_count,
        truncate_to_tokens,
        write_json,
    )
except ImportError:
    from config import (
        DEFAULT_FILE_EVIDENCE_MODEL,
        DEFAULT_OBSUNIT_MODEL,
        MAX_FILE_EVIDENCE_PROMPT_TOKENS,
        MAX_OBSUNIT_PROMPT_TOKENS,
        MIAPPE_JSON_PATH,
        MIAPPE_TSV_PATH,
        OBSUNIT_PROMPT_PATH,
        STAGE2_PROMPT_PATH,
        STUDY_STAGES,
    )
    from helpers import (
        clean_llm_json_text as base_clean_llm_json_text,
        ensure_directory,
        format_validation_errors,
        load_json,
        token_count,
        truncate_to_tokens,
        write_json,
    )

ModelT = TypeVar("ModelT", bound=BaseModel)

PROMPT_TEMPLATES: Dict[str, str] = {
    "Scientific Name": "Extract the scientific name(s) of the species studied in the text. Use binomial nomenclature (e.g., Quercus robur), and include full names only, avoiding abbreviations unless unambiguous.",
    "Genetic Traits": "Extract the names of genes explicitly mentioned in the study. Include gene symbols (e.g., FT, AP1, WRKY70), gene identifiers (e.g., Potri.001G045600), and any standard gene or locus names. Exclude descriptions of methods, markers, or general genetic processes. Focus only on named genes.",
    "Phenotypic Traits": "Extract all phenotypic traits that were measured or evaluated in the study. Include quantitative (e.g., tree height, bud set timing) and qualitative traits (e.g., susceptibility to pathogens, leaf shape). Use full descriptive terms, and avoid duplicating genetic or environmental terms unless the study itself conflates them. Clarify units or measurement context where available. Whenever possible, include the units of measurement (e.g., cm, mm, mmol m⁻² s⁻¹, °C) and a brief description of how or where the sample was taken (e.g., upper canopy sun-exposed leaves, terminal shoot, current-year foliage).",
    "Environmental Traits": "Extract all abiotic environmental variables that were measured, modeled, or analyzed in the study (e.g., precipitation, altitude, temperature, drought). Focus on variables, not locations or habitats. Exclude vague mentions unless they are tied to quantitative analysis. Mention units or data sources (e.g., annual mean temperature from WorldClim).",
    "Traits with Associations": "Identify all traits (genetic, phenotypic, or environmental) that are explicitly reported to have statistically significant associations with other factors, such as SNPs, QTLs, environmental variables, or phenotypes. Include the associated trait and the context (e.g., DBH associated with SNP locus X on chr3). Avoid generic repetitions or vague associations—prefer structured, specific findings.",
    "Genotyping Technology": "Extract all genotyping or sequencing technology details mentioned in the text. This includes platforms (e.g., Illumina HiSeq, PacBio, Oxford Nanopore), sequencing methods (e.g., GBS, RAD-seq, WGS), library preparation protocols (e.g., exome capture, bisulfite conversion), and any associated instruments or machines used. Be comprehensive, and include version numbers or model names where available.",
    "Geolocation": "Extract the geographic location(s) where the study was conducted or samples collected. Include named locations (e.g., states, provinces, countries), specific sites (e.g., rivers, forests, research stations), and coordinates (latitude/longitude) if available. Ensure place names are complete, and use context to infer missing hierarchy when needed (e.g., Oregon → Oregon, USA).",
    "Environment Description": "Extract descriptions of the environment or ecosystem where the study took place. Include habitat types (e.g., boreal forest, riparian zone), land use (e.g., agricultural plot, managed plantation), and climatic or ecological context (e.g., drought-prone, temperate, high-elevation). Clarify temporal/spatial setup if provided (e.g., common garden at Totem Field, 2008–2012).",
    "Genome Assembly": "Extract the reference genome or genome assembly used, if any. Include version numbers or identifiers (e.g., Populus trichocarpa v4.1, TAIR10) and database references if available.",
    "Data Origin": "Determine the source of data used in the study: whether it was generated by the authors (primary data), obtained from repositories or prior studies (referenced data), or both. Use textual clues (e.g., we sampled, data from NCBI, from previous study) to infer the origin. If unclear, state Ambiguous and briefly explain why.",
    "Data Types": "Extract and categorize the types of data used: genotypic (e.g., SNPs, gene sequences), phenotypic (e.g., height, disease resistance), and/or environmental (e.g., soil moisture, climate). Include all that apply.",
    "Experimental Design": "Extract a short description of the experimental design used in the study, including any statistical design where applicable. When possible, map the design to one or more of the following controlled labels: agronomic experimental design, completely randomized design, demonstration strip design, factorial design, lattice design, alpha lattice design, square lattice design, randomized complete block design, latin square design, replicated control design, rotation layout, non-serial layout, serial layout, split plot design, strip plot design, disease state design, intervention design, strain comparison design. If multiple designs are clearly described, return a list. If the design is explicitly stated as unknown, aggregated/reduced data, or none, reflect that. If the design cannot be determined from the text, set the value to null and briefly explain why in the notes field.",
    "Growth Facility": "Determine the primary growth facility or environment where plants or experimental subjects were grown or maintained. Choose exactly one of the following controlled options when supported by the text: field study (PECO_0007256), greenhouse study (PECO_0007248), growth chamber study (PECO_0007269), laboratory study (PECO_0007255). If multiple environments are described, select the one most central to the main results and explain your choice in the notes. If the growth facility cannot be confidently determined, set the value to null and use the notes field to describe the ambiguity.",
    "Cultural Practices": "Extract any cultural or management practices applied in the study, including irrigation, fertilization, thinning, pruning, planting density, mowing, soil amendments, pest control, or other husbandry procedures. Provide a short free-text description. If the text specifies a rationale (e.g., irrigated to avoid water stress), include it. If no cultural practices are described, return null."
    ,
    "analysisMethods": "Extract the primary analysis methods used in the study. Capture terms such as GWAS, QTL mapping, association study, linkage analysis, mixed models, genomic selection, and related statistical/analytical approaches. Return a list if multiple methods are used; otherwise a single value."
}
def clean_llm_json_text(raw: str) -> str:
    return base_clean_llm_json_text(raw)


def parse_json_with_fallbacks(raw: str) -> Dict[str, object]:
    """Parse LLM JSON conservatively.

    Start with the shared cleaner, then try a couple of narrow fallback repairs
    only if JSON parsing still fails. This avoids corrupting already-valid JSON
    by aggressively unescaping quotes inside evidence strings.
    """
    candidates = [base_clean_llm_json_text(raw)]

    stripped = candidates[0]
    # Some model responses over-escape object keys while leaving values intact.
    candidates.append(re.sub(r'([,{]\s*)\\"([^"]+)\\":', r'\1"\2":', stripped))
    # Last resort: remove escaped quotes only when they appear to wrap a scalar
    # immediately after a key/value separator or right before a container close.
    narrowed = re.sub(r'(?<=:\s)\\"(?=[^"\n]*\\")', '"', stripped)
    narrowed = re.sub(r'\\"(?=\s*[,}\]])', '"', narrowed)
    candidates.append(narrowed)

    last_error: Exception | None = None
    seen: set[str] = set()
    for candidate in candidates:
        if candidate in seen:
            continue
        seen.add(candidate)
        try:
            return json.loads(candidate)
        except Exception as exc:
            last_error = exc
    assert last_error is not None
    raise last_error


def call_openai(messages: List[Dict[str, str]], model: str, *, json_object: bool = False) -> str:
    client = OpenAI()
    kwargs = {"model": model, "messages": messages}
    if not model.startswith("gpt-5"):
        kwargs["temperature"] = 0
    if json_object:
        kwargs["response_format"] = {"type": "json_object"}
    response = client.chat.completions.create(**kwargs)
    return response.choices[0].message.content if response and response.choices else ""


def call_openai_structured(messages: List[Dict[str, str]], model: str, schema: Type[ModelT]) -> ModelT:
    client = OpenAI()
    kwargs = {"model": model, "messages": messages, "response_format": schema}
    if not model.startswith("gpt-5"):
        kwargs["temperature"] = 0
    response = client.beta.chat.completions.parse(**kwargs)
    parsed = response.choices[0].message.parsed if response and response.choices else None
    if parsed is None:
        raise ValueError("Structured output parsing returned no parsed message")
    return parsed


def build_repair_messages(messages: List[Dict[str, str]], raw: str, error_text: str) -> List[Dict[str, str]]:
    return [
        *messages,
        {"role": "assistant", "content": raw},
        {
            "role": "user",
            "content": (
                "Your previous response was not valid for the required JSON schema.\n"
                "Fix it and return ONLY corrected JSON. Do not add markdown, comments, or explanation.\n"
                "Preserve the same meaning where possible.\n\n"
                f"Validation / parsing issues:\n{error_text}"
            ),
        },
    ]

# Study metadata extraction

def extract_primary_binomial(value: object) -> Optional[str]:
    """Extract the first valid Genus species binomial from a value."""
    # Accept strings or lists; ignore abbreviated genus (e.g., P. trichocarpa)
    candidates: List[str] = []
    if isinstance(value, str):
        candidates = [value]
    elif isinstance(value, list):
        candidates = [str(v) for v in value if v]
    else:
        return None
    pattern = re.compile(r"\b([A-Z][a-z]+)\s+([a-z][a-z\-]{1,})\b")
    for item in candidates:
        match = pattern.search(item)
        if match:
            genus, species = match.group(1), match.group(2)
            return f"{genus} {species}"
    return None


def study_binomial(study_meta: dict) -> Optional[str]:
    """Best 'Genus species' for the NCBI taxonomy lookup (F5b).

    Prefer ``organism`` (a full binomial, or a list of them), then fall back to
    ``genus`` + ``species``. Avoids the dead-enrichment bug where a bare species
    epithet (e.g. 'trichocarpa') was passed alone and never matched
    extract_primary_binomial's 'Genus species' pattern. Fields may be plain strings
    or ``{"value": ...}`` dicts; a multi-species ``species`` ('a; b') uses the first.
    """
    def _val(field: str) -> object:
        v = study_meta.get(field) if isinstance(study_meta, dict) else None
        return v.get("value") if isinstance(v, dict) else v

    organism = _val("organism")
    if organism:
        binomial = extract_primary_binomial(organism)
        if binomial:
            return binomial
    genus, species = _val("genus"), _val("species")
    if genus and species:
        first_species = str(species).split(";")[0].split(",")[0].strip()
        binomial = extract_primary_binomial(f"{genus} {first_species}")
        if binomial:
            return binomial
    return None

def fetch_ncbi_taxonomy_id(scientific_name: str) -> Optional[str]:
    """Lookup NCBI Taxonomy ID for a genus+species scientific name."""
    # Query NCBI E-utilities taxonomy search for a Taxonomy ID
    if not scientific_name:
        return None
    url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
    params = {
        "db": "taxonomy",
        "term": scientific_name,
        "retmode": "json",
    }
    try:
        resp = requests.get(url, params=params, timeout=10)
        if resp.status_code != 200:
            return None
        data = resp.json()
        id_list = data.get("esearchresult", {}).get("idlist", []) or []
        return id_list[0] if id_list else None
    except Exception as e:
        print(f"❌ Error fetching NCBI Taxonomy ID: {e}")
        return None


# ---------------------------------------------------------------------------
# Stage 2 helpers: MIAPPE loader + template wiring
# ---------------------------------------------------------------------------

@dataclass
class MiappeField:
    """Container for a MIAPPE field definition from the TSV."""
    section: str
    label: str
    codename: str
    definition: str
    example: str
    value_format: str
    cardinality: str

def load_miappe_fields_from_json(
    path: Path | str,
    stages: set[str] | None = None,
) -> List[MiappeField]:
    """Load MIAPPE fields from annotated JSON, optionally filtered by pipeline_stage.

    Args:
        path: Path to miappe_fields.json
        stages: Set of pipeline_stage values to include. None = all extractable fields.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"MIAPPE fields JSON not found: {path}")
    raw = json.loads(path.read_text(encoding="utf-8"))
    fields: List[MiappeField] = []
    for entry in raw:
        if not entry.get("extractable", False):
            continue
        if stages is not None and entry.get("pipeline_stage") not in stages:
            continue
        fields.append(
            MiappeField(
                section=entry.get("miappe_section", "GENERAL"),
                label=entry.get("label", ""),
                codename=entry.get("codename", ""),
                definition=entry.get("definition", ""),
                example=entry.get("example", ""),
                value_format=entry.get("format", ""),
                cardinality=entry.get("cardinality", ""),
            )
        )
    return fields

def load_miappe_fields(path: Path | str) -> List[MiappeField]:
    """Load MIAPPE fields from a TSV checklist file (legacy fallback)."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"MIAPPE checklist not found: {path}")
    fields: List[MiappeField] = []
    current_section = "GENERAL"
    with open(path, "r", encoding="utf-8", errors="ignore") as handle:
        reader = csv.DictReader(handle, delimiter="\t")
        for row in reader:
            label = (row.get("MIAPPE Check list") or "").strip()
            codename = (row.get("Codename") or "").strip()
            definition = (row.get("Definition") or "").strip()
            example = (row.get("Example") or "").strip()
            fmt = (row.get("Format") or "").strip()
            cardinality = (row.get("Cardinality") or "").strip()
            if not codename and label:
                if label.isupper():
                    current_section = label
                    continue
                if not any([definition, example, fmt]):
                    continue
            if not label or not codename:
                continue
            fields.append(
                MiappeField(
                    section=current_section,
                    label=label,
                    codename=codename,
                    definition=definition,
                    example=example,
                    value_format=fmt,
                    cardinality=cardinality,
                )
            )
    return fields

def format_miappe_catalog(fields: Sequence[MiappeField]) -> str:
    """Format MIAPPE fields as a human-readable catalog string."""
    # Render MIAPPE field definitions into a plain-text catalog for the prompt
    lines: List[str] = []
    for field in fields:
        line = f"[{field.section}] {field.label} ({field.codename}) — {field.definition}"
        if field.value_format:
            line += f" | Format: {field.value_format}"
        if field.cardinality:
            line += f" | Cardinality: {field.cardinality}"
        if field.example:
            line += f" | Example: {field.example}"
        lines.append(line)
    return "\n".join(lines)

def format_template_catalog(templates: Dict[str, str]) -> str:
    """Format PROMPT_TEMPLATES as a field template catalog."""
    # Render field templates dict into a plain-text catalog for the prompt
    lines: List[str] = []
    for name, instr in templates.items():
        lines.append(f"Field: {name}")
        lines.append(f"Instruction: {instr}")
        lines.append("---")
    return "\n".join(lines)

def format_sections_for_prompt(parsed_doc: Dict[str, object]) -> str:
    """Format the best available section text for the LLM, omitting References."""
    sections = (
        parsed_doc.get("section_text_markdown")
        or parsed_doc.get("section_text_plain")
        or parsed_doc.get("section_text")
        or {}
    )
    return format_sections_with_budget(sections, max_tokens=60000)

def format_sections_with_budget(sections: Dict[str, str], max_tokens: int) -> str:
    """Prioritize sections and truncate if total tokens exceed the budget."""
    # Prioritize key sections and truncate to stay under LLM token limits
    priority_order = ["Methods", "Results", "Abstract", "Discussion"]
    filtered_sections: List[Tuple[str, str]] = []
    for name, text in sections.items():
        if name.strip().lower().startswith("references"):
            continue
        filtered_sections.append((name, text))
    if not filtered_sections:
        return ""

    def section_key(item: Tuple[str, str]) -> Tuple[int, int]:
        name = item[0]
        try:
            priority_idx = priority_order.index(name)
        except ValueError:
            priority_idx = len(priority_order)
        return (priority_idx, 0)

    # Keep original order for non-priority sections while elevating priority ones
    priority_set = set(priority_order)
    ordered: List[Tuple[str, str]] = []
    for name, text in filtered_sections:
        if name in priority_set:
            continue
        ordered.append((name, text))
    prioritized = [(name, text) for name, text in filtered_sections if name in priority_set]
    # Preserve the priority order explicitly
    prioritized.sort(key=section_key)
    ordered_sections = prioritized + ordered

    total_tokens = sum(token_count(text) for _, text in ordered_sections)
    if total_tokens <= max_tokens:
        lines = [f"### {name}\n{text}" for name, text in ordered_sections]
        return "\n\n".join(lines)

    remaining = max_tokens
    lines: List[str] = []
    for name, text in ordered_sections:
        if remaining <= 0:
            break
        section_tokens = token_count(text)
        if section_tokens <= remaining:
            lines.append(f"### {name}\n{text}")
            remaining -= section_tokens
            continue
        truncated = truncate_to_tokens(text, remaining)
        if truncated:
            lines.append(f"### {name}\n{truncated}")
        break
    return "\n\n".join(lines)

def load_stage2_prompt_template(prompt_path: Optional[Path] = None) -> str:
    """Load the Stage-2 base prompt template from disk."""
    # Read the configured or overridden Stage-2 prompt template file
    path = Path(prompt_path) if prompt_path else STAGE2_PROMPT_PATH
    if not path.exists():
        raise FileNotFoundError(f"Stage 2 prompt template not found: {path}")
    return path.read_text(encoding="utf-8")

def build_stage2_messages(
    parsed_doc: Dict[str, object],
    miappe_fields: Sequence[MiappeField],
    prompt_style: str = "v3.2",
    prompt_path: Optional[Path] = None,
    catalog_mode: str = "miappe",
) -> List[Dict[str, str]]:
    """Build ChatCompletion messages for Stage 2 based on catalog mode."""
    # Construct system/user messages combining catalog, metadata, and section text
    doc_meta = parsed_doc.get("metadata", {}) or {}
    if catalog_mode == "curated":
        catalog_text = format_template_catalog(PROMPT_TEMPLATES)
        catalog_label = "Metadata Field Template Catalog"
    else:
        # Append analysisMethods as a properly-formatted MIAPPE catalog entry so
        # the LLM sees a consistent format and doesn't treat "Instruction:" as
        # a meta-command that overrides the rest of the catalog.
        analysis_field = MiappeField(
            section="ADDITIONAL",
            label="Primary analysis methods",
            codename="analysisMethods",
            definition=PROMPT_TEMPLATES.get("analysisMethods", "Extract the primary analysis methods used in the study (e.g., GWAS, QTL mapping, mixed models). Return a list."),
            example="GWAS, QTL mapping, mixed linear model",
            value_format="list of strings",
            cardinality="0-many",
        )
        augmented_fields = list(miappe_fields) + [analysis_field]
        catalog_text = format_miappe_catalog(augmented_fields)
        catalog_label = "MIAPPE/TPPS Field Catalog"
    sections_text = format_sections_for_prompt(parsed_doc)
    base_template = load_stage2_prompt_template(prompt_path)
    input_block = dedent(
        f"""
        ---
        ### Input 1 — {catalog_label}

        {catalog_text}

        ---
        ### Input 2 — Parsed Document (summary)

        Document metadata:
        - document_id: {parsed_doc.get("document_id")}
        - Title: {doc_meta.get("title")}
        - CrossRef title: {doc_meta.get("crossref_title")}
        - CrossRef authors: {doc_meta.get("crossref_authors")}
        - DOI: {doc_meta.get("doi")}
        - Links: {doc_meta.get("links")}
        - Detected sections: {doc_meta.get("detected_sections")}
        - Page count: {doc_meta.get("page_count")}

        Document content grouped by section (preferring section_text_markdown; "References" omitted):
        {sections_text}
        """
    ).strip()
    user_message = base_template.rstrip() + "\n\n" + input_block
    system_message = (
        "You are an applied metadata scientist specializing in MIAPPE/TPPS study-level and trait-focused metadata extraction. "
        "Follow the user's instructions exactly. Think step-by-step internally but "
        "respond ONLY with the final JSON object. Do not use markdown or backticks."
    )
    return [
        {"role": "system", "content": system_message},
        {"role": "user", "content": user_message},
    ]

class MiappeFieldValue(BaseModel):
    """Schema for a single MIAPPE field entry in study_metadata."""
    field_label: Optional[str] = None
    value: object = None  # str, list, or None
    evidence_sections: Optional[List[str]] = None
    evidence_text: Optional[str] = None
    confidence: Optional[Literal["High", "Medium", "Low"]] = None
    notes: Optional[str] = None

    @field_validator("confidence", mode="before")
    @classmethod
    def normalise_confidence(cls, v):
        if isinstance(v, str):
            return v.capitalize()
        return v

class StudyLLMOutput(BaseModel):
    """Legacy schema for *_llm_study.json files emitted before the hard cutover to
    CombinedStudyLLMOutput. Kept so downstream loaders (skeleton.py) can still
    validate or read pre-cutover artifacts. Active study extraction now uses
    CombinedStudyLLMOutput (defined further down in this file)."""
    document_id: str
    study_metadata: Dict[str, MiappeFieldValue]

    @model_validator(mode="after")
    def check_key_fields_present(self):
        recommended = {"studyTitle", "organism", "genus", "species", "locationCountry"}
        missing = recommended - self.study_metadata.keys()
        if missing:
            print(f"⚠️ [validate] study_metadata missing recommended fields: {sorted(missing)}")
        null_required = [
            k for k in ("studyTitle", "organism")
            if k in self.study_metadata and self.study_metadata[k].value is None
        ]
        if null_required:
            print(f"⚠️ [validate] Null value for important fields: {null_required}")
        return self


class OVAlignmentPair(BaseModel):
    """A single alignment between a narrative observed_variable and a supplemental one.

    Returned by the OV-residual LLM matcher in skeleton.py (Task 9 of the
    Phase 1 plan); consumed by the three-layer alignment orchestrator.
    """
    model_config = ConfigDict(extra="ignore")
    narrative_id: str
    supplemental_id: str
    confidence: Literal["High", "Medium", "Low"]


class OVAlignmentOutput(BaseModel):
    """Structured response schema for the residual OV-alignment LLM call.

    A small gpt-5-mini call sends two lists of OV names/IDs and asks for
    semantic alignment pairs the deterministic normalizer couldn't catch.
    Low-confidence pairs are dropped by the caller.
    """
    model_config = ConfigDict(extra="ignore")
    alignments: List[OVAlignmentPair] = []


def validate_stage2_output(data: Dict[str, object]) -> None:
    """Validate Stage 2 LLM output (CombinedStudyLLMOutput shape); log warnings, don't raise."""
    try:
        if "study_metadata" not in data:
            print("⚠️ [validate] LLM response missing 'study_metadata' key")
            return
        CombinedStudyLLMOutput.model_validate(data)
        print("✅ [validate] CombinedStudyLLMOutput schema OK")
    except Exception as exc:
        for err in getattr(exc, "errors", lambda: [{"msg": str(exc)}])():
            loc = " → ".join(str(l) for l in err.get("loc", []))
            print(f"⚠️ [validate] {loc}: {err.get('msg', err)}")

def parse_and_validate_stage2_output(raw: str) -> Dict[str, object]:
    """Clean, parse, and validate the study-stage LLM response (CombinedStudyLLMOutput)."""
    data = parse_json_with_fallbacks(raw)
    # CombinedStudyLLMOutput is defined later in this module (forward reference).
    model = CombinedStudyLLMOutput.model_validate(data)
    return model.model_dump(mode="json", exclude_none=False)


def run_stage2(
    parsed_doc: Dict[str, object],
    miappe_fields: Sequence["MiappeField"],
    model: str,
    out_path: Path,
    prompt_path: Optional[Path] = None,
) -> Optional[Dict[str, object]]:
    """Run Stage 2: merged study + experimental-design + obsunit + samples + observed-variables extraction."""
    chosen_prompt = prompt_path or STAGE2_PROMPT_PATH
    messages = build_stage2_messages(parsed_doc, miappe_fields, prompt_path=chosen_prompt, catalog_mode="miappe")
    raw = call_openai(messages, model=model, json_object=True)
    ensure_directory(out_path.parent)
    fallback = out_path.with_suffix(".raw.txt")
    try:
        data = parse_and_validate_stage2_output(raw)
    except Exception as exc:
        error_text = format_validation_errors(exc)
        print(f"⚠️ [stage2] First-pass JSON/schema validation failed:\n{error_text}")
        repair_messages = build_repair_messages(messages, raw, error_text)
        try:
            repaired_raw = call_openai(repair_messages, model=model, json_object=True)
            data = parse_and_validate_stage2_output(repaired_raw)
            print("✅ [stage2] Repair retry succeeded")
        except Exception as repair_exc:
            with open(fallback, "w", encoding="utf-8") as f:
                f.write(raw)
            raise ValueError(
                f"Stage 2 output was not valid JSON/schema. Saved raw text to {fallback}"
            ) from repair_exc
    # NCBI taxonomy enrichment (preserved from the legacy run_stage2 implementation).
    if isinstance(data, dict) and "taxonomyId" not in (data.get("study_metadata") or {}):
        scientific_name = study_binomial(data.get("study_metadata") or {})
        taxonomy_id = fetch_ncbi_taxonomy_id(scientific_name) if scientific_name else None
        taxonomy_payload = {
            "value": taxonomy_id,
            "evidence_text": f"NCBI Taxonomy lookup for '{scientific_name}'" if scientific_name else None,
            "source_section": "NCBI Taxonomy API",
            "confidence": "medium" if taxonomy_id else "low",
        }
        data.setdefault("study_metadata", {})["taxonomyId"] = dict(taxonomy_payload)
        # (F5b) the junk top-level ``data["taxonomyId"]`` mirror write was removed —
        # the taxonomyId belongs only under study_metadata.
    validate_stage2_output(data)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    print(f"✅ Stage 2 study JSON saved: {out_path}")
    return data

# ---------------------------------------------------------------------------
# CLI glue
# ---------------------------------------------------------------------------

# Observation units and samples extraction

def load_obsunit_prompt() -> str:
    """Load the observation unit/sample extraction prompt."""
    if not OBSUNIT_PROMPT_PATH.exists():
        raise FileNotFoundError(f"ObsUnit prompt not found: {OBSUNIT_PROMPT_PATH}")
    return OBSUNIT_PROMPT_PATH.read_text(encoding="utf-8")

def load_stage2_traits(doc_dir: Path, doc_id: str) -> list[str]:
    """Load trait names extracted by llm_study.py for injection into the obsunit prompt."""
    study_path = doc_dir / f"{doc_id}_llm_study.json"
    if not study_path.exists():
        return []
    try:
        data = json.loads(study_path.read_text(encoding="utf-8"))
        sm = data.get("study_metadata", {})
        traits = []
        for field in ("variableName", "traitName", "traitCharacteristic"):
            entry = sm.get(field, {})
            if not entry:
                continue
            val = entry.get("value") if isinstance(entry, dict) else entry
            if isinstance(val, list):
                traits.extend(str(v) for v in val if v)
            elif val:
                traits.append(str(val))
        # Deduplicate while preserving order
        seen = set()
        deduped = []
        for t in traits:
            if t.lower() not in seen:
                seen.add(t.lower())
                deduped.append(t)
        return deduped
    except Exception:
        return []

def load_supporting_file_evidence(doc_dir: Path, doc_id: str) -> dict:
    """Load enriched supplemental file evidence when present, else deterministic evidence."""
    candidates = [
        doc_dir / f"{doc_id}_file_evidence_enriched.json",
        doc_dir / f"{doc_id}_file_evidence.json",
    ]
    evidence_path = None
    for candidate in candidates:
        if candidate.exists():
            evidence_path = candidate
            break
    if evidence_path is None:
        return {}
    try:
        return json.loads(evidence_path.read_text(encoding="utf-8"))
    except Exception:
        return {}

def format_file_evidence_for_prompt(
    file_evidence: dict,
    *,
    max_tables: int = 5,
    max_sheets_per_table: int = 5,
    max_preview_rows: int = 3,
    max_notes_per_table: int = 2,
    max_docs: int = 3,
    max_doc_pages: int = 1,
) -> str:
    """Render compact supplemental-file evidence for the obsunit prompt."""
    if not file_evidence:
        return ""
    lines: List[str] = []
    summary = file_evidence.get("summary", {}) or {}
    lines.append("### Supplemental file evidence")
    lines.append(
        f"- table_file_count: {summary.get('table_file_count', 0)}"
    )
    lines.append(
        f"- document_file_count: {summary.get('document_file_count', 0)}"
    )
    assessment_map = {}
    for assessment in (file_evidence.get("llm_assessment", {}) or {}).get("table_assessments", []):
        key = (assessment.get("file_name"), assessment.get("sheet_name"))
        assessment_map[key] = assessment

    for table in file_evidence.get("supplemental_tables", [])[:max_tables]:
        lines.append(f"- table_file: {table.get('file_name')}")
        id_cols = table.get("identifier_columns") or []
        group_cols = table.get("grouping_columns") or []
        trait_cols = table.get("trait_columns") or []
        marker_cols = table.get("marker_columns") or []
        if id_cols:
            lines.append(f"  identifier_columns: {id_cols}")
        if group_cols:
            lines.append(f"  grouping_columns: {group_cols}")
        if trait_cols:
            lines.append(f"  trait_columns: {trait_cols[:12]}")
        if marker_cols:
            lines.append(f"  marker_columns: {marker_cols[:12]}")
        for sheet in table.get("sheet_summaries", [])[:max_sheets_per_table]:
            assessment = assessment_map.get((table.get("file_name"), sheet.get("sheet_name")), {})
            if assessment and assessment.get("usefulness_for_obsunits") == "low":
                continue
            lines.append(f"  sheet: {sheet.get('sheet_name')}")
            if assessment:
                lines.append(f"    sheet_role: {assessment.get('sheet_role')}")
                lines.append(f"    usefulness_for_obsunits: {assessment.get('usefulness_for_obsunits')}")
                lines.append(f"    usefulness_for_ner: {assessment.get('usefulness_for_ner')}")
                lines.append(f"    explanation: {assessment.get('explanation')}")
            headers = sheet.get("headers") or []
            if headers:
                lines.append(f"    headers: {headers[:20]}")
            preview_rows = sheet.get("preview_rows") or []
            for row in preview_rows[:max_preview_rows]:
                lines.append(f"    preview_row: {row}")
        if table.get("notes"):
            notes = table.get("notes") or []
            for note in notes[:max_notes_per_table]:
                lines.append(f"  note: {note}")
    for doc in file_evidence.get("supplemental_documents", [])[:max_docs]:
        lines.append(f"- supplemental_document: {doc.get('file_name')}")
        for page in doc.get("page_summaries", [])[:max_doc_pages]:
            head_lines = page.get("head_lines") or []
            if head_lines:
                lines.append(f"  head_lines: {head_lines[:12]}")
    lines.append(
        "Use these file summaries as additional evidence for observation-unit, sample, replicate, block, plot, tree, clone, and trait-method extraction. "
        "Do not invent structure that is not supported by the paper text or supplemental evidence."
    )
    return "\n".join(lines)

def build_obsunit_messages(
    parsed_doc: dict,
    doc_dir: Path | None = None,
    *,
    method_text_limit: int = 15000,
    results_text_limit: int = 5000,
    file_evidence_options: Optional[dict] = None,
    include_file_evidence: bool = True,
) -> list:
    """Build messages for observation unit/sample extraction."""
    # Extract only Methods section (most relevant)
    sections = (
        parsed_doc.get("section_text_markdown")
        or parsed_doc.get("section_text_plain")
        or parsed_doc.get("section_text")
        or {}
    )
    methods_text = ""
    remaining_method_chars = method_text_limit

    # Look for methods-related sections
    method_sections = ["Materials and Methods", "Methods", "Experimental Procedures",
                      "Study Design", "Experimental Design"]

    for key in method_sections:
        section_text = sections.get(key, "")
        if section_text and remaining_method_chars > 0:
            section_excerpt = section_text[:remaining_method_chars]
            methods_text += f"### {key}\n{section_excerpt}\n\n"
            remaining_method_chars -= len(section_excerpt)

    # Fallback to full text if no methods section found
    if not methods_text:
        methods_text = sections.get("FullText", "")[:method_text_limit]

    # Also get some context from Results if needed
    results_text = sections.get("Results", "")[:results_text_limit]
    if results_text:
        methods_text += f"\n### Results (for context on sample sizes)\n{results_text}"

    if not methods_text:
        methods_text = sections.get("FullText", "")[:method_text_limit]

    base_prompt = load_obsunit_prompt()

    # Inject Stage 2 trait list so the LLM extracts methods for the right traits
    trait_section = ""
    file_evidence_section = ""
    if doc_dir is not None:
        doc_id = parsed_doc.get("document_id", "")
        stage2_traits = load_stage2_traits(doc_dir, doc_id)
        if stage2_traits:
            trait_list = "\n".join(f"- {t}" for t in stage2_traits)
            trait_section = dedent(f"""
                ---

                ### Traits identified in study-level extraction

                The following traits were already extracted from this paper. For the
                `trait_methods` array, extract method/scale information for each of
                these traits specifically (use the same trait name exactly):

                {trait_list}
            """)
        file_evidence = load_supporting_file_evidence(doc_dir, doc_id) if include_file_evidence else {}
        if file_evidence:
            file_evidence_text = format_file_evidence_for_prompt(
                file_evidence,
                **(file_evidence_options or {})
            )
            if file_evidence_text:
                file_evidence_section = dedent(f"""
                    ---

                    {file_evidence_text}
                """)

    user_message = dedent(f"""
        {base_prompt}
        {trait_section}
        {file_evidence_section}
        ---

        ### Document: {parsed_doc.get('document_id')}

        ### Methods Section Text

        {methods_text}

        ---

        Respond ONLY with a JSON object matching the schema above. No markdown, no backticks.
    """).strip()

    system_message = (
        "You are an expert plant biologist specializing in experimental design. "
        "Extract structured information about observation units and samples from "
        "scientific methods sections. Be precise and include evidence for all extractions."
    )

    return [
        {"role": "system", "content": system_message},
        {"role": "user", "content": user_message},
    ]

def build_obsunit_messages_with_budget(parsed_doc: dict, doc_dir: Path | None = None) -> list:
    """Build an obsunit prompt that fits within a conservative token budget."""
    configs = [
        dict(method_text_limit=15000, results_text_limit=5000, include_file_evidence=True, file_evidence_options=dict(max_tables=5, max_sheets_per_table=5, max_preview_rows=3, max_notes_per_table=2, max_docs=3, max_doc_pages=1)),
        dict(method_text_limit=12000, results_text_limit=4000, include_file_evidence=True, file_evidence_options=dict(max_tables=3, max_sheets_per_table=3, max_preview_rows=2, max_notes_per_table=1, max_docs=1, max_doc_pages=1)),
        dict(method_text_limit=10000, results_text_limit=3000, include_file_evidence=True, file_evidence_options=dict(max_tables=2, max_sheets_per_table=2, max_preview_rows=1, max_notes_per_table=1, max_docs=0, max_doc_pages=0)),
        dict(method_text_limit=10000, results_text_limit=3000, include_file_evidence=False, file_evidence_options=None),
        dict(method_text_limit=7000, results_text_limit=2000, include_file_evidence=False, file_evidence_options=None),
        dict(method_text_limit=5000, results_text_limit=1000, include_file_evidence=False, file_evidence_options=None),
    ]
    last_messages = build_obsunit_messages(parsed_doc, doc_dir=doc_dir)
    for config in configs:
        messages = build_obsunit_messages(parsed_doc, doc_dir=doc_dir, **config)
        prompt_text = "\n\n".join(str(message.get("content", "")) for message in messages)
        prompt_tokens = token_count(prompt_text)
        last_messages = messages
        if prompt_tokens <= MAX_OBSUNIT_PROMPT_TOKENS:
            print(f"[obsunit] Prompt size {prompt_tokens} tokens within budget ({MAX_OBSUNIT_PROMPT_TOKENS})")
            return messages
        print(f"[obsunit] Prompt size {prompt_tokens} exceeds budget; trimming with {config}")
    return last_messages


# ---------------------------------------------------------------------------
# Pydantic output schemas
# ---------------------------------------------------------------------------

class ExperimentalFactor(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expeFactorType: Optional[str] = None
    expeFactorDesc: Optional[str] = None
    expeFactorValues: List[str] = []
    evidence_text: Optional[str] = None
    confidence: Optional[Literal["High", "Medium", "Low"]] = None
    notes: Optional[str] = None

    @field_validator("confidence", mode="before")
    @classmethod
    def normalise_confidence(cls, v):
        if isinstance(v, str):
            return v.capitalize()
        return v


class BlockingInfo(BaseModel):
    model_config = ConfigDict(extra="ignore")

    present: Optional[bool] = None
    num_blocks: Optional[Union[int, float, str]] = None
    block_factor: Optional[str] = None


class ReplicationInfo(BaseModel):
    model_config = ConfigDict(extra="ignore")

    type: Optional[str] = None
    replicates_per_unit: Optional[Union[int, float, str]] = None
    notes: Optional[str] = None


class ExperimentalDesign(BaseModel):
    model_config = ConfigDict(extra="ignore")

    expeDesignDesc: Optional[str] = None
    expeDesignType: Optional[str] = None
    expeDesignTypeAccession: Optional[str] = None
    obsUnitLevelHierarchy: Optional[str] = None
    obsUnitDesc: Optional[str] = None
    totalObservationUnits: Optional[Union[int, float, str]] = None
    blocking: Optional[BlockingInfo] = None
    replication: Optional[ReplicationInfo] = None
    evidence_text: Optional[str] = None
    confidence: Optional[Literal["High", "Medium", "Low"]] = None
    notes: Optional[str] = None

    @field_validator("confidence", mode="before")
    @classmethod
    def normalise_confidence(cls, v):
        if isinstance(v, str):
            return v.capitalize()
        return v

    @field_validator("expeDesignType", mode="before")
    @classmethod
    def check_agro_accession(cls, v):
        if v and str(v).startswith("AGRO:"):
            return v
        if v and str(v).startswith("CO_"):
            return v
        if v and ":" in str(v):
            print(f"⚠️ [validate] expeDesignType '{v}' is not a recognized AGRO/CO accession")
        return v


class ObservationUnitRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    obsUnitType: Optional[str] = None
    obsUnitDescription: Optional[str] = None
    identifierPattern: Optional[str] = None
    spatialDistribution: List[str] = []
    obsUnitFactorValue: List[str] = []
    totalCount: Optional[Union[int, float, str]] = None
    isPhysicalUnit: Optional[bool] = None
    isAnalyticalUnit: Optional[bool] = None
    evidence_text: Optional[str] = None
    confidence: Optional[Literal["High", "Medium", "Low"]] = None
    notes: Optional[str] = None

    @field_validator("confidence", mode="before")
    @classmethod
    def normalise_confidence(cls, v):
        if isinstance(v, str):
            return v.capitalize()
        return v


class SampleRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sampleType: Optional[str] = None
    sampleDesc: Optional[str] = None
    anatomicalEntity: Optional[str] = None
    anatomicalEntityAccession: Optional[str] = None
    developmentStage: Optional[str] = None
    developmentStageAccession: Optional[str] = None
    collectionDate: Optional[str] = None
    collectionMethod: Optional[str] = None
    storageMethod: Optional[str] = None
    purpose: Optional[str] = None
    sourceObservationUnit: Optional[str] = None
    sourceBiologicalMaterial: Optional[str] = None
    samplesPerUnit: Optional[Union[int, float, str]] = None
    totalSamples: Optional[Union[int, float, str]] = None
    evidence_text: Optional[str] = None
    confidence: Optional[Literal["High", "Medium", "Low"]] = None
    notes: Optional[str] = None

    @field_validator("confidence", mode="before")
    @classmethod
    def normalise_confidence(cls, v):
        if isinstance(v, str):
            return v.capitalize()
        return v

    @field_validator("anatomicalEntityAccession", "developmentStageAccession", mode="before")
    @classmethod
    def check_po_accession(cls, v):
        if v and not str(v).startswith("PO:"):
            print(f"⚠️ [validate] accession '{v}' does not start with 'PO:'")
        return v


class ObservedVariableRow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    variableId: Optional[str] = None
    variableName: Optional[str] = None
    traitName: Optional[str] = None
    traitEntity: Optional[str] = None
    traitEntityAccessionNumber: Optional[str] = None
    traitCharacteristic: Optional[str] = None
    traitCharacteristicAccessionNumber: Optional[str] = None
    methodName: Optional[str] = None
    methodDesc: Optional[str] = None
    methodRef: Optional[str] = None
    scaleName: Optional[str] = None
    scaleType: Optional[Literal["Numerical", "Ordinal", "Nominal", "Date", "Text"]] = None
    timeScale: Optional[str] = None
    recordedOn: Optional[str] = None
    sourceSample: Optional[str] = None
    sourceObservationUnit: Optional[str] = None
    evidence_text: Optional[str] = None
    confidence: Optional[Literal["High", "Medium", "Low"]] = None
    notes: Optional[str] = None

    @field_validator("confidence", mode="before")
    @classmethod
    def normalise_confidence(cls, v):
        if isinstance(v, str):
            return v.capitalize()
        return v

    @field_validator("scaleType", mode="before")
    @classmethod
    def normalise_scale_type(cls, v):
        if isinstance(v, str):
            return v.capitalize()
        return v

    @field_validator("traitEntityAccessionNumber", mode="before")
    @classmethod
    def check_trait_entity_accession(cls, v):
        if v and not str(v).startswith("PO:"):
            print(f"⚠️ [validate] trait_entity_accession '{v}' does not start with 'PO:'")
        return v


class ObsUnitLLMOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    experimental_design: ExperimentalDesign
    experimental_factors: List[ExperimentalFactor]
    observation_units: List[ObservationUnitRow]
    samples: List[SampleRow]
    observed_variables: List[ObservedVariableRow]

    @model_validator(mode="after")
    def check_nonempty(self):
        if not self.observation_units:
            print("⚠️ [validate] observation_units is empty or missing")
        if not self.observed_variables:
            print("⚠️ [validate] observed_variables is empty or missing")
        return self


class CombinedStudyLLMOutput(BaseModel):
    """Merged schema for the combined miappe + obsunit study extraction call.

    Covers everything the legacy --task study (miappe) emitted, plus everything
    --task obsunits (experimental_design / factors / observation_units / samples /
    observed_variables) used to emit — but called in a single LLM round-trip
    against the parsed article (no supplemental-file evidence in scope).
    """
    model_config = ConfigDict(extra="ignore")

    document_id: str
    study_metadata: Dict[str, MiappeFieldValue]
    experimental_design: Optional[ExperimentalDesign] = None
    experimental_factors: List[ExperimentalFactor] = []
    observation_units: List[ObservationUnitRow] = []
    samples: List[SampleRow] = []
    observed_variables: List[ObservedVariableRow] = []
    # F12a — expected panel/sample sizes captured at the study stage as enumeration
    # HINTS for the downstream harness (a search target + coverage check, NEVER a
    # fabrication license). Optional: None when the paper states no count.
    expectedBiologicalMaterialCount: Optional[int] = None
    expectedObservationUnitCount: Optional[int] = None
    expectedCountQuote: Optional[str] = None

    @model_validator(mode="after")
    def warn_on_gaps(self):
        recommended = {"studyTitle", "organism", "genus", "species", "locationCountry"}
        missing = recommended - self.study_metadata.keys()
        if missing:
            print(f"⚠️ [validate] study_metadata missing recommended fields: {sorted(missing)}")
        if self.experimental_design is None:
            print("⚠️ [validate] experimental_design is null")
        if not self.observation_units:
            print("⚠️ [validate] observation_units is empty")
        if not self.observed_variables:
            print("⚠️ [validate] observed_variables is empty")
        return self

def validate_obsunit_output(data: dict) -> None:
    """Validate obsunit LLM output against Pydantic schema; log warnings, don't raise."""
    try:
        ObsUnitLLMOutput.model_validate(data)
        print("✅ [validate] obsunit schema OK")
    except Exception as exc:
        for err in getattr(exc, "errors", lambda: [{"msg": str(exc)}])():
            loc = " → ".join(str(l) for l in err.get("loc", []))
            print(f"⚠️ [validate] {loc}: {err.get('msg', err)}")

def parse_and_validate_obsunit_output(raw: str) -> dict:
    """Clean, parse, and validate a raw LLM response."""
    clean = clean_llm_json_text(raw)
    data = json.loads(clean)
    model = ObsUnitLLMOutput.model_validate(data)
    return model.model_dump(mode="json", exclude_none=False)


# ---------------------------------------------------------------------------
# F5-counts: grounding guard for totalObservationUnits
# ---------------------------------------------------------------------------

def is_grounded_count(count: "int | float | str | None", *texts: str) -> bool:
    """Return True if *count* is grounded in at least one of *texts*.

    Grounded means the integer form of the count (e.g. ``41796``) or its
    common thousands-comma form (e.g. ``"41,796"``) appears as a literal
    substring of at least one source text.

    Special cases:
    - ``None`` → trivially grounded (no value to guard).
    - No texts supplied → ungrounded (no evidence available).
    """
    if count is None:
        return True
    try:
        int_count = int(float(str(count).replace(",", "").strip()))
    except (ValueError, TypeError):
        # Non-numeric string → treat as ungrounded
        return not texts or False

    if not texts:
        return False

    plain = str(int_count)
    # Build comma-formatted variant (e.g. "41,796")
    try:
        comma = f"{int_count:,}"
    except Exception:
        comma = plain

    combined = " ".join(t for t in texts if t)
    return plain in combined or comma in combined


def guard_total_observation_units(design: dict, *source_texts: str) -> None:
    """Null out ``totalObservationUnits`` in *design* if it is not grounded.

    Mutates *design* in-place.  When the count is not grounded, sets
    ``totalObservationUnits`` to ``None`` and prints a one-line warning.
    The key must already exist in *design* for the guard to fire.

    Args:
        design: an ``experimental_design`` dict (from obsunit LLM output).
        *source_texts: the design's ``evidence_text`` plus the parsed article
            text, in order (any non-empty string is searched).
    """
    if "totalObservationUnits" not in design:
        return
    count = design["totalObservationUnits"]
    if count is None:
        return
    if not is_grounded_count(count, *source_texts):
        print(
            f"⚠️ [F5-counts] totalObservationUnits={count!r} not found in "
            f"evidence_text or article text — nulling (fabrication guard)."
        )
        design["totalObservationUnits"] = None


def run_stage2_5(
    parsed_doc: dict,
    model: str,
    out_path: Path,
    doc_dir: Path | None = None,
) -> dict | None:
    """Run Stage 2.5: Observation unit and sample extraction."""
    messages = build_obsunit_messages_with_budget(parsed_doc, doc_dir=doc_dir)
    prompt_text = "\n\n".join(str(message.get("content", "")) for message in messages)
    prompt_tokens = token_count(prompt_text)
    if prompt_tokens > MAX_OBSUNIT_PROMPT_TOKENS:
        raise ValueError(
            f"Stage 2.5 prompt still exceeds token budget after trimming "
            f"({prompt_tokens} > {MAX_OBSUNIT_PROMPT_TOKENS})"
        )

    print(f"[obsunit] Calling {model} for observation unit/sample extraction...")
    raw = call_openai(messages, model=model, json_object=True)

    # Ensure output directory exists
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fallback = out_path.with_suffix(".raw.txt")

    try:
        data = parse_and_validate_obsunit_output(raw)
    except Exception as exc:
        error_text = format_validation_errors(exc)
        print(f"⚠️ [obsunit] First-pass JSON/schema validation failed:\n{error_text}")
        repair_messages = build_repair_messages(messages, raw, error_text)
        try:
            repaired = call_openai_structured(repair_messages, model=model, schema=ObsUnitLLMOutput)
            data = repaired.model_dump(mode="json", exclude_none=False)
            print("✅ [obsunit] Structured-output repair succeeded")
        except Exception as repair_exc:
            with open(fallback, "w", encoding="utf-8") as f:
                f.write(raw)
            raise ValueError(
                f"Stage 2.5 output was not valid JSON/schema. Saved raw text to {fallback}"
            ) from repair_exc

    validate_obsunit_output(data)

    # F5-counts: guard fabricated totalObservationUnits before persisting.
    ed_dict = data.get("experimental_design") or {}
    if ed_dict:
        article_text = (
            parsed_doc.get("section_text_markdown")
            or parsed_doc.get("section_text_plain")
            or parsed_doc.get("section_text")
            or {}
        )
        # Flatten section dict → single string for substring search
        if isinstance(article_text, dict):
            article_text = " ".join(str(v) for v in article_text.values() if v)
        evidence = ed_dict.get("evidence_text") or ""
        guard_total_observation_units(ed_dict, evidence, str(article_text))
        data["experimental_design"] = ed_dict

    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

    print(f"✅ Stage 2.5 (ObsUnit/Samples) saved: {out_path}")
    return data

# Supplemental file-evidence enrichment

class SheetAssessment(BaseModel):
    file_name: str
    sheet_name: str
    sheet_role: Literal[
        "sample_metadata",
        "trait_matrix",
        "experimental_design",
        "site_metadata",
        "climate_metadata",
        "gwas_results",
        "genetic_marker_table",
        "supplementary_index",
        "unknown",
    ]
    usefulness_for_obsunits: Literal["high", "medium", "low"]
    usefulness_for_ner: Literal["high", "medium", "low"]
    explanation: str
    suggested_identifier_columns: List[str] = []
    suggested_grouping_columns: List[str] = []
    suggested_trait_columns: List[str] = []

    @field_validator("sheet_role", "usefulness_for_obsunits", "usefulness_for_ner", mode="before")
    @classmethod
    def normalize_enum(cls, value):
        if isinstance(value, str):
            return value.strip().lower()
        return value

class EvidenceAssessment(BaseModel):
    table_assessments: List[SheetAssessment]
    document_summaries: List[Dict[str, str]] = []

def load_file_evidence_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))

def build_file_evidence_messages(
    data: dict,
    *,
    max_tables: int = 8,
    max_docs: int = 5,
    max_sheets_per_table: int = 5,
    max_preview_rows: int = 4,
    max_doc_pages: int = 2,
) -> List[Dict[str, str]]:
    document_id = data.get("document_id")
    summary = data.get("summary", {})
    tables = data.get("supplemental_tables", [])[:max_tables]
    docs = data.get("supplemental_documents", [])[:max_docs]
    lines = [
        f"Document ID: {document_id}",
        f"Table file count: {summary.get('table_file_count', 0)}",
        f"Document file count: {summary.get('document_file_count', 0)}",
        "",
        "Classify each sheet by what kind of evidence it contains.",
        "Pay close attention to whether it informs observation units/samples/replicates/blocks or trait/genetic association results.",
    ]
    for table in tables:
        lines.append("")
        lines.append(f"FILE: {table.get('file_name')} ({table.get('file_type')})")
        lines.append(f"Deterministic identifier columns: {table.get('identifier_columns')}")
        lines.append(f"Deterministic grouping columns: {table.get('grouping_columns')}")
        lines.append(f"Deterministic trait columns: {table.get('trait_columns')[:20]}")
        lines.append(f"Deterministic marker columns: {table.get('marker_columns', [])[:20]}")
        for sheet in table.get("sheet_summaries", [])[:max_sheets_per_table]:
            lines.append(f"SHEET: {sheet.get('sheet_name')}")
            lines.append(f"header_row_index: {sheet.get('header_row_index')}")
            lines.append(f"headers: {sheet.get('headers')[:25]}")
            lines.append(f"identifier_columns: {sheet.get('identifier_columns', [])}")
            lines.append(f"grouping_columns: {sheet.get('grouping_columns', [])}")
            lines.append(f"trait_columns: {sheet.get('trait_columns', [])[:20]}")
            lines.append(f"marker_columns: {sheet.get('marker_columns', [])[:20]}")
            for row in sheet.get("preview_rows", [])[:max_preview_rows]:
                lines.append(f"preview_row: {row}")
        notes = table.get("notes") or []
        for note in notes[:2]:
            lines.append(f"note: {note}")
    for doc in docs:
        lines.append("")
        lines.append(f"DOCUMENT: {doc.get('file_name')}")
        for page in doc.get("page_summaries", [])[:max_doc_pages]:
            lines.append(f"head_lines: {page.get('head_lines', [])[:15]}")
    user = dedent(
        """
        Return JSON with keys:
        - table_assessments: list of sheet assessments
        - document_summaries: list of {file_name, likely_role, explanation}

        For each sheet assessment include:
        - file_name
        - sheet_name
        - sheet_role: one of sample_metadata, trait_matrix, experimental_design, site_metadata, climate_metadata, gwas_results, genetic_marker_table, supplementary_index, unknown
        - usefulness_for_obsunits: high, medium, or low
        - usefulness_for_ner: high, medium, or low
        - explanation
        - suggested_identifier_columns
        - suggested_grouping_columns
        - suggested_trait_columns

        Rules:
        - GWAS and marker association sheets are important; classify them as gwas_results or genetic_marker_table, not low-value noise.
        - Only mark usefulness_for_obsunits as high when the sheet genuinely helps infer observation units, samples, replicates, plots, trees, clones, sites, or treatments.
        - Prefer short, concrete explanations.
        - Output valid JSON only.
        """
    ).strip()
    content = "\n".join(lines)
    return [
        {
            "role": "system",
            "content": "You are an expert scientific data curator. Classify supplemental file summaries into downstream extraction roles and usefulness levels. Respond only with valid JSON.",
        },
        {
            "role": "user",
            "content": f"{user}\n\n{content}",
        },
    ]

def build_file_evidence_messages_with_budget(data: dict, max_prompt_tokens: int = MAX_FILE_EVIDENCE_PROMPT_TOKENS) -> List[Dict[str, str]]:
    """Build a file-evidence prompt that fits within a conservative token budget."""
    configs = [
        dict(max_tables=8, max_docs=5, max_sheets_per_table=5, max_preview_rows=4, max_doc_pages=2),
        dict(max_tables=6, max_docs=4, max_sheets_per_table=4, max_preview_rows=3, max_doc_pages=1),
        dict(max_tables=4, max_docs=3, max_sheets_per_table=3, max_preview_rows=2, max_doc_pages=1),
        dict(max_tables=3, max_docs=2, max_sheets_per_table=2, max_preview_rows=1, max_doc_pages=1),
        dict(max_tables=2, max_docs=1, max_sheets_per_table=2, max_preview_rows=1, max_doc_pages=1),
        dict(max_tables=1, max_docs=0, max_sheets_per_table=2, max_preview_rows=1, max_doc_pages=0),
    ]
    last_messages: List[Dict[str, str]] = build_file_evidence_messages(data)
    for config in configs:
        messages = build_file_evidence_messages(data, **config)
        prompt_text = "\n\n".join(str(message.get("content", "")) for message in messages)
        prompt_tokens = token_count(prompt_text)
        last_messages = messages
        if prompt_tokens <= max_prompt_tokens:
            print(f"[file_evidence_llm] Prompt size {prompt_tokens} tokens within budget ({max_prompt_tokens})")
            return messages
        print(f"[file_evidence_llm] Prompt size {prompt_tokens} exceeds budget; trimming with {config}")
    return last_messages

def enrich_file_evidence(path: Path, model: str) -> Optional[dict]:
    data = load_file_evidence_json(path)
    messages = build_file_evidence_messages_with_budget(data)
    prompt_text = "\n\n".join(str(message.get("content", "")) for message in messages)
    if token_count(prompt_text) > MAX_FILE_EVIDENCE_PROMPT_TOKENS:
        print(f"[file_evidence_llm] Skipping LLM enrichment for {path.name}: prompt still exceeds {MAX_FILE_EVIDENCE_PROMPT_TOKENS} tokens after trimming")
        return None
    raw = call_openai(messages, model, json_object=True)
    clean = raw.strip()
    if clean.startswith("```"):
        clean = clean.split("\n", 1)[1].rsplit("```", 1)[0].strip()
    clean = re.sub(r"(?m)^\s*//.*$", "", clean)
    clean = re.sub(r",(\s*[}\]])", r"\1", clean)
    parsed = json.loads(clean)
    validated = EvidenceAssessment.model_validate(parsed)
    enriched = dict(data)
    enriched["llm_assessment"] = validated.model_dump()
    return enriched

def process_study_input(doc_dir: Path, model: Optional[str], prompt_path: Optional[Path]) -> None:
    if not model:
        raise SystemExit("--model is required for --task study")
    if not doc_dir.is_dir():
        raise SystemExit(f"Input must be a directory: {doc_dir}")
    miappe_fields: Sequence[MiappeField] = []
    if MIAPPE_JSON_PATH.exists():
        miappe_fields = load_miappe_fields_from_json(MIAPPE_JSON_PATH, stages=STUDY_STAGES)
        print(f"[stage2] Loaded {len(miappe_fields)} study-stage MIAPPE fields from JSON")
    else:
        miappe_fields = load_miappe_fields(MIAPPE_TSV_PATH)
        print(f"[stage2] Loaded {len(miappe_fields)} MIAPPE fields from TSV (JSON not found)")
    ingest_files = sorted(doc_dir.glob("*_ingest.json"))
    if not ingest_files:
        raise SystemExit(f"No *_ingest.json files found in {doc_dir}")
    for ingest_path in ingest_files:
        doc_slug = ingest_path.name.replace("_ingest.json", "")
        print(f"📄 Running merged study + obsunit extraction for {doc_slug}")
        parsed_doc = load_json(ingest_path)
        llm_study_path = doc_dir / f"{doc_slug}_llm_study.json"
        run_stage2(parsed_doc, miappe_fields, model, llm_study_path, prompt_path=prompt_path)


def process_obsunit_document(doc_dir: Path, model: str) -> None:
    ingest_files = list(doc_dir.glob("*_ingest.json"))
    if not ingest_files:
        print(f"[obsunit] No ingest JSON found in {doc_dir}")
        return
    ingest_path = ingest_files[0]
    doc_id = ingest_path.name.replace("_ingest.json", "")
    print(f"[obsunit] Processing {doc_id}...")
    parsed_doc = load_json(ingest_path)
    out_path = doc_dir / f"{doc_id}_llm_obsunits.json"
    if out_path.exists():
        print(f"[obsunit] Output already exists, skipping: {out_path}")
        return
    result = run_stage2_5(parsed_doc, model, out_path, doc_dir=doc_dir)
    if result:
        exp_design = result.get("experimental_design", {})
        obs_units = result.get("observation_units", [])
        samples = result.get("samples", [])
        print(f"   Design type: {exp_design.get('design_type', 'N/A')}")
        print(f"   Observation units: {len(obs_units)}")
        print(f"   Samples: {len(samples)}")


def process_obsunit_input(input_dir: Path, model: str) -> None:
    print(f"[obsunit] Processing directory: {input_dir}")
    doc_dirs: List[Path] = []
    if list(input_dir.glob("*_ingest.json")):
        doc_dirs.append(input_dir)
    else:
        for item in sorted(input_dir.iterdir()):
            if item.is_dir() and list(item.glob("*_ingest.json")):
                doc_dirs.append(item)
    if not doc_dirs:
        print(f"[obsunit] No documents with ingest JSON found in {input_dir}")
        return
    print(f"[obsunit] Found {len(doc_dirs)} documents to process")
    for doc_dir in doc_dirs:
        process_obsunit_document(doc_dir, model)
        print()


def process_file_evidence_document(doc_dir: Path, model: str) -> None:
    evidence_files = sorted(doc_dir.glob("*_file_evidence.json"))
    if not evidence_files:
        print(f"[file_evidence_llm] No file evidence JSON found in {doc_dir}")
        return
    evidence_path = evidence_files[0]
    base = evidence_path.name.replace("_file_evidence.json", "")
    out_path = doc_dir / f"{base}_file_evidence_enriched.json"
    if out_path.exists():
        print(f"[file_evidence_llm] Output already exists, skipping: {out_path}")
        return
    enriched = enrich_file_evidence(evidence_path, model)
    if enriched is None:
        return
    write_json(out_path, enriched)
    assessments = enriched.get("llm_assessment", {}).get("table_assessments", [])
    print(f"[file_evidence_llm] Wrote {out_path} | assessments={len(assessments)}")


def process_file_evidence_input(input_dir: Path, model: str) -> None:
    doc_dirs: List[Path] = []
    if list(input_dir.glob("*_file_evidence.json")):
        doc_dirs.append(input_dir)
    else:
        for item in sorted(input_dir.iterdir()):
            if item.is_dir() and list(item.glob("*_file_evidence.json")):
                doc_dirs.append(item)
    for doc_dir in doc_dirs:
        process_file_evidence_document(doc_dir, model)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Unified LLM pipeline: study-stage extraction (merged study + obsunits/samples/OVs "
            "via llm_api_prompt.md), standalone obsunit extraction, and supplemental file evidence."
        )
    )
    parser.add_argument("--task", choices=["study", "obsunits", "file-evidence"], required=True)
    parser.add_argument("--input", "-i", required=True, help="Input directory")
    parser.add_argument("--model", "-m", default=None, help="OpenAI model to use")
    parser.add_argument("--prompt", dest="prompt_path", help="Study task only: alternate prompt template file")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    input_path = Path(args.input).expanduser().resolve()
    if not input_path.exists():
        raise SystemExit(f"Input path does not exist: {input_path}")
    if args.task == "study":
        process_study_input(input_path, args.model, Path(args.prompt_path) if args.prompt_path else None)
        return
    if args.task == "obsunits":
        process_obsunit_input(input_path, args.model or DEFAULT_OBSUNIT_MODEL)
        return
    if args.task == "file-evidence":
        process_file_evidence_input(input_path, args.model or DEFAULT_FILE_EVIDENCE_MODEL)
        return
    raise SystemExit(f"Unsupported task: {args.task}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
