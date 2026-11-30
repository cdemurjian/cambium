import os
import re
import json
import argparse
import subprocess
import fitz
import requests
import tiktoken
from rapidfuzz import fuzz
# -----------------------
# Global config
# -----------------------
SECTIONS_LIST = [
    "Title","Abstract","Summary","Introduction","Background",
    "Materials and Methods","Methods","Experimental Procedures","Study Design",
    "Results","Findings","Observations","Data Analysis","Experimental Results",
    "Discussion","Analysis and Discussion","Results and Discussion",
    "Conclusion","Conclusions","Acknowledgements","References",
    "Supporting Information","FullText"
]
ALIASES = {
    "Materials & Methods":"Materials and Methods",
    "Experimental Methods":"Materials and Methods",
    "M&M":"Materials and Methods",
    "Methods and Materials":"Materials and Methods",
    "Intro":"Introduction",
    "Background Information":"Background",
    "Results and Discussion":"Discussion",
    "Concluding Remarks":"Conclusions"
}
FUZZY_THRESHOLD = 80
HEADER_REGEX = re.compile(r'^(\d+\s*[|\.]?\s*)?([A-Za-z][A-Za-z\s&-]{3,})$')
encoding = tiktoken.encoding_for_model("gpt-4.1")
# -----------------------
# Shared helper functions
# -----------------------
def clean_text(text: str) -> str:
    """Fix hyphenated line breaks and collapse newlines to spaces."""
    text = re.sub(r'(\w)-\n(\w)', r'\1\2', text)
    text = text.replace('\n',' ')
    return text.strip()
def token_count(text: str) -> int:
    """Count GPT-4.1 tokens in a string."""
    if not text:
        return 0
    return len(encoding.encode(text))
def word_set(text: str, max_words: int = 5000):
    """Convert text to a capped set of lowercase word tokens."""
    if not text:
        return set()
    words = re.findall(r"\w+", text.lower())
    if max_words and len(words) > max_words:
        words = words[:max_words]
    return set(words)
def jaccard_overlap(a: str, b: str) -> float:
    """Jaccard overlap between two texts' word sets."""
    sa = word_set(a)
    sb = word_set(b)
    if not sa or not sb:
        return 0.0
    inter = len(sa & sb)
    union = len(sa | sb)
    return inter / union if union else 0.0
def repetition_ratio(text: str) -> float:
    """Heuristic: how repetitive is this text (1-unique/total)."""
    if not text:
        return 0.0
    tokens = re.findall(r"\w+", text.lower())
    if not tokens:
        return 0.0
    unique = len(set(tokens))
    return 1.0 - (unique / len(tokens))
def is_reference_heavy(text: str) -> bool:
    """Detect if text looks like mostly references/citations."""
    if not text:
        return False
    tokens = re.findall(r"\w+", text.lower())
    if not tokens:
        return False
    n = len(tokens)
    if n == 0:
        return False
    hits = 0
    patterns = ["doi","et","al","journal","volume","vol","issue","press","publisher"]
    for t in tokens:
        if any(p in t for p in patterns):
            hits += 1
    return (hits / n) > 0.15
# -----------------------
# PyMuPDF-based extractor
# -----------------------
def find_closest_section(header: str):
    """Map a candidate header line to the closest canonical section."""
    header = header.strip().lower()
    best_match = None
    best_score = 0
    for section in SECTIONS_LIST:
        score = fuzz.ratio(header, section.lower())
        if score > best_score:
            best_score = score
            best_match = section
    if best_score >= FUZZY_THRESHOLD:
        return best_match
    return None
def extract_sections(text: str):
    """Heuristically segment full text into sections using regex + fuzzy header matching."""
    lines = text.split('\n')
    sections = {}
    current_section = None
    buffer = []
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
                    sections[current_section] = clean_text(' '.join(buffer))
                current_section = matched_section
                buffer = []
                continue
        if current_section:
            buffer.append(line_stripped)
    if current_section and buffer:
        sections[current_section] = clean_text(' '.join(buffer))
    if not sections:
        sections["FullText"] = clean_text(text)
    return sections
def extract_doi_from_text(text: str):
    """Extract first DOI-like pattern from text."""
    match = re.search(r'(10.\d{4,9}/[-._;()/:A-Za-z0-9]+)', text)
    return match.group(1) if match else None
