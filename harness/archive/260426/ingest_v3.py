#!/usr/bin/env python3
"""ingest_v3.py — PDF/DOCX/TXT parsing + structured JSON assembly.

Stage 1 of the extraction pipeline: parse document into metadata,
section_text_markdown / section_text_plain, token statistics, tables,
and figures. No LLM calls.

v3 changes vs v2:
  - PDF text extraction via pymupdf4llm layout analysis (GNN-based, CPU-only)
    with automatic fallback to fitz.get_text() if layout fails
  - Section segmentation driven by ## heading markers in layout markdown
    rather than line-by-line regex + fuzzy matching
  - Dual output: section_text_markdown + section_text_plain
  - extraction_method field in output JSON ("layout" or "text_fallback")
  - text_format field ("markdown" or "plain")
  - Figure captions extracted from layout-analyzed text (cleaner than raw PDF)
  - All v2 functionality preserved: CrossRef, Unpaywall, repository
    discovery, downloads, table extraction, link classification

Output: *_ingest.json
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import hashlib
import json
import mimetypes
import shutil
import os
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse, unquote

import docx  # type: ignore
import fitz  # type: ignore
import requests  # type: ignore
import tiktoken  # type: ignore
from rapidfuzz import fuzz  # type: ignore
from dotenv import load_dotenv
load_dotenv()


# ---------------------------------------------------------------------------
# Constants & lightweight helpers  (unchanged from v2)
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
HEADER_REGEX = re.compile(r'^(\d+(?:\.\d+)*\s*[|.]?\s*)?([A-Za-z][A-Za-z0-9\s,&()\/:-]{3,})$')

DOI_PATTERN = re.compile(r"(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)")
URL_PATTERN = re.compile(r"https?://[^\s)]+", re.IGNORECASE)
HTML_TAG_PATTERN = re.compile(r"<[^>]+>")
HREF_PATTERN = re.compile(r"""href=["']([^"'#]+)["']""", re.IGNORECASE)
ANCHOR_TAG_PATTERN = re.compile(
    r"""<a\b[^>]*href=["']([^"'#]+)["'][^>]*>(.*?)</a>""",
    re.IGNORECASE | re.DOTALL,
)
FIGURE_CAPTION_PATTERN = re.compile(
    r"^(Supplementary\s+Figure|Figure|Fig\.)\s*([A-Za-z0-9]+(?:[-–]\d+)*)?\s*[:.\-]?\s*(.*)$",
    re.IGNORECASE,
)
UNPAYWALL_EMAIL = os.getenv("UNPAYWALL_EMAIL", "metadata@treegenes.org")
REPO_PATTERNS = [
    ("Dryad", "data_archive", r"(?:doi\.org/|doi:)\s*(10\.5061/dryad\.[A-Za-z0-9]+)"),
    ("Dryad", "data_archive", r"\b(dryad\.[A-Za-z0-9]{6,})\b"),
    ("Figshare", "data_archive", r"(figshare\.com/(?:articles|collections)/[^\s\"<>]+)"),
    ("Figshare", "data_archive", r"(?:doi\.org/|doi:)\s*(10\.6084/m9\.figshare\.[0-9]+)"),
    ("Zenodo", "data_archive", r"zenodo\.org/(?:record|badge/doi)/([0-9]+)"),
    ("Zenodo", "data_archive", r"(?:doi\.org/|doi:)\s*(10\.5281/zenodo\.[0-9]+)"),
    ("SRA", "sequence_archive", r"\b(SRP[0-9]{6,})\b"),
    ("SRA", "sequence_archive", r"\b(SRR[0-9]{6,})\b"),
    ("SRA", "sequence_archive", r"\b(PRJNA[0-9]{5,})\b"),
    ("NCBI", "sequence_archive", r"\b(GSE[0-9]{5,})\b"),
    ("GitHub", "code_repository", r"(github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)"),
    ("OSF", "data_archive", r"osf\.io/([A-Za-z0-9]{5})"),
    ("TreeGenes", "phenotype_archive", r"(treegenesdb\.org/[^\s\"<>]+)"),
    ("ENA", "sequence_archive", r"\b(ERP[0-9]{6,})\b"),
    ("ENA", "sequence_archive", r"\b(ERS[0-9]{6,})\b"),
]
ALLOWED_DOWNLOAD_EXTENSIONS = {".pdf", ".xml", ".html", ".htm", ".csv", ".tsv", ".xlsx", ".xls", ".zip"}
ALLOWED_DOWNLOAD_CONTENT_TYPES = {
    "application/pdf",
    "application/xml",
    "text/xml",
    "application/xhtml+xml",
    "text/html",
    "text/csv",
    "text/tab-separated-values",
    "application/vnd.ms-excel",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/zip",
    "application/x-zip-compressed",
}
SKIP_REPOSITORIES = {"SRA", "NCBI", "ENA"}
MAX_DOWNLOAD_BYTES = 50 * 1024 * 1024
HTML_SCRAPE_DENYLIST = (
    "accessibility",
    "cookie",
    "privacy",
    "terms",
    "policy",
    "opensearch",
    "login",
    "signin",
    "javascript:",
    "mailto:",
    ".css",
    ".js",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".svg",
    ".woff",
    ".woff2",
    ".ttf",
)
HTML_SCRAPE_ALLOW_HINTS = (
    "supplement",
    "supplementary",
    "supporting",
    "appendix",
    "dataset",
    "table",
    "mediaobjects",
    "moesm",
    "source-data",
)
REPOSITORY_HOST_HINTS = ("dryad", "datadryad.org", "figshare.com", "zenodo.org")
REPOSITORY_FILE_HINTS = (
    "/download",
    "/downloads/",
    "/file/download",
    "/files/",
    "/ndownloader/files/",
    "/api/files/",
    "/api/records/",
    "/articles/",
    "/records/",
)
REPOSITORY_HTML_DENYLIST = (
    "github.com",
    "twitter.com",
    "facebook.com",
    "linkedin.com",
    "orcid.org",
    "mailto:",
    "javascript:",
)
PARSEABLE_EXTENSIONS = {".pdf", ".xml", ".html", ".htm", ".csv", ".tsv", ".xlsx", ".xls"}
BOT_CHALLENGE_MARKERS = (
    "Protected by",
    "BotStopper",
    "Validating...",
    "AwsWafIntegration",
    "challenge.js",
    "You are seeing this because the administrator of this website has set up Anubis",
)
HTTP_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36"
    ),
    "Accept": (
        "text/html,application/xhtml+xml,application/xml;q=0.9,"
        "application/pdf,text/csv,*/*;q=0.8"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}

try:
    ENCODING = tiktoken.encoding_for_model("gpt-4.1")
except Exception:
    try:
        ENCODING = tiktoken.get_encoding("cl100k_base")
    except Exception:
        ENCODING = None


def slugify(value: str) -> str:
    value = re.sub(r"[^A-Za-z0-9]+", "-", value).strip("-").lower()
    return value or "document"


def ensure_directory(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def clean_text(text: str) -> str:
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)
    text = text.replace("\n", " ")
    return text.strip()


def token_count(text: str) -> int:
    if not text:
        return 0
    if ENCODING is None:
        return len(text.split())
    return len(ENCODING.encode(text))


def truncate_to_tokens(text: str, max_tokens: int) -> str:
    if max_tokens <= 0 or not text:
        return ""
    if ENCODING is None:
        return " ".join(text.split()[:max_tokens])
    tokens = ENCODING.encode(text)
    if len(tokens) <= max_tokens:
        return text
    return ENCODING.decode(tokens[:max_tokens])


def extract_doi(text: str) -> Optional[str]:
    match = DOI_PATTERN.search(text)
    return normalize_doi(match.group(1)) if match else None


def normalize_doi(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    doi = value.strip()
    doi = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/)", "", doi, flags=re.IGNORECASE)
    doi = doi.rstrip(");,.:]}")
    return doi or None


def clean_repository_token(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    cleaned = html.unescape(value)
    cleaned = HTML_TAG_PATTERN.sub("", cleaned)
    cleaned = cleaned.replace(" ", "").replace(" ", "").replace(" ", "")
    cleaned = cleaned.replace("&thinsp;", "").replace("&nbsp;", "")
    cleaned = cleaned.strip()
    cleaned = re.sub(r"\s+", "", cleaned)
    cleaned = cleaned.rstrip(");,.:]}")
    return cleaned or None


def extract_urls_from_nested_json(obj: object) -> List[str]:
    urls: List[str] = []
    if isinstance(obj, dict):
        for value in obj.values():
            urls.extend(extract_urls_from_nested_json(value))
    elif isinstance(obj, list):
        for value in obj:
            urls.extend(extract_urls_from_nested_json(value))
    elif isinstance(obj, str):
        cleaned = clean_repository_token(obj)
        if cleaned and cleaned.startswith(("http://", "https://")):
            urls.append(cleaned)
    return dedupe_preserve_order(urls)


def dedupe_preserve_order(values: List[str]) -> List[str]:
    seen = set()
    result: List[str] = []
    for value in values:
        if value not in seen:
            seen.add(value)
            result.append(value)
    return result


def extract_urls(text: str) -> List[str]:
    return dedupe_preserve_order([m.group(0).rstrip(").,;") for m in URL_PATTERN.finditer(text)])


def strip_html_tags(text: Optional[str]) -> Optional[str]:
    if not text:
        return text
    return html.unescape(HTML_TAG_PATTERN.sub(" ", text)).strip()


def normalize_label_text(text: Optional[str]) -> Optional[str]:
    if not text:
        return None
    cleaned = strip_html_tags(text)
    if not cleaned:
        return None
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned or None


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
# NEW (v3): Markdown strip utility
# ---------------------------------------------------------------------------

def strip_markdown(text: str) -> str:
    """Strip markdown syntax to produce clean plain text for NER and token counting."""
    # Heading markers
    text = re.sub(r"^#{1,6}\s+", "", text, flags=re.MULTILINE)
    # Bold / italic
    text = re.sub(r"\*{1,3}([^*\n]+)\*{1,3}", r"\1", text)
    text = re.sub(r"_{1,3}([^_\n]+)_{1,3}", r"\1", text)
    # Table separator rows (|---|---|)
    text = re.sub(r"^\|[-| :]+\|$", "", text, flags=re.MULTILINE)
    # Table pipes → spaces
    text = re.sub(r"\|", " ", text)
    # Fenced code blocks
    text = re.sub(r"```[^`]*```", "", text, flags=re.DOTALL)
    # Inline code
    text = re.sub(r"`([^`\n]+)`", r"\1", text)
    # Markdown links → link text only
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    # Collapse excessive blank lines and trailing spaces
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]+", " ", text)
    return text.strip()


# ---------------------------------------------------------------------------
# NEW (v3): Layout quality check
# ---------------------------------------------------------------------------

def _layout_quality_ok(md: str) -> bool:
    """Return True when pymupdf4llm output looks usable as structured text.

    Accepts two heading styles produced by pymupdf4llm:
      - ## markdown headings  (e.g. BMC/Frontiers/Nature journals)
      - **bold-only lines**   (e.g. Wiley numbered format: **2** | **METHODS**)
    The title-only # heading may have ** immediately after the #, so we do not
    require \\w after the # marker.
    """
    if not md or len(md.strip()) < 200:
        return False
    has_md_headings = bool(re.search(r"^#{1,3}\s+", md, re.MULTILINE))
    # Bold-only lines are used as section headers in Wiley/numbered journal formats
    has_bold_headers = bool(re.search(r"^\*\*[^\n*]{3,}\*\*\s*$", md, re.MULTILINE))
    plain = strip_markdown(md)
    has_content = len(plain.split()) > 100
    return (has_md_headings or has_bold_headers) and has_content


# ---------------------------------------------------------------------------
# Section segmentation  (v2 original kept for fallback)
# ---------------------------------------------------------------------------

def find_closest_section(header: str) -> Optional[str]:
    """Map a candidate header line to the closest canonical section label."""
    def _normalize_header_text(value: str) -> str:
        value = value.lower().replace("&", " and ")
        value = re.sub(r"[^a-z0-9\s]", " ", value)
        value = re.sub(r"\s+", " ", value).strip()
        return value

    raw = header.strip().rstrip(":").rstrip(".")
    if not raw:
        return None
    if raw in ALIASES:
        return ALIASES[raw]
    normalized_raw = _normalize_header_text(raw)

    contained_matches: List[Tuple[int, str]] = []
    for alias, canonical in ALIASES.items():
        normalized_alias = _normalize_header_text(alias)
        if normalized_alias and normalized_alias in normalized_raw:
            contained_matches.append((len(normalized_alias), canonical))
    for section in SECTIONS_LIST:
        normalized_section = _normalize_header_text(section)
        if normalized_section and normalized_section in normalized_raw:
            contained_matches.append((len(normalized_section), section))
    if contained_matches:
        contained_matches.sort(reverse=True)
        return contained_matches[0][1]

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
    """v2 original: heuristically segment full text using regex + fuzzy header matching."""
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
            header_prefix = (header_match.group(1) or "").strip()
            possible_header = header_match.group(2)
            matched_section = find_closest_section(possible_header)
            numeric_depth = header_prefix.count(".") if header_prefix else 0
            if numeric_depth > 1 and current_section:
                matched_section = None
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
    sections["FullText"] = clean_text(text)
    return sections


# ---------------------------------------------------------------------------
# NEW (v3): Markdown-based section segmentation
# ---------------------------------------------------------------------------

# Matches # / ## / ### heading lines produced by pymupdf4llm
_MD_HEADING_RE = re.compile(r"^(#{1,3})\s+(.+)$")

# Matches lines that are entirely bold segments + optional | separators
# e.g. "**Abstract**"  or  "**2** | **MATERIALS** **AND** **METHODS**"
_BOLD_ONLY_LINE_RE = re.compile(r"^(?:\*\*[^*\n]+\*\*[\s|]*)+$")


def _extract_bold_heading_text(line: str) -> Tuple[str, int]:
    """Extract plain text and nesting depth from a bold-only heading line.

    Returns (heading_text, depth) where depth 1 = top-level section,
    depth > 1 = subsection (should fold into current section).
    e.g. "**2** | **MATERIALS** **AND** **METHODS**" → ("MATERIALS AND METHODS", 1)
         "**2.1** | **Sampling**"                    → ("Sampling", 2)
    """
    segments = re.findall(r"\*\*([^*\n]+)\*\*", line)
    text = " ".join(s.strip() for s in segments)
    # Detect depth from leading numbering before the | separator
    depth_match = re.match(r"^(\d+(?:\.\d+)*)\s*[|.]?\s*", text)
    depth = depth_match.group(1).count(".") + 1 if depth_match else 1
    # Strip the leading number + separator to get the heading name
    text = re.sub(r"^\d+(?:\.\d+)*\s*[|.]\s*", "", text).strip()
    return text, depth


def extract_sections_from_markdown(md: str) -> Dict[str, str]:
    """Split layout-analyzed markdown on heading markers into canonical sections.

    Strategy:
    - # and ## headings are treated as section boundaries.
    - ### headings fold into the current parent section (subsections stay attached).
    - Each heading text is passed through find_closest_section() for canonicalization,
      reusing the same fuzzy matcher as v2 — but now it only runs on real headings
      (GNN-identified), not every line, so false-positive rate is much lower.
    - If fewer than 2 sections are detected, falls back to extract_sections().
    - FullText key is always added as the full markdown string.
    """
    lines = md.split("\n")
    sections: Dict[str, str] = {}
    current_section: Optional[str] = None
    buffer: List[str] = []

    for line in lines:
        heading_match = _MD_HEADING_RE.match(line)
        if heading_match:
            level = len(heading_match.group(1))
            # Strip bold markers that may wrap the heading text (e.g. "# **Title**")
            heading_text = re.sub(r"\*+", "", heading_match.group(2)).strip()

            if level <= 2:
                canonical = find_closest_section(heading_text)
                if canonical:
                    if current_section and buffer:
                        existing = sections.get(current_section, "")
                        joined = "\n".join(buffer).strip()
                        sections[current_section] = (
                            existing + "\n\n" + joined if existing else joined
                        )
                    current_section = canonical
                    buffer = [line]
                    continue

            # ### headings and unrecognized ## headings fold into current section
            if current_section:
                buffer.append(line)

        elif _BOLD_ONLY_LINE_RE.match(line):
            # Wiley/numbered journal format: section headers are bold-only lines
            # e.g. "**2** | **MATERIALS** **AND** **METHODS**"
            heading_text, depth = _extract_bold_heading_text(line)
            if depth <= 1 and heading_text:
                canonical = find_closest_section(heading_text)
                if canonical:
                    if current_section and buffer:
                        existing = sections.get(current_section, "")
                        joined = "\n".join(buffer).strip()
                        sections[current_section] = (
                            existing + "\n\n" + joined if existing else joined
                        )
                    current_section = canonical
                    buffer = [line]
                    continue
            # Subsection bold lines (depth > 1) or unmatched → fold in
            if current_section:
                buffer.append(line)

        else:
            if current_section:
                buffer.append(line)

    # Flush last section
    if current_section and buffer:
        existing = sections.get(current_section, "")
        joined = "\n".join(buffer).strip()
        sections[current_section] = existing + "\n\n" + joined if existing else joined

    # Quality gate: fall back to v2 logic if layout segmentation failed
    if len(sections) < 2:
        print("   [Ingest] Markdown section split found <2 sections — falling back to v2 regex segmentation")
        plain_text = strip_markdown(md)
        return extract_sections(plain_text)

    sections["FullText"] = md
    return sections


def map_sections_to_markdown(section_names: List[str], layout_md: str) -> Dict[str, str]:
    """Map canonical section names onto their corresponding markdown slices.

    Uses the same heading-detection logic as extract_sections_from_markdown but
    scoped to the supplied section names (from v2 fitz detection).  Sections whose
    headings can't be located in the markdown are simply omitted — callers should
    fall back to plain text for those.  Always includes "FullText" = layout_md.
    """
    result: Dict[str, str] = {"FullText": layout_md}
    target = set(section_names) - {"FullText"}
    if not target:
        return result

    lines = layout_md.split("\n")
    # Ordered list of (line_index, canonical_name) for each matched heading
    heading_positions: List[Tuple[int, str]] = []
    seen: set = set()

    for i, line in enumerate(lines):
        heading_text: Optional[str] = None

        m = _MD_HEADING_RE.match(line)
        if m:
            level = len(m.group(1))
            if level <= 2:
                heading_text = re.sub(r"\*+", "", m.group(2)).strip()
        elif _BOLD_ONLY_LINE_RE.match(line):
            ht, depth = _extract_bold_heading_text(line)
            if depth <= 1:
                heading_text = ht

        if not heading_text:
            continue

        canonical = find_closest_section(heading_text)
        if canonical and canonical in target and canonical not in seen:
            heading_positions.append((i, canonical))
            seen.add(canonical)

    for idx, (line_pos, sec_name) in enumerate(heading_positions):
        end_pos = (
            heading_positions[idx + 1][0] if idx + 1 < len(heading_positions) else len(lines)
        )
        result[sec_name] = "\n".join(lines[line_pos:end_pos]).strip()

    return result


# ---------------------------------------------------------------------------
# Document I/O — PDF / DOCX / TXT
# ---------------------------------------------------------------------------

def read_pdf_text(path: Path) -> Tuple[str, str, int]:
    """v2 original: flat text extraction via fitz.get_text()."""
    doc = fitz.open(path)
    texts = [page.get_text("text") for page in doc]
    first_page_text = texts[0] if texts else ""
    full_text = "\n".join(texts)
    return full_text, first_page_text, len(doc)


# ---------------------------------------------------------------------------
# NEW (v3): Layout-aware PDF extraction with fallback
# ---------------------------------------------------------------------------

def read_pdf_layout_markdown(path: Path) -> Tuple[str, str, int, str]:
    """Extract PDF text via pymupdf4llm layout analysis with get_text() fallback.

    Returns:
        full_text       — markdown string (layout) or plain text (fallback)
        first_page_text — first ~3000 chars of full_text
        page_count      — number of pages
        extraction_method — "layout" | "text_fallback"
    """
    # Page count via fitz (always available, fast)
    with fitz.open(path) as _doc:
        page_count = len(_doc)

    try:
        import pymupdf4llm  # type: ignore
        md = pymupdf4llm.to_markdown(str(path))
        if not _layout_quality_ok(md):
            raise ValueError(f"quality check failed (len={len(md)}, words={len(md.split())})")
        first_page_approx = md[:3000]
        print(f"   [Ingest] pymupdf4llm layout extraction succeeded ({len(md):,} chars, {page_count} pages)")
        return md, first_page_approx, page_count, "layout"

    except ImportError:
        print("   [Ingest] pymupdf4llm not installed — falling back to fitz.get_text()")
    except Exception as exc:
        print(f"   [Ingest] Layout extraction failed ({exc}) — falling back to fitz.get_text()")

    # Fallback: v2 original behavior
    full_text, first_page_text, _ = read_pdf_text(path)
    print(f"   [Ingest] fitz.get_text() fallback: {len(full_text):,} chars, {page_count} pages")
    return full_text, first_page_text, page_count, "text_fallback"


def extract_pdf_tables(path: Path) -> List[List[List[str]]]:
    """Extract tables from a PDF using PyMuPDF's table finder (unchanged from v2)."""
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
    """v2 original: extract figure captions via regex on raw page text."""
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


