from __future__ import annotations

import csv
import json
import zipfile
from pathlib import Path
from typing import Dict, Iterable, List, Optional
from xml.etree import ElementTree as ET

import fitz  # type: ignore

try:
    from .artifact import (
        classify_headers,
        choose_header_row,
        column_index_from_ref,
        normalize_header,
        parse_xlsx_shared_strings,
        parse_xlsx_sheet_names,
        row_to_record,
        summarize_html_file,
    )
    from .config import HTML_EXTENSIONS, NS_MAIN, NS_ODS
except ImportError:
    from artifact import (
        classify_headers,
        choose_header_row,
        column_index_from_ref,
        normalize_header,
        parse_xlsx_shared_strings,
        parse_xlsx_sheet_names,
        row_to_record,
        summarize_html_file,
    )
    from config import HTML_EXTENSIONS, NS_MAIN, NS_ODS


def ensure_directory(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def load_json(path: Path) -> Dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data: Dict[str, object]) -> None:
    ensure_directory(path.parent)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


MAX_SHEETS_PER_FILE = 8
MAX_ROWS_PER_SHEET = 250
MAX_FULL_ROWS_PER_SHEET = 120
MAX_PREVIEW_ROWS = 8
MAX_CELL_CHARS = 500
MAX_PDF_PAGES = 4
MAX_PDF_CHARS_PER_PAGE = 4000


def _trim_cell(value: object, max_chars: int = MAX_CELL_CHARS) -> str:
    text = normalize_header(value)
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 3].rstrip() + "..."


def _iter_limited(rows: Iterable[List[str]], limit: int) -> List[List[str]]:
    collected: List[List[str]] = []
    for row in rows:
        collected.append([_trim_cell(cell) for cell in row])
        if len(collected) >= limit:
            break
    return collected


def read_delimited_rows(path: Path, delimiter: str, row_limit: int = MAX_ROWS_PER_SHEET) -> List[List[str]]:
    with open(path, "r", encoding="utf-8", errors="ignore", newline="") as handle:
        reader = csv.reader(handle, delimiter=delimiter)
        return _iter_limited(([str(cell) for cell in row] for row in reader), row_limit)


def read_xlsx_sheet_rows(
    zf: zipfile.ZipFile,
    target: str,
    shared_strings: List[str],
    row_limit: int = MAX_ROWS_PER_SHEET,
) -> List[List[str]]:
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
            values[index] = _trim_cell(value)
        if any(values):
            rows.append(values)
        if len(rows) >= row_limit:
            break
    return rows


def read_xlsx_workbook(path: Path, row_limit: int = MAX_ROWS_PER_SHEET) -> List[Dict[str, object]]:
    sheets: List[Dict[str, object]] = []
    with zipfile.ZipFile(path) as zf:
        shared = parse_xlsx_shared_strings(zf)
        for sheet_name, target in parse_xlsx_sheet_names(zf)[:MAX_SHEETS_PER_FILE]:
            sheets.append(
                {
                    "sheet_name": sheet_name,
                    "rows": read_xlsx_sheet_rows(zf, target, shared, row_limit=row_limit),
                }
            )
    return sheets


def _ods_cell_text(cell: ET.Element) -> str:
    text_parts = [node.text or "" for node in cell.findall(".//text:p", NS_ODS)]
    if not text_parts and cell.text:
        text_parts.append(cell.text)
    return _trim_cell(" ".join(part.strip() for part in text_parts if part and part.strip()))


def read_ods_workbook(path: Path, row_limit: int = MAX_ROWS_PER_SHEET) -> List[Dict[str, object]]:
    with zipfile.ZipFile(path) as zf:
        root = ET.fromstring(zf.read("content.xml"))
    sheets: List[Dict[str, object]] = []
    for table in root.findall(".//table:table", NS_ODS)[:MAX_SHEETS_PER_FILE]:
        sheet_name = table.attrib.get(f"{{{NS_ODS['table']}}}name", "Sheet")
        rows: List[List[str]] = []
        for row in table.findall("table:table-row", NS_ODS):
            repeat_rows = int(row.attrib.get(f"{{{NS_ODS['table']}}}number-rows-repeated", "1") or "1")
            values: List[str] = []
            for cell in row.findall("table:table-cell", NS_ODS):
                repeat_cols = int(cell.attrib.get(f"{{{NS_ODS['table']}}}number-columns-repeated", "1") or "1")
                value = _ods_cell_text(cell)
                values.extend([value] * min(repeat_cols, 64))
            if any(values):
                rows.append(values)
            if len(rows) >= row_limit:
                break
            if repeat_rows > 1 and values:
                extra = min(repeat_rows - 1, row_limit - len(rows))
                rows.extend([list(values) for _ in range(extra)])
            if len(rows) >= row_limit:
                break
        sheets.append({"sheet_name": sheet_name, "rows": rows})
    return sheets


