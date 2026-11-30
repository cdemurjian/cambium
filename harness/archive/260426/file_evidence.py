#!/usr/bin/env python3
"""file_evidence.py — Summarize downloaded supplemental files for downstream LLM use.

Reads:  *_ingest.json
Writes: *_file_evidence.json
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from xml.etree import ElementTree as ET

import fitz  # type: ignore


SCRIPT_DIR = Path(__file__).resolve().parent

TABLE_EXTENSIONS = {".csv", ".tsv", ".xlsx", ".xls"}
DOCUMENT_EXTENSIONS = {".pdf"}
MAX_SCAN_ROWS = 12
MAX_PREVIEW_ROWS = 8
MAX_PDF_PAGES = 2

NS_MAIN = {"a": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
NS_REL = {"r": "http://schemas.openxmlformats.org/package/2006/relationships"}


def ensure_directory(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def normalize_header(value: object) -> str:
    text = str(value or "").strip()
    text = re.sub(r"\s+", " ", text)
    return text


def slug_token(value: object) -> str:
    text = normalize_header(value).lower()
    return re.sub(r"[^a-z0-9]+", "_", text).strip("_")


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
    elif ext == ".xlsx":
        data = read_xlsx_table(path)
        sheet_summaries = data["sheet_summaries"]
        notes = []
    elif ext == ".xls":
        sheet_summaries = []
        notes = ["Legacy .xls preview not supported in current environment; file retained for manual follow-up."]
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


def build_file_evidence(parsed_doc: Dict[str, object]) -> Dict[str, object]:
    files = parsed_doc.get("files", {}) or {}
    downloaded = files.get("downloaded_files", []) or []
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
        if ext in TABLE_EXTENSIONS and artifact_type in {"supplemental_file", "repository_file"}:
            tables.append(summarize_table_file(path))
        elif ext in DOCUMENT_EXTENSIONS and artifact_type == "supplemental_file":
            documents.append(summarize_pdf_file(path))
        else:
            skipped.append({
                "local_path": str(path),
                "artifact_type": artifact_type,
                "reason": "not a prioritized supplemental evidence file",
            })
    return {
        "document_id": parsed_doc.get("document_id"),
        "source_ingest": parsed_doc.get("source_path"),
        "supplemental_tables": tables,
        "supplemental_documents": documents,
        "skipped_files": skipped,
        "summary": {
            "table_file_count": len(tables),
            "document_file_count": len(documents),
            "skipped_file_count": len(skipped),
        },
    }


def process_document(doc_dir: Path) -> None:
    ingest_files = sorted(doc_dir.glob("*_ingest.json"))
    if not ingest_files:
        print(f"[file_evidence] No ingest JSON found in {doc_dir}")
        return
    ingest_path = ingest_files[0]
    doc_id = ingest_path.name.replace("_ingest.json", "")
    out_path = doc_dir / f"{doc_id}_file_evidence.json"
    parsed_doc = json.loads(ingest_path.read_text(encoding="utf-8"))
    evidence = build_file_evidence(parsed_doc)
    out_path.write_text(json.dumps(evidence, indent=2, ensure_ascii=False), encoding="utf-8")
    print(
        f"[file_evidence] Wrote {out_path} | "
        f"tables={evidence['summary']['table_file_count']} docs={evidence['summary']['document_file_count']}"
    )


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
