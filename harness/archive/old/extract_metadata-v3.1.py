#!/usr/bin/env python3
"""Structured multi-stage metadata extraction pipeline (v3.1, section-only).

Stages implemented:
    1. Parse scientific documents (PDF/DOCX/TXT) into:
       - metadata
       - section_text: {section_name: long text}
       - token statistics
    2. Study-level metadata extraction aligned with MIAPPE/TPPS using Stage-1 JSON.

No Docling dependency; all parsing is done via PyMuPDF / DOCX / TXT and
pure-Python heuristics.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from textwrap import dedent
from typing import Dict, List, Optional, Sequence, Tuple

import docx          # type: ignore
import fitz          # type: ignore
import requests      # type: ignore
import tiktoken      # type: ignore
from rapidfuzz import fuzz  # type: ignore
from openai import OpenAI   # type: ignore

# ---------------------------------------------------------------------------
# Constants & lightweight helpers
# ---------------------------------------------------------------------------

SUPPORTED_EXTENSIONS = {"pdf", "doc", "docx", "txt", "text"}
SCRIPT_DIR = Path(__file__).resolve().parent
MIAPPE_TSV_PATH = SCRIPT_DIR / "MIAPPE_Checklist_Data_Model.tsv"

SECTIONS_LIST = [
    "Title",
    "Abstract",
    "Summary",
    "Introduction",
    "Background",
    "Materials and Methods",
    "Methods",
    "Experimental Procedures",
    "Study Design",
    "Results",
    "Findings",
    "Observations",
    "Data Analysis",
    "Experimental Results",
    "Discussion",
    "Analysis and Discussion",
    "Results and Discussion",
    "Conclusion",
    "Conclusions",
    "Acknowledgements",
    "References",
    "Supporting Information",
    "FullText",
]

ALIASES = {
    "Materials & Methods": "Materials and Methods",
    "Experimental Methods": "Materials and Methods",
    "M&M": "Materials and Methods",
    "Methods and Materials": "Materials and Methods",
    "Intro": "Introduction",
    "Background Information": "Background",
    "Results and Discussion": "Discussion",
    "Concluding Remarks": "Conclusions",
}

FUZZY_THRESHOLD = 80
HEADER_REGEX = re.compile(r'^(\d+\s*[|\.]?\s*)?([A-Za-z][A-Za-z\s&-]{3,})$')

DOI_PATTERN = re.compile(r"(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)")
URL_PATTERN = re.compile(r"https?://[^\s)]+", re.IGNORECASE)

try:
    ENCODING = tiktoken.encoding_for_model("gpt-4.1")
except Exception:
    ENCODING = tiktoken.get_encoding("cl100k_base")


def slugify(value: str) -> str:
    value = re.sub(r"[^A-Za-z0-9]+", "-", value).strip("-").lower()
    return value or "document"


def ensure_directory(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def clean_text(text: str) -> str:
    """Fix hyphenated line breaks and collapse newlines to spaces."""
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)
    text = text.replace("\n", " ")
    return text.strip()


def token_count(text: str) -> int:
    """Count tokens in a string using the configured encoding."""
    if not text:
        return 0
    return len(ENCODING.encode(text))


def extract_doi(text: str) -> Optional[str]:
    match = DOI_PATTERN.search(text)
    return match.group(1) if match else None


def extract_urls(text: str) -> List[str]:
    return list({m.group(0).rstrip(").,;") for m in URL_PATTERN.finditer(text)})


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
# Section segmentation (Docling-style logic, pure Python)
# ---------------------------------------------------------------------------

def find_closest_section(header: str) -> Optional[str]:
    """Map a candidate header line to the closest canonical section label."""
    raw = header.strip().rstrip(":").rstrip(".")
    if not raw:
        return None
    if raw in ALIASES:
        return ALIASES[raw]
    header_lower = raw.lower()
    best_match = None
    best_score = 0
    for section in SECTIONS_LIST:
        score = fuzz.ratio(header_lower, section.lower())
        if score > best_score:
            best_score = score
            best_match = section
    if best_score >= FUZZY_THRESHOLD:
        return best_match
    return None


def extract_sections(text: str) -> Dict[str, str]:
    """Heuristically segment full text into sections using regex + fuzzy header matching."""
    lines = text.split("\n")
    sections: Dict[str, str] = {}
    current_section: Optional[str] = None
    buffer: List[str] = []
    for line in lines:
        line_stripped = line.strip()
        if not line_stripped:
            continue
        header_match = HEADER_REGEX.match(line_stripped)
        if header_match:
            possible_header = header_match.group(2)
            matched_section = find_closest_section(possible_header)
            if matched_section:
                if current_section and buffer:
                    sections[current_section] = clean_text(" ".join(buffer))
                current_section = matched_section
                buffer = []
                continue
        if current_section:
            buffer.append(line_stripped)
    if current_section and buffer:
        sections[current_section] = clean_text(" ".join(buffer))
    if not sections:
        sections["FullText"] = clean_text(text)
    return sections


# ---------------------------------------------------------------------------
# Document I/O (PDF / DOCX / TXT)
# ---------------------------------------------------------------------------

def read_pdf_text(path: Path) -> Tuple[str, str, int]:
    doc = fitz.open(path)
    texts = [page.get_text("text") for page in doc]
    first_page_text = texts[0] if texts else ""
    full_text = "\n".join(texts)
    return full_text, first_page_text, len(doc)


def read_docx_text(path: Path) -> Tuple[str, str, int]:
    document = docx.Document(str(path))
    paragraphs = [p.text for p in document.paragraphs]
    text = "\n".join(paragraphs)
    return text, text, 1


def read_txt_text(path: Path) -> Tuple[str, str, int]:
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        text = f.read()
    return text, text, 1


def read_document_text(path: Path) -> Tuple[str, str, int]:
    ext = path.suffix.lower().lstrip(".")
    if ext == "pdf":
        return read_pdf_text(path)
    if ext in {"doc", "docx"}:
        return read_docx_text(path)
    if ext in {"txt", "text"}:
        return read_txt_text(path)
    raise ValueError(f"Unsupported file extension: {path.suffix}")


# ---------------------------------------------------------------------------
# CrossRef metadata (optional enrichment)
# ---------------------------------------------------------------------------

def fetch_crossref_metadata(doi: str) -> Dict[str, object]:
    """Lookup title/authors via CrossRef for extra metadata."""
    url = f"https://api.crossref.org/works/{doi}"
    try:
        resp = requests.get(url, timeout=10)
        if resp.status_code == 200:
            msg = resp.json().get("message", {})
            title = ""
            titles = msg.get("title") or []
            if titles:
                title = titles[0]
            authors = []
            for a in msg.get("author", []) or []:
                authors.append(f"{a.get('given', '')} {a.get('family', '')}".strip())
            return {"DOI": doi, "Title": title, "Authors": authors}
    except Exception as e:
        print(f"❌ Error fetching CrossRef metadata: {e}")
    return {"DOI": doi, "Title": "", "Authors": []}


# ---------------------------------------------------------------------------
# Stage 1: Parse document → section_text + metadata + token stats
# ---------------------------------------------------------------------------

def parse_document(path: Path) -> Dict[str, object]:
    full_text, first_page_text, page_count = read_document_text(path)
    sections = extract_sections(full_text)
    doi = extract_doi(full_text)
    crossref_title = None
    crossref_authors: List[str] = []
    if doi:
        print(f"   [Meta] DOI detected: {doi} – fetching CrossRef metadata...")
        meta = fetch_crossref_metadata(doi)
        crossref_title = meta.get("Title") or None
        crossref_authors = meta.get("Authors") or []
    else:
        print("   [Meta] DOI not detected in text")
    title_guess = guess_title(first_page_text)
    title = crossref_title or title_guess
    links = extract_urls(full_text)
    section_token_counts = {name: token_count(text) for name, text in sections.items()}
    total_tokens = sum(section_token_counts.values())
    detected_sections = list(sections.keys())
    print(f"   [Meta] Sections detected: {detected_sections}")
    print(f"   [Meta] Approx total tokens: {total_tokens}")
    return {
        "document_id": slugify(path.stem),
        "source_path": str(path),
        "parser_version": "v3.1-stage1-sections",
        "extracted_at": dt.datetime.utcnow().isoformat() + "Z",
        "metadata": {
            "title": title,
            "doi": doi,
            "links": links,
            "page_count": page_count,
            "detected_sections": detected_sections,
            "file_name": path.name,
            "file_extension": path.suffix.lower().lstrip("."),
            "crossref_title": crossref_title,
            "crossref_authors": crossref_authors,
        },
        "section_text": sections,
        "statistics": {
            "total_tokens": total_tokens,
            "section_token_counts": section_token_counts,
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


def format_sections_for_prompt(parsed_doc: Dict[str, object]) -> str:
    sections = parsed_doc.get("section_text", {}) or {}
    lines: List[str] = []
    for name, text in sections.items():
        lines.append(f"### {name}\n{text}")
    return "\n\n".join(lines)


def build_stage2_messages(
    parsed_doc: Dict[str, object],
    miappe_fields: Sequence[MiappeField],
    prompt_style: str = "default",
) -> List[Dict[str, str]]:
    doc_meta = parsed_doc.get("metadata", {})
    stats = parsed_doc.get("statistics", {}) or {}
    catalog_text = format_miappe_catalog(miappe_fields)
    sections_text = format_sections_for_prompt(parsed_doc)
    summary_block = dedent(
        """
        You are a metadata extraction expert tasked with producing MIAPPE/TPPS study-level
        metadata for a forestry or plant science investigation. Internal mission:
        - Become an expert on the specific publication based on the structured context below.
        - Capture provenance by clearly referencing section names for every extracted field.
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
                 "evidence_sections": ["Abstract", "Materials and Methods", ...],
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
        3. If value is null, still include evidence_sections (empty array allowed) and notes.
        4. Evidence must clearly reference section names from the document context.
        5. Keep JSON minified except for necessary whitespace; do not include Markdown.
        """
    ).format(doc_id=parsed_doc.get("document_id", "unknown-doc"))
    document_context = dedent(
        """
        Document metadata summary:
        - Title: {title}
        - CrossRef title: {xtitle}
        - CrossRef authors: {xauth}
        - DOI: {doi}
        - Links: {links}
        - Detected sections: {sections}
        - Page count: {page_count}
        - Token statistics: {token_stats}

        Document content grouped by canonical section:
        {sections_text}
        """
    ).format(
        title=doc_meta.get("title"),
        xtitle=doc_meta.get("crossref_title"),
        xauth=doc_meta.get("crossref_authors"),
        doi=doc_meta.get("doi"),
        links=doc_meta.get("links"),
        sections=doc_meta.get("detected_sections"),
        page_count=doc_meta.get("page_count"),
        token_stats=stats,
        sections_text=sections_text,
    )
    user_message = "\n\n".join([summary_block, miappe_block, output_spec, document_context])
    system_message = (
        "You are an applied metadata scientist specializing in MIAPPE and TPPS submissions. "
        "Analyze documents methodically, reason step-by-step in your internal thoughts, and "
        "only expose the final JSON answer in your response."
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
    parser = argparse.ArgumentParser(
        description="Structured metadata extraction pipeline (v3.1, section-only)"
    )
    parser.add_argument("--input", required=False, help="PDF/DOCX/TXT file or directory to parse")
    parser.add_argument("--parsed-json", dest="parsed_json", help="Existing Stage-1 JSON to reuse", default=None)
    parser.add_argument("--output-dir", default="outputs", help="Directory to write outputs (default: outputs/)")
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
