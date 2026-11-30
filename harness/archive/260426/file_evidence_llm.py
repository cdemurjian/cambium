#!/usr/bin/env python3
"""file_evidence_llm.py — LLM enrichment of deterministic supplemental file evidence.

Reads:  *_file_evidence.json
Writes: *_file_evidence_enriched.json
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from textwrap import dedent
from typing import Dict, List, Literal, Optional

from dotenv import load_dotenv
from openai import OpenAI
from pydantic import BaseModel, field_validator
import tiktoken

load_dotenv()
MAX_PROMPT_TOKENS = 25000

try:
    ENCODING = tiktoken.encoding_for_model("gpt-4.1")
except Exception:
    ENCODING = tiktoken.get_encoding("cl100k_base")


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


def load_file_evidence(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def token_count(text: str) -> int:
    if not text:
        return 0
    return len(ENCODING.encode(text))


def build_messages(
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


def build_messages_with_budget(data: dict, max_prompt_tokens: int = MAX_PROMPT_TOKENS) -> List[Dict[str, str]]:
    """Build a file-evidence prompt that fits within a conservative token budget."""
    configs = [
        dict(max_tables=8, max_docs=5, max_sheets_per_table=5, max_preview_rows=4, max_doc_pages=2),
        dict(max_tables=6, max_docs=4, max_sheets_per_table=4, max_preview_rows=3, max_doc_pages=1),
        dict(max_tables=4, max_docs=3, max_sheets_per_table=3, max_preview_rows=2, max_doc_pages=1),
        dict(max_tables=3, max_docs=2, max_sheets_per_table=2, max_preview_rows=1, max_doc_pages=1),
        dict(max_tables=2, max_docs=1, max_sheets_per_table=2, max_preview_rows=1, max_doc_pages=1),
        dict(max_tables=1, max_docs=0, max_sheets_per_table=2, max_preview_rows=1, max_doc_pages=0),
    ]
    last_messages: List[Dict[str, str]] = build_messages(data)
    for config in configs:
        messages = build_messages(data, **config)
        prompt_text = "\n\n".join(str(message.get("content", "")) for message in messages)
        prompt_tokens = token_count(prompt_text)
        last_messages = messages
        if prompt_tokens <= max_prompt_tokens:
            print(f"[file_evidence_llm] Prompt size {prompt_tokens} tokens within budget ({max_prompt_tokens})")
            return messages
        print(f"[file_evidence_llm] Prompt size {prompt_tokens} exceeds budget; trimming with {config}")
    return last_messages


def call_openai(messages: List[Dict[str, str]], model: str) -> str:
    client = OpenAI()
    kwargs = {"model": model, "messages": messages}
    if not model.startswith("gpt-5"):
        kwargs["temperature"] = 0
    response = client.chat.completions.create(**kwargs)
    return response.choices[0].message.content if response and response.choices else ""


def enrich_file_evidence(path: Path, model: str) -> Optional[dict]:
    data = load_file_evidence(path)
    messages = build_messages_with_budget(data)
    prompt_text = "\n\n".join(str(message.get("content", "")) for message in messages)
    if token_count(prompt_text) > MAX_PROMPT_TOKENS:
        print(f"[file_evidence_llm] Skipping LLM enrichment for {path.name}: prompt still exceeds {MAX_PROMPT_TOKENS} tokens after trimming")
        return None
    raw = call_openai(messages, model)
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


def process_document(doc_dir: Path, model: str) -> None:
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
    out_path.write_text(json.dumps(enriched, indent=2, ensure_ascii=False), encoding="utf-8")
    assessments = enriched.get("llm_assessment", {}).get("table_assessments", [])
    print(f"[file_evidence_llm] Wrote {out_path} | assessments={len(assessments)}")


def process_directory(input_dir: Path, model: str) -> None:
    doc_dirs = []
    if list(input_dir.glob("*_file_evidence.json")):
        doc_dirs.append(input_dir)
    else:
        for item in sorted(input_dir.iterdir()):
            if item.is_dir() and list(item.glob("*_file_evidence.json")):
                doc_dirs.append(item)
    for doc_dir in doc_dirs:
        process_document(doc_dir, model)


def main() -> None:
    parser = argparse.ArgumentParser(description="LLM-enrich *_file_evidence.json into *_file_evidence_enriched.json")
    parser.add_argument("--input", "-i", required=True, help="Document directory or parent directory containing *_file_evidence.json")
    parser.add_argument("--model", "-m", default="gpt-4.1", help="OpenAI model to use")
    args = parser.parse_args()
    input_path = Path(args.input).expanduser().resolve()
    if not input_path.exists():
        raise SystemExit(f"Input path does not exist: {input_path}")
    process_directory(input_path, args.model)


if __name__ == "__main__":
    main()
