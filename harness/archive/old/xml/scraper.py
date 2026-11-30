import os, re, sys, json, requests
DOI_PATTERN = re.compile(r'\b10\.\d{4,9}/\S+\b')
URL_PATTERN = re.compile(r'https?://[^\s)>"\']+')
SRA_PATTERN = re.compile(r'\b(SRP\d+|SRR\d+|SRX\d+|SRS\d+)\b', re.IGNORECASE)
ENA_PATTERN = re.compile(r'\bPRJ\w+\d+\b', re.IGNORECASE)
GEO_PATTERN = re.compile(r'\bGSE\d+|GSM\d+\b', re.IGNORECASE)
DBGAP_PATTERN = re.compile(r'\bphs\d+\b', re.IGNORECASE)
def extract_pdf_text(path):
    import fitz
    doc = fitz.open(path)
    pages = min(len(doc), 10)
    return "\n".join(doc.load_page(i).get_text() for i in range(pages))
def extract_docx_text(path):
    import docx
    doc = docx.Document(path)
    return "\n".join(p.text for p in doc.paragraphs)
def read_file_text(path):
    lower = path.lower()
    if lower.endswith(".pdf"):
        return extract_pdf_text(path)
    if lower.endswith(".docx"):
        return extract_docx_text(path)
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        return f.read()
def find_doi(text):
    m = DOI_PATTERN.search(text or "")
    if not m:
        return None
    doi = m.group(0)
    doi = re.sub(r'^https?://(dx\.)?doi\.org/', '', doi, flags=re.IGNORECASE)
    return doi.strip().rstrip('.,);]')
def fetch_crossref_record(doi):
    url = f"https://api.crossref.org/works/{doi}"
    headers = {"User-Agent":"Mozilla/5.0 (compatible; pdf-to-xml-scraper/1.0)"}
    r = requests.get(url, headers=headers, timeout=20)
    if r.status_code != 200:
        raise RuntimeError(f"Crossref error {r.status_code}: {r.text[:200]}")
    return r.json()
def find_xml_link(crossref_json):
    msg = crossref_json.get("message", {})
    links = msg.get("link", []) or []
    xml_url = None
    for link in links:
        ctype = (link.get("content-type") or "").lower()
        if ctype == "application/xml":
            xml_url = link.get("URL")
            break
    if not xml_url:
        for link in links:
            url = link.get("URL") or ""
            if "full-xml" in url:
                xml_url = url
                break
    return xml_url
def download_xml(url):
    headers = {"User-Agent":"Mozilla/5.0 (compatible; pdf-to-xml-scraper/1.0)"}
    r = requests.get(url, headers=headers, timeout=30)
    if r.status_code != 200:
        raise RuntimeError(f"XML fetch error {r.status_code}: {r.text[:200]}")
    return r.text
def extract_urls(text):
    urls = []
    for m in URL_PATTERN.findall(text or ""):
        url = m.strip().rstrip('.,);]"\'')
        urls.append(url)
    return sorted(set(urls))
def extract_accessions(text):
    return {
        "sra": sorted(set(SRA_PATTERN.findall(text or ""))),
        "ena": sorted(set(ENA_PATTERN.findall(text or ""))),
        "geo": sorted(set(GEO_PATTERN.findall(text or ""))),
        "dbgap": sorted(set(DBGAP_PATTERN.findall(text or "")))
    }
def make_output_folder(pdf_path):
    base = os.path.splitext(os.path.basename(pdf_path))[0]
    out_dir = os.path.join(os.getcwd(), base)
    os.makedirs(out_dir, exist_ok=True)
    return out_dir
def main():
    if len(sys.argv) != 2:
        print("Usage: python pdf_to_xml_links.py /path/to/file.pdf")
        sys.exit(1)
    pdf_path = sys.argv[1]
    if not os.path.isfile(pdf_path):
        print(f"File not found: {pdf_path}")
        sys.exit(1)
    text = read_file_text(pdf_path)
    doi = find_doi(text)
    if not doi:
        print("No DOI found in file.")
        sys.exit(1)
    print(f"Found DOI: {doi}")
    try:
        crossref = fetch_crossref_record(doi)
    except Exception as e:
        print(f"Crossref fetch failed: {e}")
        sys.exit(1)
    xml_url = find_xml_link(crossref)
    if not xml_url:
        print("No application/xml (or full-xml) link found in Crossref record.")
        out_dir = make_output_folder(pdf_path)
        meta = {"doi": doi, "xml_url": None, "error": "No XML link found in Crossref 'link' array.", "crossref_message": crossref.get("message", {})}
        with open(os.path.join(out_dir,"xml_links.json"),"w",encoding="utf-8") as f:
            json.dump(meta,f,indent=2,ensure_ascii=False)
        print(f"Wrote xml_links.json with error into {out_dir}")
        sys.exit(0)
    print(f"XML URL: {xml_url}")
    try:
        xml_text = download_xml(xml_url)
    except Exception as e:
        print(f"Downloading XML failed: {e}")
        out_dir = make_output_folder(pdf_path)
        meta = {"doi": doi, "xml_url": xml_url, "error": f"XML download failed: {e}"}
        with open(os.path.join(out_dir,"xml_links.json"),"w",encoding="utf-8") as f:
            json.dump(meta,f,indent=2,ensure_ascii=False)
        print(f"Wrote xml_links.json with error into {out_dir}")
        sys.exit(1)
    out_dir = make_output_folder(pdf_path)
    xml_path = os.path.join(out_dir,"article.xml")
    with open(xml_path,"w",encoding="utf-8") as f:
        f.write(xml_text)
    urls = extract_urls(xml_text)
    accessions = extract_accessions(xml_text)
    summary = {
        "doi": doi,
        "xml_url": xml_url,
        "xml_file": xml_path,
        "url_count": len(urls),
        "urls": urls,
        "accessions": accessions
    }
    json_path = os.path.join(out_dir,"xml_links.json")
    with open(json_path,"w",encoding="utf-8") as f:
        json.dump(summary,f,indent=2,ensure_ascii=False)
    print(f"Saved XML to {xml_path}")
    print(f"Saved link/accession summary to {json_path}")
if __name__ == "__main__":
    main()
