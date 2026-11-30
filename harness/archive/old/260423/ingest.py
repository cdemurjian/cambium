#!/usr/bin/env python3
"""ingest.py — PDF/DOCX/TXT parsing + structured JSON assembly.

Stage 1 of the extraction pipeline: parse document into metadata,
section_text, token statistics, tables, and figures. No LLM calls.

Output: *_ingest.json
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import docx  # type: ignore
import fitz  # type: ignore
import requests  # type: ignore
import tiktoken  # type: ignore
from rapidfuzz import fuzz  # type: ignore
from dotenv import load_dotenv
load_dotenv()


# ---------------------------------------------------------------------------
# Constants & lightweight helpers
# ---------------------------------------------------------------------------

SUPPORTED_EXTENSIONS = {"pdf", "doc", "docx", "txt", "text"}

SCRIPT_DIR = Path(__file__).resolve().parent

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
FIGURE_CAPTION_PATTERN = re.compile(
    r"^(Supplementary\s+Figure|Figure|Fig\.)\s*([A-Za-z0-9]+(?:[-–]\d+)*)?\s*[:.\-]?\s*(.*)$",
    re.IGNORECASE,
)

try:
    ENCODING = tiktoken.encoding_for_model("gpt-4.1")
except Exception:
    ENCODING = tiktoken.get_encoding("cl100k_base")


def slugify(value: str) -> str:
    """Convert a string into a filesystem-safe slug."""
    # Normalize a string into a lowercase, dash-separated identifier
    value = re.sub(r"[^A-Za-z0-9]+", "-", value).strip("-").lower()
    return value or "document"


def ensure_directory(path: Path) -> None:
    """Ensure a directory exists, creating parents as needed."""
    # Create the directory tree if it does not already exist
    path.mkdir(parents=True, exist_ok=True)


def clean_text(text: str) -> str:
    """Fix hyphenated line breaks and collapse newlines to spaces."""
    # Normalize line breaks and hyphenation artifacts from PDF/DOCX extraction
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)
    text = text.replace("\n", " ")
    return text.strip()


def token_count(text: str) -> int:
    """Count tokens in a string using the configured encoding."""
    # Return approximate token count for LLM budgeting/debugging
    if not text:
        return 0
    return len(ENCODING.encode(text))


def truncate_to_tokens(text: str, max_tokens: int) -> str:
    """Truncate text to a maximum number of tokens."""
    # Safely truncate text by token count while preserving UTF-8 integrity
    if max_tokens <= 0 or not text:
        return ""
    tokens = ENCODING.encode(text)
    if len(tokens) <= max_tokens:
        return text
    return ENCODING.decode(tokens[:max_tokens])


def extract_doi(text: str) -> Optional[str]:
    """Extract the first DOI-like pattern from text, if present."""
    # Use a regex to find a DOI substring within the text
    match = DOI_PATTERN.search(text)
    return match.group(1) if match else None


def extract_urls(text: str) -> List[str]:
    """Extract unique HTTP/HTTPS URLs from text."""
    # Use regex to collect and de-duplicate URLs found in the text
    return list({m.group(0).rstrip(").,;") for m in URL_PATTERN.finditer(text)})


def guess_title(first_page_text: str) -> Optional[str]:
    """Heuristically guess a title from the first page of text."""
    # Scan the first page for a plausible title-like line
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
    # Fuzzy-match a header string against known section names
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
    # Split document text into labeled sections based on header patterns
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
    """Read all text and first-page text from a PDF file."""
    # Use PyMuPDF to extract text and page count from a PDF
    doc = fitz.open(path)
    texts = [page.get_text("text") for page in doc]
    first_page_text = texts[0] if texts else ""
    full_text = "\n".join(texts)
    return full_text, first_page_text, len(doc)


def extract_pdf_tables(path: Path) -> List[List[List[str]]]:
    """Extract tables from a PDF using PyMuPDF's table finder."""
    # Use page.find_tables() to collect list-of-lists table data
    tables: List[List[List[str]]] = []
    doc = fitz.open(path)
    for page in doc:
        try:
            finder = page.find_tables()
        except Exception:
            continue
        page_tables = getattr(finder, "tables", finder) or []
        for table in page_tables:
            try:
                extracted = table.extract()
            except Exception:
                continue
            if extracted:
                tables.append(extracted)
    return tables


def extract_pdf_figures(path: Path) -> List[Dict[str, Optional[str]]]:
    """Extract figure captions from PDF text."""
    # Scan page text for lines starting with Figure/Fig./Supplementary Figure
    figures: List[Dict[str, Optional[str]]] = []
    doc = fitz.open(path)
    for page in doc:
        text = page.get_text("text")
        lines = [ln.strip() for ln in text.splitlines()]
        for idx, line in enumerate(lines):
            if not line:
                continue
            match = FIGURE_CAPTION_PATTERN.match(line)
            if not match:
                continue
            number = (match.group(2) or "").strip() or None
            caption = (match.group(3) or "").strip()
            if not caption:
                continuation: List[str] = []
                for next_line in lines[idx + 1 :]:
                    next_line = next_line.strip()
                    if not next_line:
                        break
                    if FIGURE_CAPTION_PATTERN.match(next_line):
                        break
                    continuation.append(next_line)
                if continuation:
                    caption = " ".join(continuation)
            figures.append({"figure_number": number, "caption": caption})
    return figures