# ---------------------------------------------------------------------------
# NEW (v3): Layout-aware figure caption extraction
# ---------------------------------------------------------------------------

def extract_pdf_figures_from_layout(path: Path) -> List[Dict[str, Optional[str]]]:
    """Extract figure captions from layout-analyzed page chunks.

    pymupdf4llm with page_chunks=True gives per-page markdown where layout
    analysis has already separated text blocks — figure captions appear on
    their own lines, cleanly separated from body text and column content.
    The same FIGURE_CAPTION_PATTERN regex works much more reliably here than
    on raw fitz.get_text() output.

    Falls back to the v2 regex approach on any failure.
    """
    try:
        import pymupdf4llm  # type: ignore
        pages = pymupdf4llm.to_markdown(str(path), page_chunks=True)
        figures: List[Dict[str, Optional[str]]] = []
        seen: set = set()

        for page in pages:
            page_text = page.get("text", "") if isinstance(page, dict) else str(page)
            lines = [ln.strip() for ln in page_text.splitlines()]
            for idx, line in enumerate(lines):
                if not line:
                    continue
                # Strip leading markdown formatting before regex match
                clean_line = re.sub(r"^\*+|^\s*[-*]+\s", "", line).strip()
                match = FIGURE_CAPTION_PATTERN.match(clean_line)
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
                key = (number, caption[:60])
                if key in seen:
                    continue
                seen.add(key)
                figures.append({
                    "figure_number": number,
                    "caption": caption,
                    "source": "layout_markdown",
                })

        if figures:
            return figures

        print("   [Ingest] No figure captions found via layout — falling back to v2 regex")

    except Exception as exc:
        print(f"   [Ingest] Layout figure extraction failed ({exc}) — falling back to v2 regex")

    # Fallback: v2 original, tag source for observability
    return [
        {**fig, "source": "text_regex"}
        for fig in extract_pdf_figures(path)
    ]


