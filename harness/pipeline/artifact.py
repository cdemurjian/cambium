from __future__ import annotations

import argparse
import bz2
import csv
import gzip
import hashlib
import html
import json
import mimetypes
import os
import re
import shutil
import tarfile
import time
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse, unquote
from xml.etree import ElementTree as ET

import fitz  # type: ignore
import requests  # type: ignore
from requests.adapters import HTTPAdapter  # type: ignore

try:
    from urllib3.util.retry import Retry  # type: ignore
except Exception:  # pragma: no cover - urllib3 always ships with requests
    Retry = None  # type: ignore

try:
    from .config import (
        ALLOWED_DOWNLOAD_CONTENT_TYPES,
        ALLOWED_DOWNLOAD_EXTENSIONS,
        ANCHOR_TAG_PATTERN,
        BOT_CHALLENGE_MARKERS,
        DEFAULT_HOST_MIN_INTERVAL,
        DOCUMENT_EXTENSIONS,
        DOCX_EXTENSIONS,
        HREF_PATTERN,
        HTML_EXTENSIONS,
        HTML_SCRAPE_ALLOW_HINTS,
        HTML_SCRAPE_DENYLIST,
        HTTP_HEADERS,
        HTTP_RETRY_BACKOFF_FACTOR,
        HTTP_RETRY_STATUS_FORCELIST,
        HTTP_RETRY_TOTAL,
        MAX_ARCHIVE_DEPTH,
        MAX_ARCHIVE_MEMBERS,
        MAX_ARCHIVE_NODES,
        MAX_ARCHIVE_UNCOMPRESSED_BYTES,
        MAX_DOWNLOAD_BYTES,
        MAX_HTML_LINKS,
        MAX_HTML_TEXT_CHARS,
        MAX_PDF_PAGES,
        MAX_SUMMARIZE_BYTES,
        MAX_PREVIEW_ROWS,
        MAX_SCAN_ROWS,
        NON_DATA_ZENODO_TYPES,
        NS_MAIN,
        NS_ODS,
        NS_REL,
        PARSEABLE_EXTENSIONS,
        PER_HOST_MIN_INTERVAL,
        REPO_PATTERNS,
        REPOSITORY_FILE_HINTS,
        REPOSITORY_HOST_HINTS,
        REPOSITORY_HTML_DENYLIST,
        DRYAD_CLIENT_ID,
        DRYAD_CLIENT_SECRET,
        DRYAD_TOKEN,
        ELSEVIER_API_KEY,
        GITHUB_DATA_REPO_ALLOWLIST,
        SKIP_REPOSITORIES,
        SPRINGER_OA_KEY,
        TABLE_EXTENSIONS,
        UNPAYWALL_EMAIL,
        WILEY_TDM_TOKEN,
    )
    from .helpers import (
        archive_kind_from_name,
        clean_repository_token,
        ensure_directory,
        extract_urls_from_nested_json,
        host_throttle_delay,
        load_json,
        normalize_doi,
        normalize_label_text,
        sniff_magic_bytes,
        write_json,
    )
except ImportError:
    from config import (
        ALLOWED_DOWNLOAD_CONTENT_TYPES,
        ALLOWED_DOWNLOAD_EXTENSIONS,
        ANCHOR_TAG_PATTERN,
        BOT_CHALLENGE_MARKERS,
        DEFAULT_HOST_MIN_INTERVAL,
        DOCUMENT_EXTENSIONS,
        DOCX_EXTENSIONS,
        HREF_PATTERN,
        HTML_EXTENSIONS,
        HTML_SCRAPE_ALLOW_HINTS,
        HTML_SCRAPE_DENYLIST,
        HTTP_HEADERS,
        HTTP_RETRY_BACKOFF_FACTOR,
        HTTP_RETRY_STATUS_FORCELIST,
        HTTP_RETRY_TOTAL,
        MAX_ARCHIVE_DEPTH,
        MAX_ARCHIVE_MEMBERS,
        MAX_ARCHIVE_NODES,
        MAX_ARCHIVE_UNCOMPRESSED_BYTES,
        MAX_DOWNLOAD_BYTES,
        MAX_HTML_LINKS,
        MAX_HTML_TEXT_CHARS,
        MAX_PDF_PAGES,
        MAX_SUMMARIZE_BYTES,
        MAX_PREVIEW_ROWS,
        MAX_SCAN_ROWS,
        NON_DATA_ZENODO_TYPES,
        NS_MAIN,
        NS_ODS,
        NS_REL,
        PARSEABLE_EXTENSIONS,
        PER_HOST_MIN_INTERVAL,
        REPO_PATTERNS,
        REPOSITORY_FILE_HINTS,
        REPOSITORY_HOST_HINTS,
        REPOSITORY_HTML_DENYLIST,
        DRYAD_CLIENT_ID,
        DRYAD_CLIENT_SECRET,
        DRYAD_TOKEN,
        ELSEVIER_API_KEY,
        GITHUB_DATA_REPO_ALLOWLIST,
        SKIP_REPOSITORIES,
        SPRINGER_OA_KEY,
        TABLE_EXTENSIONS,
        UNPAYWALL_EMAIL,
        WILEY_TDM_TOKEN,
    )
    from helpers import (
        archive_kind_from_name,
        clean_repository_token,
        ensure_directory,
        extract_urls_from_nested_json,
        host_throttle_delay,
        load_json,
        normalize_doi,
        normalize_label_text,
        sniff_magic_bytes,
        write_json,
    )

# File-evidence summarization

def normalize_header(value: object) -> str:
    text = str(value or "").strip()
    text = re.sub(r"\s+", " ", text)
    return text

def slug_token(value: object) -> str:
    text = normalize_header(value).lower()
    return re.sub(r"[^a-z0-9]+", "_", text).strip("_")

# Patterns for known per-record identifiers in plant-genomics studies. Add
# new patterns as new corpora surface them — keep lean.
_ACCESSION_PATTERNS = [
    re.compile(r"^BESC-\d+$", re.IGNORECASE),
    re.compile(r"^GW-\d+$", re.IGNORECASE),
    re.compile(r"^YALE-\d+(-\d+)?$", re.IGNORECASE),
    re.compile(r"^[A-Z]{2,4}\d+(_DNA\d+)?$", re.IGNORECASE),
    re.compile(r"^chr[\dXY]+_\d+$", re.IGNORECASE),
    re.compile(r"^\d+$"),  # numeric IDs
    re.compile(r"^Potri\.[\d]+G[\d]+$"),  # Populus gene IDs
]


def _looks_like_data_row(first_cell: object) -> bool:
    """True if the first column value looks like a per-record identifier
    rather than a footnote / title / summary text row."""
    if first_cell is None:
        return True  # null first cells are valid (full-row data)
    cell = str(first_cell).strip()
    if not cell:
        return True
    if any(p.match(cell) for p in _ACCESSION_PATTERNS):
        return True
    try:
        float(cell)
        return True
    except (TypeError, ValueError):
        pass
    if len(cell) > 30 and " " in cell:
        return False
    return True


def _strip_footer_rows(rows: list[list[str]]) -> list[list[str]]:
    """Remove trailing rows whose first column looks like footnote prose."""
    out = list(rows or [])
    while out and not _looks_like_data_row(out[-1][0] if out[-1] else None):
        out.pop()
    return out


def looks_numeric(value: object) -> bool:
    text = str(value or "").strip()
    if not text:
        return False
    return bool(re.fullmatch(r"[-+]?\d+(?:\.\d+)?", text))

def row_nonempty_count(row: List[str]) -> int:
    return sum(1 for cell in row if normalize_header(cell))

def row_long_text_count(row: List[str]) -> int:
    return sum(1 for cell in row if len(normalize_header(cell)) >= 40)

def row_numeric_count(row: List[str]) -> int:
    return sum(1 for cell in row if looks_numeric(cell))

def header_label_score(cell: str) -> int:
    text = normalize_header(cell)
    if not text:
        return 0
    token = slug_token(text)
    score = 0
    if 1 <= len(text) <= 40:
        score += 2
    if len(text.split()) <= 6:
        score += 2
    if not looks_numeric(text):
        score += 1
    if token and any(key in token for key in ("id", "sample", "trait", "site", "block", "plot", "geno", "genotype", "tree", "plant", "lat", "lon", "height", "dbh", "chromosome", "position", "p_value", "beta")):
        score += 3
    if len(text) >= 70:
        score -= 4
    return score

def choose_header_row(rows: List[List[str]]) -> int:
    """Choose the most plausible header row among the first scanned rows."""
    best_idx = 0
    best_score = -10**9
    for idx, row in enumerate(rows[:MAX_SCAN_ROWS]):
        nonempty = row_nonempty_count(row)
        if nonempty == 0:
            continue
        score = 0
        score += nonempty * 3
        score -= row_long_text_count(row) * 3
        score -= row_numeric_count(row) * 2
        score += sum(header_label_score(cell) for cell in row if normalize_header(cell))
        if idx + 1 < len(rows):
            next_row = rows[idx + 1]
            if row_nonempty_count(next_row) >= max(nonempty - 1, 1):
                score += 4
        if score > best_score:
            best_score = score
            best_idx = idx
    return best_idx

def row_to_record(headers: List[str], row: List[str]) -> Dict[str, str]:
    record: Dict[str, str] = {}
    for i in range(max(len(headers), len(row))):
        key = headers[i] if i < len(headers) and headers[i] else f"column_{i+1}"
        value = row[i] if i < len(row) else ""
        record[key] = value
    return record

def classify_headers(headers: List[str], preview_rows: Optional[List[Dict[str, str]]] = None) -> Dict[str, List[str]]:
    preview_rows = preview_rows or []
    id_columns: List[str] = []
    grouping_columns: List[str] = []
    trait_columns: List[str] = []
    ignored_columns: List[str] = []
    marker_columns: List[str] = []
    id_tokens = ("sample", "tree", "plant", "clone", "genotype", "id", "accession", "ramet", "name", "geno")
    grouping_tokens = ("block", "plot", "rep", "replicate", "row", "col", "column", "population", "family", "site", "treatment", "river", "location")
    ignore_tokens = ("note", "comment", "remark")
    marker_tokens = ("chromosome", "position", "reference", "alternate", "allele", "beta", "p_value", "p-value", "gene model", "snpeff", "fst")
    for header in headers:
        token = slug_token(header)
        if not token:
            continue
        values = [str(row.get(header, "")).strip() for row in preview_rows[:MAX_PREVIEW_ROWS]]
        nonempty_values = [v for v in values if v]
        unique_ratio = 0.0
        if nonempty_values:
            unique_ratio = len(set(nonempty_values)) / len(nonempty_values)
        if any(part in token for part in ignore_tokens):
            ignored_columns.append(header)
        elif any(part in token for part in marker_tokens):
            marker_columns.append(header)
        elif any(part in token for part in id_tokens) or (unique_ratio >= 0.8 and len(nonempty_values) >= 3 and not all(looks_numeric(v) for v in nonempty_values)):
            id_columns.append(header)
        elif any(part in token for part in grouping_tokens) or (0 < unique_ratio <= 0.6 and len(nonempty_values) >= 3):
            grouping_columns.append(header)
        else:
            trait_columns.append(header)
    return {
        "identifier_columns": id_columns,
        "grouping_columns": grouping_columns,
        "trait_columns": trait_columns,
        "marker_columns": marker_columns,
        "ignored_columns": ignored_columns,
    }

def summarize_rows(rows: List[List[str]], sheet_name: str) -> Dict[str, object]:
    """Convert raw rows into a prompt-ready sheet summary."""
    rows = _strip_footer_rows(rows)
    if not rows:
        return {
            "sheet_name": sheet_name,
            "header_row_index": 0,
            "headers": [],
            "preview_rows": [],
        }
    header_row_index = choose_header_row(rows)
    headers = [normalize_header(cell) for cell in rows[header_row_index]]
    preview = []
    for row in rows[header_row_index + 1: header_row_index + 1 + MAX_PREVIEW_ROWS]:
        if not any(normalize_header(cell) for cell in row):
            continue
        preview.append(row_to_record(headers, row))
    classes = classify_headers(headers, preview)
    return {
        "sheet_name": sheet_name,
        "header_row_index": header_row_index,
        "headers": headers,
        "preview_rows": preview,
        **classes,
    }

