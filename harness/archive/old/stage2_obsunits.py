#!/usr/bin/env python3
"""
Stage 2.5: Observation Unit & Sample Extraction via LLM

This module extracts experimental design details, observation units, and samples
using a specialized LLM prompt. It runs after Stage 2 and before Stage 3.

Usage:
    python3 stage2.5_obsunit_samples.py --input outputs/working/<doc_id> --model gpt-4.1
    
Or to process all documents in a directory:
    python3 stage2.5_obsunit_samples.py --input outputs/working --model gpt-4.1
"""
import argparse
import json
import sys
from pathlib import Path
from textwrap import dedent
from dotenv import load_dotenv
load_dotenv()
from openai import OpenAI


SCRIPT_DIR = Path(__file__).resolve().parent
OBSUNIT_PROMPT_PATH = SCRIPT_DIR / "prompts" / "obsunit_samples_prompt.txt"


def load_obsunit_prompt() -> str:
    """Load the observation unit/sample extraction prompt."""
    if not OBSUNIT_PROMPT_PATH.exists():
        raise FileNotFoundError(f"ObsUnit prompt not found: {OBSUNIT_PROMPT_PATH}")
    return OBSUNIT_PROMPT_PATH.read_text(encoding="utf-8")


def build_obsunit_messages(parsed_doc: dict) -> list:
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

    user_message = dedent(f"""
        {base_prompt}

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
) -> dict | None:
    """Run Stage 2.5: Observation unit and sample extraction."""
    messages = build_obsunit_messages(parsed_doc)
    
    print(f"[obsunit] Calling {model} for observation unit/sample extraction...")
    raw = call_openai(messages, model=model)

    # Ensure output directory exists
    out_path.parent.mkdir(parents=True, exist_ok=True)
    
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        # Save raw output for debugging
        fallback = out_path.with_suffix(".raw.txt")
        with open(fallback, "w", encoding="utf-8") as f:
            f.write(raw)
        print(f"⚠️ Stage 2.5 output was not valid JSON. Raw saved to {fallback}")
        return None

    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)

    print(f"✅ Stage 2.5 (ObsUnit/Samples) saved: {out_path}")
    return data


def process_document(doc_dir: Path, model: str):
    """Process a single document."""
    # Find the stage1 JSON
    stage1_files = list(doc_dir.glob("*_stage1.json"))
    if not stage1_files:
        print(f"[obsunit] No Stage 1 JSON found in {doc_dir}")
        return
    
    stage1_path = stage1_files[0]
    doc_id = stage1_path.name.replace("_stage1.json", "")
    
    print(f"[obsunit] Processing {doc_id}...")
    
    # Load parsed document
    with open(stage1_path, "r", encoding="utf-8") as f:
        parsed_doc = json.load(f)
    
    # Output path
    out_path = doc_dir / f"{doc_id}_stage2.5_obsunits_samples.json"
    
    # Skip if already exists
    if out_path.exists():
        print(f"[obsunit] Output already exists, skipping: {out_path}")
        return
    
    # Run extraction
    result = run_stage2_5(parsed_doc, model, out_path)
    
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
    
    # Find all subdirectories with stage1 files
    doc_dirs = []
    
    # Check if input_dir itself contains a stage1 file
    if list(input_dir.glob("*_stage1.json")):
        doc_dirs.append(input_dir)
    else:
        # Look for subdirectories
        for item in sorted(input_dir.iterdir()):
            if item.is_dir() and list(item.glob("*_stage1.json")):
                doc_dirs.append(item)
    
    if not doc_dirs:
        print(f"[obsunit] No documents with Stage 1 JSON found in {input_dir}")
        return
    
    print(f"[obsunit] Found {len(doc_dirs)} documents to process")
    
    for doc_dir in doc_dirs:
        process_document(doc_dir, model)
        print()


def main():
    parser = argparse.ArgumentParser(
        description="Stage 2.5: Extract observation units and samples via LLM"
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