def extract_pdf_links(path: Path) -> List[str]:
    """Extract hyperlink URLs embedded in a PDF (unchanged from v2)."""
    urls: List[str] = []
    doc = fitz.open(path)
    for page in doc:
        for link in page.get_links():
            uri = link.get("uri")
            if isinstance(uri, str) and uri.startswith(("http://", "https://")):
                urls.append(uri.rstrip(").,;"))
    return dedupe_preserve_order(urls)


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
# CrossRef metadata (unchanged from v2)
# ---------------------------------------------------------------------------

def fetch_crossref_metadata(doi: str) -> Dict[str, object]:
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
            crossref_links = msg.get("link", []) or []
            return {
                "DOI": doi,
                "Title": title,
                "Authors": authors,
                "AuthorDetails": author_details,
                "Extras": {
                    "journal": (msg.get("container-title") or [None])[0],
                    "issn": (msg.get("ISSN") or [None])[0],
                    "published_date": extract_crossref_date(msg),
                    "publisher": msg.get("publisher"),
                    "funders": [f.get("name") for f in (msg.get("funder") or []) if f.get("name")],
                    "abstract": strip_html_tags(msg.get("abstract")),
                    "license": [l.get("URL") for l in (msg.get("license") or []) if l.get("URL")],
                    "crossref_links": crossref_links,
                    "relations": msg.get("relation") or {},
                },
            }
    except Exception as e:
        print(f"❌ Error fetching CrossRef metadata: {e}")
    return {"DOI": doi, "Title": "", "Authors": [], "AuthorDetails": [], "Extras": {}}


def extract_crossref_date(msg: Dict[str, object]) -> Optional[str]:
    for key in ("published-online", "published-print", "issued"):
        raw = msg.get(key) or {}
        if not isinstance(raw, dict):
            continue
        parts = (raw.get("date-parts") or [[]])[0]
        if parts:
            return "-".join(str(part).zfill(2) for part in parts)
    return None


def fetch_unpaywall(doi: str) -> Optional[Dict[str, object]]:
    if not doi:
        return None
    url = f"https://api.unpaywall.org/v2/{doi}?email={UNPAYWALL_EMAIL}"
    try:
        resp = requests.get(url, timeout=10)
        if resp.status_code != 200:
            print(f"   [Unpaywall] Failed for {doi}: HTTP {resp.status_code}")
            return None
        data = resp.json()
        best = data.get("best_oa_location") or {}
        return {
            "is_oa": data.get("is_oa", False),
            "oa_status": data.get("oa_status"),
            "best_oa_url": best.get("url_for_pdf") or best.get("url"),
            "best_oa_location": {
                "host_type": best.get("host_type"),
                "license": best.get("license"),
                "url": best.get("url"),
            },
        }
    except Exception as exc:
        print(f"   [Unpaywall] Failed for {doi}: {exc}")
        return None


def extract_zenodo_record_id(record: Dict[str, object]) -> Optional[str]:
    accession = str(record.get("accession") or "")
    if accession.isdigit():
        return accession
    for candidate in (str(record.get("url") or ""), accession):
        match = re.search(r"zenodo\.org/(?:record|records)/([0-9]+)", candidate, re.IGNORECASE)
        if match:
            return match.group(1)
    return None


def extract_figshare_article_id(record: Dict[str, object]) -> Optional[str]:
    for candidate in (str(record.get("url") or ""), str(record.get("accession") or "")):
        match = re.search(r"figshare\.com/(?:articles|collections)/[^/]+/([0-9]+)", candidate, re.IGNORECASE)
        if match:
            return match.group(1)
    accession = str(record.get("accession") or "")
    match = re.search(r"10\.6084/m9\.figshare\.([0-9]+)", accession, re.IGNORECASE)
    if match:
        return match.group(1)
    return None


def make_repository_file_record(repository: str, source: str, url: str, label: Optional[str] = None) -> Dict[str, object]:
    cleaned_url = clean_repository_token(url) or url
    return {
        "repository": repository,
        "url": cleaned_url,
        "accession": cleaned_url,
        "type": "repository_file",
        "source": source,
        **classify_link(cleaned_url, repository=repository, record_type="repository_file", source=source, label=label),
    }


def fetch_dryad_files(record: Dict[str, object], session: requests.Session) -> List[Dict[str, object]]:
    accession = normalize_doi(str(record.get("accession") or "")) or clean_repository_token(str(record.get("accession") or ""))
    url = clean_repository_token(str(record.get("url") or "")) or ""
    if accession and accession.startswith("10.5061/"):
        linkset_url = f"https://datadryad.org/dataset/doi:{accession}/linkset.json"
    elif "datadryad.org" in url or "dryad" in url:
        base = url.rstrip("/")
        linkset_url = f"{base}/linkset.json" if not base.endswith("linkset.json") else base
    else:
        return []
    try:
        resp = session.get(linkset_url, timeout=20, headers={"Accept": "application/json"})
        resp.raise_for_status()
        data = resp.json()
    except Exception as exc:
        print(f"   [Repo] Dryad metadata fetch failed: {linkset_url} ({exc})")
        return []
    candidates = extract_urls_from_nested_json(data)
    results: List[Dict[str, object]] = []
    for candidate in candidates:
        lowered = candidate.lower()
        if "datadryad.org" not in lowered:
            continue
        if "/dataset/doi:" in lowered and "linkset" not in lowered:
            continue
        if any(token in lowered for token in ("/downloads/file_stream/", "/download", "/stash/downloads", ".csv", ".tsv", ".xlsx", ".xls", ".zip", ".pdf", ".xml")):
            results.append(make_repository_file_record("Dryad", "dryad_api", candidate, label="dryad_linkset"))
    return dedupe_link_records(results)


def fetch_zenodo_files(record: Dict[str, object], session: requests.Session) -> List[Dict[str, object]]:
    record_id = extract_zenodo_record_id(record)
    if not record_id:
        url = str(record.get("url") or "")
        accession = normalize_doi(str(record.get("accession") or ""))
        try:
            if accession and accession.startswith("10.5281/"):
                resp = session.get(f"https://doi.org/{accession}", timeout=20, allow_redirects=True)
                resp.raise_for_status()
                record_id = extract_zenodo_record_id({"url": resp.url})
            elif url:
                resp = session.get(url, timeout=20, allow_redirects=True)
                resp.raise_for_status()
                record_id = extract_zenodo_record_id({"url": resp.url})
        except Exception as exc:
            print(f"   [Repo] Zenodo resolve failed: {url or accession} ({exc})")
            return []
    if not record_id:
        return []
    api_url = f"https://zenodo.org/api/records/{record_id}"
    try:
        resp = session.get(api_url, timeout=20, headers={"Accept": "application/json"})
        resp.raise_for_status()
        data = resp.json()
    except Exception as exc:
        print(f"   [Repo] Zenodo metadata fetch failed: {api_url} ({exc})")
        return []
    results: List[Dict[str, object]] = []
    for file_entry in data.get("files") or []:
        if not isinstance(file_entry, dict):
            continue
        links = file_entry.get("links") or {}
        candidate = links.get("self") or links.get("download") or file_entry.get("download") or file_entry.get("url")
        if isinstance(candidate, str) and candidate:
            results.append(make_repository_file_record("Zenodo", "zenodo_api", candidate, label="zenodo_record_file"))
    return dedupe_link_records(results)