def sniff_table_delimiter(path: Path) -> Optional[str]:
    """Detect the delimiter of an extension-less-ish table (.txt), or None.

    Returns None when the file is not tabular. That matters as much as the
    positive case: the staged tree holds .txt files that are prose
    (suarez-gonzalez-2016 text.txt) or a bare ID per line (jordan-2017
    population.txt, 33k Arabidopsis gene IDs from goatools example data).
    Promoting those to one-column "tables" would feed the paid file-enrichment
    subagent noise, so this fails closed.
    """
    try:
        with open(path, "r", encoding="utf-8", errors="ignore", newline="") as handle:
            sample = handle.read(64 * 1024)
    except OSError:
        return None
    if not sample.strip():
        return None
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",\t;| ")
    except csv.Error:
        return None
    delimiter = dialect.delimiter
    # The sniffer will happily "find" a delimiter in prose (a space, a comma in a
    # sentence). Two further checks, both fail-closed:
    #   - at least 2 non-blank lines, each splitting into >= 2 fields — a bare ID
    #     list (jordan population.txt) is one column and not a table;
    #   - UNIFORM width across the sampled lines. This is what separates a real
    #     table from a paragraph: prose split on spaces yields a different field
    #     count on every line, while a table is rectangular.
    lines = [ln for ln in sample.splitlines() if ln.strip()][:8]
    if len(lines) < 2:
        return None
    widths = [len(next(csv.reader([ln], delimiter=delimiter), [])) for ln in lines]
    data_widths = widths[1:]
    if not data_widths or min(data_widths) < 2:
        return None
    # DATA rows must be rectangular. The HEADER is allowed to be exactly one
    # field narrower: R's write.table(row.names=TRUE) — which produced
    # resende-2017's Pedigree_data.txt / Phenotypic_data.txt — emits a row-name
    # column with no corresponding header, so a genuine 14-column table ships a
    # 13-field header line.
    if len(set(data_widths)) != 1:
        return None
    if widths[0] not in (data_widths[0], data_widths[0] - 1):
        return None
    return delimiter


def read_delimited_table(path: Path, delimiter: str) -> Dict[str, object]:
    rows: List[List[str]] = []
    with open(path, "r", encoding="utf-8", errors="ignore", newline="") as handle:
        reader = csv.reader(handle, delimiter=delimiter)
        for idx, row in enumerate(reader):
            rows.append([str(cell).strip() for cell in row])
            if idx >= MAX_SCAN_ROWS + MAX_PREVIEW_ROWS:
                break
    return summarize_rows(rows, path.stem)

def column_index_from_ref(cell_ref: str) -> int:
    letters = "".join(ch for ch in cell_ref if ch.isalpha()).upper()
    index = 0
    for ch in letters:
        index = index * 26 + (ord(ch) - 64)
    return max(index - 1, 0)

def parse_xlsx_shared_strings(zf: zipfile.ZipFile) -> List[str]:
    try:
        raw = zf.read("xl/sharedStrings.xml")
    except KeyError:
        return []
    root = ET.fromstring(raw)
    strings: List[str] = []
    for si in root.findall("a:si", NS_MAIN):
        parts = [node.text or "" for node in si.findall(".//a:t", NS_MAIN)]
        strings.append("".join(parts))
    return strings

def parse_xlsx_sheet_names(zf: zipfile.ZipFile) -> List[tuple[str, str]]:
    workbook = ET.fromstring(zf.read("xl/workbook.xml"))
    rels = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
    rel_map = {}
    for rel in rels.findall("r:Relationship", NS_REL):
        rel_id = rel.attrib.get("Id")
        target = rel.attrib.get("Target")
        if rel_id and target:
            rel_map[rel_id] = target.lstrip("/")
    sheets: List[tuple[str, str]] = []
    for sheet in workbook.findall("a:sheets/a:sheet", NS_MAIN):
        name = sheet.attrib.get("name") or "Sheet"
        rel_id = sheet.attrib.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
        target = rel_map.get(rel_id or "", "")
        if target and not target.startswith("xl/"):
            target = f"xl/{target}"
        if target:
            sheets.append((name, target))
    return sheets

def parse_xlsx_sheet(zf: zipfile.ZipFile, target: str, shared_strings: List[str], sheet_name: str) -> Dict[str, object]:
    root = ET.fromstring(zf.read(target))
    rows: List[List[str]] = []
    for row in root.findall(".//a:sheetData/a:row", NS_MAIN):
        values: List[str] = []
        for cell in row.findall("a:c", NS_MAIN):
            cell_ref = cell.attrib.get("r", "")
            index = column_index_from_ref(cell_ref)
            while len(values) <= index:
                values.append("")
            cell_type = cell.attrib.get("t")
            value = ""
            if cell_type == "s":
                v = cell.find("a:v", NS_MAIN)
                if v is not None and v.text and v.text.isdigit():
                    pos = int(v.text)
                    value = shared_strings[pos] if pos < len(shared_strings) else ""
            elif cell_type == "inlineStr":
                texts = [node.text or "" for node in cell.findall(".//a:t", NS_MAIN)]
                value = "".join(texts)
            else:
                v = cell.find("a:v", NS_MAIN)
                if v is not None and v.text is not None:
                    value = v.text
            values[index] = normalize_header(value)
        if any(values):
            rows.append(values)
        if len(rows) >= MAX_SCAN_ROWS + MAX_PREVIEW_ROWS:
            break
    return summarize_rows(rows, sheet_name)

def read_xlsx_table(path: Path) -> Dict[str, object]:
    with zipfile.ZipFile(path) as zf:
        shared = parse_xlsx_shared_strings(zf)
        sheets = parse_xlsx_sheet_names(zf)
        sheet_summaries = []
        for sheet_name, target in sheets[:5]:
            summary = parse_xlsx_sheet(zf, target, shared, sheet_name)
            sheet_summaries.append(summary)
    return {
        "sheet_summaries": sheet_summaries,
    }

def read_ods_table(path: Path) -> Dict[str, object]:
    with zipfile.ZipFile(path) as zf:
        root = ET.fromstring(zf.read("content.xml"))
    sheet_summaries = []
    for table in root.findall(".//table:table", NS_ODS)[:5]:
        sheet_name = table.attrib.get(f"{{{NS_ODS['table']}}}name", "Sheet")
        rows: List[List[str]] = []
        for row in table.findall("table:table-row", NS_ODS):
            repeat_rows = int(row.attrib.get(f"{{{NS_ODS['table']}}}number-rows-repeated", "1") or "1")
            values: List[str] = []
            for cell in row.findall("table:table-cell", NS_ODS):
                repeat_cols = int(cell.attrib.get(f"{{{NS_ODS['table']}}}number-columns-repeated", "1") or "1")
                texts = [node.text or "" for node in cell.findall(".//text:p", NS_ODS)]
                value = normalize_header(" ".join(part.strip() for part in texts if part and part.strip()))
                values.extend([value] * min(repeat_cols, 64))
            if any(values):
                rows.append(values)
            if len(rows) >= MAX_SCAN_ROWS + MAX_PREVIEW_ROWS:
                break
            if repeat_rows > 1 and values:
                extra = min(repeat_rows - 1, (MAX_SCAN_ROWS + MAX_PREVIEW_ROWS) - len(rows))
                rows.extend([list(values) for _ in range(extra)])
            if len(rows) >= MAX_SCAN_ROWS + MAX_PREVIEW_ROWS:
                break
        sheet_summaries.append(summarize_rows(rows, sheet_name))
    return {
        "sheet_summaries": sheet_summaries,
    }

def _xls_cell_text(cell) -> str:
    value = cell.value
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return normalize_header(value)


def read_xls_table(path: Path) -> Dict[str, object]:
    """Read a legacy .xls workbook via xlrd (xlsx/ods have their own readers)."""
    import xlrd  # type: ignore
    book = xlrd.open_workbook(str(path))
    sheet_summaries = []
    for sheet in book.sheets()[:5]:
        rows: List[List[str]] = []
        for r in range(min(sheet.nrows, MAX_SCAN_ROWS + MAX_PREVIEW_ROWS)):
            rows.append([_xls_cell_text(sheet.cell(r, c)) for c in range(sheet.ncols)])
        sheet_summaries.append(summarize_rows(rows, sheet.name))
    return {"sheet_summaries": sheet_summaries}


def summarize_pptx_file(path: Path) -> Dict[str, object]:
    """Extract slide text from a .pptx (python-pptx); degrade to a note if absent."""
    notes: List[str] = []
    snippets: List[str] = []
    try:
        from pptx import Presentation  # type: ignore
        prs = Presentation(str(path))
        for slide in prs.slides:
            for shape in slide.shapes:
                if getattr(shape, "has_text_frame", False):
                    text = shape.text_frame.text.strip()
                    if text:
                        snippets.append(text)
            if len(snippets) >= 60:
                break
    except ImportError:
        notes.append("python-pptx not installed; .pptx text not extracted (file retained).")
    except Exception as exc:
        notes.append(f".pptx parse failed: {exc}")
    return {
        "local_path": str(path),
        "file_name": path.name,
        "file_type": "pptx",
        "text_snippets": snippets[:60],
        "notes": notes,
    }


def summarize_doc_file(path: Path) -> Dict[str, object]:
    """Extract text from a legacy .doc via antiword/libreoffice; else a note."""
    import subprocess
    notes: List[str] = []
    text = ""
    antiword = shutil.which("antiword")
    soffice = shutil.which("libreoffice") or shutil.which("soffice")
    try:
        if antiword:
            text = subprocess.run([antiword, str(path)], capture_output=True, text=True, timeout=60).stdout or ""
        elif soffice:
            notes.append("libreoffice present but headless .doc conversion not wired; file retained.")
        else:
            notes.append("No .doc converter (antiword/libreoffice) available; file retained for manual follow-up.")
    except Exception as exc:
        notes.append(f".doc parse failed: {exc}")
    return {
        "local_path": str(path),
        "file_name": path.name,
        "file_type": "doc",
        "text_excerpt": text[:2000],
        "notes": notes,
    }


def summarize_table_file(path: Path) -> Dict[str, object]:
    ext = path.suffix.lower()
    if ext == ".csv":
        data = read_delimited_table(path, ",")
        sheet_summaries = [data]
        notes = []
    elif ext == ".tsv":
        data = read_delimited_table(path, "\t")
        sheet_summaries = [data]
        notes = []
    elif ext == ".txt":
        # No implied delimiter — sniff, and reject non-tabular content.
        delimiter = sniff_table_delimiter(path)
        if delimiter is None:
            sheet_summaries = []
            notes = ["Not tabular (no consistent multi-column delimiter); not row-summarized."]
        else:
            data = read_delimited_table(path, delimiter)
            sheet_summaries = [data]
            notes = []
    elif ext == ".xlsx":
        data = read_xlsx_table(path)
        sheet_summaries = data["sheet_summaries"]
        notes = []
    elif ext == ".ods":
        data = read_ods_table(path)
        sheet_summaries = data["sheet_summaries"]
        notes = []
    elif ext == ".xls":
        try:
            data = read_xls_table(path)
            sheet_summaries = data["sheet_summaries"]
            notes = [] if sheet_summaries else ["Legacy .xls parsed to no rows."]
        except Exception as exc:
            sheet_summaries = []
            notes = [f"Legacy .xls preview unavailable: {exc}"]
    else:
        sheet_summaries = []
        notes = []

    headers = []
    preview_rows: List[Dict[str, str]] = []
    for sheet in sheet_summaries:
        headers.extend(sheet.get("headers", []))
        preview_rows.extend(sheet.get("preview_rows", []))
    headers = [h for h in headers if h]
    header_classes = classify_headers(headers, preview_rows)
    return {
        "local_path": str(path),
        "file_name": path.name,
        "file_type": ext.lstrip("."),
        "sheet_summaries": sheet_summaries,
        **header_classes,
        "notes": notes,
    }

def summarize_pdf_file(path: Path) -> Dict[str, object]:
    doc = fitz.open(path)
    pages = []
    for idx, page in enumerate(doc):
        if idx >= MAX_PDF_PAGES:
            break
        text = page.get_text("text")
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        pages.append({
            "page_number": idx + 1,
            "head_lines": lines[:20],
        })
    return {
        "local_path": str(path),
        "file_name": path.name,
        "file_type": "pdf",
        "page_summaries": pages,
    }

# .docx tables are often per-accession rosters the subagent must enumerate in full.
# The subagent reads the (compact) evidence JSON, not the binary .docx, so capture all
# rows up to a safety cap rather than an 8-row preview.
_DOCX_MAX_TABLE_ROWS = 2000
_DOCX_MAX_PARAGRAPHS = 60