def _sheet_context_from_rows(sheet_name: str, rows: List[List[str]]) -> Dict[str, object]:
    if not rows:
        return {
            "sheet_name": sheet_name,
            "row_count_scanned": 0,
            "header_row_index": 0,
            "headers": [],
            "preview_rows": [],
            "full_rows": [],
            "truncated": False,
            "identifier_columns": [],
            "grouping_columns": [],
            "trait_columns": [],
            "marker_columns": [],
            "ignored_columns": [],
        }
    header_row_index = choose_header_row(rows)
    headers = [normalize_header(cell) for cell in rows[header_row_index]]
    data_rows = [row for row in rows[header_row_index + 1 :] if any(normalize_header(cell) for cell in row)]
    preview_rows = [row_to_record(headers, row) for row in data_rows[:MAX_PREVIEW_ROWS]]
    full_row_count = min(len(data_rows), MAX_FULL_ROWS_PER_SHEET)
    full_rows = [row_to_record(headers, row) for row in data_rows[:full_row_count]]
    classes = classify_headers(headers, preview_rows)
    return {
        "sheet_name": sheet_name,
        "row_count_scanned": len(rows),
        "data_row_count_scanned": len(data_rows),
        "header_row_index": header_row_index,
        "headers": headers,
        "preview_rows": preview_rows,
        "full_rows": full_rows,
        "truncated": len(data_rows) > MAX_FULL_ROWS_PER_SHEET,
        **classes,
    }


def preprocess_table_file(path: Path) -> Dict[str, object]:
    ext = path.suffix.lower()
    sheets: List[Dict[str, object]]
    notes: List[str] = []
    if ext == ".csv":
        sheets = [{"sheet_name": path.stem, "rows": read_delimited_rows(path, ",")}]
    elif ext == ".tsv":
        sheets = [{"sheet_name": path.stem, "rows": read_delimited_rows(path, "\t")}]
    elif ext == ".xlsx":
        sheets = read_xlsx_workbook(path)
    elif ext == ".ods":
        sheets = read_ods_workbook(path)
    elif ext == ".xls":
        sheets = []
        notes.append("Legacy .xls full parsing is not supported in the current environment.")
    else:
        sheets = []
        notes.append(f"Unsupported table extension for preprocessing: {ext}")

    sheet_contexts = [_sheet_context_from_rows(sheet["sheet_name"], sheet["rows"]) for sheet in sheets]
    header_pool: List[str] = []
    preview_pool: List[Dict[str, str]] = []
    for sheet in sheet_contexts:
        header_pool.extend(sheet.get("headers", []))
        preview_pool.extend(sheet.get("preview_rows", []))

    header_classes = classify_headers(header_pool, preview_pool)
    return {
        "local_path": str(path),
        "file_name": path.name,
        "file_type": ext.lstrip("."),
        "sheet_contexts": sheet_contexts,
        "identifier_columns": header_classes.get("identifier_columns", []),
        "grouping_columns": header_classes.get("grouping_columns", []),
        "trait_columns": header_classes.get("trait_columns", []),
        "marker_columns": header_classes.get("marker_columns", []),
        "notes": notes,
    }


def preprocess_pdf_file(path: Path) -> Dict[str, object]:
    doc = fitz.open(path)
    pages: List[Dict[str, object]] = []
    for idx, page in enumerate(doc):
        if idx >= MAX_PDF_PAGES:
            break
        text = page.get_text("text")
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        excerpt = "\n".join(lines)[:MAX_PDF_CHARS_PER_PAGE]
        pages.append(
            {
                "page_number": idx + 1,
                "head_lines": lines[:20],
                "text_excerpt": excerpt,
            }
        )
    return {
        "local_path": str(path),
        "file_name": path.name,
        "file_type": "pdf",
        "page_contexts": pages,
    }