def fetch_figshare_files(record: Dict[str, object], session: requests.Session) -> List[Dict[str, object]]:
    article_id = extract_figshare_article_id(record)
    if not article_id:
        accession = normalize_doi(str(record.get("accession") or ""))
        try:
            if accession and accession.startswith("10.6084/"):
                resp = session.get(f"https://doi.org/{accession}", timeout=20, allow_redirects=True)
                resp.raise_for_status()
                article_id = extract_figshare_article_id({"url": resp.url})
        except Exception as exc:
            print(f"   [Repo] Figshare resolve failed: {accession} ({exc})")
            return []
    if not article_id:
        return []
    api_url = f"https://api.figshare.com/v2/articles/{article_id}"
    try:
        resp = session.get(api_url, timeout=20, headers={"Accept": "application/json"})
        resp.raise_for_status()
        data = resp.json()
    except Exception as exc:
        print(f"   [Repo] Figshare metadata fetch failed: {api_url} ({exc})")
        return []
    results: List[Dict[str, object]] = []
    for file_entry in data.get("files") or []:
        if not isinstance(file_entry, dict):
            continue
        candidate = file_entry.get("download_url")
        if isinstance(candidate, str) and candidate:
            results.append(make_repository_file_record("Figshare", "figshare_api", candidate, label="figshare_article_file"))
    return dedupe_link_records(results)


def resolve_repository_files(data_links: List[Dict[str, object]]) -> List[Dict[str, object]]:
    session = make_http_session()
    results: List[Dict[str, object]] = []
    try:
        for record in data_links:
            repository = str(record.get("repository") or "")
            if repository == "Dryad":
                results.extend(fetch_dryad_files(record, session))
            elif repository == "Zenodo":
                results.extend(fetch_zenodo_files(record, session))
            elif repository == "Figshare":
                results.extend(fetch_figshare_files(record, session))
    finally:
        session.close()
    return dedupe_link_records(results)


def build_link_record(repository: str, record_type: str, token: str, source: str, url: Optional[str] = None) -> Dict[str, object]:
    token = clean_repository_token(token) or token
    url = clean_repository_token(url) if url else url
    link = {
        "repository": repository,
        "url": url,
        "accession": token,
        "type": record_type,
        "source": source,
    }
    link.update(classify_link(url, repository=repository, record_type=record_type, source=source))
    return link


def guess_repo_from_doi(doi_or_url: str) -> str:
    lowered = doi_or_url.lower()
    if "10.5061" in lowered or "dryad" in lowered:
        return "Dryad"
    if "10.5281" in lowered or "zenodo" in lowered:
        return "Zenodo"
    if "10.6084" in lowered or "figshare" in lowered:
        return "Figshare"
    if "github.com" in lowered:
        return "GitHub"
    if "osf.io" in lowered:
        return "OSF"
    if "treegenesdb.org" in lowered:
        return "TreeGenes"
    return "Unknown"


def classify_link(
    url: Optional[str],
    *,
    repository: Optional[str] = None,
    record_type: Optional[str] = None,
    source: Optional[str] = None,
    label: Optional[str] = None,
) -> Dict[str, object]:
    lowered = (url or "").lower()
    path = urlparse(url or "").path.lower()
    ext = Path(path).suffix.lower()
    kind = "external_link"
    category = "misc"
    if repository and repository not in {"Unknown", ""}:
        if ext in {".csv", ".tsv", ".xlsx", ".xls", ".pdf", ".xml", ".zip"}:
            kind = "repository_file"
            category = "data"
        elif repository not in SKIP_REPOSITORIES:
            kind = "repository_landing"
            category = "data"
    elif any(token in lowered for token in ("supplement", "supplementary", "supporting", "appendix", "dataset")):
        kind = "supplemental_candidate"
        category = "supplemental"
    elif ext in {".csv", ".tsv", ".xlsx", ".xls", ".zip"}:
        kind = "repository_file"
        category = "data"
    elif any(token in lowered for token in ("pdfdirect", "/pdf", ".pdf")):
        kind = "publisher_pdf"
        category = "publisher"
    elif any(token in lowered for token in ("/full-xml/", ".xml")):
        kind = "publisher_xml"
        category = "publisher"
    elif ext in {".html", ".htm"} or "fulltext" in lowered or "article" in lowered or (source == "unpaywall" and ext == ""):
        kind = "landing_page"
        category = "publisher"
    elif record_type == "data_archive":
        kind = "repository_landing"
        category = "data"
    return {
        "kind": kind,
        "category": category,
        "label": label,
        "is_parseable_for_llm": ext in PARSEABLE_EXTENSIONS or kind == "landing_page",
    }


def extract_repository_accessions(full_text: str) -> List[Dict[str, object]]:
    results: List[Dict[str, object]] = []
    seen = set()
    for repo, record_type, pattern in REPO_PATTERNS:
        for match in re.finditer(pattern, full_text, re.IGNORECASE):
            token = clean_repository_token(match.group(1) if match.lastindex else match.group(0))
            if not token:
                continue
            dedupe_key = (repo, token.lower())
            if dedupe_key in seen:
                continue
            seen.add(dedupe_key)
            url: Optional[str] = None
            if token.startswith("10."):
                url = f"https://doi.org/{token}"
            elif token.startswith(("http://", "https://")):
                url = token
            elif repo in {"GitHub", "TreeGenes"}:
                url = f"https://{token}"
            elif repo == "Zenodo" and token.isdigit():
                url = f"https://zenodo.org/record/{token}"
            elif repo == "OSF":
                url = f"https://osf.io/{token}"
            results.append(build_link_record(repo, record_type, token, "text_regex", url))
    return results


def classify_url(url: str) -> Optional[Dict[str, object]]:
    for repo, record_type, pattern in REPO_PATTERNS:
        match = re.search(pattern, url, re.IGNORECASE)
        if not match:
            continue
        token = clean_repository_token(match.group(1) if match.lastindex else match.group(0))
        if not token:
            continue
        return build_link_record(repo, record_type, token, "pdf_hyperlink", url)
    return None


def extract_crossref_relations(relations: Dict[str, object]) -> List[Dict[str, object]]:
    results: List[Dict[str, object]] = []
    for rel_type, entries in relations.items():
        rel_entries = entries if isinstance(entries, list) else [entries]
        for entry in rel_entries:
            if not isinstance(entry, dict):
                continue
            doi_or_url = entry.get("id") or entry.get("ID") or entry.get("URL")
            if not isinstance(doi_or_url, str) or not doi_or_url:
                continue
            url = doi_or_url if doi_or_url.startswith(("http://", "https://")) else f"https://doi.org/{doi_or_url}"
            results.append(
                build_link_record(
                    guess_repo_from_doi(doi_or_url),
                    str(rel_type),
                    doi_or_url,
                    "crossref_relation",
                    url,
                )
            )
    return results


def extract_supplemental_links(crossref_links: List[Dict[str, object]]) -> List[Dict[str, object]]:
    results: List[Dict[str, object]] = []
    seen = set()
    for link in crossref_links:
        if not isinstance(link, dict):
            continue
        url = link.get("URL")
        if not isinstance(url, str) or not url:
            continue
        intended = str(link.get("intended-application") or "")
        content_type = str(link.get("content-type") or "")
        lowered_url = url.lower()
        if not (
            "supplement" in lowered_url
            or "supinfo" in lowered_url
            or "supporting" in lowered_url
            or "suppinfo" in lowered_url
            or "supplementary" in lowered_url
            or "appendix" in lowered_url
            or "dataset" in lowered_url
            or "s1" in lowered_url
            or "supp" in content_type.lower()
            or "supp" in intended.lower()
        ):
            continue
        key = url.lower()
        if key in seen:
            continue
        seen.add(key)
        results.append(
            {
                "url": url,
                "label": intended or content_type or "supplemental",
                "source": "crossref_links",
                **classify_link(
                    url,
                    record_type="supplemental",
                    source="crossref_links",
                    label=intended or content_type or "supplemental",
                ),
            }
        )
    return results


def article_tokens_from_url(url: str) -> List[str]:
    parsed = unquote(urlparse(url).path)
    pieces = re.split(r"[^A-Za-z0-9]+", parsed.lower())
    return [piece for piece in pieces if len(piece) >= 4]


def extract_links_from_html_file(path: Path, base_url: str) -> List[Dict[str, object]]:
    try:
        content = path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return []
    results: List[Dict[str, object]] = []
    seen = set()
    article_tokens = article_tokens_from_url(base_url)
    for href, anchor_html in ANCHOR_TAG_PATTERN.findall(content):
        absolute = urljoin(base_url, html.unescape(href).strip())
        lowered = absolute.lower()
        if not absolute.startswith(("http://", "https://")):
            continue
        if any(token in lowered for token in HTML_SCRAPE_DENYLIST):
            continue
        if lowered in seen:
            continue
        seen.add(lowered)
        has_article_hint = any(token in lowered for token in article_tokens)
        has_allow_hint = any(token in lowered for token in HTML_SCRAPE_ALLOW_HINTS)
        if not (has_article_hint or has_allow_hint):
            continue
        classified = classify_link(absolute, source="html_scrape", label="landing_page_discovery")
        kind = classified.get("kind")
        category = classified.get("category")
        is_file_like = any(token in lowered for token in (".csv", ".tsv", ".xlsx", ".xls", ".zip", ".pdf", ".xml"))
        is_strong_supplement = any(token in lowered for token in ("moesm", "supplement", "supplementary", "source-data"))
        if kind not in {"supplemental_candidate", "repository_file", "publisher_pdf", "publisher_xml"}:
            continue
        if not (is_file_like or is_strong_supplement):
            continue
        if is_strong_supplement:
            kind = "supplemental_candidate"
            category = "supplemental"
        anchor_text = normalize_label_text(anchor_html)
        suggested_filename = filename_hint_from_url(absolute)
        results.append(
            {
                "url": absolute,
                "kind": kind,
                "category": category,
                "source": "html_scrape",
                "label": "landing_page_discovery",
                "context_url": base_url,
                "anchor_text": anchor_text,
                "suggested_filename": suggested_filename,
                "display_label": build_manual_pull_display_label(
                    repository=None,
                    category=category,
                    kind=kind,
                    source_url=absolute,
                    anchor_text=anchor_text,
                    suggested_filename=suggested_filename,
                ),
                "is_parseable_for_llm": classified.get("is_parseable_for_llm"),
            }
        )
    return results