def summarize_docx_file(path: Path) -> Dict[str, object]:
    import docx  # python-docx; handles .docx only

    document = docx.Document(str(path))

    paragraph_head_lines: List[str] = []
    for para in document.paragraphs:
        text = (para.text or "").strip()
        if text:
            paragraph_head_lines.append(text)
        if len(paragraph_head_lines) >= _DOCX_MAX_PARAGRAPHS:
            break

    table_summaries: List[Dict[str, object]] = []
    for table in document.tables:
        rows = [[(cell.text or "").strip() for cell in row.cells] for row in table.rows]
        if not rows:
            continue
        headers = [h for h in rows[0]]
        data_rows = rows[1:]
        preview_rows: List[Dict[str, str]] = []
        for row in data_rows[:_DOCX_MAX_TABLE_ROWS]:
            preview_rows.append({
                (headers[i] if i < len(headers) and headers[i] else f"col{i}"): val
                for i, val in enumerate(row)
            })
        table_summaries.append({
            "headers": headers,
            "preview_rows": preview_rows,
            "row_count": len(data_rows),
            "truncated": len(data_rows) > _DOCX_MAX_TABLE_ROWS,
        })

    return {
        "local_path": str(path),
        "file_name": path.name,
        "file_type": "docx",
        "paragraph_head_lines": paragraph_head_lines,
        "table_summaries": table_summaries,
        "notes": [],
    }


class _HtmlTextExtractor(HTMLParser):
    """Stdlib-only HTML reader: visible text, links, and JSON-LD blocks.

    Deliberately not bs4/lxml — neither is a declared dependency, and the job is
    narrow: repository landing pages and publisher full-text pages carry the
    per-file download URLs, the licence, and prose that answers questions the
    pipeline otherwise records as unanswerable.
    """

    _SKIP_TAGS = {"script", "style", "noscript"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.chunks: List[str] = []
        self.links: List[Dict[str, str]] = []
        self.json_ld_raw: List[str] = []
        self._skip_depth = 0
        self._in_ld_json = False
        self._href: Optional[str] = None
        self._link_text: List[str] = []

    def handle_starttag(self, tag, attrs):
        attrs_d = {k.lower(): (v or "") for k, v in attrs}
        if tag in self._SKIP_TAGS:
            self._skip_depth += 1
            if tag == "script" and attrs_d.get("type", "").lower() == "application/ld+json":
                self._in_ld_json = True
        elif tag == "a":
            self._href = attrs_d.get("href") or None
            self._link_text = []

    def handle_endtag(self, tag):
        if tag in self._SKIP_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)
            self._in_ld_json = False
        elif tag == "a" and self._href:
            text = " ".join("".join(self._link_text).split())
            self.links.append({"href": self._href, "text": text})
            self._href = None
            self._link_text = []

    def handle_data(self, data):
        if self._in_ld_json:
            self.json_ld_raw.append(data)
            return
        if self._skip_depth:
            # Inside a script/style/noscript tag: never trusted as prose,
            # whether it closes normally or (see summarize_html_file) never
            # closes at all. html.parser can't tell "real markup that
            # survived a truncated download" from "a tag-like substring
            # inside a JS string literal" (e.g. document.write("<img ...>")),
            # so nothing from in here is ever emitted — not buffered for
            # later recovery either.
            return
        self.chunks.append(data)
        if self._href is not None:
            self._link_text.append(data)


def summarize_html_file(path: Path) -> Dict[str, object]:
    """Summarize a landing page / publisher HTML file.

    Repository landing pages state what a deposit contains and under what licence;
    publisher full-text pages name the supporting-information files. Both were
    previously discarded into skipped_files as 'not a prioritized supplemental
    evidence file'.
    """
    notes: List[str] = []
    text_excerpt = ""
    links: List[Dict[str, str]] = []
    json_ld: List[object] = []
    try:
        raw = path.read_text(encoding="utf-8", errors="ignore")
        parser = _HtmlTextExtractor()
        parser.feed(raw)
        # Without close(), html.parser buffers an unterminated <script>/<style>/
        # <noscript> (or any incomplete trailing tag) indefinitely and never
        # even flushes it to handle_data — close() is what surfaces the fact
        # that the document ended mid-tag at all.
        parser.close()
        if parser._skip_depth:
            # close() could not find the matching end tag for an open
            # script/style/noscript: the document was truncated (or
            # bot-challenge-mangled) mid-tag. Nothing from that point to EOF
            # is ever emitted, deliberately — html.parser has no way to tell
            # "the download cut off partway through real markup, which then
            # resumes" from "this is JS/CSS source that merely contains a
            # tag-like substring" (e.g. document.write("<img ...>")), and a
            # heuristic that tries to guess can be tricked into leaking
            # script/CSS source as if it were prose. So: only content
            # recovered BEFORE the break is kept, and the note says exactly
            # that rather than implying anything after it was recovered.
            notes.append(
                "HTML was truncated at an unclosed <script>/<style>/<noscript> tag; "
                "content after that point was not recovered."
            )
        text_excerpt = " ".join(" ".join(parser.chunks).split())[:MAX_HTML_TEXT_CHARS]
        links = parser.links[:MAX_HTML_LINKS]
        for blob in parser.json_ld_raw:
            try:
                json_ld.append(json.loads(blob))
            except (ValueError, TypeError):
                notes.append("A JSON-LD block was present but did not parse.")
    except Exception as exc:  # noqa: BLE001 - a bad page must not kill the stage
        notes.append(f"HTML parse failed: {exc}")
    if not text_excerpt and not links:
        notes.append("No visible text or links recovered from this HTML file.")
    return {
        "local_path": str(path),
        "file_name": path.name,
        "file_type": "html",
        "text_excerpt": text_excerpt,
        "links": links,
        "json_ld": json_ld,
        "notes": notes,
    }


def _safe_member_target(member_name: str, dest_root: Path) -> Optional[Path]:
    """Resolve an archive member to a path inside dest_root, or None if unsafe.

    Rejects absolute paths and ``..`` traversal that would escape dest_root.
    """
    name = (member_name or "").replace("\\", "/").strip()
    if not name or name.endswith("/"):
        return None
    try:
        root = dest_root.resolve()
        candidate = (dest_root / name).resolve()
        candidate.relative_to(root)
    except (ValueError, OSError):
        return None
    return candidate


def _stream_member_to(reader, target: Path, state: Dict[str, int], max_bytes: int, *, count: bool) -> bool:
    """Stream one archive member to disk, enforcing the shared total-byte budget.

    Returns True on success. Aborts (and reports failure) if the member would push
    cumulative extracted bytes past max_bytes. When count is False (intermediate
    nested-archive payloads) the bytes are written but not added to the budget;
    the parseable members extracted from it are counted instead.
    """
    remaining = max_bytes - state["bytes"]
    if remaining <= 0:
        return False
    written = 0
    try:
        with open(target, "wb") as out:
            while True:
                chunk = reader.read(65536)
                if not chunk:
                    break
                if written + len(chunk) > remaining:
                    return False
                out.write(chunk)
                written += len(chunk)
    except OSError:
        return False
    if count:
        state["bytes"] += written
    return True


def _handle_archive_member(
    name: str,
    open_reader,
    dest: Path,
    limits: Dict[str, int],
    state: Dict[str, int],
    depth: int,
    extracted: List[str],
) -> None:
    nested_kind = archive_kind_from_name(name)
    if nested_kind:
        if depth + 1 > limits["max_depth"]:
            return
        target = _safe_member_target(name, dest)
        if target is None:
            return
        ensure_directory(target.parent)
        reader = open_reader()
        if reader is None:
            return
        try:
            ok = _stream_member_to(reader, target, state, limits["max_bytes"], count=False)
        finally:
            reader.close()
        if not ok:
            try:
                target.unlink()
            except OSError:
                pass
            return
        sub_dest = dest / f"{target.stem}_extracted"
        _extract_archive_into(target, sub_dest, limits, state, depth + 1, extracted)
        try:
            target.unlink()
        except OSError:
            pass
        return
    ext = Path(name).suffix.lower()
    if ext not in PARSEABLE_EXTENSIONS:
        return
    target = _safe_member_target(name, dest)
    if target is None:
        return
    ensure_directory(target.parent)
    reader = open_reader()
    if reader is None:
        return
    try:
        ok = _stream_member_to(reader, target, state, limits["max_bytes"], count=True)
    finally:
        reader.close()
    if ok:
        state["members"] += 1
        extracted.append(str(target))
    else:
        try:
            target.unlink()
        except OSError:
            pass


def _extract_single_compressed(
    arc_path: Path, dest: Path, kind: str, limits: Dict[str, int], state: Dict[str, int], extracted: List[str]
) -> None:
    """Decompress a bare single-stream gzip/bzip2 file (not a tar) into one member."""
    inner_name = arc_path.name
    for suffix in (".gz", ".bz2"):
        if inner_name.lower().endswith(suffix):
            inner_name = inner_name[: -len(suffix)]
            break
    if Path(inner_name).suffix.lower() not in PARSEABLE_EXTENSIONS:
        return
    target = _safe_member_target(inner_name, dest)
    if target is None:
        return
    ensure_directory(target.parent)
    opener = gzip.open if kind == "gz" else bz2.open
    try:
        with opener(str(arc_path), "rb") as reader:
            ok = _stream_member_to(reader, target, state, limits["max_bytes"], count=True)
    except (OSError, EOFError) as exc:
        print(f"   [Archive] Failed to decompress {arc_path.name}: {exc}")
        return
    if ok:
        state["members"] += 1
        extracted.append(str(target))
    else:
        try:
            target.unlink()
        except OSError:
            pass


def _extract_archive_into(
    arc_path: Path,
    dest: Path,
    limits: Dict[str, int],
    state: Dict[str, int],
    depth: int,
    extracted: List[str],
) -> None:
    if depth > limits["max_depth"] or not arc_path.exists():
        return
    if state["nodes"] >= limits["max_nodes"]:
        return
    state["nodes"] += 1
    ensure_directory(dest)
    kind = archive_kind_from_name(arc_path.name)
    is_zip = kind == "zip" or (kind is None and zipfile.is_zipfile(str(arc_path)))

    def _capped() -> bool:
        return (
            state["members"] >= limits["max_members"]
            or state["bytes"] >= limits["max_bytes"]
            or state["nodes"] >= limits["max_nodes"]
        )

    try:
        if is_zip:
            with zipfile.ZipFile(str(arc_path)) as zf:
                for info in zf.infolist():
                    if _capped():
                        break
                    if info.is_dir():
                        continue
                    _handle_archive_member(
                        info.filename, lambda i=info: zf.open(i), dest, limits, state, depth, extracted
                    )
            return
        # tar (incl. tar.gz / tar.bz2): auto-detect compression.
        try:
            with tarfile.open(str(arc_path), "r:*") as tf:
                for member in tf.getmembers():
                    if _capped():
                        break
                    if not member.isfile():
                        continue
                    _handle_archive_member(
                        member.name, lambda m=member: tf.extractfile(m), dest, limits, state, depth, extracted
                    )
            return
        except tarfile.ReadError:
            pass  # not a tar — maybe a bare single-stream gzip/bzip2
        if kind in {"gz", "bz2"}:
            _extract_single_compressed(arc_path, dest, kind, limits, state, extracted)
    except (zipfile.BadZipFile, tarfile.TarError, OSError, EOFError) as exc:
        print(f"   [Archive] Failed to read {arc_path.name}: {exc}")


def extract_archive(
    path: Path,
    dest: Path,
    max_uncompressed_bytes: int = MAX_ARCHIVE_UNCOMPRESSED_BYTES,
    max_members: int = MAX_ARCHIVE_MEMBERS,
    max_depth: int = MAX_ARCHIVE_DEPTH,
    max_nodes: int = MAX_ARCHIVE_NODES,
) -> List[str]:
    """Safely extract parseable members from a zip/tar(.gz/.bz2) archive (and bare
    single-stream gzip/bzip2 files).

    Traversal-safe (rejects ``..`` / absolute members), enforces — across the whole
    operation including nested archives (the OUP supplement is a zip-within-zip) —
    a total uncompressed-byte cap, a member-count cap, and a total-archives-opened
    cap (max_nodes, which bounds a zip-of-zips that advances neither other cap).
    Extracts only PARSEABLE_EXTENSIONS members. Returns the extracted file paths;
    never raises on a malformed archive — degrades to what it could extract.
    """
    path = Path(path)
    dest = Path(dest)
    extracted: List[str] = []
    state: Dict[str, int] = {"bytes": 0, "members": 0, "nodes": 0}
    limits = {
        "max_bytes": int(max_uncompressed_bytes),
        "max_members": int(max_members),
        "max_depth": int(max_depth),
        "max_nodes": int(max_nodes),
    }
    _extract_archive_into(path, dest, limits, state, depth=0, extracted=extracted)
    return extracted