def read_docx_text(path: Path) -> Tuple[str, str, int]:
    """Read text from a DOCX file."""
    # Use python-docx to extract paragraphs from a DOCX document
    document = docx.Document(str(path))
    paragraphs = [p.text for p in document.paragraphs]
    text = "\n".join(paragraphs)
    return text, text, 1


def read_txt_text(path: Path) -> Tuple[str, str, int]:
    """Read text from a plain text file."""
    # Load entire contents of a UTF-8 text file into memory
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        text = f.read()
    return text, text, 1


def read_document_text(path: Path) -> Tuple[str, str, int]:
    """Dispatch to the appropriate reader based on file extension."""
    # Route PDF/DOCX/TXT files to their respective parsing functions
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
    """Lookup title/authors/affiliations via CrossRef for extra metadata."""
    # Call the CrossRef API to enrich DOI with title, author list, and affiliations
    url = f"https://api.crossref.org/works/{doi}"
    try:
        resp = requests.get(url, timeout=10)
        if resp.status_code == 200:
            msg = resp.json().get("message", {})
            title = ""
            titles = msg.get("title") or []
            if titles:
                title = titles[0]
            authors: List[str] = []
            author_details: List[Dict] = []
            for a in msg.get("author", []) or []:
                name = f"{a.get('given', '')} {a.get('family', '')}".strip()
                affiliations = [
                    aff.get("name", "") for aff in (a.get("affiliation") or [])
                    if aff.get("name")
                ]
                raw_orcid = a.get("ORCID", "") or ""
                orcid = raw_orcid.replace("https://orcid.org/", "").replace("http://orcid.org/", "") or None
                authors.append(name)
                author_details.append({"name": name, "affiliations": affiliations, "orcid": orcid})
            return {"DOI": doi, "Title": title, "Authors": authors, "AuthorDetails": author_details}
    except Exception as e:
        print(f"❌ Error fetching CrossRef metadata: {e}")
    return {"DOI": doi, "Title": "", "Authors": [], "AuthorDetails": []}


# ---------------------------------------------------------------------------
# Stage 1: Parse document → section_text + metadata + token stats
# ---------------------------------------------------------------------------

def parse_document(path: Path) -> Dict[str, object]:
    """Parse a document into metadata, section_text, and basic statistics."""
    # Read the document, segment into sections, and compute token statistics
    full_text, first_page_text, page_count = read_document_text(path)
    tables: List[List[List[str]]] = []
    figures: List[Dict[str, Optional[str]]] = []
    if path.suffix.lower().lstrip(".") == "pdf":
        tables = extract_pdf_tables(path)
        figures = extract_pdf_figures(path)
    sections = extract_sections(full_text)
    doi = extract_doi(full_text)
    crossref_title = None
    crossref_authors: List[str] = []
    crossref_author_details: List[Dict] = []
    if doi:
        print(f"   [Meta] DOI detected: {doi} – fetching CrossRef metadata...")
        meta = fetch_crossref_metadata(doi)
        crossref_title = meta.get("Title") or None
        crossref_authors = meta.get("Authors") or []
        crossref_author_details = meta.get("AuthorDetails") or []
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
        "parser_version": "v3.2-stage1-sections",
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
            "crossref_author_details": crossref_author_details,
        },
        "section_text": sections,
        "statistics": {
            "total_tokens": total_tokens,
            "section_token_counts": section_token_counts,
        },
        "tables": tables,
        "figures": figures,
    }


def save_ingest(parsed_doc: Dict[str, object], out_path: Path) -> None:
    """Write ingest parsed document JSON to disk."""
    # Serialize and save the ingest dictionary to a JSON file
    ensure_directory(out_path.parent)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(parsed_doc, f, indent=2, ensure_ascii=False)


# ---------------------------------------------------------------------------
# CLI glue
# ---------------------------------------------------------------------------

def list_input_files(path: Path) -> List[Path]:
    """List all supported input files under a path (file or directory)."""
    # Return a sorted list of files to process (or just the file itself)
    if path.is_file():
        return [path]
    files: List[Path] = []
    for candidate in sorted(path.iterdir()):
        if candidate.is_file() and candidate.suffix.lower().lstrip(".") in SUPPORTED_EXTENSIONS:
            files.append(candidate)
    return files


def parse_args() -> argparse.Namespace:
    """Parse command-line arguments for the ingest pipeline."""
    # Configure and read CLI parameters (input, output)
    parser = argparse.ArgumentParser(
        description="ingest.py — PDF/DOCX/TXT parsing into structured JSON (no LLM)"
    )
    parser.add_argument("--input", required=True, help="PDF/DOCX/TXT file or directory to parse")
    parser.add_argument("--output-dir", default="outputs", help="Directory to write outputs (default: outputs/)")
    parser.add_argument("--run-name", default=None, help="Optional name to group outputs (defaults to document slug)")
    return parser.parse_args()


def main() -> None:
    """Main CLI entrypoint for the ingest stage."""
    # Orchestrate document parsing and save ingest JSON
    args = parse_args()
    output_root = Path(args.output_dir)
    ensure_directory(output_root)
    input_path = Path(args.input)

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
        ingest_path = doc_dir / f"{doc_slug}_ingest.json"
        save_ingest(parsed_doc, ingest_path)
        print(f"✅ Ingest JSON saved: {ingest_path}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