def repository_name_from_url(url: str) -> Optional[str]:
    lowered = url.lower()
    if "dryad" in lowered or "datadryad.org" in lowered:
        return "Dryad"
    if "figshare.com" in lowered:
        return "Figshare"
    if "zenodo.org" in lowered:
        return "Zenodo"
    return None


def extract_links_from_repository_html_file(path: Path, base_url: str) -> List[Dict[str, object]]:
    repository = repository_name_from_url(base_url)
    if not repository:
        return []
    try:
        content = path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return []
    results: List[Dict[str, object]] = []
    seen = set()
    base_lower = base_url.lower()
    for href, anchor_html in ANCHOR_TAG_PATTERN.findall(content):
        absolute = urljoin(base_url, html.unescape(href).strip())
        absolute = clean_repository_token(absolute)
        if not absolute or not absolute.startswith(("http://", "https://")):
            continue
        lowered = absolute.lower()
        if lowered == base_lower or lowered in seen:
            continue
        if any(token in lowered for token in HTML_SCRAPE_DENYLIST):
            continue
        if any(token in lowered for token in REPOSITORY_HTML_DENYLIST):
            continue
        if repository_name_from_url(lowered) != repository:
            continue
        is_file_like = any(token in lowered for token in (".csv", ".tsv", ".xlsx", ".xls", ".zip", ".pdf", ".xml", ".json"))
        has_repo_file_hint = any(token in lowered for token in REPOSITORY_FILE_HINTS)
        has_download_hint = any(token in lowered for token in ("download", "file", "export"))
        if not (is_file_like or has_repo_file_hint or has_download_hint):
            continue
        seen.add(lowered)
        category = "data"
        kind = "repository_file" if (is_file_like or has_download_hint) else "repository_landing"
        anchor_text = normalize_label_text(anchor_html)
        suggested_filename = filename_hint_from_url(absolute)
        results.append(
            {
                "url": absolute,
                "kind": kind,
                "category": category,
                "source": "repository_html_scrape",
                "label": repository.lower(),
                "repository": repository,
                "context_url": base_url,
                "anchor_text": anchor_text,
                "suggested_filename": suggested_filename,
                "display_label": build_manual_pull_display_label(
                    repository=repository,
                    category=category,
                    kind=kind,
                    source_url=absolute,
                    anchor_text=anchor_text,
                    suggested_filename=suggested_filename,
                ),
                "is_parseable_for_llm": is_file_like and Path(urlparse(absolute).path).suffix.lower() in PARSEABLE_EXTENSIONS,
            }
        )
    return results


def dedupe_link_records(records: List[Dict[str, object]]) -> List[Dict[str, object]]:
    seen = set()
    deduped: List[Dict[str, object]] = []
    for record in records:
        key = str(record.get("accession") or record.get("url") or "").lower()
        if not key or key in seen:
            continue
        seen.add(key)
        deduped.append(record)
    return deduped


def summarize_link_counts(records: List[Dict[str, object]]) -> str:
    counts: Dict[str, int] = {}
    for record in records:
        repo = str(record.get("repository") or "Unknown")
        counts[repo] = counts.get(repo, 0) + 1
    parts = [f"{repo}x{count}" for repo, count in sorted(counts.items())]
    return ", ".join(parts) if parts else "none"


def make_http_session() -> requests.Session:
    session = requests.Session()
    session.headers.update(HTTP_HEADERS)
    return session


def build_publisher_links(crossref_links: List[Dict[str, object]], unpaywall_data: Optional[Dict[str, object]]) -> List[Dict[str, object]]:
    results: List[Dict[str, object]] = []
    seen = set()
    best_oa_url = (unpaywall_data or {}).get("best_oa_url")
    if isinstance(best_oa_url, str) and best_oa_url:
        seen.add(best_oa_url.lower())
        results.append(
            {
                "url": best_oa_url,
                "source": "unpaywall",
                "content_type": mimetypes.guess_type(best_oa_url)[0],
                **classify_link(best_oa_url, source="unpaywall", label="best_oa_url"),
            }
        )
    for link in crossref_links:
        if not isinstance(link, dict):
            continue
        url = link.get("URL")
        if not isinstance(url, str) or not url:
            continue
        content_type = str(link.get("content-type") or "")
        intended = str(link.get("intended-application") or "")
        key = url.lower()
        if key in seen:
            continue
        seen.add(key)
        results.append(
            {
                "url": url,
                "content_type": content_type or None,
                "source": "crossref_links",
                **classify_link(url, source="crossref_links", label=intended or None),
            }
        )
    return results


def infer_filename_from_url(url: str, content_type: Optional[str], default_stem: str) -> str:
    parsed = urlparse(url)
    name = Path(unquote(parsed.path)).name
    if name:
        name = re.sub(r"[^A-Za-z0-9._-]+", "_", name)
    if (content_type or "").startswith("text/html"):
        if not name:
            name = f"{default_stem}.html"
        elif not name.endswith(".html"):
            name = f"{name}.html"
        return name
    if not name or "." not in name:
        ext = mimetypes.guess_extension(content_type or "") or mimetypes.guess_extension(mimetypes.guess_type(url)[0] or "")
        if not ext:
            ext = ".html" if (content_type or "").startswith("text/html") else ".bin"
        name = f"{default_stem}{ext}"
    elif "." not in name and (content_type or "").startswith("text/html"):
        name = f"{name}.html"
    return name


def filename_hint_from_url(url: str) -> Optional[str]:
    parsed = urlparse(url)
    name = Path(unquote(parsed.path)).name
    if not name:
        return None
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", name)
    return name or None


def build_manual_pull_display_label(
    *,
    repository: Optional[str],
    category: Optional[str],
    kind: Optional[str],
    source_url: str,
    anchor_text: Optional[str] = None,
    suggested_filename: Optional[str] = None,
) -> str:
    if anchor_text:
        return anchor_text
    if suggested_filename:
        return suggested_filename
    tail = filename_hint_from_url(source_url)
    if tail and tail.lower() != "file_stream":
        return tail
    prefix_parts = [part for part in (repository, category, kind) if part]
    prefix = " / ".join(prefix_parts) if prefix_parts else "manual pull"
    return f"{prefix}: {source_url}"


def is_bot_challenge_file(path: Path) -> bool:
    try:
        content = path.read_text(encoding="utf-8", errors="ignore")[:12000]
    except Exception:
        return False
    return any(marker in content for marker in BOT_CHALLENGE_MARKERS)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def infer_artifact_type_from_category(category: str, path: Path) -> str:
    """Map a local staged file to the artifact type expected by downstream steps."""
    suffix = path.suffix.lower()
    if suffix in {".html", ".htm"}:
        return "landing_page"
    if category == "supplemental":
        return "supplemental_file"
    if category == "data":
        return "repository_file"
    if category == "publisher" and suffix == ".pdf":
        return "article_pdf"
    if category == "publisher" and suffix == ".xml":
        return "article_xml"
    return "generic_file"


def copy_staged_file(src: Path, dest_dir: Path) -> Path:
    """Copy one staged file into the output tree without clobbering existing files."""
    ensure_directory(dest_dir)
    dest_path = dest_dir / src.name
    suffix = 1
    while dest_path.exists():
        dest_path = dest_dir / f"{src.stem}_{suffix}{src.suffix}"
        suffix += 1
    shutil.copy2(src, dest_path)
    return dest_path


def load_staged_files(doc_slug: str, doc_dir: Path, staged_files_root: Path) -> List[Dict[str, object]]:
    """Import pre-downloaded files from input staging into the standard output layout."""
    staged_doc_root = staged_files_root / doc_slug
    if not staged_doc_root.exists():
        print(f"   [Files] No staged files found at {staged_doc_root}")
        return []

    files_root = doc_dir / "files"
    ensure_directory(files_root)
    imported: List[Dict[str, object]] = []
    staged_categories = ("data", "supplemental", "publisher")

    def _record_import(src: Path, category: str, relative_path: Path) -> None:
        dest_path = copy_staged_file(src, files_root / relative_path.parent)
        imported.append(
            {
                "kind": "staged_file",
                "artifact_type": infer_artifact_type_from_category(category, dest_path),
                "category": category,
                "source": "staged_files",
                "source_url": None,
                "final_url": None,
                "local_path": str(dest_path),
                "content_type": mimetypes.guess_type(dest_path.name)[0],
                "size_bytes": dest_path.stat().st_size,
                "sha256": sha256_file(dest_path),
                "repository": None,
                "accession": None,
                "is_parseable_for_llm": dest_path.suffix.lower() in PARSEABLE_EXTENSIONS,
                "staged_source_path": str(src),
            }
        )

    categorized_dirs = [name for name in staged_categories if (staged_doc_root / name).is_dir()]
    if categorized_dirs:
        for category in categorized_dirs:
            category_root = staged_doc_root / category
            for src in sorted(p for p in category_root.rglob("*") if p.is_file()):
                relative_path = Path(category) / src.relative_to(category_root)
                _record_import(src, category, relative_path)
    else:
        for src in sorted(p for p in staged_doc_root.rglob("*") if p.is_file()):
            relative_path = Path("data") / src.relative_to(staged_doc_root)
            _record_import(src, "data", relative_path)

    print(f"   [Files] Imported staged files: {len(imported)} from {staged_doc_root}")
    return imported


