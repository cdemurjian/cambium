#!/usr/bin/env python3
"""
llm_obsunits.py — Observation Unit & Sample Extraction via LLM (Stage 2.5)

This module extracts experimental design details, observation units, and samples
using a specialized LLM prompt. It runs after llm_study.py and before ner.py.

Reads:  *_ingest.json  (for section_text_markdown / section_text_plain)
Writes: *_llm_obsunits.json

Usage:
    python3 refactor/llm_obsunits.py --input outputs/working/<doc_dir> --model gpt-4.1

Or to process all documents in a directory:
    python3 refactor/llm_obsunits.py --input outputs/working --model gpt-4.1
"""
import argparse
import json
import re
import sys
from pathlib import Path
from textwrap import dedent
from typing import List, Literal, Optional, Type, TypeVar, Union
from dotenv import load_dotenv
load_dotenv()
from openai import OpenAI
from pydantic import BaseModel, field_validator, model_validator
import tiktoken


SCRIPT_DIR = Path(__file__).resolve().parent
CODE_DIR = SCRIPT_DIR.parent
OBSUNIT_PROMPT_PATH = CODE_DIR / "prompts" / "obsunit_samples_prompt.txt"
ModelT = TypeVar("ModelT", bound=BaseModel)
MAX_OBSUNIT_PROMPT_TOKENS = 25000

try:
    ENCODING = tiktoken.encoding_for_model("gpt-4.1")
except Exception:
    ENCODING = tiktoken.get_encoding("cl100k_base")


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


def load_file_evidence(doc_dir: Path, doc_id: str) -> dict:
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


def token_count(text: str) -> int:
    if not text:
        return 0
    return len(ENCODING.encode(text))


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
        file_evidence = load_file_evidence(doc_dir, doc_id) if include_file_evidence else {}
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

class TraitMethod(BaseModel):
    traitName: str
    methodName: Optional[str] = None
    methodDesc: Optional[str] = None
    scaleName: Optional[str] = None
    scaleType: Optional[Literal["Numerical", "Ordinal", "Nominal", "Date", "Text"]] = None

    @field_validator("scaleType", mode="before")
    @classmethod
    def normalise_scale_type(cls, v):
        if isinstance(v, str):
            return v.capitalize()
        return v


class Replication(BaseModel):
    type: Optional[str] = None
    replicates_per_unit: Optional[Union[int, float, str]] = None
    notes: Optional[str] = None


class Blocking(BaseModel):
    present: Optional[bool] = None
    num_blocks: Optional[int] = None
    block_factor: Optional[str] = None


class Factor(BaseModel):
    name: Optional[str] = None
    levels: Optional[Union[int, List[str], str]] = None
    type: Optional[str] = None


class ExperimentalDesign(BaseModel):
    design_type: Optional[str] = None
    design_type_accession: Optional[str] = None
    total_observation_units: Optional[Union[int, float, str]] = None
    replication: Optional[Replication] = None
    blocking: Optional[Blocking] = None
    factors: Optional[List[Factor]] = None
    evidence_text: Optional[str] = None
    confidence: Optional[Literal["High", "Medium", "Low"]] = None

    @field_validator("confidence", mode="before")
    @classmethod
    def normalise_confidence(cls, v):
        if isinstance(v, str):
            return v.capitalize()
        return v

    @field_validator("design_type_accession", mode="before")
    @classmethod
    def check_agro_accession(cls, v):
        if v and not str(v).startswith("AGRO:"):
            print(f"⚠️ [validate] design_type_accession '{v}' does not start with 'AGRO:'")
        return v


class ObservationUnit(BaseModel):
    unit_type: Optional[str] = None
    unit_type_definition: Optional[str] = None
    total_count: Optional[Union[int, float, str]] = None
    identifier_pattern: Optional[str] = None
    spatial_info: Optional[str] = None
    notes: Optional[str] = None


class Sample(BaseModel):
    sample_type: Optional[str] = None
    anatomical_entity: Optional[str] = None
    anatomical_entity_accession: Optional[str] = None
    development_stage: Optional[str] = None
    collection_date: Optional[str] = None
    collection_method: Optional[str] = None
    purpose: Optional[str] = None
    samples_per_unit: Optional[Union[int, float, str]] = None
    total_samples: Optional[Union[int, float, str]] = None
    storage_method: Optional[str] = None
    evidence_text: Optional[str] = None
    confidence: Optional[Literal["High", "Medium", "Low"]] = None

    @field_validator("confidence", mode="before")
    @classmethod
    def normalise_confidence(cls, v):
        if isinstance(v, str):
            return v.capitalize()
        return v

    @field_validator("anatomical_entity_accession", mode="before")
    @classmethod
    def check_po_accession(cls, v):
        if v and not str(v).startswith("PO:"):
            print(f"⚠️ [validate] anatomical_entity_accession '{v}' does not start with 'PO:'")
        return v


class ObsUnitLLMOutput(BaseModel):
    trait_methods: Optional[List[TraitMethod]] = None
    experimental_design: Optional[ExperimentalDesign] = None
    observation_units: Optional[List[ObservationUnit]] = None
    samples: Optional[List[Sample]] = None

    @model_validator(mode="after")
    def check_nonempty(self):
        if not self.observation_units:
            print("⚠️ [validate] observation_units is empty or missing")
        if not self.samples:
            print("⚠️ [validate] samples is empty or missing")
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


