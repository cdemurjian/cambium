#!/usr/bin/env python3
"""Structured multi-stage metadata extraction pipeline (v3.2, section-only).



Stages implemented:
    1. Parse scientific documents (PDF/DOCX/TXT) into:
       - metadata
       - section_text: {section_name: long text}
       - token statistics (not sent to the LLM)
    2. Study-level metadata extraction aligned with either:
       - MIAPPE/TPPS checklist (TSV-driven), or
       - Trait-focused field templates (PROMPT_TEMPLATES),
       using Stage-1 JSON as input to the LLM.

No Docling dependency; all parsing is done via PyMuPDF / DOCX / TXT and pure-Python heuristics.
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

import docx  # type: ignore
import fitz  # type: ignore
import requests  # type: ignore
import tiktoken  # type: ignore
from rapidfuzz import fuzz  # type: ignore
from dotenv import load_dotenv
load_dotenv()
from openai import OpenAI  # type: ignore


# ---------------------------------------------------------------------------
# Constants & lightweight helpers
# ---------------------------------------------------------------------------

SUPPORTED_EXTENSIONS = {"pdf", "doc", "docx", "txt", "text"}

SCRIPT_DIR = Path(__file__).resolve().parent
MIAPPE_TSV_PATH = SCRIPT_DIR / "MIAPPE_Checklist_Data_Model.tsv"
STAGE2_PROMPT_PATH = SCRIPT_DIR / "prompts" / "miappe_prompt.txt"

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

PROMPT_TEMPLATES: Dict[str, str] = {
    "Scientific Name": "Extract the scientific name(s) of the species studied in the text. Use binomial nomenclature (e.g., Quercus robur), and include full names only, avoiding abbreviations unless unambiguous.",
    "Genetic Traits": "Extract the names of genes explicitly mentioned in the study. Include gene symbols (e.g., FT, AP1, WRKY70), gene identifiers (e.g., Potri.001G045600), and any standard gene or locus names. Exclude descriptions of methods, markers, or general genetic processes. Focus only on named genes.",
    "Phenotypic Traits": "Extract all phenotypic traits that were measured or evaluated in the study. Include quantitative (e.g., tree height, bud set timing) and qualitative traits (e.g., susceptibility to pathogens, leaf shape). Use full descriptive terms, and avoid duplicating genetic or environmental terms unless the study itself conflates them. Clarify units or measurement context where available. Whenever possible, include the units of measurement (e.g., cm, mm, mmol m⁻² s⁻¹, °C) and a brief description of how or where the sample was taken (e.g., upper canopy sun-exposed leaves, terminal shoot, current-year foliage).",
    "Environmental Traits": "Extract all abiotic environmental variables that were measured, modeled, or analyzed in the study (e.g., precipitation, altitude, temperature, drought). Focus on variables, not locations or habitats. Exclude vague mentions unless they are tied to quantitative analysis. Mention units or data sources (e.g., annual mean temperature from WorldClim).",
    "Traits with Associations": "Identify all traits (genetic, phenotypic, or environmental) that are explicitly reported to have statistically significant associations with other factors, such as SNPs, QTLs, environmental variables, or phenotypes. Include the associated trait and the context (e.g., DBH associated with SNP locus X on chr3). Avoid generic repetitions or vague associations—prefer structured, specific findings.",
    "Genotyping Technology": "Extract all genotyping or sequencing technology details mentioned in the text. This includes platforms (e.g., Illumina HiSeq, PacBio, Oxford Nanopore), sequencing methods (e.g., GBS, RAD-seq, WGS), library preparation protocols (e.g., exome capture, bisulfite conversion), and any associated instruments or machines used. Be comprehensive, and include version numbers or model names where available.",
    "Geolocation": "Extract the geographic location(s) where the study was conducted or samples collected. Include named locations (e.g., states, provinces, countries), specific sites (e.g., rivers, forests, research stations), and coordinates (latitude/longitude) if available. Ensure place names are complete, and use context to infer missing hierarchy when needed (e.g., Oregon → Oregon, USA).",
    "Environment Description": "Extract descriptions of the environment or ecosystem where the study took place. Include habitat types (e.g., boreal forest, riparian zone), land use (e.g., agricultural plot, managed plantation), and climatic or ecological context (e.g., drought-prone, temperate, high-elevation). Clarify temporal/spatial setup if provided (e.g., common garden at Totem Field, 2008–2012).",
    "Genome Assembly": "Extract the reference genome or genome assembly used, if any. Include version numbers or identifiers (e.g., Populus trichocarpa v4.1, TAIR10) and database references if available.",
    "Data Origin": "Determine the source of data used in the study: whether it was generated by the authors (primary data), obtained from repositories or prior studies (referenced data), or both. Use textual clues (e.g., we sampled, data from NCBI, from previous study) to infer the origin. If unclear, state Ambiguous and briefly explain why.",
    "Data Types": "Extract and categorize the types of data used: genotypic (e.g., SNPs, gene sequences), phenotypic (e.g., height, disease resistance), and/or environmental (e.g., soil moisture, climate). Include all that apply.",
    "Experimental Design": "Extract a short description of the experimental design used in the study, including any statistical design where applicable. When possible, map the design to one or more of the following controlled labels: agronomic experimental design, completely randomized design, demonstration strip design, factorial design, lattice design, alpha lattice design, square lattice design, randomized complete block design, latin square design, replicated control design, rotation layout, non-serial layout, serial layout, split plot design, strip plot design, disease state design, intervention design, strain comparison design. If multiple designs are clearly described, return a list. If the design is explicitly stated as unknown, aggregated/reduced data, or none, reflect that. If the design cannot be determined from the text, set the value to null and briefly explain why in the notes field.",
    "Growth Facility": "Determine the primary growth facility or environment where plants or experimental subjects were grown or maintained. Choose exactly one of the following controlled options when supported by the text: field study (PECO_0007256), greenhouse study (PECO_0007248), growth chamber study (PECO_0007269), laboratory study (PECO_0007255). If multiple environments are described, select the one most central to the main results and explain your choice in the notes. If the growth facility cannot be confidently determined, set the value to null and use the notes field to describe the ambiguity.",
    "Cultural Practices": "Extract any cultural or management practices applied in the study, including irrigation, fertilization, thinning, pruning, planting density, mowing, soil amendments, pest control, or other husbandry procedures. Provide a short free-text description. If the text specifies a rationale (e.g., irrigated to avoid water stress), include it. If no cultural practices are described, return null."
    ,
    "analysisMethods": "Extract the primary analysis methods used in the study. Capture terms such as GWAS, QTL mapping, association study, linkage analysis, mixed models, genomic selection, and related statistical/analytical approaches. Return a list if multiple methods are used; otherwise a single value."
}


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
    """Lookup title/authors via CrossRef for extra metadata."""
    # Call the CrossRef API to enrich DOI with title and author list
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
            for a in msg.get("author", []) or []:
                authors.append(f"{a.get('given', '')} {a.get('family', '')}".strip())
            return {"DOI": doi, "Title": title, "Authors": authors}
    except Exception as e:
        print(f"❌ Error fetching CrossRef metadata: {e}")
    return {"DOI": doi, "Title": "", "Authors": []}


def fetch_ncbi_taxonomy_id(scientific_name: str) -> Optional[str]:
    """Lookup NCBI Taxonomy ID for a genus+species scientific name."""
    # Query NCBI E-utilities taxonomy search for a Taxonomy ID
    if not scientific_name:
        return None
    url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
    params = {
        "db": "taxonomy",
        "term": scientific_name,
        "retmode": "json",
    }
    try:
        resp = requests.get(url, params=params, timeout=10)
        if resp.status_code != 200:
            return None
        data = resp.json()
        id_list = data.get("esearchresult", {}).get("idlist", []) or []
        return id_list[0] if id_list else None
    except Exception as e:
        print(f"❌ Error fetching NCBI Taxonomy ID: {e}")
        return None


def extract_primary_binomial(value: object) -> Optional[str]:
    """Extract the first valid Genus species binomial from a value."""
    # Accept strings or lists; ignore abbreviated genus (e.g., P. trichocarpa)
    candidates: List[str] = []
    if isinstance(value, str):
        candidates = [value]
    elif isinstance(value, list):
        candidates = [str(v) for v in value if v]
    else:
        return None
    pattern = re.compile(r"\b([A-Z][a-z]+)\s+([a-z][a-z\-]{1,})\b")
    for item in candidates:
        match = pattern.search(item)
        if match:
            genus, species = match.group(1), match.group(2)
            return f"{genus} {species}"
    return None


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
        },
        "section_text": sections,
        "statistics": {
            "total_tokens": total_tokens,
            "section_token_counts": section_token_counts,
        },
        "tables": tables,
        "figures": figures,
    }


def save_stage1(parsed_doc: Dict[str, object], out_path: Path) -> None:
    """Write Stage-1 parsed document JSON to disk."""
    # Serialize and save the Stage-1 dictionary to a JSON file
    ensure_directory(out_path.parent)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(parsed_doc, f, indent=2, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Stage 2 helpers: MIAPPE loader + template wiring
# ---------------------------------------------------------------------------

@dataclass
class MiappeField:
    """Container for a MIAPPE field definition from the TSV."""
    section: str
    label: str
    codename: str
    definition: str
    example: str
    value_format: str
    cardinality: str


def load_miappe_fields(path: Path | str) -> List[MiappeField]:
    """Load MIAPPE fields from a TSV checklist file."""
    # Parse the MIAPPE checklist TSV into a list of MiappeField objects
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
    """Format MIAPPE fields as a human-readable catalog string."""
    # Render MIAPPE field definitions into a plain-text catalog for the prompt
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


def format_template_catalog(templates: Dict[str, str]) -> str:
    """Format PROMPT_TEMPLATES as a field template catalog."""
    # Render field templates dict into a plain-text catalog for the prompt
    lines: List[str] = []
    for name, instr in templates.items():
        lines.append(f"Field: {name}")
        lines.append(f"Instruction: {instr}")
        lines.append("---")
    return "\n".join(lines)


def format_sections_for_prompt(parsed_doc: Dict[str, object]) -> str:
    """Format section_text for the LLM, omitting References."""
    # Concatenate per-section text with headings, excluding references and enforcing token budget
    sections = parsed_doc.get("section_text", {}) or {}
    return format_sections_with_budget(sections, max_tokens=60000)


def format_sections_with_budget(sections: Dict[str, str], max_tokens: int) -> str:
    """Prioritize sections and truncate if total tokens exceed the budget."""
    # Prioritize key sections and truncate to stay under LLM token limits
    priority_order = ["Methods", "Results", "Abstract", "Discussion"]
    filtered_sections: List[Tuple[str, str]] = []
    for name, text in sections.items():
        if name.strip().lower().startswith("references"):
            continue
        filtered_sections.append((name, text))
    if not filtered_sections:
        return ""

    def section_key(item: Tuple[str, str]) -> Tuple[int, int]:
        name = item[0]
        try:
            priority_idx = priority_order.index(name)
        except ValueError:
            priority_idx = len(priority_order)
        return (priority_idx, 0)

    # Keep original order for non-priority sections while elevating priority ones
    priority_set = set(priority_order)
    ordered: List[Tuple[str, str]] = []
    for name, text in filtered_sections:
        if name in priority_set:
            continue
        ordered.append((name, text))
    prioritized = [(name, text) for name, text in filtered_sections if name in priority_set]
    # Preserve the priority order explicitly
    prioritized.sort(key=section_key)
    ordered_sections = prioritized + ordered

    total_tokens = sum(token_count(text) for _, text in ordered_sections)
    if total_tokens <= max_tokens:
        lines = [f"### {name}\n{text}" for name, text in ordered_sections]
        return "\n\n".join(lines)

    remaining = max_tokens
    lines: List[str] = []
    for name, text in ordered_sections:
        if remaining <= 0:
            break
        section_tokens = token_count(text)
        if section_tokens <= remaining:
            lines.append(f"### {name}\n{text}")
            remaining -= section_tokens
            continue
        truncated = truncate_to_tokens(text, remaining)
        if truncated:
            lines.append(f"### {name}\n{truncated}")
        break
    return "\n\n".join(lines)


def load_stage2_prompt_template(prompt_path: Optional[Path] = None) -> str:
    """Load the Stage-2 base prompt template from disk."""
    # Read the configured or overridden Stage-2 prompt template file
    path = Path(prompt_path) if prompt_path else STAGE2_PROMPT_PATH
    if not path.exists():
        raise FileNotFoundError(f"Stage 2 prompt template not found: {path}")
    return path.read_text(encoding="utf-8")


def build_stage2_messages(
    parsed_doc: Dict[str, object],
    miappe_fields: Sequence[MiappeField],
    prompt_style: str = "v3.2",
    prompt_path: Optional[Path] = None,
    catalog_mode: str = "miappe",
) -> List[Dict[str, str]]:
    """Build ChatCompletion messages for Stage 2 based on catalog mode."""
    # Construct system/user messages combining catalog, metadata, and section text
    doc_meta = parsed_doc.get("metadata", {}) or {}
    if catalog_mode == "curated":
        catalog_text = format_template_catalog(PROMPT_TEMPLATES)
        catalog_label = "Metadata Field Template Catalog"
    else:
        # Append analysisMethods as a properly-formatted MIAPPE catalog entry so
        # the LLM sees a consistent format and doesn't treat "Instruction:" as
        # a meta-command that overrides the rest of the catalog.
        analysis_field = MiappeField(
            section="ADDITIONAL",
            label="Primary analysis methods",
            codename="analysisMethods",
            definition=PROMPT_TEMPLATES.get("analysisMethods", "Extract the primary analysis methods used in the study (e.g., GWAS, QTL mapping, mixed models). Return a list."),
            example="GWAS, QTL mapping, mixed linear model",
            value_format="list of strings",
            cardinality="0-many",
        )
        augmented_fields = list(miappe_fields) + [analysis_field]
        catalog_text = format_miappe_catalog(augmented_fields)
        catalog_label = "MIAPPE/TPPS Field Catalog"
    sections_text = format_sections_for_prompt(parsed_doc)
    base_template = load_stage2_prompt_template(prompt_path)
    input_block = dedent(
        f"""
        ---
        ### Input 1 — {catalog_label}

        {catalog_text}

        ---
        ### Input 2 — Parsed Document (summary)

        Document metadata:
        - document_id: {parsed_doc.get("document_id")}
        - Title: {doc_meta.get("title")}
        - CrossRef title: {doc_meta.get("crossref_title")}
        - CrossRef authors: {doc_meta.get("crossref_authors")}
        - DOI: {doc_meta.get("doi")}
        - Links: {doc_meta.get("links")}
        - Detected sections: {doc_meta.get("detected_sections")}
        - Page count: {doc_meta.get("page_count")}

        Document content grouped by section (from section_text; "References" omitted):
        {sections_text}
        """
    ).strip()
    user_message = base_template.rstrip() + "\n\n" + input_block
    system_message = (
        "You are an applied metadata scientist specializing in MIAPPE/TPPS study-level and trait-focused metadata extraction. "
        "Follow the user's instructions exactly. Think step-by-step internally but "
        "respond ONLY with the final JSON object. Do not use markdown or backticks."
    )
    return [
        {"role": "system", "content": system_message},
        {"role": "user", "content": user_message},
    ]


def call_openai(messages: List[Dict[str, str]], model: str) -> str:
    """Call the OpenAI Chat Completions API and return raw content."""
    # Send messages to the configured chat model and return its text response
    client = OpenAI()
    # Some models (e.g. gpt-5-mini) only support temperature=1 (the default)
    kwargs = {"model": model, "messages": messages}
    if not model.startswith("gpt-5"):
        kwargs["temperature"] = 0
    response = client.chat.completions.create(**kwargs)
    return response.choices[0].message.content if response and response.choices else ""


def validate_stage2_output(stage2: Dict[str, object]) -> None:
    """Validate Stage-2 JSON structure and log warnings without raising."""
    # Best-effort validation of required fields and expected structure
    required_fields = ["studyTitle", "species", "expeDesignType"]
    allowed_confidence = {"high", "medium", "low"}

    def warn(message: str) -> None:
        print(f"⚠️ Stage 2 validation: {message}")

    if not isinstance(stage2, dict):
        warn("Stage 2 output is not a JSON object (dict).")
        return

    for field in required_fields:
        if field not in stage2:
            warn(f"Missing required field: {field}")
            continue
        value = stage2.get(field)
        if not isinstance(value, dict):
            warn(f"Field '{field}' should be an object with value/evidence_text/source_section/confidence.")
            continue
        for key in ("value", "evidence_text", "source_section", "confidence"):
            if key not in value:
                warn(f"Field '{field}' missing key: {key}")
        confidence = value.get("confidence")
        if confidence is not None and confidence not in allowed_confidence:
            warn(
                f"Field '{field}' has invalid confidence '{confidence}'. "
                f"Expected one of: {sorted(allowed_confidence)}"
            )


def run_stage2(
    parsed_doc: Dict[str, object],
    miappe_fields: Sequence[MiappeField],
    model: str,
    prompt_only: bool,
    out_path: Path,
    prompt_path: Optional[Path] = None,
    catalog_mode: str = "miappe",
) -> Optional[Dict[str, object]]:
    """Run Stage 2: LLM-based metadata extraction and JSON saving."""
    # Build messages, optionally only save the prompt, or call OpenAI and save JSON
    messages = build_stage2_messages(parsed_doc, miappe_fields, prompt_path=prompt_path, catalog_mode=catalog_mode)
    if prompt_only:
        ensure_directory(out_path.parent)
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump({"messages": messages}, f, indent=2, ensure_ascii=False)
        print(f"💡 Prompt saved for inspection: {out_path}")
        return None
    raw = call_openai(messages, model=model)
    ensure_directory(out_path.parent)
    # Strip markdown code fences if present
    clean = raw.strip()
    if clean.startswith("```"):
        clean = clean.split("\n", 1)[1].rsplit("```", 1)[0].strip()
    # Strip // line comments (not valid JSON but sometimes emitted by LLMs)
    clean = re.sub(r"//[^\n\"]*(?=\"|$|\n)", "", clean)
    try:
        data = json.loads(clean)
    except json.JSONDecodeError as exc:
        fallback = out_path.with_suffix(".raw.txt")
        with open(fallback, "w", encoding="utf-8") as f:
            f.write(raw)
        raise ValueError(f"Stage 2 output was not valid JSON. Saved raw text to {fallback}") from exc
    # Enrich with NCBI Taxonomy ID using genus+species from extracted species field
    if isinstance(data, dict) and "taxonomyId" not in data:
        species_value = None
        species_field = data.get("species")
        if isinstance(species_field, dict):
            species_value = species_field.get("value")
        scientific_name = extract_primary_binomial(species_value)
        taxonomy_id = fetch_ncbi_taxonomy_id(scientific_name) if scientific_name else None
        data["taxonomyId"] = {
            "value": taxonomy_id,
            "evidence_text": f"NCBI Taxonomy lookup for '{scientific_name}'" if scientific_name else None,
            "source_section": "NCBI Taxonomy API",
            "confidence": "medium" if taxonomy_id else "low",
        }
    validate_stage2_output(data)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    print(f"✅ Stage 2 JSON saved: {out_path}")
    return data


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
    """Parse command-line arguments for the pipeline."""
    # Configure and read CLI parameters (input, output, model, modes)
    parser = argparse.ArgumentParser(
        description="Structured metadata extraction pipeline (v3.2, section-only)"
    )
    parser.add_argument("--input", required=False, help="PDF/DOCX/TXT file or directory to parse")
    parser.add_argument("--parsed-json", dest="parsed_json", help="Existing Stage-1 JSON to reuse", default=None)
    parser.add_argument("--output-dir", default="outputs", help="Directory to write outputs (default: outputs/)")
    parser.add_argument("--run-name", default=None, help="Optional name to group outputs (defaults to document slug)")
    parser.add_argument("--model", help="OpenAI chat completion model for Stage 2")
    parser.add_argument("--prompt-only", action="store_true", help="Only generate and save prompts (no OpenAI call)")
    parser.add_argument("--stage1-only", action="store_true", help="Stop after Stage 1 JSON is produced")
    parser.add_argument("--prompt", dest="prompt_path", help="Optional alternate Stage 2 prompt template file")
    parser.add_argument("--mode", choices=["miappe", "curated"], default="miappe", help="Field catalog mode for Stage 2: 'miappe' uses MIAPPE TSV; 'curated' uses built-in PROMPT_TEMPLATES.")
    return parser.parse_args()


def main() -> None:
    """Main CLI entrypoint for the multi-stage extraction pipeline."""
    # Orchestrate Stage-1 parsing and optional Stage-2 LLM extraction
    args = parse_args()
    output_root = Path(args.output_dir)
    ensure_directory(output_root)
    parsed_json_override = Path(args.parsed_json) if args.parsed_json else None
    input_path = Path(args.input) if args.input else None
    prompt_path = Path(args.prompt_path) if getattr(args, "prompt_path", None) else None
    catalog_mode = args.mode
    if not parsed_json_override and not input_path:
        raise SystemExit("Either --input or --parsed-json must be provided")
    miappe_fields: Sequence[MiappeField] = []
    if catalog_mode == "miappe":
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
            run_stage2(parsed_doc, miappe_fields, args.model, args.prompt_only, stage2_path, prompt_path=prompt_path, catalog_mode=catalog_mode)
        return
    assert input_path is not None
    files = list_input_files(input_path)
    if not files:
        raise SystemExit(f"No supported files found at {input_path}")
    if not args.stage1_only and not args.model and not args.prompt_only:
        raise SystemExit("--model is required for Stage 2 unless --prompt-only is set")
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
        stage2_path = doc_dir / f"{doc_slug}_stage2_study_metadata.json"
        run_stage2(parsed_doc, miappe_fields, args.model, args.prompt_only, stage2_path, prompt_path=prompt_path, catalog_mode=catalog_mode)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