def should_download_link(record: Dict[str, object]) -> bool:
    repository = str(record.get("repository") or "")
    if repository in SKIP_REPOSITORIES:
        return False
    url = record.get("url")
    if not isinstance(url, str) or not url.startswith(("http://", "https://")):
        return False
    lowered = url.lower()
    if any(token in lowered for token in ("/sra/", "ncbi.nlm.nih.gov/sra", "geo/query/acc.cgi", "trace.ncbi.nlm.nih.gov")):
        return False
    kind = str(record.get("kind") or record.get("type") or "")
    if any(token in lowered for token in HTML_SCRAPE_DENYLIST):
        return False
    if any(host in lowered for host in ("github.com", "doi.org/10.1371", "zenodo.org", "figshare.com", "dryad", "datadryad.org", "osti.gov")):
        if any(token in lowered for token in (".csv", ".tsv", ".xlsx", ".xls", ".zip", ".pdf", ".xml", ".html", "/record/", "/dataset/", "/articles/", "/files/", "/download", "/downloads/")):
            return True
    if any(token in lowered for token in ("/pdf", "pdfdirect", "/full-xml/", ".xml", ".csv", ".tsv", ".xlsx", ".xls", ".zip")):
        return True
    if kind in {"publisher_pdf", "publisher_xml", "landing_page", "supplemental_candidate", "repository_file", "repository_landing"}:
        return True
    path = urlparse(url).path.lower()
    ext = Path(path).suffix.lower()
    if ext in ALLOWED_DOWNLOAD_EXTENSIONS:
        return True
    return False


def download_priority(record: Dict[str, object]) -> Tuple[int, str]:
    url = str(record.get("url") or "").lower()
    kind = str(record.get("kind") or "")
    if any(token in url for token in (".csv", ".tsv", ".xlsx", ".xls")):
        return (10, url)
    if kind == "supplemental_candidate" and any(token in url for token in (".pdf", ".zip")):
        return (20, url)
    if kind in {"repository_file", "repository_landing"}:
        return (30, url)
    if kind == "landing_page":
        return (40, url)
    if kind in {"publisher_pdf", "publisher_xml"}:
        return (50, url)
    return (60, url)


def classify_manual_pull_candidate(failure: Dict[str, object]) -> Optional[Dict[str, object]]:
    category = str(failure.get("category") or "")
    kind = str(failure.get("kind") or "")
    repository = str(failure.get("repository") or "")
    status_code = failure.get("status_code")
    error_text = str(failure.get("error") or "").lower()
    source_url = str(failure.get("source_url") or "")
    final_url = str(failure.get("final_url") or "") or source_url
    context_url = str(failure.get("context_url") or "") or None
    anchor_text = normalize_label_text(failure.get("anchor_text"))
    suggested_filename = str(failure.get("suggested_filename") or "") or filename_hint_from_url(final_url)

    blocked_markers = (
        "bot protection",
        "challenge",
        "forbidden",
        "access denied",
        "unauthorized",
        "captcha",
        "protected by",
        "blocked",
    )
    is_blocked_access = (
        any(marker in error_text for marker in blocked_markers)
        or status_code in {401, 403, 429}
    )

    manual_pull_reason: Optional[str] = None
    priority: Optional[str] = None
    target_subdir: Optional[str] = None

    if category == "supplemental" and kind == "supplemental_candidate":
        manual_pull_reason = "blocked supplemental artifact"
        priority = "high"
        target_subdir = "files/supplemental"
    elif category == "data" and repository in {"Dryad", "Figshare", "Zenodo", "OSF", "TreeGenes"}:
        if "archive blocked for data category" in error_text:
            manual_pull_reason = "repository archive intentionally skipped by ingest"
            priority = "medium"
            target_subdir = "files/data"
        elif is_blocked_access:
            manual_pull_reason = f"blocked repository artifact from {repository}"
            priority = "high" if kind == "repository_file" else "medium"
            target_subdir = "files/data"

    if not manual_pull_reason:
        return None

    return {
        "url": final_url,
        "manual_pull_url": final_url,
        "source_url": source_url,
        "final_url": final_url,
        "context_url": context_url,
        "kind": kind or None,
        "category": category or None,
        "repository": repository or None,
        "accession": failure.get("accession"),
        "source": failure.get("source"),
        "status_code": status_code,
        "error": failure.get("error"),
        "anchor_text": anchor_text,
        "suggested_filename": suggested_filename,
        "display_label": build_manual_pull_display_label(
            repository=repository or None,
            category=category or None,
            kind=kind or None,
            source_url=final_url,
            anchor_text=anchor_text,
            suggested_filename=suggested_filename,
        ),
        "manual_pull_required": True,
        "manual_pull_reason": manual_pull_reason,
        "manual_pull_priority": priority,
        "target_subdir": target_subdir,
    }


def dedupe_manual_pull_candidates(candidates: List[Dict[str, object]]) -> List[Dict[str, object]]:
    seen = set()
    deduped: List[Dict[str, object]] = []
    for item in candidates:
        key = (
            str(item.get("source_url") or "").lower(),
            str(item.get("final_url") or "").lower(),
            str(item.get("repository") or "").lower(),
        )
        if key in seen:
            continue
        seen.add(key)
        deduped.append(item)
    return deduped


def download_file_record(
    session: requests.Session,
    record: Dict[str, object],
    files_root: Path,
    default_prefix: str,
) -> Tuple[Optional[Dict[str, object]], Optional[Dict[str, object]]]:
    if not should_download_link(record):
        return None, None
    url = str(record["url"])
    category = str(record.get("category") or "misc")
    dest_dir = files_root / category
    ensure_directory(dest_dir)
    request_headers = {"Referer": url}
    try:
        resp = session.get(url, timeout=20, stream=True, allow_redirects=True, headers=request_headers)
        resp.raise_for_status()
    except Exception as exc:
        status_code = getattr(getattr(exc, "response", None), "status_code", None)
        final_url = getattr(getattr(exc, "response", None), "url", None)
        print(f"   [Files] Download failed: {url} ({exc})")
        failure = {
            "kind": record.get("kind") or record.get("type"),
            "category": category,
            "source": record.get("source"),
            "source_url": url,
            "final_url": final_url,
            "context_url": record.get("context_url"),
            "repository": record.get("repository"),
            "accession": record.get("accession"),
            "anchor_text": record.get("anchor_text"),
            "suggested_filename": record.get("suggested_filename"),
            "display_label": record.get("display_label"),
            "status_code": status_code,
            "error": str(exc),
        }
        manual_pull = classify_manual_pull_candidate(failure)
        failure["manual_pull_required"] = bool(manual_pull)
        if manual_pull:
            failure["manual_pull_reason"] = manual_pull["manual_pull_reason"]
            failure["manual_pull_priority"] = manual_pull["manual_pull_priority"]
            failure["target_subdir"] = manual_pull["target_subdir"]
        return None, failure
    content_type = str(resp.headers.get("content-type") or "").split(";")[0].strip().lower() or None
    content_length = resp.headers.get("content-length")
    if content_length and content_length.isdigit() and int(content_length) > MAX_DOWNLOAD_BYTES:
        failure = {
            "kind": record.get("kind") or record.get("type"),
            "category": category,
            "source": record.get("source"),
            "source_url": url,
            "final_url": resp.url,
            "context_url": record.get("context_url"),
            "repository": record.get("repository"),
            "accession": record.get("accession"),
            "anchor_text": record.get("anchor_text"),
            "suggested_filename": record.get("suggested_filename"),
            "display_label": record.get("display_label"),
            "status_code": resp.status_code,
            "error": f"content-length exceeds limit: {content_length}",
        }
        manual_pull = classify_manual_pull_candidate(failure)
        failure["manual_pull_required"] = bool(manual_pull)
        if manual_pull:
            failure["manual_pull_reason"] = manual_pull["manual_pull_reason"]
            failure["manual_pull_priority"] = manual_pull["manual_pull_priority"]
            failure["target_subdir"] = manual_pull["target_subdir"]
        return None, failure
    parsed_path = urlparse(resp.url).path.lower()
    ext = Path(parsed_path).suffix.lower()
    if ext not in ALLOWED_DOWNLOAD_EXTENSIONS and (content_type not in ALLOWED_DOWNLOAD_CONTENT_TYPES):
        print(f"   [Files] Skipped non-document link: {url} ({content_type or 'unknown'})")
        failure = {
            "kind": record.get("kind") or record.get("type"),
            "category": category,
            "source": record.get("source"),
            "source_url": url,
            "final_url": resp.url,
            "context_url": record.get("context_url"),
            "repository": record.get("repository"),
            "accession": record.get("accession"),
            "anchor_text": record.get("anchor_text"),
            "suggested_filename": record.get("suggested_filename"),
            "display_label": record.get("display_label"),
            "status_code": resp.status_code,
            "error": f"unsupported content type: {content_type or 'unknown'}",
        }
        manual_pull = classify_manual_pull_candidate(failure)
        failure["manual_pull_required"] = bool(manual_pull)
        if manual_pull:
            failure["manual_pull_reason"] = manual_pull["manual_pull_reason"]
            failure["manual_pull_priority"] = manual_pull["manual_pull_priority"]
            failure["target_subdir"] = manual_pull["target_subdir"]
        return None, failure
    if content_type in {"application/zip", "application/x-zip-compressed"} and category == "data":
        print(f"   [Files] Skipped archive in data category: {url}")
        failure = {
            "kind": record.get("kind") or record.get("type"),
            "category": category,
            "source": record.get("source"),
            "source_url": url,
            "final_url": resp.url,
            "context_url": record.get("context_url"),
            "repository": record.get("repository"),
            "accession": record.get("accession"),
            "anchor_text": record.get("anchor_text"),
            "suggested_filename": record.get("suggested_filename"),
            "display_label": record.get("display_label"),
            "status_code": resp.status_code,
            "error": "archive blocked for data category",
        }
        manual_pull = classify_manual_pull_candidate(failure)
        failure["manual_pull_required"] = bool(manual_pull)
        if manual_pull:
            failure["manual_pull_reason"] = manual_pull["manual_pull_reason"]
            failure["manual_pull_priority"] = manual_pull["manual_pull_priority"]
            failure["target_subdir"] = manual_pull["target_subdir"]
        return None, failure
    file_name = infer_filename_from_url(resp.url, content_type, default_prefix)
    dest_path = dest_dir / file_name
    suffix = 1
    while dest_path.exists():
        stem = dest_path.stem
        extension = dest_path.suffix
        dest_path = dest_dir / f"{stem}_{suffix}{extension}"
        suffix += 1
    with open(dest_path, "wb") as fh:
        for chunk in resp.iter_content(chunk_size=8192):
            if chunk:
                fh.write(chunk)
                if fh.tell() > MAX_DOWNLOAD_BYTES:
                    fh.close()
                    try:
                        dest_path.unlink()
                    except Exception:
                        pass
                    failure = {
                        "kind": record.get("kind") or record.get("type"),
                        "category": category,
                        "source": record.get("source"),
                        "source_url": url,
                        "final_url": resp.url,
                        "context_url": record.get("context_url"),
                        "repository": record.get("repository"),
                        "accession": record.get("accession"),
                        "anchor_text": record.get("anchor_text"),
                        "suggested_filename": record.get("suggested_filename"),
                        "display_label": record.get("display_label"),
                        "status_code": resp.status_code,
                        "error": f"download exceeds limit: {MAX_DOWNLOAD_BYTES}",
                    }
                    manual_pull = classify_manual_pull_candidate(failure)
                    failure["manual_pull_required"] = bool(manual_pull)
                    if manual_pull:
                        failure["manual_pull_reason"] = manual_pull["manual_pull_reason"]
                        failure["manual_pull_priority"] = manual_pull["manual_pull_priority"]
                        failure["target_subdir"] = manual_pull["target_subdir"]
                    return None, failure
    if content_type == "text/html" and is_bot_challenge_file(dest_path):
        try:
            dest_path.unlink()
        except Exception:
            pass
        failure = {
            "kind": record.get("kind") or record.get("type"),
            "category": category,
            "source": record.get("source"),
            "source_url": url,
            "final_url": resp.url,
            "context_url": record.get("context_url"),
            "repository": record.get("repository"),
            "accession": record.get("accession"),
            "anchor_text": record.get("anchor_text"),
            "suggested_filename": record.get("suggested_filename"),
            "display_label": record.get("display_label"),
            "status_code": resp.status_code,
            "error": "bot protection challenge page",
        }
        manual_pull = classify_manual_pull_candidate(failure)
        failure["manual_pull_required"] = bool(manual_pull)
        if manual_pull:
            failure["manual_pull_reason"] = manual_pull["manual_pull_reason"]
            failure["manual_pull_priority"] = manual_pull["manual_pull_priority"]
            failure["target_subdir"] = manual_pull["target_subdir"]
        print(f"   [Files] Blocked by bot challenge: {url}")
        return None, failure
    artifact_type = "generic_file"
    if content_type == "text/html":
        artifact_type = "landing_page"
    elif category == "supplemental":
        artifact_type = "supplemental_file"
    elif category == "data":
        artifact_type = "repository_file"
    elif str(record.get("kind")) == "publisher_pdf":
        artifact_type = "article_pdf"
    elif str(record.get("kind")) == "publisher_xml":
        artifact_type = "article_xml"
    success = {
        "kind": record.get("kind") or record.get("type"),
        "artifact_type": artifact_type,
        "category": category,
        "source": record.get("source"),
        "source_url": url,
        "final_url": resp.url,
        "local_path": str(dest_path),
        "content_type": content_type,
        "size_bytes": dest_path.stat().st_size,
        "sha256": sha256_file(dest_path),
        "repository": record.get("repository"),
        "accession": record.get("accession"),
        "is_parseable_for_llm": Path(dest_path).suffix.lower() in PARSEABLE_EXTENSIONS,
    }
    return success, None


