from __future__ import annotations

import argparse
import datetime as dt
import json
import mimetypes
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import docx  # type: ignore
import fitz  # type: ignore
import requests  # type: ignore
from rapidfuzz import fuzz  # type: ignore
from dotenv import load_dotenv

load_dotenv()

try:
    from .artifact import (
        build_publisher_links,
        classify_deposit_dois,
        classify_manual_pull_candidate,
        classify_url,
        dedupe_link_records,
        dedupe_manual_pull_candidates,
        download_related_files,
        extract_crossref_relations,
        extract_data_availability_references,
        extract_repository_accessions,
        extract_supplemental_links,
        load_staged_files,
        resolve_europepmc_files,
        resolve_publisher_tdm,
        resolve_repository_files,
        sha256_file,
        strip_reference_span,
        summarize_link_counts,
    )
    from .config import (
        FIGURE_CAPTION_PATTERN,
        FUZZY_THRESHOLD,
        HEADER_REGEX,
        HTTP_HEADERS,
        PARSEABLE_EXTENSIONS,
        SECTION_ALIASES,
        SECTIONS_LIST,
        SUPPORTED_EXTENSIONS,
        UNPAYWALL_EMAIL,
    )
    from .helpers import (
        clean_text,
        dedupe_preserve_order,
        ensure_directory,
        extract_doi,
        extract_urls,
        guess_title,
        normalize_label_text,
        slugify,
        strip_html_tags,
        strip_markdown,
        token_count,
        truncate_to_tokens,
        write_json,
    )
except ImportError:
    from artifact import (
        build_publisher_links,
        classify_deposit_dois,
        classify_manual_pull_candidate,
        classify_url,
        dedupe_link_records,
        dedupe_manual_pull_candidates,
        download_related_files,
        extract_crossref_relations,
        extract_data_availability_references,
        extract_repository_accessions,
        extract_supplemental_links,
        load_staged_files,
        resolve_europepmc_files,
        resolve_publisher_tdm,
        resolve_repository_files,
        sha256_file,
        strip_reference_span,
        summarize_link_counts,
    )
    from config import (
        FIGURE_CAPTION_PATTERN,
        FUZZY_THRESHOLD,
        HEADER_REGEX,
        HTTP_HEADERS,
        PARSEABLE_EXTENSIONS,
        SECTION_ALIASES,
        SECTIONS_LIST,
        SUPPORTED_EXTENSIONS,
        UNPAYWALL_EMAIL,
    )
    from helpers import (
        clean_text,
        dedupe_preserve_order,
        ensure_directory,
        extract_doi,
        extract_urls,
        guess_title,
        normalize_label_text,
        slugify,
        strip_html_tags,
        strip_markdown,
        token_count,
        truncate_to_tokens,
        write_json,
    )

def _build_files_manifest(
    *,
    doc_slug: str,
    discovered_links: list[dict],
    downloaded_files: list[dict],
    download_attempts: list[dict],
) -> dict:
    """Bucket discovered links into auto_fetched / needs_manual_pull / unfetchable."""
    auto_fetched = []
    for d in downloaded_files:
        auto_fetched.append({
            "url": d.get("source_url"),
            "local_path": d.get("local_path"),
            "category": d.get("category"),
            "sha256": d.get("sha256"),
            "size_bytes": d.get("size_bytes"),
            "content_type": d.get("content_type"),
            "artifact_type": d.get("artifact_type"),
        })

    needs_manual_pull = []
    unfetchable = []
    for f in download_attempts:
        if f.get("manual_pull_required"):
            needs_manual_pull.append({
                "url": f.get("source_url"),
                "suggested_filename": f.get("suggested_filename"),
                "target_subdir": f.get("target_subdir"),
                "reason": f.get("manual_pull_reason"),
                "priority": f.get("manual_pull_priority"),
                "display_label": f.get("display_label"),
            })
        else:
            unfetchable.append({
                "url": f.get("source_url"),
                "status_code": f.get("status_code"),
                "error": f.get("error"),
                "final_url": f.get("final_url"),
            })

    return {
        "doc_slug": doc_slug,
        "auto_fetched": auto_fetched,
        "needs_manual_pull": needs_manual_pull,
        "unfetchable": unfetchable,
        "discovered_link_count": len(discovered_links),
        "summary": {
            "total_discovered": len(discovered_links),
            "auto_fetched": len(auto_fetched),
            "needs_manual_pull": len(needs_manual_pull),
            "unfetchable": len(unfetchable),
        },
    }