def expand_archive_members(downloaded: List[Dict[str, object]]) -> List[Dict[str, object]]:
    """Extract parseable members from any downloaded archives into synthetic
    file records so they flow through the normal summarization gate.

    Members of a supplement bundle are treated as supplemental evidence (so both
    tables and documents are summarized). Non-archive / missing files are ignored.
    """
    synthetic: List[Dict[str, object]] = []
    for item in downloaded:
        local_path = item.get("local_path")
        if not isinstance(local_path, str):
            continue
        archive_path = Path(local_path)
        kind = item.get("archive_kind") or archive_kind_from_name(archive_path.name)
        if not kind or not archive_path.exists():
            continue
        dest = archive_path.parent / f"{archive_path.stem}_extracted"
        members = extract_archive(archive_path, dest)
        if members:
            print(f"   [Archive] Extracted {len(members)} parseable member(s) from {archive_path.name}")
        for member_path in members:
            synthetic.append(
                {
                    "local_path": member_path,
                    "artifact_type": "supplemental_file",
                    "category": item.get("category") or "supplemental",
                    "source": "archive_extraction",
                    "source_url": item.get("source_url") or item.get("url"),
                    "parent_archive": local_path,
                    "is_parseable_for_llm": Path(member_path).suffix.lower() in PARSEABLE_EXTENSIONS,
                }
            )
    return synthetic


def build_named_data_deposits(parsed_doc: Dict[str, object]) -> List[Dict[str, object]]:
    """Surface every data deposit the paper NAMES (discovery runs in staged + live
    mode), each tagged with whether it was actually fetched.

    Directly addresses the staged-batch masking: a zero-row run can still report
    the ORNL/SRA deposit it *should* have pulled.
    """
    files = parsed_doc.get("files", {}) or {}
    data_links = files.get("data_links", []) or []
    downloaded = files.get("downloaded_files", []) or []
    fetched_keys = set()
    for item in downloaded:
        for value in (item.get("accession"), item.get("source_url"), item.get("url")):
            if value:
                fetched_keys.add(str(value).lower())
    deposits: List[Dict[str, object]] = []
    seen = set()
    for record in data_links:
        accession = record.get("accession")
        url = record.get("url")
        key = str(accession or url or "").lower()
        if not key or key in seen:
            continue
        seen.add(key)
        doi = accession if str(accession or "").startswith("10.") else None
        fetched = key in fetched_keys or (bool(url) and str(url).lower() in fetched_keys) or (
            bool(accession) and str(accession).lower() in fetched_keys
        )
        deposits.append({
            "accession": accession,
            "doi": doi,
            "url": url,
            "repository": record.get("repository"),
            "record_type": record.get("type") or record.get("kind"),
            "resource_type_general": record.get("resource_type_general"),
            "is_data_deposit": record.get("is_data_deposit"),
            "context_sentence": record.get("context_sentence"),
            "source": record.get("source"),
            "fetched": bool(fetched),
        })
    return deposits


def build_file_evidence(parsed_doc: Dict[str, object]) -> Dict[str, object]:
    files = parsed_doc.get("files", {}) or {}
    downloaded = list(files.get("downloaded_files", []) or [])
    # Expand archive bundles (Zenodo files-archive, Europe PMC supplementaryFiles)
    # so their parseable members are summarized rather than skipped as opaque zips.
    downloaded = downloaded + expand_archive_members(downloaded)
    tables = []
    documents = []
    skipped = []
    for item in downloaded:
        local_path = item.get("local_path")
        if not isinstance(local_path, str):
            continue
        path = Path(local_path)
        ext = path.suffix.lower()
        artifact_type = str(item.get("artifact_type") or "")
        # Size guard: very large authenticated files (e.g. a 90 MB Dryad SNP
        # report) are named + kept on disk but not auto-row-summarized.
        try:
            file_size = path.stat().st_size if path.exists() else 0
        except OSError:
            file_size = 0
        if file_size > MAX_SUMMARIZE_BYTES:
            skipped.append({
                "local_path": str(path),
                "artifact_type": artifact_type,
                "reason": f"large file ({file_size // (1024 * 1024)} MB) — not row-summarized; read directly if needed",
            })
            continue
        # Each summarizer is guarded: a malformed file (e.g. a truncated .docx
        # extracted from a partial archive) must land in skipped_files, not crash
        # the whole evidence stage.
        try:
            # repository_file PDFs/DOCX (per-accession rosters on Dryad/Zenodo/etc.)
            # are now summarized as documents, not skipped (P2 #11).
            doc_types = {"supplemental_file", "repository_file"}
            if ext in TABLE_EXTENSIONS and artifact_type in doc_types:
                entry = summarize_table_file(path)
                entry["source_url"] = item.get("source_url") or item.get("url") or None  # M23
                tables.append(entry)
            elif ext in DOCUMENT_EXTENSIONS and artifact_type in doc_types:
                entry = summarize_pdf_file(path)
                entry["source_url"] = item.get("source_url") or item.get("url") or None  # M23
                documents.append(entry)
            elif ext in DOCX_EXTENSIONS and artifact_type in doc_types:
                entry = summarize_docx_file(path)
                entry["source_url"] = item.get("source_url") or item.get("url") or None  # M23
                documents.append(entry)
            elif ext == ".pptx" and artifact_type in doc_types:
                entry = summarize_pptx_file(path)
                entry["source_url"] = item.get("source_url") or item.get("url") or None
                documents.append(entry)
            elif ext in {".doc"} and artifact_type in doc_types:
                entry = summarize_doc_file(path)
                entry["source_url"] = item.get("source_url") or item.get("url") or None
                documents.append(entry)
            elif ext in HTML_EXTENSIONS and artifact_type in doc_types | {"landing_page"}:
                entry = summarize_html_file(path)
                entry["source_url"] = item.get("source_url") or item.get("url") or None
                documents.append(entry)
            else:
                skipped.append({
                    "local_path": str(path),
                    "artifact_type": artifact_type,
                    "reason": "not a prioritized supplemental evidence file",
                })
        except Exception as exc:
            print(f"   [file_evidence] Failed to summarize {path.name}: {exc}")
            skipped.append({
                "local_path": str(path),
                "artifact_type": artifact_type,
                "reason": f"summarization failed: {exc}",
            })
    named_data_deposits = build_named_data_deposits(parsed_doc)
    return {
        "document_id": parsed_doc.get("document_id"),
        "source_ingest": parsed_doc.get("source_path"),
        "supplemental_tables": tables,
        "supplemental_documents": documents,
        "skipped_files": skipped,
        "named_data_deposits": named_data_deposits,
        "summary": {
            "table_file_count": len(tables),
            "document_file_count": len(documents),
            "skipped_file_count": len(skipped),
            "named_data_deposit_count": len(named_data_deposits),
            "unfetched_deposit_count": sum(1 for d in named_data_deposits if not d.get("fetched")),
        },
    }


def build_file_evidence_compact(
    full_evidence: dict,
    target_bytes: int = 200_000,
    max_bytes: int = 256_000,
    max_preview_rows: int | None = None,
) -> dict:
    """Build a compact file_evidence companion.

    By default (max_preview_rows=None), dynamically targets `target_bytes`:
    tries 3 -> 2 -> 1 -> 0 preview rows; then drops headers_full + notes
    if still over max_bytes. Logs a warning if the final result still
    exceeds max_bytes (subagent will need to offset-paginate).

    Legacy mode: if `max_preview_rows` is set explicitly (int), fixes
    the density and skips the dynamic targeting loop. Preserves
    backward compat with the original Phase 2.5 P13 test fixture.

    M20 (Phase 2.5c): replaces the hardcoded 3-row truncation that
    produced 274 KB compact files on evans (over the 256 KB Read cap).
    """
    if max_preview_rows is not None:
        # Legacy fixed-density path
        return _build_compact_at_density(full_evidence, max_preview_rows)
    # New dynamic-targeting path
    for density in (3, 2, 1, 0):
        compact = _build_compact_at_density(full_evidence, density)
        size = len(json.dumps(compact, ensure_ascii=False).encode("utf-8"))
        if size <= target_bytes:
            return compact
    # Last resort: drop verbose fields beyond just data_dictionary_lines
    compact = _build_compact_at_density(full_evidence, max_preview_rows=0)
    for table in compact.get("supplemental_tables") or []:
        for sheet in _iter_sheets(table):
            sheet.pop("headers_full", None)
            sheet.pop("notes", None)
    final_size = len(json.dumps(compact, ensure_ascii=False).encode("utf-8"))
    if final_size > max_bytes:
        print(
            f"[artifact] WARNING: compact file_evidence is {final_size // 1024} KB, "
            f"exceeds {max_bytes // 1024} KB Read cap; subagent will offset-paginate"
        )
    return compact


def _iter_sheets(table: dict):
    """Yield sheet dicts from a table entry, handling both field-name conventions.

    Real file_evidence uses 'sheet_summaries'; synthetic fixtures and newer
    callers may use 'sheets'.
    """
    yield from (table.get("sheets") or table.get("sheet_summaries") or [])


# HTML supplemental_documents entries carry no table_summaries, so the
# 3->2->1->0 dynamic-targeting loop below previously had no lever on them —
# each shipped its full MAX_HTML_TEXT_CHARS (20 KB) text_excerpt + up to
# MAX_HTML_LINKS links regardless of density. Give the loop a lever: shrink
# text_excerpt and cap links progressively as density drops.
_HTML_COMPACT_TEXT_CHARS = {3: MAX_HTML_TEXT_CHARS, 2: 6_000, 1: 1_500, 0: 400}
_HTML_COMPACT_LINK_CAP = {3: MAX_HTML_LINKS, 2: 80, 1: 20, 0: 5}


def _html_compact_caps(max_preview_rows: int) -> tuple:
    """Map the preview-row density (same 3/2/1/0 lever used for table rows) to
    (text_excerpt_chars, links_cap) for an HTML supplemental_documents entry.
    Densities outside 0..3 (legacy fixed-density callers) clamp to the nearest
    defined step.
    """
    density = max(0, min(3, max_preview_rows))
    return _HTML_COMPACT_TEXT_CHARS[density], _HTML_COMPACT_LINK_CAP[density]


def _build_compact_at_density(full_evidence: dict, max_preview_rows: int) -> dict:
    """Helper: build compact at a specific preview-row density.

    Always drops data_dictionary_lines (the largest per-sheet field).
    Trims sample_rows (or preview_rows for the legacy format) to
    `max_preview_rows` per sheet.

    Handles both field-name conventions:
    - New / synthetic: tables use 'sheets' key, sheets use 'sample_rows'
    - Real file_evidence: tables use 'sheet_summaries' key, sheets use 'preview_rows'
    """
    compact = dict(full_evidence or {})

    new_tables = []
    for table in (full_evidence.get("supplemental_tables") or []):
        # Determine which sheet-list key this table uses
        if "sheets" in table:
            sheets_key = "sheets"
            rows_key = "sample_rows"
        else:
            sheets_key = "sheet_summaries"
            rows_key = "preview_rows"

        new_sheets = [
            {**sheet, rows_key: (sheet.get(rows_key) or [])[:max_preview_rows]}
            for sheet in (table.get(sheets_key) or [])
        ]
        # Drop data_dictionary_lines from each sheet copy
        for sheet in new_sheets:
            sheet.pop("data_dictionary_lines", None)

        new_tables.append({**table, sheets_key: new_sheets})

    compact["supplemental_tables"] = new_tables

    # Trim embedded-table preview rows inside docx supplemental_documents too —
    # a single large supplement docx table (up to ~2000 rows) would otherwise
    # push the compact file over the subagent's 256 KB Read cap.
    new_documents = []
    for doc in (full_evidence.get("supplemental_documents") or []):
        if doc.get("file_type") == "html":
            text_chars, link_cap = _html_compact_caps(max_preview_rows)
            trimmed_html = {**doc}
            if isinstance(trimmed_html.get("text_excerpt"), str):
                trimmed_html["text_excerpt"] = trimmed_html["text_excerpt"][:text_chars]
            if isinstance(trimmed_html.get("links"), list):
                trimmed_html["links"] = trimmed_html["links"][:link_cap]
            new_documents.append(trimmed_html)
            continue
        table_summaries = doc.get("table_summaries")
        if isinstance(table_summaries, list) and table_summaries:
            new_summaries = []
            for summary in table_summaries:
                trimmed = {**summary}
                if isinstance(trimmed.get("preview_rows"), list):
                    trimmed["preview_rows"] = trimmed["preview_rows"][:max_preview_rows]
                trimmed.pop("data_dictionary_lines", None)
                new_summaries.append(trimmed)
            new_documents.append({**doc, "table_summaries": new_summaries})
        else:
            new_documents.append(doc)
    if "supplemental_documents" in full_evidence:
        compact["supplemental_documents"] = new_documents
    return compact