def dedupe_downloaded_files(downloaded: List[Dict[str, object]]) -> List[Dict[str, object]]:
    seen = set()
    deduped: List[Dict[str, object]] = []
    for item in downloaded:
        key = (
            str(item.get("final_url") or "").lower(),
            str(item.get("sha256") or ""),
            int(item.get("size_bytes") or 0),
        )
        if key in seen:
            local_path = item.get("local_path")
            if isinstance(local_path, str):
                try:
                    Path(local_path).unlink()
                except Exception:
                    pass
            continue
        seen.add(key)
        deduped.append(item)
    return deduped


def download_related_files(
    doc_slug: str,
    doc_dir: Path,
    discovered_links: List[Dict[str, object]],
) -> Tuple[List[Dict[str, object]], List[Dict[str, object]]]:
    files_root = doc_dir / "files"
    ensure_directory(files_root)
    session = make_http_session()
    download_queue: List[Dict[str, object]] = [dict(item) for item in discovered_links]
    download_queue.sort(key=download_priority)
    downloaded: List[Dict[str, object]] = []
    failed: List[Dict[str, object]] = []
    seen_urls = set()
    for idx, item in enumerate(download_queue, start=1):
        url = item.get("url")
        if not isinstance(url, str) or url.lower() in seen_urls:
            continue
        seen_urls.add(url.lower())
        manifest, failure = download_file_record(session, item, files_root, f"{doc_slug}_{idx}")
        if manifest:
            downloaded.append(manifest)
        if failure:
            failed.append(failure)
    discovered_from_html: List[Dict[str, object]] = []
    discovered_from_repository_html: List[Dict[str, object]] = []
    for item in list(downloaded):
        if item.get("content_type") == "text/html":
            local_path = item.get("local_path")
            final_url = item.get("final_url") or item.get("source_url")
            if isinstance(local_path, str) and isinstance(final_url, str):
                discovered_from_html.extend(extract_links_from_html_file(Path(local_path), final_url))
                discovered_from_repository_html.extend(extract_links_from_repository_html_file(Path(local_path), final_url))
    discovered_from_html = dedupe_link_records(discovered_from_html)
    discovered_from_html.sort(key=download_priority)
    for idx, item in enumerate(discovered_from_html, start=len(download_queue) + 1):
        url = item.get("url")
        if not isinstance(url, str) or url.lower() in seen_urls:
            continue
        seen_urls.add(url.lower())
        manifest, failure = download_file_record(session, item, files_root, f"{doc_slug}_{idx}")
        if manifest:
            downloaded.append(manifest)
        if failure:
            failed.append(failure)
    discovered_from_repository_html = dedupe_link_records(discovered_from_repository_html)
    discovered_from_repository_html.sort(key=download_priority)
    for idx, item in enumerate(discovered_from_repository_html, start=len(download_queue) + len(discovered_from_html) + 1):
        url = item.get("url")
        if not isinstance(url, str) or url.lower() in seen_urls:
            continue
        seen_urls.add(url.lower())
        manifest, failure = download_file_record(session, item, files_root, f"{doc_slug}_{idx}")
        if manifest:
            downloaded.append(manifest)
        if failure:
            failed.append(failure)
    session.close()
    return dedupe_downloaded_files(downloaded), failed


# ---------------------------------------------------------------------------
# Stage 1: Parse document → section_text_markdown / section_text_plain + metadata + token stats
# ---------------------------------------------------------------------------