def fetch_crossref_metadata(doi: str):
    """Lookup title/authors via CrossRef for extra metadata."""
    url = f"https://api.crossref.org/works/{doi}"
    try:
        resp = requests.get(url, timeout=10)
        if resp.status_code == 200:
            data = resp.json().get("message",{})
            return {
                "DOI":doi,
                "Title":data.get("title",[""])[0],
                "Authors":[f"{a.get('given','')} {a.get('family','')}".strip() for a in data.get("author",[])]
            }
    except Exception as e:
        print(f"❌ Error fetching CrossRef metadata: {e}")
    return {"DOI":doi,"Title":"","Authors":[]}
def gen_pymupdf_json_dict(pdf_path: str) -> dict:
    """Generate section dict from PDF using PyMuPDF + header heuristics."""
    print("   [PyMuPDF] Opening PDF and extracting text...")
    doc = fitz.open(pdf_path)
    full_text = "\n".join([page.get_text("text") for page in doc])
    print("   [PyMuPDF] Segmenting into sections...")
    sections = extract_sections(full_text)
    first_page_text = doc[0].get_text("text")
    doi = extract_doi_from_text(first_page_text)
    if doi:
        print(f"   [PyMuPDF] DOI detected: {doi} – fetching CrossRef metadata...")
        metadata = fetch_crossref_metadata(doi)
        sections.update(metadata)
    else:
        print("   [PyMuPDF] ⚠️ DOI not found on first page")
    total_tokens = sum(token_count(v) for v in sections.values() if isinstance(v,str))
    print(f"   [PyMuPDF] Done. Approx tokens: {total_tokens}")
    return sections
# -----------------------
# Docling JSON normalization
# (logic mirrors normalize_docling_to_json.py, JSON path only)
# -----------------------
def normalize_section(name: str) -> str:
    """Map fuzzy/alias section names to canonical form."""
    if not name:
        return "Uncategorized"
    name = name.strip().rstrip(":").rstrip(".")
    if name in ALIASES:
        return ALIASES[name]
    match = None
    best_score = -1
    for candidate in SECTIONS_LIST:
        score = fuzz.partial_ratio(name, candidate)
        if score > best_score:
            best_score = score
            match = candidate
    if best_score > 80:
        return match
    return "Uncategorized"
def convert_docling_json(raw_json: dict) -> dict:
    """
    Traverse Docling JSON and detect headings heuristically.
    This mirrors the behavior of normalize_docling_to_json.py
    for the .json input path.
    """
    from collections import defaultdict
    cleaned = defaultdict(str)
    current_section = "Uncategorized"
    def walk(node, current_section):
        if isinstance(node, dict):
            if "text" in node:
                text = node["text"].strip()
                word_count = len(text.split())
                # For short lines, treat as candidate headings
                sec = normalize_section(text) if word_count < 10 else "Uncategorized"
                if sec != "Uncategorized":
                    current_section = sec
                else:
                    cleaned[current_section] += text + " "
            for v in node.values():
                current_section = walk(v, current_section)
        elif isinstance(node, list):
            for item in node:
                current_section = walk(item, current_section)
        return current_section
    walk(raw_json, current_section)
    cleaned_final = {k:clean_text(v) for k,v in cleaned.items() if v.strip()}
    total_tokens = sum(token_count(v) for v in cleaned_final.values())
    print(f"   [Docling] Normalized sections. Approx tokens: {total_tokens}")
    return cleaned_final