def process_document(doc_dir: Path) -> None:
    ingest_files = sorted(doc_dir.glob("*_ingest.json"))
    if not ingest_files:
        print(f"[file_evidence] No ingest JSON found in {doc_dir}")
        return
    ingest_path = ingest_files[0]
    doc_id = ingest_path.name.replace("_ingest.json", "")
    out_path = doc_dir / f"{doc_id}_file_evidence.json"
    parsed_doc = load_json(ingest_path)
    evidence = build_file_evidence(parsed_doc)
    write_json(out_path, evidence)
    compact_path = doc_dir / f"{doc_id}_file_evidence_compact.json"
    # Compact companion is written UNINDENTED so on-disk size matches the un-indented
    # budget and honors the 256 KB harness Read cap (F-art); the full forensic file stays pretty.
    write_json(compact_path, build_file_evidence_compact(evidence), indent=None)
    print(
        f"[file_evidence] Wrote {out_path} | "
        f"tables={evidence['summary']['table_file_count']} docs={evidence['summary']['document_file_count']}"
    )
    print(f"[file_evidence] Wrote compact preview {compact_path}")

def process_directory(input_dir: Path) -> None:
    doc_dirs = []
    if list(input_dir.glob("*_ingest.json")):
        doc_dirs.append(input_dir)
    else:
        for item in sorted(input_dir.iterdir()):
            if item.is_dir() and list(item.glob("*_ingest.json")):
                doc_dirs.append(item)
    for doc_dir in doc_dirs:
        process_document(doc_dir)

def main() -> None:
    parser = argparse.ArgumentParser(description="Summarize downloaded supplemental files into *_file_evidence.json")
    parser.add_argument("--input", "-i", required=True, help="Document directory or parent directory containing ingest outputs")
    args = parser.parse_args()
    input_path = Path(args.input).expanduser().resolve()
    if not input_path.exists():
        raise SystemExit(f"Input path does not exist: {input_path}")
    process_directory(input_path)


if __name__ == "__main__":
    main()

# Artifact discovery and download helpers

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

_DRYAD_DATA_EXTS = (
    ".csv", ".tsv", ".xlsx", ".xls", ".ods", ".zip", ".pdf", ".xml", ".docx",
    ".txt", ".nwk", ".tree", ".nex", ".nexus", ".gff", ".gff3", ".gz", ".tar",
)


def is_dryad_data_file(url: str) -> bool:
    """True if a Dryad URL points at a downloadable data file (not the landing page).

    Broadened over the original CSV/ZIP-only filter to include README/genotype
    .txt, phylo trees (.nwk/.nex), annotations, and archives.
    """
    lowered = (url or "").lower()
    if "datadryad.org" not in lowered:
        return False
    if "/dataset/doi:" in lowered and "linkset" not in lowered:
        return False
    if any(token in lowered for token in
           ("/downloads/file_stream/", "/download", "/stash/downloads", "/api/v2/files/")):
        return True
    return any(lowered.split("?")[0].endswith(ext) for ext in _DRYAD_DATA_EXTS)


def parse_sra_runinfo_csv(text: str) -> List[Dict[str, object]]:
    """Parse an NCBI SRA efetch runinfo CSV into per-run records.

    The runinfo CSV (run ↔ BioProject ↔ BioSample map) is the MIAPPE-relevant
    per-individual artifact; raw FASTQ reads stay blocked.
    """
    if not text or not text.strip():
        return []
    import io
    rows: List[Dict[str, object]] = []
    for row in csv.DictReader(io.StringIO(text)):
        run = (row.get("Run") or "").strip()
        if not run:
            continue
        rows.append({
            "run": run,
            "bioproject": (row.get("BioProject") or "").strip() or None,
            "biosample": (row.get("BioSample") or "").strip() or None,
            "sample_name": (row.get("SampleName") or "").strip() or None,
        })
    return rows


_GITHUB_CODE_MARKERS = {
    "description", "namespace", "setup.py", "pyproject.toml", "package.json",
    "cargo.toml", "pom.xml", "makefile", "dockerfile",
}
_GITHUB_DATA_DIRS = {
    "data", "datasets", "raw_data", "rawdata", "supplementary", "supplementary_data",
    "supplementary-data", "phenotypes", "genotypes",
}


def github_contents_classification(
    entries: List[Dict[str, object]], repo_url: str = ""
) -> Dict[str, object]:
    """Classify a GitHub repo's top-level contents listing.

    Returns {is_code_repo, data_dirs, rejected_reason}.

    A code repo's `data/` directory is NOT harvested. It previously was — the
    docstring used to say "recurse only the data dirs in that case" — and that is
    how the goatools package's bundled Arabidopsis demo files (study.txt,
    population.txt, association.txt) became 310 of the 338 analytical_summaries
    rows in a Eucalyptus microcarpa study. A tool's example data is not the
    paper's data.

    Override per-repo via config.GITHUB_DATA_REPO_ALLOWLIST.
    """
    lower_names = {str(e.get("name") or "").lower() for e in entries if isinstance(e, dict)}
    dir_names = {str(e.get("name") or "").lower() for e in entries
                 if isinstance(e, dict) and e.get("type") == "dir"}
    is_code = bool(lower_names & _GITHUB_CODE_MARKERS) or ("r" in dir_names and "man" in dir_names)
    data_dirs = [str(e.get("name")) for e in entries
                 if isinstance(e, dict) and e.get("type") == "dir"
                 and str(e.get("name") or "").lower() in _GITHUB_DATA_DIRS]
    rejected_reason = None
    if is_code and data_dirs:
        allowed = repo_url and repo_url.rstrip("/") in {
            u.rstrip("/") for u in GITHUB_DATA_REPO_ALLOWLIST
        }
        if not allowed:
            rejected_reason = (
                "code repository: data/ not harvested (a tool's bundled example "
                "data is not the study's data); allowlist the repo URL to override"
            )
            data_dirs = []
    return {"is_code_repo": is_code, "data_dirs": data_dirs,
            "rejected_reason": rejected_reason}


def fetch_dryad_files(record: Dict[str, object], session: requests.Session) -> List[Dict[str, object]]:
    accession = normalize_doi(str(record.get("accession") or "")) or clean_repository_token(str(record.get("accession") or ""))
    url = clean_repository_token(str(record.get("url") or "")) or ""
    # Prefer the current v2 API: legacy linkset entries point at deprecated
    # /downloads/file_stream/ URLs that now 403, whereas the v2
    # /api/v2/files/<id>/download URLs are live.
    if accession and accession.startswith("10.5061/"):
        v2 = fetch_dryad_v2_files(accession, session)
        if not v2:
            # The paper may cite an alias DOI the API doesn't redirect (e.g.
            # dryad.0817 → dryad.0817m); canonicalize via doi.org and retry.
            canonical = _canonical_dryad_doi(accession, session)
            if canonical and canonical != accession:
                v2 = fetch_dryad_v2_files(canonical, session)
        if v2:
            return dedupe_link_records(v2)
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
        print(f"   [Repo] Dryad linkset fetch failed: {linkset_url} ({exc})")
        data = None
    results: List[Dict[str, object]] = []
    for candidate in extract_urls_from_nested_json(data) if data else []:
        if is_dryad_data_file(candidate):
            results.append(make_repository_file_record("Dryad", "dryad_api", candidate, label="dryad_linkset"))
    return dedupe_link_records(results)


def dryad_doi_from_landing_url(url: str) -> Optional[str]:
    """Extract the canonical Dryad DOI from a resolved landing URL.

    Dryad's website redirects an alias DOI (e.g. dryad.0817) to its canonical
    form (dryad.0817m), but the v2 API does not follow that alias — so we read
    the canonical DOI off the redirected landing URL.
    """
    match = re.search(r"doi(?::|%3[Aa])(10\.5061/dryad\.[A-Za-z0-9.]+)", unquote(url or ""), re.IGNORECASE)
    return match.group(1) if match else None


def _canonical_dryad_doi(doi: str, session: requests.Session) -> Optional[str]:
    try:
        resp = session.get(f"https://doi.org/{doi}", timeout=20, allow_redirects=True)
        return dryad_doi_from_landing_url(str(resp.url))
    except Exception:
        return None


def fetch_dryad_v2_files(doi: str, session: requests.Session) -> List[Dict[str, object]]:
    """Current Dryad v2 API: dataset → versions → files → per-file download URLs."""
    from urllib.parse import quote
    base = "https://datadryad.org/api/v2"
    enc = quote(f"doi:{doi}", safe="")
    try:
        ds = session.get(f"{base}/datasets/{enc}", timeout=20, headers={"Accept": "application/json"})
        ds.raise_for_status()
        files_href = (((ds.json().get("_links") or {}).get("stash:version") or {}).get("href"))
        # Fall back to the conventional files endpoint when the version href is absent.
        files_url = f"https://datadryad.org{files_href}/files" if files_href else f"{base}/datasets/{enc}/files"
        fr = session.get(files_url, timeout=20, headers={"Accept": "application/json"})
        fr.raise_for_status()
        payload = fr.json()
    except Exception as exc:
        print(f"   [Repo] Dryad v2 fetch failed: {doi} ({exc})")
        return []
    results: List[Dict[str, object]] = []
    embedded = (payload.get("_embedded") or {}).get("stash:files") or []
    for f in embedded:
        href = (((f.get("_links") or {}).get("stash:download") or {}).get("href"))
        if href:
            results.append(make_repository_file_record(
                "Dryad", "dryad_api_v2", f"https://datadryad.org{href}",
                label=str(f.get("path") or "dryad_v2_file")))
    return results

# Records resolved to a non-data resource_type (software/poster/...) within this
# process. Consulted by should_download_link so a software deposit is not
# re-fetched if its file URLs are rediscovered by scraping the landing-page HTML
# (the API resolver already skips them, but the HTML-scrape path would not).
_NON_DATA_REPO_RECORDS: set = set()


def github_repo_signature(owner: str, repo: str) -> str:
    """Canonical 'github.com/<owner>/<repo>' signature — case-normalized.

    This is the single source of truth for both sides of the
    _NON_DATA_REPO_RECORDS cross-route guard: the write side
    (fetch_github_files, when it rejects a code repo's data/ dir) and the read
    side (record_signature_from_url, when a landing-page HTML scrape
    rediscovers the same repo's files under a different URL). GitHub's own
    routing is case-insensitive for owner/repo, but the two sites used to
    disagree — the write side kept the URL's original case while the read
    side lowercased the whole URL first — so a mixed-case repo (e.g. the real
    goatools repo, TangHaibao/GOATOOLS) would never round-trip and the guard
    would silently fail to fire for it. Both call sites MUST go through this
    helper rather than building the string inline.
    """
    repo_clean = re.sub(r"\.git$", "", repo, flags=re.IGNORECASE)
    return f"github.com/{owner.lower()}/{repo_clean.lower()}"


def record_signature_from_url(url: str) -> Optional[str]:
    """Return a stable 'zenodo:<id>' or 'github.com/<owner>/<repo>' signature for a
    repository record URL, else None.

    Matches landing, api/records, and file-download URL forms. GitHub matches both
    github.com and raw.githubusercontent.com hosts (but not api.github.com, whose
    path shape is different) so a file rediscovered via landing-page HTML scraping
    resolves to the same repo signature that fetch_github_files recorded when it
    rejected a code repo's data/ dir — otherwise that rejection would never be
    consulted and the cross-route hole it exists to close would stay open. See
    github_repo_signature for why owner/repo case must be normalized here.
    """
    lowered = (url or "").lower()
    match = re.search(r"zenodo\.org/(?:api/)?record(?:s)?/([0-9]+)", lowered)
    if match:
        return f"zenodo:{match.group(1)}"
    host = urlparse(lowered).netloc
    if host in {"github.com", "www.github.com", "raw.githubusercontent.com"}:
        parts = [p for p in urlparse(lowered).path.split("/") if p]
        if len(parts) >= 2:
            return github_repo_signature(parts[0], parts[1])
    return None


