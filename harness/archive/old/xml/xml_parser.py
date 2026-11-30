import os, sys, re, json, xml.etree.ElementTree as ET
def read_xml(path):
    with open(path,"r",encoding="utf-8",errors="ignore") as f:
        return f.read()
def tag_name(el):
    return el.tag.split("}")[-1]
def scrape_wiley_xml(path):
    text = read_xml(path)
    try:
        root = ET.fromstring(text)
    except ET.ParseError as e:
        raise RuntimeError(f"XML parse error: {e}")
    media_resources = []
    supplementary_files = []
    figures = []
    other_media = []
    for el in root.iter():
        if tag_name(el) == "mediaResource":
            href = el.attrib.get("href")
            alt = el.attrib.get("alt")
            rec = {"href": href, "alt": alt}
            media_resources.append(rec)
            if href and href.startswith("suppl/"):
                supplementary_files.append(rec)
            elif href and ("graphic/" in href or "urn:x-wiley:" in href):
                figures.append(rec)
            else:
                other_media.append(rec)
    pdf_link = None
    internal_links = []
    for el in root.iter():
        if tag_name(el) == "link":
            href = el.attrib.get("href")
            ltype = el.attrib.get("type")
            text_content = (el.text or "").strip()
            rec = {"href": href, "type": ltype, "text": text_content}
            if ltype == "toTypesetVersion" and href and href.startswith("file:"):
                pdf_link = rec
            internal_links.append(rec)
    http_urls = sorted(set(re.findall(r'https?://[^\s"\'<>]+', text)))
    return {
        "source_xml": os.path.abspath(path),
        "media_resources": media_resources,
        "supplementary_files": supplementary_files,
        "figures": figures,
        "other_media": other_media,
        "pdf_link": pdf_link,
        "internal_links": internal_links,
        "http_urls": http_urls
    }
def make_output_folder(xml_path):
    base = os.path.splitext(os.path.basename(xml_path))[0]
    out_dir = os.path.join(os.getcwd(), base)
    os.makedirs(out_dir, exist_ok=True)
    return out_dir
def main():
    if len(sys.argv) != 2:
        print("Usage: python wiley_xml_link_scraper.py jill.x")
        sys.exit(1)
    xml_path = sys.argv[1]
    if not os.path.isfile(xml_path):
        print(f"File not found: {xml_path}")
        sys.exit(1)
    try:
        result = scrape_wiley_xml(xml_path)
    except Exception as e:
        print(f"Error scraping XML: {e}")
        sys.exit(1)
    out_dir = make_output_folder(xml_path)
    out_path = os.path.join(out_dir,"xml_links.json")
    with open(out_path,"w",encoding="utf-8") as f:
        json.dump(result,f,indent=2,ensure_ascii=False)
    print(f"Saved Wiley XML link summary → {out_path}")
if __name__=="__main__":
    main()