def build_file_context(
    file_evidence: Dict[str, object],
    *,
    study_expected_counts: Optional[Dict[str, object]] = None,
) -> Dict[str, object]:
    tables: List[Dict[str, object]] = []
    documents: List[Dict[str, object]] = []
    skipped: List[Dict[str, object]] = []

    for item in file_evidence.get("supplemental_tables", []) or []:
        local_path = item.get("local_path")
        if not isinstance(local_path, str):
            continue
        path = Path(local_path)
        if not path.exists():
            skipped.append({"local_path": local_path, "reason": "missing local file"})
            continue
        entry = preprocess_table_file(path)
        entry["source_url"] = item.get("source_url") or item.get("url") or None  # M23
        tables.append(entry)

    for item in file_evidence.get("supplemental_documents", []) or []:
        local_path = item.get("local_path")
        if not isinstance(local_path, str):
            continue
        path = Path(local_path)
        if not path.exists():
            skipped.append({"local_path": local_path, "reason": "missing local file"})
            continue
        if path.suffix.lower() in HTML_EXTENSIONS:
            # Landing pages / publisher HTML have no pages to walk with fitz —
            # routing them through preprocess_pdf_file would crash the stage.
            # Reuse artifact.py's HTML summarizer instead (C4).
            entry = summarize_html_file(path)
        else:
            entry = preprocess_pdf_file(path)
        entry["source_url"] = item.get("source_url") or item.get("url") or None  # M23
        documents.append(entry)

    # Populate expected_counts only when the caller supplies non-empty counts data.
    _COUNT_KEYS = ("expectedBiologicalMaterialCount", "expectedObservationUnitCount", "expectedCountQuote")
    if study_expected_counts and any(study_expected_counts.get(k) is not None for k in _COUNT_KEYS):
        expected_counts: Optional[Dict[str, object]] = {k: study_expected_counts.get(k) for k in _COUNT_KEYS}
    else:
        expected_counts = None

    result: Dict[str, object] = {
        "document_id": file_evidence.get("document_id"),
        "source_ingest": file_evidence.get("source_ingest"),
        "source_file_evidence": file_evidence.get("source_file_evidence"),
        "supplemental_tables": tables,
        "supplemental_documents": documents,
        "skipped_files": skipped,
        "named_data_deposits": file_evidence.get("named_data_deposits", []) or [],
        "summary": {
            "table_file_count": len(tables),
            "document_file_count": len(documents),
            "skipped_file_count": len(skipped),
            "named_data_deposit_count": len(file_evidence.get("named_data_deposits", []) or []),
        },
    }
    if expected_counts is not None:
        result["expected_counts"] = expected_counts
    return result


def ensure_file_context(doc_dir: Path, doc_id: str) -> Path:
    file_evidence_path = doc_dir / f"{doc_id}_file_evidence.json"
    if not file_evidence_path.exists():
        raise FileNotFoundError(f"File evidence JSON not found: {file_evidence_path}")
    context_path = doc_dir / f"{doc_id}_file_context.json"
    file_evidence = load_json(file_evidence_path)
    file_evidence["source_file_evidence"] = str(file_evidence_path)

    # Load expected-count fields from study output when available (F12b).
    study_path = doc_dir / f"{doc_id}_llm_study.json"
    study_expected_counts: Optional[Dict[str, object]] = None
    if study_path.exists():
        try:
            study_data = load_json(study_path)
            _COUNT_KEYS = ("expectedBiologicalMaterialCount", "expectedObservationUnitCount", "expectedCountQuote")
            candidate = {k: study_data.get(k) for k in _COUNT_KEYS}
            if any(v is not None for v in candidate.values()):
                study_expected_counts = candidate
        except Exception:
            pass  # Malformed study JSON — degrade gracefully

    context = build_file_context(file_evidence, study_expected_counts=study_expected_counts)
    ensure_directory(context_path.parent)
    write_json(context_path, context)
    return context_path


def main() -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Build normalized supplemental file context JSON for harness extraction")
    parser.add_argument("--input", "-i", required=True, help="Document run directory")
    args = parser.parse_args()

    doc_dir = Path(args.input).expanduser().resolve()
    ingest_files = sorted(doc_dir.glob("*_ingest.json"))
    if not ingest_files:
        raise SystemExit(f"No *_ingest.json found in {doc_dir}")
    doc_id = ingest_files[0].name.replace("_ingest.json", "")
    context_path = ensure_file_context(doc_dir, doc_id)
    print(f"[file_context] Wrote {context_path}")


if __name__ == "__main__":
    main()