def is_rejected_repository_url(url: str, rejected: set) -> bool:
    """True if `url` belongs to a repository record classified as non-data."""
    signature = record_signature_from_url(url)
    return bool(signature and signature in rejected)


def zenodo_skip_reason(record_json: Dict[str, object]) -> Optional[str]:
    """Return the non-data resource_type if a Zenodo record should be skipped.

    Reads ``metadata.resource_type.type`` and matches it against
    ``NON_DATA_ZENODO_TYPES`` (software/poster/lesson/...). Returns the matched
    type string (for logging) or None when the deposit may be research data.
    """
    metadata = record_json.get("metadata")
    if not isinstance(metadata, dict):
        return None
    resource_type = metadata.get("resource_type")
    if not isinstance(resource_type, dict):
        return None
    rtype = str(resource_type.get("type") or "").strip().lower()
    if rtype in NON_DATA_ZENODO_TYPES:
        return rtype
    return None


def figshare_skip_reason(record_json: Dict[str, object]) -> Optional[str]:
    """Return the non-data defined_type_name if a Figshare article should be skipped."""
    dtype = str(record_json.get("defined_type_name") or "").strip().lower()
    if dtype in NON_DATA_ZENODO_TYPES:
        return dtype
    return None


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
    skip = zenodo_skip_reason(data)
    if skip:
        print(f"   [Repo] Zenodo record {record_id} skipped: non-data resource_type '{skip}'")
        # Remember the rejection so HTML-scrape rediscovery of these files (e.g.
        # parallel-*.tar.bz2 on the landing page) is also suppressed.
        _NON_DATA_REPO_RECORDS.add(f"zenodo:{record_id}")
        return []
    results: List[Dict[str, object]] = []
    for file_entry in data.get("files") or []:
        if not isinstance(file_entry, dict):
            continue
        links = file_entry.get("links") or {}
        candidate = links.get("self") or links.get("download") or file_entry.get("download") or file_entry.get("url")
        if isinstance(candidate, str) and candidate:
            results.append(make_repository_file_record("Zenodo", "zenodo_api", candidate, label="zenodo_record_file"))
    if not results:
        # When files[] is empty (e.g. poster/figure deposits), the bulk archive
        # link is the reliable enumeration endpoint.
        archive_url = ((data.get("links") or {}).get("archive"))
        if isinstance(archive_url, str) and archive_url:
            results.append(make_repository_file_record("Zenodo", "zenodo_api", archive_url, label="zenodo_archive"))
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
    skip = figshare_skip_reason(data)
    if skip:
        print(f"   [Repo] Figshare article {article_id} skipped: non-data defined_type '{skip}'")
        return []
    results: List[Dict[str, object]] = []
    for file_entry in data.get("files") or []:
        if not isinstance(file_entry, dict):
            continue
        candidate = file_entry.get("download_url")
        if isinstance(candidate, str) and candidate:
            results.append(make_repository_file_record("Figshare", "figshare_api", candidate, label="figshare_article_file"))
    return dedupe_link_records(results)

def _eutils_params(extra: Dict[str, str]) -> Dict[str, str]:
    return {"tool": "treegenes-metadata", "email": UNPAYWALL_EMAIL, **extra}


def fetch_sra_runinfo(accession: str, session: requests.Session) -> List[Dict[str, object]]:
    """Emit a downloadable SRA runinfo CSV (run ↔ BioProject ↔ BioSample map).

    Only runs for study/project-level accessions (SRP/ERP/DRP/PRJ…) so one
    runinfo covers all runs; raw FASTQ reads stay blocked. eutils esearch→efetch.
    """
    acc = clean_repository_token(accession) or ""
    if not acc or not re.match(r"^(?:[SED]RP|PRJ)", acc, re.IGNORECASE):
        return []
    try:
        es = session.get(
            "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi",
            params=_eutils_params({"db": "sra", "term": acc, "retmode": "json", "retmax": "1"}),
            timeout=20,
        )
        es.raise_for_status()
        ids = ((es.json().get("esearchresult") or {}).get("idlist")) or []
    except Exception as exc:
        print(f"   [Repo] SRA esearch failed: {acc} ({exc})")
        return []
    if not ids:
        return []
    efetch = (
        "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
        f"?db=sra&id={ids[0]}&rettype=runinfo&retmode=text"
        f"&tool=treegenes-metadata&email={UNPAYWALL_EMAIL}"
    )
    # repository "SRA-runinfo" is NOT in SKIP_REPOSITORIES, so this CSV downloads
    # while the raw SRA reads stay blocked.
    return [make_repository_file_record("SRA-runinfo", "sra_eutils", efetch, label=f"runinfo_{acc}.csv")]