def run_docling_to_dict(pdf_path: str, work_dir: str = None) -> dict:
    """
    Run Docling CLI to JSON (no OCR), then normalize JSON into
    {section_name: text} using the same logic as normalize_docling_to_json.py.
    No doctags are generated.
    """
    if work_dir is None:
        work_dir = os.path.dirname(os.path.abspath(pdf_path))
    base = os.path.splitext(os.path.basename(pdf_path))[0]
    out_json = os.path.join(work_dir, f"{base}.docling_raw.json")
    print("   [Docling] Running docling CLI to JSON (no OCR)...")
    cmd = ["docling", pdf_path, "--to","json","--no-ocr","--output",work_dir]
    subprocess.run(cmd, check=True)
    auto_json = os.path.join(work_dir, f"{base}.json")
    if os.path.exists(auto_json) and auto_json != out_json:
        os.rename(auto_json, out_json)
    print(f"   [Docling] Raw JSON saved to: {out_json}")
    with open(out_json,"r",encoding="utf-8") as f:
        raw = json.load(f)
    print("   [Docling] Normalizing JSON to section dict...")
    cleaned = convert_docling_json(raw)
    dict_path = os.path.join(work_dir, f"{base}.docling.dict.json")
    with open(dict_path,"w",encoding="utf-8") as f:
        json.dump(cleaned, f, indent=2, ensure_ascii=False)
    print(f"   [Docling] ✅ Saved normalized Docling dict to: {dict_path}")
    return cleaned
# -----------------------
# Section-wise merge logic
# -----------------------
def merge_section(p_text: str, d_text: str, section_name: str, bloat_factor: float = 3.0):
    """
    Merge a single section from PyMuPDF and Docling using heuristics:
    - Prefer non-empty source when the other is empty.
    - Detect extreme length bloat and high overlap.
    - Penalize reference-heavy / repetitive content.
    - Optionally concatenate to preserve unique content.
    """
    lenP = token_count(p_text) if p_text is not None else 0
    lenD = token_count(d_text) if d_text is not None else 0
    if lenP == 0 and lenD == 0:
        return "",{"source":"none","len_pymupdf":0,"len_docling":0,"overlap":0.0}
    if lenP > 0 and lenD == 0:
        return p_text,{"source":"pymupdf_only","len_pymupdf":lenP,"len_docling":0,"overlap":0.0}
    if lenD > 0 and lenP == 0:
        return d_text,{"source":"docling_only","len_pymupdf":0,"len_docling":lenD,"overlap":0.0}
    overlap = jaccard_overlap(p_text, d_text)
    min_len = min(lenP,lenD)
    max_len = max(lenP,lenD)
    ratio = max_len / max(1,min_len)
    repP = repetition_ratio(p_text)
    repD = repetition_ratio(d_text)
    refP = is_reference_heavy(p_text)
    refD = is_reference_heavy(d_text)
    def concat_merge(primary: str, secondary: str) -> str:
        """Append unique sentences from secondary into primary."""
        if not secondary:
            return primary
        base = primary
        sentences = re.split(r'(?<=[.!?])\s+', secondary)
        for s in sentences:
            s_strip = s.strip()
            if not s_strip:
                continue
            if s_strip.lower() in base.lower():
                continue
            if len(s_strip) < 30 and s_strip.lower() in base.lower():
                continue
            base += " " + s_strip
        return clean_text(base)
    if ratio >= bloat_factor:
        if overlap >= 0.8:
            if lenP <= lenD:
                src = "pymupdf_shorter"
                chosen = p_text
            else:
                src = "docling_shorter"
                chosen = d_text
            return chosen,{"source":src,"len_pymupdf":lenP,"len_docling":lenD,"overlap":overlap}
        else:
            if refD and not refP:
                chosen = p_text
                src = "pymupdf_avoid_ref_docling"
                return chosen,{"source":src,"len_pymupdf":lenP,"len_docling":lenD,"overlap":overlap}
            if refP and not refD:
                chosen = d_text
                src = "docling_avoid_ref_pymupdf"
                return chosen,{"source":src,"len_pymupdf":lenP,"len_docling":lenD,"overlap":overlap}
            primary = p_text if lenP >= lenD else d_text
            secondary = d_text if primary is p_text else p_text
            merged = concat_merge(primary, secondary)
            return merged,{"source":"merged_concat_bloat","len_pymupdf":lenP,"len_docling":lenD,"overlap":overlap}
    len_ratio = lenP / max(1,lenD)
    if 0.5 <= len_ratio <= 2.0:
        if overlap >= 0.9:
            chosen = p_text
            return chosen,{"source":"pymupdf_similar_high_overlap","len_pymupdf":lenP,"len_docling":lenD,"overlap":overlap}
        if 0.6 <= overlap < 0.9:
            base = p_text
            merged = concat_merge(base, d_text)
            return merged,{"source":"merged_concat_mid_overlap","len_pymupdf":lenP,"len_docling":lenD,"overlap":overlap}
        if repP <= repD:
            chosen = p_text
            return chosen,{"source":"pymupdf_less_repetitive","len_pymupdf":lenP,"len_docling":lenD,"overlap":overlap}
        else:
            chosen = d_text
            return chosen,{"source":"docling_less_repetitive","len_pymupdf":lenP,"len_docling":lenD,"overlap":overlap}
    if lenP < lenD:
        chosen = p_text
        src = "pymupdf_smaller_default"
    else:
        chosen = d_text
        src = "docling_smaller_default"
    return chosen,{"source":src,"len_pymupdf":lenP,"len_docling":lenD,"overlap":overlap}