def call_openai(messages: list, model: str) -> str:
    """Call the OpenAI API."""
    client = OpenAI()
    kwargs = {"model": model, "messages": messages}
    if not model.startswith("gpt-5"):
        kwargs["temperature"] = 0
    response = client.chat.completions.create(**kwargs)
    return response.choices[0].message.content if response and response.choices else ""


def call_openai_structured(messages: list, model: str, schema: Type[ModelT]) -> ModelT:
    """Call the OpenAI API using Structured Outputs and parse into a Pydantic model."""
    client = OpenAI()
    kwargs = {"model": model, "messages": messages, "response_format": schema}
    if not model.startswith("gpt-5"):
        kwargs["temperature"] = 0
    response = client.beta.chat.completions.parse(**kwargs)
    parsed = response.choices[0].message.parsed if response and response.choices else None
    if parsed is None:
        raise ValueError("Structured output parsing returned no parsed message")
    return parsed


def clean_llm_json_text(raw: str) -> str:
    """Apply lightweight local JSON cleanup before parsing."""
    clean = raw.strip()
    if clean.startswith("```"):
        clean = clean.split("\n", 1)[1].rsplit("```", 1)[0].strip()
    clean = re.sub(r"(?m)^\s*//.*$", "", clean)
    clean = clean.replace('\n"', ' "')
    clean = re.sub(r'(?<=:\s)\\"', '"', clean)
    clean = re.sub(r'\\"(?=\s*[,}\]])', '"', clean)
    clean = re.sub(r",(\s*[}\]])", r"\1", clean)
    clean = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", clean)
    return clean


def format_validation_errors(exc: Exception) -> str:
    """Render validation errors into a compact repair-oriented string."""
    lines: List[str] = []
    for err in getattr(exc, "errors", lambda: [{"msg": str(exc)}])():
        loc = " → ".join(str(l) for l in err.get("loc", []))
        msg = err.get("msg", str(err))
        lines.append(f"- {loc or '<root>'}: {msg}")
    return "\n".join(lines) if lines else f"- {exc}"


def parse_and_validate_obsunit_output(raw: str) -> dict:
    """Clean, parse, and validate a raw LLM response."""
    clean = clean_llm_json_text(raw)
    data = json.loads(clean)
    model = ObsUnitLLMOutput.model_validate(data)
    return model.model_dump(mode="json", exclude_none=False)


def build_repair_messages(messages: list, raw: str, error_text: str) -> list:
    """Append a repair turn that asks the model to correct invalid JSON/schema output."""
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
    raw = call_openai(messages, model=model)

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

    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

    print(f"✅ Stage 2.5 (ObsUnit/Samples) saved: {out_path}")
    return data


def process_document(doc_dir: Path, model: str):
    """Process a single document."""
    # Find the ingest JSON
    ingest_files = list(doc_dir.glob("*_ingest.json"))
    if not ingest_files:
        print(f"[obsunit] No ingest JSON found in {doc_dir}")
        return

    ingest_path = ingest_files[0]
    doc_id = ingest_path.name.replace("_ingest.json", "")

    print(f"[obsunit] Processing {doc_id}...")

    # Load parsed document
    with open(ingest_path, "r", encoding="utf-8") as f:
        parsed_doc = json.load(f)

    # Output path
    out_path = doc_dir / f"{doc_id}_llm_obsunits.json"

    # Skip if already exists
    if out_path.exists():
        print(f"[obsunit] Output already exists, skipping: {out_path}")
        return

    # Run extraction (pass doc_dir so Stage 2 trait list can be injected into prompt)
    result = run_stage2_5(parsed_doc, model, out_path, doc_dir=doc_dir)

    if result:
        # Print summary
        exp_design = result.get("experimental_design", {})
        obs_units = result.get("observation_units", [])
        samples = result.get("samples", [])

        print(f"   Design type: {exp_design.get('design_type', 'N/A')}")
        print(f"   Observation units: {len(obs_units)}")
        print(f"   Samples: {len(samples)}")


def process_directory(input_dir: Path, model: str):
    """Process all documents in a directory."""
    print(f"[obsunit] Processing directory: {input_dir}")

    # Find all subdirectories with ingest files
    doc_dirs = []

    # Check if input_dir itself contains an ingest file
    if list(input_dir.glob("*_ingest.json")):
        doc_dirs.append(input_dir)
    else:
        # Look for subdirectories
        for item in sorted(input_dir.iterdir()):
            if item.is_dir() and list(item.glob("*_ingest.json")):
                doc_dirs.append(item)

    if not doc_dirs:
        print(f"[obsunit] No documents with ingest JSON found in {input_dir}")
        return

    print(f"[obsunit] Found {len(doc_dirs)} documents to process")

    for doc_dir in doc_dirs:
        process_document(doc_dir, model)
        print()


def main():
    parser = argparse.ArgumentParser(
        description="llm_obsunits.py: Extract observation units and samples via LLM"
    )
    parser.add_argument(
        "--input", "-i", required=True,
        help="Input directory (document dir or parent dir with document subdirs)"
    )
    parser.add_argument(
        "--model", "-m",
        default="gpt-4.1",
        help="OpenAI model to use (default: gpt-4.1)"
    )
    args = parser.parse_args()

    input_path = Path(args.input).expanduser().resolve()
    if not input_path.exists():
        raise SystemExit(f"Input path does not exist: {input_path}")

    if input_path.is_dir():
        process_directory(input_path, args.model)
    else:
        print("Input must be a directory")


if __name__ == "__main__":
    main()
