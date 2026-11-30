#!/usr/bin/env python3
"""
llm_obsunits.py — Observation Unit & Sample Extraction via LLM (Stage 2.5)

This module extracts experimental design details, observation units, and samples
using a specialized LLM prompt. It runs after llm_study.py and before ner.py.

Reads:  *_ingest.json  (for section_text)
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
from typing import List, Literal, Optional, Union
from dotenv import load_dotenv
load_dotenv()
from openai import OpenAI
from pydantic import BaseModel, field_validator, model_validator


SCRIPT_DIR = Path(__file__).resolve().parent
CODE_DIR = SCRIPT_DIR.parent / "code"
OBSUNIT_PROMPT_PATH = CODE_DIR / "prompts" / "obsunit_samples_prompt.txt"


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


def build_obsunit_messages(parsed_doc: dict, doc_dir: Path | None = None) -> list:
    """Build messages for observation unit/sample extraction."""
    # Extract only Methods section (most relevant)
    sections = parsed_doc.get("section_text", {})
    methods_text = ""

    # Look for methods-related sections
    method_sections = ["Materials and Methods", "Methods", "Experimental Procedures",
                      "Study Design", "Experimental Design"]

    for key in method_sections:
        if key in sections:
            methods_text += f"### {key}\n{sections[key]}\n\n"

    # Fallback to full text if no methods section found
    if not methods_text:
        methods_text = sections.get("FullText", "")[:15000]  # Limit length

    # Also get some context from Results if needed
    results_text = sections.get("Results", "")[:5000]
    if results_text:
        methods_text += f"\n### Results (for context on sample sizes)\n{results_text}"

    if not methods_text:
        methods_text = sections.get("FullText", "")[:15000]

    base_prompt = load_obsunit_prompt()

    # Inject Stage 2 trait list so the LLM extracts methods for the right traits
    trait_section = ""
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

    user_message = dedent(f"""
        {base_prompt}
        {trait_section}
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
    replicates_per_unit: Optional[Union[int, str]] = None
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
    total_observation_units: Optional[Union[int, str]] = None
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
    total_count: Optional[Union[int, str]] = None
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
    samples_per_unit: Optional[Union[int, str]] = None
    total_samples: Optional[Union[int, str]] = None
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


def run_stage2_5(
    parsed_doc: dict,
    model: str,
    out_path: Path,
    doc_dir: Path | None = None,
) -> dict | None:
    """Run Stage 2.5: Observation unit and sample extraction."""
    messages = build_obsunit_messages(parsed_doc, doc_dir=doc_dir)

    print(f"[obsunit] Calling {model} for observation unit/sample extraction...")
    raw = call_openai(messages, model=model)

    # Ensure output directory exists
    out_path.parent.mkdir(parents=True, exist_ok=True)

    # Clean LLM output: strip markdown fences and invalid control characters
    clean = raw.strip()
    if clean.startswith("```"):
        clean = clean.split("\n", 1)[1].rsplit("```", 1)[0].strip()
    clean = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", clean)

    try:
        data = json.loads(clean)
    except json.JSONDecodeError as exc:
        fallback = out_path.with_suffix(".raw.txt")
        with open(fallback, "w", encoding="utf-8") as f:
            f.write(raw)
        print(f"⚠️ Stage 2.5 output was not valid JSON. Raw saved to {fallback}")
        return None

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