def parse_document(
    path: Path,
    doc_dir: Path,
    *,
    use_staged_files: bool = False,
    staged_files_root: Optional[Path] = None,
) -> Dict[str, object]:
    """Parse a document into metadata, normalized section text, and statistics.

    v3 changes:
    - PDFs go through read_pdf_layout_markdown() first (pymupdf4llm with fallback)
    - sections split via extract_sections_from_markdown() when layout succeeds
    - section_text_markdown holds markdown when reliable / usable
    - section_text_plain holds plain text for regex / NER / fallback consumers
    - extraction_method and text_format keys added to output
    - All other behaviour (CrossRef, Unpaywall, tables, links, downloads) unchanged
    """
    is_pdf = path.suffix.lower().lstrip(".") == "pdf"

    # --- Text extraction ---
    if is_pdf:
        full_text, first_page_text, page_count, extraction_method = read_pdf_layout_markdown(path)
    else:
        full_text, first_page_text, page_count = read_document_text(path)
        extraction_method = "text_native"

    # --- Section segmentation ---
    section_text_markdown: Dict[str, str] = {}
    section_quality: Dict[str, object] = {}
    if extraction_method == "layout":
        sections = extract_sections_from_markdown(full_text)
        _section_names = [k for k in sections if k != "FullText"]
        section_text_markdown = map_sections_to_markdown(_section_names, full_text)
        mapped = [k for k in section_text_markdown if k != "FullText"]
        mapped_section_ratio = (len(mapped) / len(_section_names)) if _section_names else 0.0
        _ft = sections.get("FullText", "")
        _ft_tokens = token_count(strip_markdown(_ft))
        mapped_token_total = sum(
            token_count(strip_markdown(section_text_markdown[name]))
            for name in mapped
            if name in section_text_markdown
        )
        mapped_token_coverage = (mapped_token_total / _ft_tokens) if _ft_tokens > 0 else 0.0
        section_quality = {
            "section_count": len(_section_names),
            "mapped_section_count": len(mapped),
            "mapped_section_ratio": round(mapped_section_ratio, 3),
            "mapped_token_coverage": round(mapped_token_coverage, 3),
            "markdown_fulltext_tokens": _ft_tokens,
        }
        print(f"   [Ingest] markdown_text mapped {len(mapped)}/{len(_section_names)} sections: {mapped}")

        layout_reliable = (
            mapped_section_ratio >= 0.60
            or (mapped_section_ratio >= 0.50 and mapped_token_coverage >= 0.50)
        )

        if layout_reliable:
            text_format = "markdown" if re.search(r"^#{1,3}\s+", _ft, re.MULTILINE) else "plain"
        else:
            print(
                "   [Ingest] Layout section mapping below threshold "
                f"(ratio={mapped_section_ratio:.0%}, coverage={mapped_token_coverage:.0%})"
            )
            _fitz_full, _, _ = read_pdf_text(path)
            fitz_sections = extract_sections(_fitz_full)
            fitz_full_tokens = token_count(_fitz_full)
            section_quality["fitz_fulltext_tokens"] = fitz_full_tokens

            if fitz_full_tokens < 24000:
                print(
                    f"   [Ingest] Using plain FullText fallback ({fitz_full_tokens} tokens < 24000)"
                )
                sections = {"FullText": _fitz_full}
                section_text_markdown = {"FullText": full_text}
                extraction_method = "layout_fulltext_fallback"
            else:
                print(
                    f"   [Ingest] Using plain v2-style sections for downstream selection "
                    f"({fitz_full_tokens} tokens >= 24000)"
                )
                sections = fitz_sections
                section_text_markdown = {}
                extraction_method = "layout_plain_sections_fallback"
            text_format = "plain"
    else:
        sections = extract_sections(full_text)
        text_format = "plain"
        section_quality = {
            "section_count": len([k for k in sections if k != "FullText"]),
            "mapped_section_count": 0,
            "mapped_section_ratio": 0.0,
            "mapped_token_coverage": 0.0,
        }

    # --- Plain-text mirror (for NER and token counting) ---
    if text_format == "markdown":
        sections_plain = {k: strip_markdown(v) for k, v in sections.items()}
    else:
        sections_plain = dict(sections)

    # --- PDF-only extras ---
    tables: List[List[List[str]]] = []
    figures: List[Dict[str, Optional[str]]] = []
    pdf_hyperlinks: List[str] = []
    if is_pdf:
        tables = extract_pdf_tables(path)
        if extraction_method.startswith("layout"):
            figures = extract_pdf_figures_from_layout(path)
        else:
            figures = extract_pdf_figures(path)
        pdf_hyperlinks = extract_pdf_links(path)

    # --- Bibliographic metadata ---
    # Use plain text for DOI/URL regex so markdown syntax doesn't interfere
    plain_full = sections_plain.get("FullText") or strip_markdown(full_text)
    doi = extract_doi(plain_full)
    crossref_title = None
    crossref_authors: List[str] = []
    crossref_author_details: List[Dict] = []
    crossref_extras: Dict[str, object] = {}
    unpaywall_data: Optional[Dict[str, object]] = None
    if doi:
        print(f"   [Meta] DOI detected: {doi} – fetching CrossRef metadata...")
        meta = fetch_crossref_metadata(doi)
        crossref_title = meta.get("Title") or None
        crossref_authors = meta.get("Authors") or []
        crossref_author_details = meta.get("AuthorDetails") or []
        crossref_extras = meta.get("Extras") or {}
        print(f"   [Meta] DOI detected: {doi} – fetching Unpaywall metadata...")
        unpaywall_data = fetch_unpaywall(doi)
    else:
        print("   [Meta] DOI not detected in text")

    title_guess = guess_title(first_page_text)
    title = crossref_title or title_guess
    links = extract_urls(plain_full)

    # --- Repository / file discovery (unchanged) ---
    publisher_links = build_publisher_links(crossref_extras.get("crossref_links") or [], unpaywall_data)
    data_links: List[Dict[str, object]] = []
    for url in pdf_hyperlinks:
        classified = classify_url(url)
        if classified:
            data_links.append(classified)
    data_links.extend(extract_repository_accessions(plain_full))
    data_links.extend(extract_crossref_relations(crossref_extras.get("relations") or {}))
    data_links = dedupe_link_records(data_links)
    repository_file_links = [] if use_staged_files else resolve_repository_files(data_links)
    supplemental_links = extract_supplemental_links(crossref_extras.get("crossref_links") or [])
    discovered_links = dedupe_link_records([
        *publisher_links,
        *supplemental_links,
        *data_links,
        *repository_file_links,
    ])
    if use_staged_files:
        staged_root = staged_files_root or (path.parent / "files")
        downloaded_files = load_staged_files(slugify(path.stem), doc_dir, staged_root)
        download_attempts = []
        manual_pull_candidates = []
    else:
        downloaded_files, download_attempts = download_related_files(
            slugify(path.stem), doc_dir, discovered_links
        )
        manual_pull_candidates = dedupe_manual_pull_candidates(
            [
                candidate
                for attempt in download_attempts
                for candidate in [classify_manual_pull_candidate(attempt)]
                if candidate
            ]
        )
        html_discovered_supplementals = [
            {
                "url": item.get("source_url"),
                "label": item.get("artifact_type"),
                "source": "downloaded_html_scrape",
                "local_path": item.get("local_path"),
                "kind": "supplemental_candidate",
                "category": "supplemental",
                "is_parseable_for_llm": item.get("is_parseable_for_llm"),
            }
            for item in downloaded_files
            if item.get("source") == "html_scrape" and item.get("category") == "supplemental"
        ]
        if html_discovered_supplementals:
            existing = {str(item.get("url")).lower() for item in supplemental_links}
            for item in html_discovered_supplementals:
                key = str(item.get("url")).lower()
                if key not in existing:
                    supplemental_links.append(item)
                    existing.add(key)
                    discovered_links.append(item)
        discovered_links = dedupe_link_records(discovered_links)

    # --- Token stats from plain text (no markdown syntax tokens) ---
    section_token_counts = {name: token_count(text) for name, text in sections_plain.items()}
    detected_sections = [k for k in sections.keys() if k != "FullText"]
    if detected_sections:
        total_tokens = sum(v for k, v in section_token_counts.items() if k != "FullText")
    else:
        total_tokens = section_token_counts.get("FullText", 0)

    summary = {
        "discovered_link_count": len(discovered_links),
        "downloaded_file_count": len(downloaded_files),
        "blocked_file_count": len(download_attempts),
        "manual_pull_required": bool(manual_pull_candidates),
        "manual_pull_required_count": len(manual_pull_candidates),
        "landing_page_count": sum(1 for item in downloaded_files if item.get("artifact_type") == "landing_page"),
        "supplemental_file_count": sum(1 for item in downloaded_files if item.get("artifact_type") == "supplemental_file"),
        "repository_file_count": sum(1 for item in downloaded_files if item.get("artifact_type") == "repository_file"),
        "article_file_count": sum(1 for item in downloaded_files if item.get("artifact_type") in {"article_pdf", "article_xml"}),
    }
    print(f"   [Meta] Extraction method: {extraction_method} | text_format: {text_format}")
    print(f"   [Meta] Sections detected: {detected_sections}")
    print(f"   [Meta] Approx total tokens (plain): {total_tokens}")
    files = {
        "mode": "staged_files" if use_staged_files else "live_download",
        "staged_files_root": str((staged_files_root or (path.parent / "files")).resolve()) if use_staged_files else None,
        "unpaywall": unpaywall_data,
        "discovered_links": discovered_links,
        "publisher_links": publisher_links,
        "data_links": data_links,
        "supplemental_links": supplemental_links,
        "crossref_links": crossref_extras.get("crossref_links") or [],
        "downloaded_files": downloaded_files,
        "download_attempts": download_attempts,
        "manual_pull_candidates": manual_pull_candidates,
        "summary": summary,
    }
    oa_status = (unpaywall_data or {}).get("oa_status")
    best_oa_url = (unpaywall_data or {}).get("best_oa_url")
    print(f"   [Files] Unpaywall: {oa_status or 'unavailable'} | best_oa_url: {best_oa_url or 'none'}")
    print(f"   [Files] Publisher links: {len(publisher_links)}")
    print(f"   [Files] Data links found: {len(data_links)} ({summarize_link_counts(data_links)})")
    print(f"   [Files] Supplemental links: {len(supplemental_links)}")
    if use_staged_files:
        print("   [Files] File acquisition mode: staged files only (live downloads disabled)")
    print(f"   [Files] Downloaded files: {len(downloaded_files)}")
    print(f"   [Files] Failed downloads: {len(download_attempts)}")
    print(f"   [Files] Manual pull candidates: {len(manual_pull_candidates)}")
    print(
        "   [Files] Landing pages: "
        f"{summary['landing_page_count']} | supplemental files: {summary['supplemental_file_count']} | "
        f"repository files: {summary['repository_file_count']} | article files: {summary['article_file_count']}"
    )

    return {
        "document_id": slugify(path.stem),
        "source_path": str(path),
        "parser_version": "v4.0-layout-markdown",
        "extracted_at": dt.datetime.utcnow().isoformat() + "Z",
        # --- v3 new fields ---
        "extraction_method": extraction_method,
        "text_format": text_format,               # "markdown" | "plain"
        # ---------------------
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
            "crossref_extras": crossref_extras,
        },
        "section_text_markdown": section_text_markdown,
        "section_text_plain": sections_plain,
        "statistics": {
            "total_tokens": total_tokens,
            "section_token_counts": section_token_counts,
            "section_quality": section_quality,
        },
        "tables": tables,
        "figures": figures,
        "files": files,
    }


def save_ingest(parsed_doc: Dict[str, object], out_path: Path) -> None:
    ensure_directory(out_path.parent)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(parsed_doc, f, indent=2, ensure_ascii=False)


# ---------------------------------------------------------------------------
# CLI glue (unchanged from v2)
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
        description="ingest_v3.py — PDF/DOCX/TXT parsing into structured JSON (no LLM)"
    )
    parser.add_argument("--input", required=True, help="PDF/DOCX/TXT file or directory to parse")
    parser.add_argument("--output-dir", default="outputs", help="Directory to write outputs (default: outputs/)")
    parser.add_argument("--run-name", default=None, help="Optional name to group outputs (defaults to document slug)")
    parser.add_argument(
        "--use-staged-files",
        action="store_true",
        help="Load pre-downloaded files from <input>/files/<document-slug>/ and skip live file downloads.",
    )
    parser.add_argument(
        "--staged-files-root",
        default=None,
        help="Override the staged files root (default: sibling 'files' directory next to the input PDFs).",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    output_root = Path(args.output_dir)
    ensure_directory(output_root)
    input_path = Path(args.input)
    staged_files_root = Path(args.staged_files_root) if args.staged_files_root else None

    files = list_input_files(input_path)
    if not files:
        raise SystemExit(f"No supported files found at {input_path}")

    for file_path in files:
        print(f"📄 Processing {file_path}")
        doc_slug = slugify(file_path.stem)
        run_name = args.run_name or doc_slug
        doc_dir = output_root / run_name
        ensure_directory(doc_dir)
        parsed_doc = parse_document(
            file_path,
            doc_dir,
            use_staged_files=args.use_staged_files,
            staged_files_root=staged_files_root,
        )
        doc_slug = parsed_doc["document_id"]
        ingest_path = doc_dir / f"{doc_slug}_ingest.json"
        save_ingest(parsed_doc, ingest_path)
        print(f"✅ Ingest JSON saved: {ingest_path}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