def _write_files_manifest(manifest: dict, output_dir: Path, doc_slug: str) -> tuple[Path, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / f"{doc_slug}_files_manifest.json"
    md_path = output_dir / f"{doc_slug}_files_manifest.md"

    json_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False))

    lines = [f"# Files manifest — {doc_slug}", ""]
    s = manifest.get("summary", {})
    lines.append(
        f"**Summary:** discovered={s.get('total_discovered', 0)}, "
        f"auto-fetched={s.get('auto_fetched', 0)}, "
        f"needs-manual={s.get('needs_manual_pull', 0)}, "
        f"unfetchable={s.get('unfetchable', 0)}"
    )
    lines.append("")
    lines.append("## Auto-fetched")
    if manifest.get("auto_fetched"):
        for item in manifest["auto_fetched"]:
            lines.append(f"- [{item.get('category')}] `{item.get('local_path')}` ← {item.get('url')}")
            lines.append(f"  - {item.get('size_bytes')} bytes, sha256={item.get('sha256')}")
    else:
        lines.append("- _(none)_")
    lines.append("")
    lines.append("## Needs manual pull")
    if manifest.get("needs_manual_pull"):
        for item in manifest["needs_manual_pull"]:
            label = item.get("display_label") or item.get("suggested_filename") or "unnamed"
            lines.append(f"- [{item.get('priority', '?')}] **{label}**")
            lines.append(f"  - URL: {item.get('url')}")
            lines.append(f"  - Drop into: `{item.get('target_subdir')}/` as `{item.get('suggested_filename') or '?'}`")
            lines.append(f"  - Reason: {item.get('reason') or 'unknown'}")
    else:
        lines.append("- _(none)_")
    lines.append("")
    lines.append("## Unfetchable")
    if manifest.get("unfetchable"):
        for item in manifest["unfetchable"]:
            err = item.get("error") or f"HTTP {item.get('status_code')}"
            lines.append(f"- {item.get('url')} — {err}")
    else:
        lines.append("- _(none)_")
    lines.append("")

    md_path.write_text("\n".join(lines))
    return json_path, md_path


def _load_staged_files_flat(slug: str, doc_dir: Path, staged_root: Path) -> list[dict]:
    """Load staged files when category dirs live directly under staged_root.

    Mirrors load_staged_files() from harness/pipeline/artifact.py but skips
    the <slug>/ subfolder level. Used when --staged-files-root points at a
    per-study files/ directory (gold_standard layout).

    Returns [] if staged_root does not exist or contains none of the expected
    category subdirs (data/, supplemental/, publisher/).
    """
    if not staged_root.is_dir():
        return []
    categories = ("data", "supplemental", "publisher")
    has_any_category = any((staged_root / c).is_dir() for c in categories)
    if not has_any_category:
        return []

    records: list[dict] = []
    for category in categories:
        cat_dir = staged_root / category
        if not cat_dir.is_dir():
            continue
        for path in sorted(cat_dir.rglob("*")):
            if not path.is_file():
                continue
            try:
                size_bytes = path.stat().st_size
                sha = sha256_file(path)
            except OSError as exc:
                print(f"  [warn] skipping {path}: {exc}", file=sys.stderr)
                continue
            content_type, _ = mimetypes.guess_type(path.name)
            records.append({
                "kind": "staged_file",
                "artifact_type": "supplemental_file",
                "category": category,
                "source": "staged_files_flat",
                "source_url": None,
                "final_url": None,
                "local_path": str(path),
                "content_type": content_type,
                "size_bytes": size_bytes,
                "sha256": sha,
                "repository": None,
                "accession": None,
                "is_parseable_for_llm": path.suffix.lower() in PARSEABLE_EXTENSIONS,
                "staged_source_path": str(path),
            })
    return records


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
    if raw in SECTION_ALIASES:
        return SECTION_ALIASES[raw]
    normalized_raw = _normalize_header_text(raw)

    contained_matches: List[Tuple[int, str]] = []
    for alias, canonical in SECTION_ALIASES.items():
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
    # Polite pool: a contact mailto routes us to CrossRef's faster, less
    # rate-limited request pool.
    url = f"https://api.crossref.org/works/{doi}?mailto={UNPAYWALL_EMAIL}"
    try:
        resp = requests.get(url, timeout=10, headers=HTTP_HEADERS)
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

def parse_unpaywall_response(data: Optional[Dict[str, object]]) -> Dict[str, object]:
    """Normalize a raw Unpaywall JSON response, keeping the full oa_locations array.

    Pure (no network) so it can be unit-tested. Each location is reduced to the
    fields build_publisher_links needs (url / url_for_pdf / host_type / version /
    license) while preserving Unpaywall's ordering.
    """
    data = data or {}
    best = data.get("best_oa_location") or {}
    oa_locations: List[Dict[str, object]] = []
    for loc in data.get("oa_locations") or []:
        if not isinstance(loc, dict):
            continue
        oa_locations.append(
            {
                "url": loc.get("url"),
                "url_for_pdf": loc.get("url_for_pdf"),
                "host_type": loc.get("host_type"),
                "version": loc.get("version"),
                "license": loc.get("license"),
            }
        )
    return {
        "is_oa": bool(data.get("is_oa", False)),
        "oa_status": data.get("oa_status"),
        "best_oa_url": best.get("url_for_pdf") or best.get("url"),
        "best_oa_location": {
            "host_type": best.get("host_type"),
            "license": best.get("license"),
            "url": best.get("url"),
        },
        "oa_locations": oa_locations,
    }