def merge_pymupdf_docling(pymupdf_dict: dict, docling_dict: dict) -> dict:
    """
    Merge full section dicts from PyMuPDF and Docling.
    Keeps DOI/Title/Authors from PyMuPDF side.
    Adds _merge_metadata with per-section decisions and token totals.
    """
    meta_keys = {"DOI","Title","Authors"}
    pymupdf_sections = {k:v for k,v in pymupdf_dict.items() if k not in meta_keys}
    metadata = {k:v for k,v in pymupdf_dict.items() if k in meta_keys}
    docling_sections = dict(docling_dict)
    all_sections = sorted(set(pymupdf_sections.keys()) | set(docling_sections.keys()))
    merged_sections = {}
    per_section_meta = {}
    print("   [Merge] Merging sections one by one...")
    for sec in all_sections:
        p_text = pymupdf_sections.get(sec,"")
        d_text = docling_sections.get(sec,"")
        merged,meta = merge_section(p_text,d_text,sec)
        if merged.strip():
            merged_sections[sec] = merged
        per_section_meta[sec] = meta
    total_p = sum(token_count(pymupdf_sections.get(sec,"")) for sec in all_sections)
    total_d = sum(token_count(docling_sections.get(sec,"")) for sec in all_sections)
    total_m = sum(token_count(merged_sections.get(sec,"")) for sec in merged_sections)
    print(f"   [Merge] Token totals – PyMuPDF: {total_p}, Docling: {total_d}, Merged: {total_m}")
    merged_sections["_merge_metadata"] = {
        "totals":{
            "pymupdf_tokens":total_p,
            "docling_tokens":total_d,
            "merged_tokens":total_m
        },
        "per_section":per_section_meta
    }
    merged_sections.update(metadata)
    return merged_sections
# -----------------------
# Pipeline entry point
# -----------------------
def process_pdf(pdf_path: str, output_path: str = None, work_dir: str = None):
    """End-to-end pipeline: PyMuPDF → Docling → merge → save merged JSON."""
    pdf_path = os.path.abspath(pdf_path)
    if work_dir is None:
        work_dir = os.path.dirname(pdf_path)
    base = os.path.splitext(os.path.basename(pdf_path))[0]
    print(f"📄 Processing: {base}")
    print("➡️ Step 1/3: Extracting with PyMuPDF...")
    pymupdf_dict = gen_pymupdf_json_dict(pdf_path)
    print("➡️ Step 2/3: Extracting + normalizing with Docling (JSON only)...")
    docling_dict = run_docling_to_dict(pdf_path, work_dir=work_dir)
    print("➡️ Step 3/3: Merging PyMuPDF + Docling sections...")
    merged = merge_pymupdf_docling(pymupdf_dict, docling_dict)
    if output_path is None:
        output_path = os.path.join(work_dir, f"{base}.merged.json")
    with open(output_path,"w",encoding="utf-8") as f:
        json.dump(merged, f, indent=2, ensure_ascii=False)
    print(f"✅ Done. Merged JSON written to: {output_path}")
def main():
    parser = argparse.ArgumentParser(description="Hybrid PyMuPDF + Docling section extractor and merger (no doctags)")
    parser.add_argument("pdf_path", help="Path to input PDF")
    parser.add_argument("--output","-o",help="Path to output merged JSON (default: <pdf>.merged.json)")
    parser.add_argument("--work-dir",help="Working/output directory for docling (default: directory of PDF)")
    args = parser.parse_args()
    process_pdf(args.pdf_path, output_path=args.output, work_dir=args.work_dir)
if __name__ == "__main__":
    main()
