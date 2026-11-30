#!/usr/bin/env python3
"""Structured multi-stage metadata extraction pipeline (v3).

Stages implemented:
    1. Structured parsing of scientific documents (PDF/DOCX/TXT) into a
       provenance-rich JSON dictionary that records metadata, sections, and
       evidence nodes with IDs.
    2. Study-level metadata extraction that aligns with MIAPPE/TPPS using the
       Stage-1 JSON as context and an OpenAI chat completion call.

Stage 3 (sample-level extraction) will be layered on top of the Stage-2 output
in a subsequent iteration.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from textwrap import dedent
from typing import Dict, Iterable, List, Optional, Sequence

import docx  # type: ignore
import fitz  # type: ignore
from openai import OpenAI


# ---------------------------------------------------------------------------
# Constants & lightweight helpers
# ---------------------------------------------------------------------------

SUPPORTED_EXTENSIONS = {"pdf", "doc", "docx", "txt", "text"}
SCRIPT_DIR = Path(__file__).resolve().parent
MIAPPE_TSV_PATH = SCRIPT_DIR / "MIAPPE_Checklist_Data_Model.tsv"

SECTION_ALIASES = {
    "abstract": {"abstract"},
    "introduction": {"introduction", "background"},
    "methods": {"methods", "materials and methods", "methodology"},
    "results": {"results"},
    "discussion": {"discussion"},
    "conclusion": {"conclusion", "conclusions"},
    "supplement": {"supplement", "supplementary", "appendix"},
    "acknowledgements": {"acknowledgements", "acknowledgments"},
    "references": {"references", "literature cited"},
}

DOI_PATTERN = re.compile(r"10\.\d{4,9}/[-._;()/:A-Z0-9]+", re.IGNORECASE)
URL_PATTERN = re.compile(r"https?://[^\s)]+", re.IGNORECASE)


def slugify(value: str) -> str:
    value = re.sub(r"[^A-Za-z0-9]+", "-", value).strip("-").lower()
    return value or "document"


def ensure_directory(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def looks_like_heading(text: str) -> Optional[str]:
    clean = text.strip().strip(":")
    if not clean:
        return None
    if len(clean) > 160:
        return None
    normalized = re.sub(r"^\d+(\.\d+)*\s+", "", clean).lower()
    for canonical, aliases in SECTION_ALIASES.items():
        for alias in aliases:
            if normalized.startswith(alias):
                return canonical
    return None


def looks_like_table(text: str) -> bool:
    if "\t" in text:
        return True
    if text.count("  ") > 8:
        return True
    if "+" in text and "|" in text:
        return True
    return False


def looks_like_caption(text: str) -> bool:
    lowered = text.strip().lower()
    return lowered.startswith("figure ") or lowered.startswith("fig. ") or lowered.startswith("table ")


def extract_doi(text: str) -> Optional[str]:
    match = DOI_PATTERN.search(text)
    if match:
        doi = match.group(0)
        return doi.rstrip(".)")
    return None


def extract_urls(text: str) -> List[str]:
    return list({m.group(0).rstrip(').,;') for m in URL_PATTERN.finditer(text)})


def guess_title(first_page_text: str) -> Optional[str]:
    lines = [ln.strip() for ln in first_page_text.splitlines() if ln.strip()]
    for line in lines[:40]:
        if len(line) < 15:
            continue
        lower = line.lower()
        if lower.startswith(("copyright", "doi", "www", "http")):
            continue
        if any(lower.startswith(prefix) for prefix in ("abstract", "introduction", "supplement")):
            continue
        if len(line.split()) > 3:
            return line
    return None


# ---------------------------------------------------------------------------
# Stage 1: Structured parsing
# ---------------------------------------------------------------------------


def read_pdf_pages(path: Path) -> List[Dict[str, str]]:
    doc = fitz.open(path)
    pages = []
    for idx, page in enumerate(doc):
        text = page.get_text("text")
        pages.append({"page_number": idx + 1, "text": text})
    return pages


def read_docx_pages(path: Path) -> List[Dict[str, str]]:
    document = docx.Document(str(path))
    paragraphs = [p.text for p in document.paragraphs]
    text = "\n".join(paragraphs)
    return [{"page_number": None, "text": text}]


def read_txt_pages(path: Path) -> List[Dict[str, str]]:
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        text = f.read()
    return [{"page_number": None, "text": text}]


def load_pages(path: Path) -> List[Dict[str, str]]:
    ext = path.suffix.lower().lstrip(".")
    if ext == "pdf":
        return read_pdf_pages(path)
    if ext in {"doc", "docx"}:
        return read_docx_pages(path)
    if ext in {"txt", "text"}:
        return read_txt_pages(path)
    raise ValueError(f"Unsupported file extension: {path.suffix}")


def chunk_paragraphs(page_text: str) -> List[str]:
    blocks = re.split(r"\n\s*\n", page_text)
    out: List[str] = []
    for block in blocks:
        clean = block.strip()
        if not clean:
            continue
        out.append(clean)
    return out


def build_nodes_and_sections(
    pages: Sequence[Dict[str, str]]
) -> tuple[List[Dict[str, object]], List[Dict[str, object]]]:
    nodes: List[Dict[str, object]] = []
    sections: List[Dict[str, object]] = []
    node_idx = 1
    section_idx = 1

    current_section = {
        "section_id": f"section-{section_idx:03d}",
        "canonical_section": "front_matter",
        "heading_text": "Front Matter",
        "heading_node_id": None,
        "node_ids": [],
        "page_start": None,
        "page_end": None,
        "char_count": 0,
        "first_content_snippet": None,
    }
    section_idx += 1

    def finalize_section() -> None:
        if not current_section["node_ids"]:
            return
        snapshot = {
            "section_id": current_section["section_id"],
            "canonical_section": current_section["canonical_section"],
            "heading_text": current_section["heading_text"],
            "heading_node_id": current_section["heading_node_id"],
            "node_ids": list(current_section["node_ids"]),
            "node_count": len(current_section["node_ids"]),
            "page_start": current_section["page_start"],
            "page_end": current_section["page_end"],
            "char_count": current_section["char_count"],
            "first_content_snippet": current_section["first_content_snippet"],
        }
        sections.append(snapshot)

    def begin_section(canonical_section: str, heading_text: str, page_number: Optional[int]) -> None:
        nonlocal section_idx, current_section
        finalize_section()
        current_section = {
            "section_id": f"section-{section_idx:03d}",
            "canonical_section": canonical_section or "other",
            "heading_text": heading_text,
            "heading_node_id": None,
            "node_ids": [],
            "page_start": page_number,
            "page_end": page_number,
            "char_count": 0,
            "first_content_snippet": None,
        }
        section_idx += 1

    def register_node(node: Dict[str, object]) -> None:
        nonlocal node_idx
        nodes.append(node)
        current_section["node_ids"].append(node["id"])
        current_section["char_count"] += len(str(node.get("text", "")))
        page_number = node.get("page_number")
        if isinstance(page_number, int):
            if current_section["page_start"] is None or page_number < current_section["page_start"]:
                current_section["page_start"] = page_number
            current_section["page_end"] = (
                page_number
                if current_section["page_end"] is None
                else max(page_number, current_section["page_end"])
            )
        if node.get("type") != "heading" and not current_section["first_content_snippet"]:
            snippet = str(node.get("text", ""))
            current_section["first_content_snippet"] = snippet
        if node.get("type") == "heading":
            current_section["heading_node_id"] = node["id"]
        node_idx += 1

    for page in pages:
        page_number = page.get("page_number")
        paragraphs = chunk_paragraphs(page.get("text", ""))
        for paragraph in paragraphs:
            heading = looks_like_heading(paragraph)
            if heading and len(paragraph.split()) < 40:
                begin_section(heading, paragraph.strip(), page_number)
                node = {
                    "id": f"node-{node_idx:04d}",
                    "type": "heading",
                    "section": heading,
                    "section_id": current_section["section_id"],
                    "page_number": page_number,
                    "text": paragraph.strip(),
                    "links": extract_urls(paragraph),
                    "char_count": len(paragraph),
                }
                register_node(node)
                continue

            node_type = (
                "table"
                if looks_like_table(paragraph)
                else "caption"
                if looks_like_caption(paragraph)
                else "paragraph"
            )
            node = {
                "id": f"node-{node_idx:04d}",
                "type": node_type,
                "section": current_section["canonical_section"],
                "section_id": current_section["section_id"],
                "page_number": page_number,
                "text": paragraph.strip(),
                "links": extract_urls(paragraph),
                "char_count": len(paragraph),
            }
            register_node(node)

    finalize_section()
    return nodes, sections


def parse_document(path: Path) -> Dict[str, object]:
    pages = load_pages(path)
    combined_text = "\n".join(page.get("text", "") for page in pages)
    title = guess_title(pages[0].get("text", "")) if pages else None
    doi = extract_doi(combined_text)
    urls = extract_urls(combined_text)
    nodes, sections = build_nodes_and_sections(pages)
    detected_sections = [section.get("canonical_section") for section in sections]

    return {
        "document_id": slugify(path.stem),
        "source_path": str(path),
        "parser_version": "v3-stage1",
        "extracted_at": dt.datetime.utcnow().isoformat() + "Z",
        "metadata": {
            "title": title,
            "doi": doi,
            "links": urls,
            "page_count": len(pages),
            "detected_sections": detected_sections,
            "file_name": path.name,
            "file_extension": path.suffix.lower().lstrip("."),
        },
        "nodes": nodes,
        "sections": sections,
        "statistics": {
            "node_count": len(nodes),
            "paragraph_nodes": sum(1 for n in nodes if n["type"] == "paragraph"),
            "table_like_nodes": sum(1 for n in nodes if n["type"] == "table"),
            "section_count": len(sections),
        },
    }


def save_stage1(parsed_doc: Dict[str, object], out_path: Path) -> None:
    ensure_directory(out_path.parent)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(parsed_doc, f, indent=2, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Stage 2 helpers: MIAPPE loader + prompt templates
# ---------------------------------------------------------------------------


@dataclass
class MiappeField:
    section: str
    label: str
    codename: str
    definition: str
    example: str
    value_format: str
    cardinality: str


def load_miappe_fields(path: Path | str) -> List[MiappeField]:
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

            # Section header rows have no codename and are uppercase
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


def format_nodes_for_prompt(parsed_doc: Dict[str, object]) -> str:
    lines: List[str] = []
    for node in parsed_doc.get("nodes", []):
        snippet = str(node.get("text", "")).strip()
        line = (
            f"{node.get('id')} | section_id={node.get('section_id')} | page={node.get('page_number')} | "
            f"section={node.get('section')} | type={node.get('type')} | text={snippet}"
        )
        lines.append(line)
    return "\n".join(lines)


def format_sections_for_prompt(parsed_doc: Dict[str, object]) -> str:
    sections = parsed_doc.get("sections", []) or []
    lines: List[str] = []
    for section in sections:
        snippet = section.get("first_content_snippet") or ""
        line = (
            f"{section.get('section_id')} | canonical={section.get('canonical_section')} | heading={section.get('heading_text')} | "
            f"pages={section.get('page_start')}–{section.get('page_end')} | nodes={section.get('node_count')} | snippet={snippet}"
        )
        lines.append("          " + line)
    return "\n".join(lines)


def build_stage2_messages(
    parsed_doc: Dict[str, object],
    miappe_fields: Sequence[MiappeField],
    prompt_style: str = "default",
) -> List[Dict[str, str]]:
    doc_meta = parsed_doc.get("metadata", {})
    catalog_text = format_miappe_catalog(miappe_fields)
    node_text = format_nodes_for_prompt(parsed_doc)
    sections_text = format_sections_for_prompt(parsed_doc)

    summary_block = dedent(
        f"""
        You are a metadata extraction expert tasked with producing MIAPPE/TPPS study-level
        metadata for a forestry or plant science investigation. Internal Mission:
        - Become an expert on the specific publication based on the structured JSON below.
        - Capture provenance by referencing node IDs for every extracted field.
        - Prefer precise quotes, numbers, and controlled vocabulary where possible.
        - Report null when information is missing, but explain what you searched for.
        """
    ).strip()

    miappe_block = dedent(
        """
        MIAPPE/TPPS extraction catalog (each line is a field requirement):
        {catalog}
        """
    ).format(catalog=catalog_text)

    output_spec = dedent(
        """
        Return STRICT JSON with this structure:
        {{
          "document_id": "{doc_id}",
          "study_metadata": {{
             "<codename>": {{
                 "field_label": "<original label>",
                 "value": "<string or list or object>",
                 "evidence_node_ids": ["node-0001", ...],
                 "evidence_text": "short quote or paraphrase",
                 "confidence": "High | Medium | Low",
                 "notes": "why this value, or why null"
             }},
             "...": {{ ... }}
          }}
        }}

        Rules:
        1. Use each MIAPPE codename as the JSON key (e.g., studyTitle, expeDesignDesc).
        2. Every object must include the five sub-fields above.
        3. If value is null, still include evidence_node_ids (empty array allowed) and notes.
        4. Evidence must cite node IDs from the structured document context.
        5. Keep JSON minified except for necessary whitespace; do not include Markdown.
        """
    ).format(doc_id=parsed_doc.get("document_id", "unknown-doc"))

    document_context = dedent(
        """
        Document metadata summary:
        - Title: {title}
        - DOI: {doi}
        - Links: {links}
        - Detected sections: {sections}
        - Node count: {node_count}
        - Section summaries:
{sections_text}

        Structured document nodes (node_id | page | section | type | text):
        {node_text}
        """
    ).format(
        title=doc_meta.get("title"),
        doi=doc_meta.get("doi"),
        links=doc_meta.get("links"),
        sections=doc_meta.get("detected_sections"),
        node_count=parsed_doc.get("statistics", {}).get("node_count"),
        sections_text=sections_text,
        node_text=node_text,
    )

    user_message = "\n\n".join([summary_block, miappe_block, output_spec, document_context])

    system_message = (
        "You are an applied metadata scientist specializing in MIAPPE and TPPS submissions. "
        "Analyze documents methodically, reason step-by-step, and keep a running log of"
        " evidence in your internal chain-of-thought. Only final answers belong in the JSON response."
    )

    return [
        {"role": "system", "content": system_message},
        {"role": "user", "content": user_message},
    ]


def call_openai(messages: List[Dict[str, str]], model: str) -> str:
    client = OpenAI()
    response = client.chat.completions.create(
        model=model,
        temperature=0,
        messages=messages,
    )
    return response.choices[0].message.content if response and response.choices else ""


def run_stage2(
    parsed_doc: Dict[str, object],
    miappe_fields: Sequence[MiappeField],
    model: str,
    prompt_only: bool,
    out_path: Path,
) -> Optional[Dict[str, object]]:
    messages = build_stage2_messages(parsed_doc, miappe_fields)
    if prompt_only:
        ensure_directory(out_path.parent)
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump({"messages": messages}, f, indent=2, ensure_ascii=False)
        print(f"💡 Prompt saved for inspection: {out_path}")
        return None

    raw = call_openai(messages, model=model)
    ensure_directory(out_path.parent)
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        fallback = out_path.with_suffix(".raw.txt")
        with open(fallback, "w", encoding="utf-8") as f:
            f.write(raw)
        raise ValueError(f"Stage 2 output was not valid JSON. Saved raw text to {fallback}") from exc

    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    print(f"✅ Stage 2 JSON saved: {out_path}")
    return data


# ---------------------------------------------------------------------------
# CLI glue
# ---------------------------------------------------------------------------


def list_input_files(path: Path) -> List[Path]:
    if path.is_file():
        return [path]
    files: List[Path] = []
    for candidate in sorted(path.iterdir()):
        if candidate.is_file() and candidate.suffix.lower().lstrip(".") in SUPPORTED_EXTENSIONS:
            files.append(candidate)
    return files


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Structured metadata extraction pipeline (v3)")
    parser.add_argument("--input", required=False, help="PDF/DOCX/TXT file or directory to parse")
    parser.add_argument("--parsed-json", dest="parsed_json", help="Existing Stage-1 JSON to reuse", default=None)
    parser.add_argument("--output-dir", default=str(Path("code") / "outputs"))
    parser.add_argument("--run-name", default=None, help="Optional name to group outputs (defaults to document slug)")
    parser.add_argument("--model", help="OpenAI chat completion model for Stage 2")
    parser.add_argument("--prompt-only", action="store_true", help="Only generate and save prompts (no OpenAI call)")
    parser.add_argument("--stage1-only", action="store_true", help="Stop after Stage 1 JSON is produced")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    output_root = Path(args.output_dir)
    ensure_directory(output_root)

    parsed_json_override = Path(args.parsed_json) if args.parsed_json else None
    input_path = Path(args.input) if args.input else None

    if not parsed_json_override and not input_path:
        raise SystemExit("Either --input or --parsed-json must be provided")

    miappe_fields = load_miappe_fields(MIAPPE_TSV_PATH)

    if parsed_json_override:
        with open(parsed_json_override, "r", encoding="utf-8") as f:
            parsed_doc = json.load(f)
        doc_slug = parsed_doc.get("document_id", slugify(parsed_json_override.stem))
        run_name = args.run_name or doc_slug
        stage1_path = output_root / run_name / f"{doc_slug}_stage1.json"
        save_stage1(parsed_doc, stage1_path)
        print(f"ℹ️ Reused Stage-1 JSON → {stage1_path}")

        if not args.stage1_only:
            if not args.model and not args.prompt_only:
                raise SystemExit("--model is required for Stage 2 unless --prompt-only is set")
            stage2_path = output_root / run_name / f"{doc_slug}_stage2_study_metadata.json"
            run_stage2(parsed_doc, miappe_fields, args.model, args.prompt_only, stage2_path)
        return

    assert input_path is not None
    files = list_input_files(input_path)
    if not files:
        raise SystemExit(f"No supported files found at {input_path}")

    for file_path in files:
        print(f"📄 Processing {file_path}")
        parsed_doc = parse_document(file_path)
        doc_slug = parsed_doc["document_id"]
        run_name = args.run_name or doc_slug
        doc_dir = output_root / run_name
        ensure_directory(doc_dir)

        stage1_path = doc_dir / f"{doc_slug}_stage1.json"
        save_stage1(parsed_doc, stage1_path)
        print(f"✅ Stage 1 JSON saved: {stage1_path}")

        if args.stage1_only:
            continue

        if not args.model and not args.prompt_only:
            raise SystemExit("--model is required for Stage 2 unless --prompt-only is set")

        stage2_path = doc_dir / f"{doc_slug}_stage2_study_metadata.json"
        run_stage2(parsed_doc, miappe_fields, args.model, args.prompt_only, stage2_path)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