def fetch_github_files(record: Dict[str, object], session: requests.Session) -> List[Dict[str, object]]:
    """GitHub contents API: reject code repos entirely; harvest data/ only from data repos."""
    url = str(record.get("url") or record.get("accession") or "")
    match = re.search(r"github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)", url)
    if not match:
        return []
    owner, repo = match.group(1), re.sub(r"\.git$", "", match.group(2))
    headers = {"Accept": "application/vnd.github+json"}
    token = os.getenv("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    api = f"https://api.github.com/repos/{owner}/{repo}/contents"
    try:
        resp = session.get(f"{api}/", timeout=20, headers=headers)
        resp.raise_for_status()
        entries = resp.json()
    except Exception as exc:
        print(f"   [Repo] GitHub contents failed: {owner}/{repo} ({exc})")
        return []
    if not isinstance(entries, list):
        return []
    classification = github_contents_classification(entries, repo_url=f"https://github.com/{owner}/{repo}")
    if classification.get("rejected_reason"):
        print(f"   [Repo] GitHub data/ rejected: {owner}/{repo} — {classification['rejected_reason']}")
        _NON_DATA_REPO_RECORDS.add(github_repo_signature(owner, repo))
    results: List[Dict[str, object]] = []

    def _emit_file(entry: Dict[str, object], label: str) -> None:
        dl = entry.get("download_url")
        name = str(entry.get("name") or "")
        if isinstance(dl, str) and dl and Path(name).suffix.lower() in PARSEABLE_EXTENSIONS | {".zip", ".gz"}:
            results.append(make_repository_file_record("GitHub", "github_api", dl, label=label))

    # Top-level data files only when this is NOT primarily a code repo.
    if not classification["is_code_repo"]:
        for entry in entries:
            if isinstance(entry, dict) and entry.get("type") == "file":
                _emit_file(entry, str(entry.get("name") or ""))
    # Always recurse the recognized data directories (even in code repos).
    for data_dir in classification["data_dirs"]:
        try:
            dr = session.get(f"{api}/{data_dir}", timeout=20, headers=headers)
            dr.raise_for_status()
            for entry in dr.json():
                if isinstance(entry, dict) and entry.get("type") == "file":
                    _emit_file(entry, f"{data_dir}/{entry.get('name')}")
        except Exception as exc:
            print(f"   [Repo] GitHub data-dir failed: {owner}/{repo}/{data_dir} ({exc})")
    return dedupe_link_records(results)


def fetch_ornl_files(record: Dict[str, object], session: requests.Session) -> List[Dict[str, object]]:
    """ORNL/CBI LabKey WebDAV resolver (validated on one dataset; degrades safely)."""
    landing = str(record.get("datacite_url") or record.get("url") or "")
    if "labkey.ornl.gov" not in landing.lower():
        accession = clean_repository_token(str(record.get("accession") or ""))
        if not accession or not accession.startswith("10."):
            return []
        try:
            resp = session.get(f"https://doi.org/{accession}", timeout=20, allow_redirects=True)
            resp.raise_for_status()
            landing = str(resp.url)
        except Exception as exc:
            print(f"   [Repo] ORNL DOI resolve failed: {accession} ({exc})")
            return []
    match = re.search(r"labkey\.ornl\.gov/(.+?)/project-begin", landing)
    if "labkey.ornl.gov" not in landing.lower() or not match:
        return []
    container = match.group(1).strip("/")
    webdav = f"https://labkey.ornl.gov/_webdav/{container}/%40files/?method=JSON"
    try:
        resp = session.get(webdav, timeout=20, headers={"Accept": "application/json"})
        resp.raise_for_status()
        listing = resp.json()
    except Exception as exc:
        print(f"   [Repo] ORNL WebDAV failed: {webdav} ({exc})")
        return []
    results: List[Dict[str, object]] = []
    for entry in (listing.get("files") or []):
        href = entry.get("href") or entry.get("id")
        name = str(entry.get("text") or entry.get("name") or "")
        if not href or entry.get("collection"):
            continue
        if Path(name).suffix.lower() in PARSEABLE_EXTENSIONS | {".zip", ".gz", ".vcf"}:
            full = href if str(href).startswith("http") else f"https://labkey.ornl.gov{href}"
            results.append(make_repository_file_record("ORNL", "ornl_webdav", full, label=name))
    return dedupe_link_records(results)


def resolve_repository_files(data_links: List[Dict[str, object]]) -> List[Dict[str, object]]:
    session = make_http_session()
    results: List[Dict[str, object]] = []
    seen_sra: set = set()
    try:
        for record in data_links:
            repository = str(record.get("repository") or "")
            if repository == "Dryad":
                results.extend(fetch_dryad_files(record, session))
            elif repository == "Zenodo":
                results.extend(fetch_zenodo_files(record, session))
            elif repository == "Figshare":
                results.extend(fetch_figshare_files(record, session))
            elif repository in {"SRA", "BioProject", "ENA"}:
                key = str(record.get("accession") or "").upper()
                if key and key not in seen_sra:
                    seen_sra.add(key)
                    results.extend(fetch_sra_runinfo(record.get("accession"), session))
            elif repository == "GitHub":
                results.extend(fetch_github_files(record, session))
            elif "oak ridge" in str(record.get("datacite_publisher") or "").lower():
                results.extend(fetch_ornl_files(record, session))
    finally:
        session.close()
    return dedupe_link_records(results)

EUROPEPMC_REST = "https://www.ebi.ac.uk/europepmc/webservices/rest"
EUROPEPMC_SEARCH = f"{EUROPEPMC_REST}/search"


def parse_europepmc_search(search_json: Dict[str, object]) -> Optional[Dict[str, object]]:
    """Extract the first PMCID + open-access flag from a Europe PMC search response.

    Pure (no network). Returns {"pmcid": str, "is_open_access": bool} for the
    first result carrying a PMCID, else None.
    """
    result_list = (search_json or {}).get("resultList")
    results = (result_list or {}).get("result") if isinstance(result_list, dict) else None
    for entry in results or []:
        if not isinstance(entry, dict):
            continue
        pmcid = entry.get("pmcid")
        if pmcid:
            return {
                "pmcid": str(pmcid),
                "is_open_access": str(entry.get("isOpenAccess") or "").strip().upper() == "Y",
            }
    return None


def europepmc_file_records(pmcid: str) -> List[Dict[str, object]]:
    """Build the two Europe PMC repository_file records for a PMCID.

    fullTextXML (JATS article body, application/xml) is preferred over the PMC
    pdf hotlink, which returns an HTML interstitial; supplementaryFiles is the
    application/zip supplement bundle (the OUP supplement that 403s on the
    publisher is served here for free).
    """
    base = f"{EUROPEPMC_REST}/{pmcid}"
    return [
        make_repository_file_record(
            "EuropePMC", "europepmc_api", f"{base}/fullTextXML", label="europepmc_fulltext_xml"
        ),
        make_repository_file_record(
            "EuropePMC", "europepmc_api", f"{base}/supplementaryFiles", label="europepmc_supplementary_files"
        ),
    ]


def resolve_europepmc_files(
    doi: str, session: Optional[requests.Session] = None
) -> List[Dict[str, object]]:
    """Resolve a DOI to Europe PMC fullTextXML + supplementaryFiles records.

    Free OA channel — recovers open-access full text + supplements even when the
    publisher 403s. Only emits records when the article is open access in PMC.
    Degrades to [] on any network/parse error.
    """
    if not doi:
        return []
    owns_session = session is None
    session = session or make_http_session()
    try:
        resp = session.get(
            EUROPEPMC_SEARCH,
            params={"query": f"DOI:{doi}", "format": "json", "resultType": "core"},
            timeout=20,
            headers={"Accept": "application/json"},
        )
        resp.raise_for_status()
        data = resp.json()
    except Exception as exc:
        print(f"   [Repo] Europe PMC search failed: {doi} ({exc})")
        return []
    finally:
        if owns_session:
            try:
                session.close()
            except Exception:
                pass
    parsed = parse_europepmc_search(data)
    if not parsed or not parsed.get("pmcid"):
        print(f"   [Repo] Europe PMC: no PMCID for {doi}")
        return []
    if not parsed.get("is_open_access"):
        print(f"   [Repo] Europe PMC: {parsed['pmcid']} is not open access — skipping")
        return []
    print(f"   [Repo] Europe PMC: {parsed['pmcid']} open access — emitting fullTextXML + supplementaryFiles")
    return europepmc_file_records(str(parsed["pmcid"]))


DATACITE_API = "https://api.datacite.org/dois"
DATA_RESOURCE_TYPES = {"dataset", "collection"}
_DATACITE_CACHE: Dict[str, Dict[str, object]] = {}


def classify_datacite_response(payload: Dict[str, object]) -> Dict[str, object]:
    """Pure: extract resourceTypeGeneral / publisher / url + is_data_deposit flag."""
    attrs = ((payload or {}).get("data") or {}).get("attributes") or {}
    types = attrs.get("types") or {}
    rtg = str(types.get("resourceTypeGeneral") or "").strip()
    return {
        "resource_type_general": rtg or None,
        "publisher": attrs.get("publisher"),
        "url": attrs.get("url"),
        "is_data_deposit": rtg.lower() in DATA_RESOURCE_TYPES,
    }


def resolve_and_classify_doi(doi: str, session: Optional[requests.Session] = None) -> Dict[str, object]:
    """Classify a DOI via DataCite: dataset vs software vs article (404).

    Returns {status, resource_type_general, publisher, url, is_data_deposit, doi}
    where status is one of dataset/software/text/.../not_a_deposit/error. Cached
    by DOI; degrades to status='error' (keep-on-failure) on any exception.
    """
    doi = normalize_doi(doi) or ""
    if not doi:
        return {"status": "error", "resource_type_general": None, "is_data_deposit": False, "doi": doi}
    if doi in _DATACITE_CACHE:
        return _DATACITE_CACHE[doi]
    owns = session is None
    session = session or make_http_session()
    try:
        resp = session.get(f"{DATACITE_API}/{doi}", timeout=20, headers={"Accept": "application/vnd.api+json"})
        if getattr(resp, "status_code", None) == 404:
            out = {"status": "not_a_deposit", "resource_type_general": None, "is_data_deposit": False, "doi": doi}
        else:
            resp.raise_for_status()
            classified = classify_datacite_response(resp.json())
            rtg = (classified["resource_type_general"] or "").lower()
            status = "dataset" if classified["is_data_deposit"] else (rtg or "other")
            out = {"status": status, **classified, "doi": doi}
    except Exception as exc:
        print(f"   [DataCite] classify failed for {doi}: {exc}")
        out = {"status": "error", "resource_type_general": None, "is_data_deposit": False, "doi": doi}
    finally:
        if owns:
            try:
                session.close()
            except Exception:
                pass
    _DATACITE_CACHE[doi] = out
    return out


def classify_deposit_dois(
    data_links: List[Dict[str, object]], session: Optional[requests.Session] = None
) -> List[Dict[str, object]]:
    """Gate generic/unknown DOI deposit records through DataCite.

    Records whose repository is already known (Dryad/Zenodo/Figshare/…) pass
    through untouched. Generic DataDeposit/Unknown DOI records are classified:
    kept (and annotated with resource_type_general + datacite_publisher) when a
    Dataset/Collection, dropped when Software/Text/article-404. On DataCite error
    the record is kept (degrade-safe).
    """
    owns = session is None
    session = session or make_http_session()
    out: List[Dict[str, object]] = []
    try:
        for record in data_links:
            repo = str(record.get("repository") or "")
            accession = str(record.get("accession") or "")
            if repo not in {"DataDeposit", "Unknown", ""} or not accession.startswith("10."):
                out.append(record)
                continue
            verdict = resolve_and_classify_doi(accession, session)
            if verdict["status"] in {"dataset", "error"}:
                if verdict.get("resource_type_general"):
                    record = {
                        **record,
                        "resource_type_general": verdict.get("resource_type_general"),
                        "datacite_publisher": verdict.get("publisher"),
                    }
                out.append(record)
            else:
                print(f"   [DataCite] dropping non-data DOI {accession} ({verdict['status']})")
    finally:
        if owns:
            try:
                session.close()
            except Exception:
                pass
    return out


def is_wiley_tdm_url(url: str) -> bool:
    lowered = (url or "").lower()
    return "api.wiley.com" in lowered and "/tdm" in lowered


def wiley_tdm_request_headers(url: str, token: Optional[str]) -> Dict[str, str]:
    """The Wiley-TDM-Client-Token header for a Wiley TDM endpoint, when a token is
    configured. Only unlocks content the institution subscribes to."""
    if token and is_wiley_tdm_url(url):
        return {"Wiley-TDM-Client-Token": token}
    return {}


def dryad_bearer_headers(url: str, token: Optional[str]) -> Dict[str, str]:
    """Authorization: Bearer header for datadryad.org downloads, when a token is set.

    Dryad's v2 API gates file downloads behind a bearer token even for public data.
    """
    if token and "datadryad.org" in (url or "").lower():
        return {"Authorization": f"Bearer {token}"}
    return {}


DRYAD_OAUTH_URL = "https://datadryad.org/oauth/token"
_DRYAD_TOKEN_CACHE: Dict[str, Optional[str]] = {"token": None}


def get_dryad_bearer_token() -> Optional[str]:
    """Resolve a Dryad API bearer token: a pre-minted DRYAD_TOKEN if set, else
    auto-mint from DRYAD_CLIENT_ID/SECRET via OAuth client-credentials (cached for
    the process). The API path is not AWS-WAF-walled, so this is the clean way
    past the website's WAF bot challenge. Returns None when no creds are present
    or the mint fails (→ honest manual-pull)."""
    if DRYAD_TOKEN:
        return DRYAD_TOKEN
    if not (DRYAD_CLIENT_ID and DRYAD_CLIENT_SECRET):
        return None
    if _DRYAD_TOKEN_CACHE["token"]:
        return _DRYAD_TOKEN_CACHE["token"]
    try:
        resp = requests.post(
            DRYAD_OAUTH_URL,
            data={
                "grant_type": "client_credentials",
                "client_id": DRYAD_CLIENT_ID,
                "client_secret": DRYAD_CLIENT_SECRET,
            },
            headers={"Accept": "application/json"},
            timeout=20,
        )
        resp.raise_for_status()
        token = resp.json().get("access_token")
    except Exception as exc:
        print(f"   [Dryad] OAuth token mint failed: {exc}")
        return None
    _DRYAD_TOKEN_CACHE["token"] = token
    return token


def springer_oa_url(doi: str, key: str) -> str:
    return f"https://api.springernature.com/openaccess/jats?q=doi:{doi}&api_key={key}"


def elsevier_fulltext_url(doi: str) -> str:
    return f"https://api.elsevier.com/content/article/doi/{doi}"


def resolve_publisher_tdm(doi: str, publisher: str, session: Optional[requests.Session] = None) -> List[Dict[str, object]]:
    """Env-gated Springer-OA / Elsevier full-text adapters (forward-looking).

    Returns full-text JATS/article records only when the matching API key is set;
    a graceful no-op otherwise. Elsevier full text needs institutional
    entitlement — the key alone yields abstract-only.
    """
    doi = normalize_doi(doi) or ""
    if not doi:
        return []
    pub = (publisher or "").lower()
    results: List[Dict[str, object]] = []
    if SPRINGER_OA_KEY and any(tok in pub for tok in ("springer", "biomed central", "bmc")):
        results.append(make_repository_file_record(
            "Springer", "springer_oa", springer_oa_url(doi, SPRINGER_OA_KEY), label="springer_jats"))
    if ELSEVIER_API_KEY and "elsevier" in pub:
        results.append(make_repository_file_record(
            "Elsevier", "elsevier_tdm", elsevier_fulltext_url(doi), label="elsevier_fulltext"))
    return results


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

_REFERENCE_HEADING = re.compile(
    r"(?im)^\s*(?:References|Bibliography|Literature\s+Cited|Works\s+Cited|"
    r"References\s+Cited)\s*$"
)
# Generic data-DOI catch-all — only ever applied within the Data-Availability
# span (never whole-body), where it cannot sweep up article/reference DOIs.
_GENERIC_DATA_DOI = re.compile(r"(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)")


def strip_reference_span(text: str) -> str:
    """Drop everything from a References/Bibliography heading onward.

    Used before whole-body accession scanning so DOIs cited in the reference
    list are not mined as data deposits.
    """
    if not text:
        return text or ""
    match = _REFERENCE_HEADING.search(text)
    if not match:
        return text
    return text[: match.start()]


def extract_data_availability_references(das_text: str) -> List[Dict[str, object]]:
    """Extract accessions from a Data-Availability-statement span.

    Applies the specific REPO_PATTERNS plus a generic data-DOI catch-all (safe
    here because the span excludes the reference list), tags each record with
    source='data_availability_statement' and the sentence it appeared in.
    """
    if not das_text:
        return []
    sentences = re.split(r"(?<=[.!?])\s+", das_text)
    patterns = list(REPO_PATTERNS) + [("DataDeposit", "data_archive", _GENERIC_DATA_DOI.pattern)]
    results: List[Dict[str, object]] = []
    seen = set()
    for repo, record_type, pattern in patterns:
        for match in re.finditer(pattern, das_text, re.IGNORECASE):
            token = clean_repository_token(match.group(1) if match.lastindex else match.group(0))
            if not token:
                continue
            key = (repo, token.lower())
            if key in seen:
                continue
            seen.add(key)
            url = f"https://doi.org/{token}" if token.startswith("10.") else None
            record = build_link_record(repo, record_type, token, "data_availability_statement", url)
            record["source"] = "data_availability_statement"
            record["context_sentence"] = next(
                (s.strip() for s in sentences if token in s), None
            )
            results.append(record)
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

# Real JATS puts the file reference on a nested <media>, not on the
# <supplementary-material> element itself:
#     <supplementary-material content-type="local-data" id="SM1">
#       <media xlink:href="Table_1.docx" .../>
#     </supplementary-material>
# Verified against Europe PMC's fullTextXML for PMC6997551 (piot-2020), which
# carries five such elements. Both forms are accepted: href on the element (used
# by some publishers) and href on any descendant.
_JATS_SUPPL_BLOCK = re.compile(
    r"<(?:inline-)?supplementary-material\b[^>]*?(?:/>|>.*?</(?:inline-)?supplementary-material\s*>)",
    re.IGNORECASE | re.DOTALL,
)
_XLINK_HREF = re.compile(r"xlink:href\s*=\s*[\"']([^\"']+)[\"']", re.IGNORECASE)

_LINK_SCANNABLE_CONTENT_TYPES = ("text/html", "application/xml", "text/xml", "application/xhtml")


def is_link_scannable_content_type(content_type: Optional[str]) -> bool:
    """True when a downloaded file should be re-scanned for further links.

    Previously the acquisition second pass keyed on ``content_type == "text/html"``
    exactly, so a Europe PMC ``fullTextXML`` — served as application/xml and the one
    artifact that carries a machine-readable supplement manifest — was downloaded and
    never scanned. 8 of the 19 distinct corpus studies have a PMCID and therefore get
    that XML on a live run.
    """
    if not content_type:
        return False
    lowered = str(content_type).split(";")[0].strip().lower()
    return lowered in _LINK_SCANNABLE_CONTENT_TYPES


def extract_supplementary_material_hrefs(path: Path, base_url: str) -> List[Dict[str, object]]:
    """Pull `<supplementary-material xlink:href>` targets out of a JATS document.

    This is the publisher-standard way a full-text record names its own supplementary
    files, and nothing in the pipeline read it: the acquisition stage would download an
    article's full text, and the file-enrichment subagent would then raise an
    unresolved_question asking where the supplements were.

    Regex rather than an XML parser on purpose — these documents are frequently
    truncated or malformed in the wild, and a strict parse would yield nothing at all
    from a document whose manifest is perfectly readable.
    """
    try:
        content = path.read_text(encoding="utf-8", errors="ignore")
    except Exception:  # noqa: BLE001 - a bad file must not kill acquisition
        return []
    results: List[Dict[str, object]] = []
    seen = set()
    hrefs: List[str] = []
    for block in _JATS_SUPPL_BLOCK.findall(content):
        hrefs.extend(_XLINK_HREF.findall(block))
    # Europe PMC's JATS names its supplements by BARE FILENAME, and the REST API
    # serves them only as one bundled /supplementaryFiles zip — which
    # resolve_europepmc_files already fetches. Resolving a relative href against
    # that base yields .../PMC6997551/Table_1.docx, which 404s (verified live).
    # So relative hrefs are dropped for this base; absolute ones still count.
    pmc_rest_base = "europepmc/webservices/rest" in (base_url or "").lower()
    for href in hrefs:
        target = html.unescape(str(href).strip())
        if not target:
            continue
        if pmc_rest_base and not target.lower().startswith(("http://", "https://")):
            continue
        absolute = urljoin(base_url, target)
        if not absolute.startswith(("http://", "https://")):
            continue
        if absolute.lower() in seen:
            continue
        seen.add(absolute.lower())
        results.append({
            "url": absolute,
            "kind": "supplemental_candidate",
            "category": "supplemental",
            "source": "jats_supplementary",
            "label": f"jats_supplementary_material:{Path(target).name}",
        })
    return results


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

class PoliteSession(requests.Session):
    """requests.Session with a per-host politeness throttle.

    Spaces requests to the same host by at least PER_HOST_MIN_INTERVAL (default
    DEFAULT_HOST_MIN_INTERVAL) seconds within this session's lifetime. The delay
    decision is the pure helpers.host_throttle_delay; only the sleep + clock read
    live here.
    """

    def __init__(self) -> None:
        super().__init__()
        self._last_request: Dict[str, float] = {}

    def request(self, method, url, *args, **kwargs):  # type: ignore[override]
        host = urlparse(str(url)).netloc.lower()
        if host:
            min_interval = PER_HOST_MIN_INTERVAL.get(host, DEFAULT_HOST_MIN_INTERVAL)
            delay = host_throttle_delay(self._last_request, host, time.monotonic(), min_interval)
            if delay > 0:
                time.sleep(delay)
            self._last_request[host] = time.monotonic()
        return super().request(method, url, *args, **kwargs)


def make_http_session() -> requests.Session:
    session = PoliteSession()
    session.headers.update(HTTP_HEADERS)
    if Retry is not None:
        # respect_retry_after_header=False: a batch ingest must never sleep on a
        # hostile/misconfigured Retry-After (urllib3's default cap is hours). The
        # small bounded backoff_factor (0/2/4s) provides spacing instead.
        retry = Retry(
            total=HTTP_RETRY_TOTAL,
            backoff_factor=HTTP_RETRY_BACKOFF_FACTOR,
            status_forcelist=list(HTTP_RETRY_STATUS_FORCELIST),
            allowed_methods=frozenset({"GET", "HEAD"}),
            respect_retry_after_header=False,
            raise_on_status=False,
        )
        adapter = HTTPAdapter(max_retries=retry)
        session.mount("https://", adapter)
        session.mount("http://", adapter)
    return session

def _oa_location_rank(location: Dict[str, object]) -> int:
    """Rank an Unpaywall oa_location so repository-hosted copies (OSTI/PMC) are
    tried before publisher-hosted ones, which are more likely to be gated."""
    host = str((location or {}).get("host_type") or "").lower()
    if host == "repository":
        return 0
    if host == "publisher":
        return 1
    return 2


def build_publisher_links(crossref_links: List[Dict[str, object]], unpaywall_data: Optional[Dict[str, object]]) -> List[Dict[str, object]]:
    results: List[Dict[str, object]] = []
    seen = set()
    unpaywall = unpaywall_data or {}
    oa_locations = unpaywall.get("oa_locations")
    if isinstance(oa_locations, list) and oa_locations:
        # Emit one candidate per OA location, repository PDFs first. The final
        # fetch order is decided by download_related_files' download_priority
        # (which already ranks repository/landing links ahead of publisher PDFs);
        # this ordering keeps the repository copy ahead when priorities tie.
        # sorted() is stable → preserves Unpaywall's own order within each bucket.
        ranked = sorted(
            (loc for loc in oa_locations if isinstance(loc, dict)),
            key=_oa_location_rank,
        )
        for loc in ranked:
            url = loc.get("url_for_pdf") or loc.get("url")
            if not isinstance(url, str) or not url:
                continue
            key = url.lower()
            if key in seen:
                continue
            seen.add(key)
            results.append(
                {
                    "url": url,
                    "source": "unpaywall",
                    "content_type": mimetypes.guess_type(url)[0],
                    "content_version": loc.get("version"),
                    "host_type": loc.get("host_type"),
                    **classify_link(url, source="unpaywall", label="oa_location"),
                }
            )
    else:
        # Legacy shape: only best_oa_url available.
        best_oa_url = unpaywall.get("best_oa_url")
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
    if is_rejected_repository_url(url, _NON_DATA_REPO_RECORDS):
        return False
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

    if (is_wiley_tdm_url(source_url) or is_wiley_tdm_url(final_url)) and not WILEY_TDM_TOKEN:
        manual_pull_reason = "requires Wiley TDM token (subscribed content)"
        priority = "medium"
        target_subdir = "files/publisher"
    elif ("datadryad.org" in (source_url + final_url).lower()) and status_code == 401 and not get_dryad_bearer_token():
        manual_pull_reason = "requires Dryad API bearer token (set DRYAD_CLIENT_ID/SECRET)"
        priority = "high"
        target_subdir = "files/data"
    elif category == "supplemental" and kind == "supplemental_candidate":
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

def evaluate_download_gate(*, ext: str, content_type: Optional[str], category: str) -> Optional[str]:
    """Decide whether a download is allowed from its declared extension/content-type.

    Returns None when accepted, else a short rejection reason. Accepts when the
    extension is in ALLOWED_DOWNLOAD_EXTENSIONS OR the content-type is in
    ALLOWED_DOWNLOAD_CONTENT_TYPES. The legacy "archive blocked for data category"
    hard-block is intentionally dropped — archives are now accepted, paired with
    the post-download magic-byte sniff and the MAX_DOWNLOAD_BYTES backstop.

    `category` is accepted for interface stability (callers pass it) but no
    longer gates archives.
    """
    ext = (ext or "").lower()
    ct = ((content_type or "").lower() or None)
    if ext in ALLOWED_DOWNLOAD_EXTENSIONS:
        return None
    if ct in ALLOWED_DOWNLOAD_CONTENT_TYPES:
        return None
    return f"unsupported content type: {ct or 'unknown'}"


HTML_CONTENT_TYPES = {"text/html", "application/xhtml+xml"}
# Canonical on-disk extension for a sniffed kind, used to correct an ambiguous
# octet-stream download so extension-based dispatch / archive extraction work.
_SNIFF_EXTENSION = {"pdf": ".pdf", "zip": ".zip", "gzip": ".gz", "bzip2": ".bz2", "xml": ".xml"}


def reconcile_magic_bytes(
    declared_content_type: Optional[str], sniffed: Optional[str]
) -> Tuple[Optional[str], Optional[str]]:
    """Reconcile a declared content-type against the sniffed leading bytes.

    Returns (reject_reason, effective_kind):
    - sniffed is None  -> (None, None): no signal, keep as declared.
    - sniffed == "html": legitimate only when the declared type is HTML-ish;
      otherwise the payload is a mislabeled HTML error/interstitial page and is
      rejected (this is what makes octet-stream acceptance safe).
    - any binary signature (pdf/zip/gzip/bzip2/xml): accepted, with the sniffed
      kind returned so callers can re-route an ambiguous octet-stream download.
    """
    if not sniffed:
        return None, None
    ct = (declared_content_type or "").lower()
    if sniffed == "html":
        if ct in HTML_CONTENT_TYPES:
            return None, "html"
        return "mislabeled HTML error page (declared non-HTML)", None
    return None, sniffed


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
    request_headers = {
        "Referer": url,
        **wiley_tdm_request_headers(url, WILEY_TDM_TOKEN),
        **dryad_bearer_headers(url, get_dryad_bearer_token()),
    }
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
    gate_reason = evaluate_download_gate(ext=ext, content_type=content_type, category=category)
    if gate_reason:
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
            "error": gate_reason,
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
    first_bytes = b""
    with open(dest_path, "wb") as fh:
        for chunk in resp.iter_content(chunk_size=8192):
            if chunk:
                if not first_bytes:
                    first_bytes = bytes(chunk[:512])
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
    if not first_bytes:
        try:
            dest_path.unlink()
        except Exception:
            pass
        print(f"   [Files] Skipped empty response body: {url}")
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
            "error": "empty response body",
        }
        manual_pull = classify_manual_pull_candidate(failure)
        failure["manual_pull_required"] = bool(manual_pull)
        if manual_pull:
            failure["manual_pull_reason"] = manual_pull["manual_pull_reason"]
            failure["manual_pull_priority"] = manual_pull["manual_pull_priority"]
            failure["target_subdir"] = manual_pull["target_subdir"]
        return None, failure
    # Post-download magic-byte reconciliation: reject mislabeled HTML error/
    # interstitial pages (makes octet-stream acceptance safe) and re-route an
    # ambiguous octet-stream download to its true kind.
    sniffed = sniff_magic_bytes(first_bytes)
    reject_reason, effective_kind = reconcile_magic_bytes(content_type, sniffed)
    if reject_reason:
        try:
            dest_path.unlink()
        except Exception:
            pass
        print(f"   [Files] Skipped {reject_reason}: {url}")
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
            "error": reject_reason,
        }
        manual_pull = classify_manual_pull_candidate(failure)
        failure["manual_pull_required"] = bool(manual_pull)
        if manual_pull:
            failure["manual_pull_reason"] = manual_pull["manual_pull_reason"]
            failure["manual_pull_priority"] = manual_pull["manual_pull_priority"]
            failure["target_subdir"] = manual_pull["target_subdir"]
        return None, failure
    # When the on-disk suffix is genuinely ambiguous (empty or .bin) and the
    # bytes reveal a concrete kind, correct the extension so downstream dispatch
    # and archive extraction find the file. Crucially, do NOT rewrite a real
    # office/table/document extension (.xlsx/.docx/.ods are ZIP-based and sniff
    # as "zip" — rewriting them to .zip would break table/docx summarization).
    if effective_kind and dest_path.suffix.lower() in {"", ".bin"}:
        want_ext = _SNIFF_EXTENSION.get(effective_kind)
        if want_ext and dest_path.suffix.lower() != want_ext:
            corrected = dest_path.with_suffix(want_ext)
            n = 1
            while corrected.exists():
                corrected = dest_path.with_name(f"{dest_path.stem}_{n}{want_ext}")
                n += 1
            dest_path.rename(corrected)
            dest_path = corrected
    # Bot-challenge / interstitial scan: run for declared HTML AND for any
    # download whose bytes are not a confirmed binary (octet-stream challenge
    # pages don't sniff as HTML but still carry bot markers).
    could_be_text = content_type == "text/html" or effective_kind not in {"pdf", "zip", "gzip", "bzip2"}
    if could_be_text and is_bot_challenge_file(dest_path):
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
    elif str(record.get("kind")) == "publisher_pdf" or (category == "publisher" and (effective_kind == "pdf" or content_type == "application/pdf")):
        # Publisher-category PDFs include OA repository copies (OSTI servlets/purl)
        # whose URL lacks a .pdf extension, so the magic-byte kind is what types them.
        artifact_type = "article_pdf"
    elif str(record.get("kind")) == "publisher_xml" or (category == "publisher" and effective_kind == "xml"):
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
        "archive_kind": archive_kind_from_name(dest_path.name),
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
        if is_link_scannable_content_type(item.get("content_type")):
            local_path = item.get("local_path")
            final_url = item.get("final_url") or item.get("source_url")
            if isinstance(local_path, str) and isinstance(final_url, str):
                discovered_from_html.extend(extract_links_from_html_file(Path(local_path), final_url))
                discovered_from_repository_html.extend(extract_links_from_repository_html_file(Path(local_path), final_url))
                # JATS <supplementary-material> — the publisher-standard manifest. Nothing
                # read it before, so acquisition downloaded an article's full text and the
                # subagent then asked where the supplements were.
                discovered_from_html.extend(
                    extract_supplementary_material_hrefs(Path(local_path), final_url)
                )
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