def fetch_unpaywall(doi: str) -> Optional[Dict[str, object]]:
    if not doi:
        return None
    url = f"https://api.unpaywall.org/v2/{doi}?email={UNPAYWALL_EMAIL}"
    try:
        resp = requests.get(url, timeout=10, headers=HTTP_HEADERS)
        if resp.status_code != 200:
            print(f"   [Unpaywall] Failed for {doi}: HTTP {resp.status_code}")
            return None
        return parse_unpaywall_response(resp.json())
    except Exception as exc:
        print(f"   [Unpaywall] Failed for {doi}: {exc}")
        return None

def parse_document(
    path: Path,
    doc_dir: Path,
    *,
    use_staged_files: bool = False,
    staged_files_root: Optional[Path] = None,
    plan_files: bool = False,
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
    # Scan the body for accessions with the reference list removed (so DOIs cited
    # in references aren't mined as data), plus the Data-Availability statement
    # span (where the generic data-DOI catch-all is safe).
    data_links.extend(extract_repository_accessions(strip_reference_span(plain_full)))
    das_text = sections_plain.get("Data Availability") or ""
    if das_text:
        data_links.extend(extract_data_availability_references(das_text))
    data_links.extend(extract_crossref_relations(crossref_extras.get("relations") or {}))
    data_links = dedupe_link_records(data_links)
    # DataCite-gate generic/unknown DOI deposits: drop software/article DOIs,
    # annotate datasets (publisher → host resolver). Live mode only (network).
    if not use_staged_files:
        data_links = classify_deposit_dois(data_links)
    repository_file_links = [] if use_staged_files else resolve_repository_files(data_links)
    # Europe PMC is a free OA fallback: recovers full text + the supplement
    # bundle even when the publisher 403s. Discovery runs in live + plan-files
    # mode (skipped only for pure staged-file runs, which disable downloads).
    europepmc_links = [] if (use_staged_files or not doi) else resolve_europepmc_files(doi)
    # P3 env-gated publisher adapters (Springer-OA / Elsevier): no-op unless a key
    # is set. Wiley TDM is applied at download time in download_file_record.
    tdm_links = [] if (use_staged_files or not doi) else resolve_publisher_tdm(
        doi, str(crossref_extras.get("publisher") or "")
    )
    supplemental_links = extract_supplemental_links(crossref_extras.get("crossref_links") or [])
    discovered_links = dedupe_link_records([
        *publisher_links,
        *supplemental_links,
        *data_links,
        *repository_file_links,
        *europepmc_links,
        *tdm_links,
    ])
    if use_staged_files:
        staged_root = staged_files_root or (path.parent / "files")
        # Try flat layout first (category dirs directly under staged_root); fall back to indexed.
        downloaded_files = _load_staged_files_flat(slugify(path.stem), doc_dir, staged_root)
        if not downloaded_files:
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

    if plan_files:
        manifest = _build_files_manifest(
            doc_slug=slugify(path.stem),
            discovered_links=discovered_links,
            downloaded_files=downloaded_files,
            download_attempts=download_attempts,
        )
        manifest_json, manifest_md = _write_files_manifest(
            manifest, doc_dir, slugify(path.stem)
        )
        print(f"   [Plan]  Manifest JSON: {manifest_json}")
        print(f"   [Plan]  Manifest MD:   {manifest_md}")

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
    write_json(out_path, parsed_doc)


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
    parser.add_argument("--input", "-i", required=True, help="PDF/DOCX/TXT file or directory to parse")
    parser.add_argument("--output-dir", default="outputs", help="Directory to write outputs (default: outputs/)")
    parser.add_argument("--run-name", default=None, help="Optional name to group outputs (defaults to document slug)")
    parser.add_argument(
        "--use-staged-files",
        action="store_true",
        help="Load pre-downloaded files from <input>/files/<document-slug>/ and skip live file downloads.",
    )
    parser.add_argument(
        "--plan-files",
        action="store_true",
        help="Run file discovery and opportunistic auto-fetch, then emit a manifest. "
             "Mutually exclusive with --use-staged-files.",
    )
    parser.add_argument(
        "--staged-files-root",
        default=None,
        help="Override the staged files root (default: sibling 'files' directory next to the input PDFs).",
    )
    args = parser.parse_args()
    if args.plan_files and args.use_staged_files:
        parser.error("--plan-files and --use-staged-files are mutually exclusive")
    return args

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
            plan_files=args.plan_files,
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
