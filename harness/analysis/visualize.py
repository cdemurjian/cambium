import os
import sys
import json
import html
import argparse

# -----------------------------
# Confidence → CSS class
# -----------------------------
def get_conf_class(confidence):
    if not isinstance(confidence, str):
        return ""
    c = confidence.strip().lower()
    if c == "high":
        return "conf-high"
    if c == "medium":
        return "conf-medium"
    if c == "low":
        return "conf-low"
    return ""

# -----------------------------
# Format values consistently
# -----------------------------
def format_value(v):
    if v is None:
        return "<i>Not reported</i>"
    if isinstance(v, (list, tuple)):
        if not v:
            return "<i>Not reported</i>"
        return html.escape(", ".join(str(x) for x in v))
    return html.escape(str(v))

# -----------------------------
# Build LI for each MIAPPE field
# -----------------------------
def build_field_li(field_key, field_obj):
    # Simple value, not a dict
    if not isinstance(field_obj, dict):
        return (f'<li><span class="field-label">{html.escape(field_key)}</span>: '
                f'<span class="field-value">{html.escape(str(field_obj))}</span></li>')

    label = html.escape(str(field_obj.get("field_label") or field_key))
    value_html = format_value(field_obj.get("value"))
    conf = field_obj.get("confidence")
    conf_class = get_conf_class(conf)

    # Tooltip content = full JSON of this object
    tooltip_dict = {field_key: field_obj}
    tooltip_json = json.dumps(tooltip_dict, indent=2, ensure_ascii=False)
    tooltip_html = html.escape(tooltip_json)

    return (
        "<li>"
        "<span class=\"field-container\">"
        f'<span class="field-label {conf_class}">{label}</span>'
        f'<span class="tooltip-box"><pre>{tooltip_html}</pre></span>'
        f': <span class="field-value">{value_html}</span>'
        "</span>"
        "</li>"
    )

# -----------------------------
# Load and render study_metadata
# -----------------------------
def load_study_metadata_block(json_path):    with open(json_path, "r", encoding="utf-8") as f:        data = json.load(f)    # Support both MIAPPE-style (`study_metadata`) and curated (`curated_metadata`) outputs    sm = data.get("study_metadata")    if not isinstance(sm, dict):        sm = data.get("curated_metadata")    if not isinstance(sm, dict):        return "<p><i>No study_metadata or curated_metadata section found.</i></p>"    html_parts = ["<ul>"]    for key, field_obj in sm.items():        html_parts.append(build_field_li(key, field_obj))    html_parts.append("</ul>")    return "".join(html_parts)

# -----------------------------
# Recursively find stage2 JSONs
# -----------------------------
def find_stage2_jsons(root):
    paths = []
    for dirpath, _, files in os.walk(root):
        for f in files:
            if f.endswith(".json") and (f.endswith("_llm_study.json") or "stage2" in f.lower()):
                paths.append(os.path.join(dirpath, f))
    paths.sort()
    return paths

# -----------------------------
# Build HTML Page
# -----------------------------
def generate_html(root_dir, output_path):
    json_paths = find_stage2_jsons(root_dir)
    if not json_paths:
        print("❌ No stage2 JSON files found.")
        return

    html_out = []

    # HTML START
    html_out.append("""
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<title>Stage 2 Study Metadata Viewer</title>

<style>
body { font-family: Arial, sans-serif; margin: 20px; }

/* Tabs */
.tab { overflow: hidden; border-bottom: 2px solid #ccc; margin-bottom: 10px; }
.tab button { background-color: inherit; border: none; padding: 10px 20px; cursor: pointer; font-size: 16px; }
.tab button:hover { background-color: #ddd; }
.tab button.active { background-color: #ccc; }

/* Tab content */
.tabcontent { display: none; padding: 20px; border: 1px solid #ccc; border-top: none; }
.tabcontent.active { display: block; }

/* Field display */
.field-label { font-weight: bold; border-bottom: 1px dotted #666; cursor: help; }
.field-value { margin-left: 4px; }

/* Confidence coloring */
.conf-high { color: #006400; }
.conf-medium { color: #8B8000; }
.conf-low { color: #8B0000; }

/* Tooltip mechanics */
.field-container { position: relative; }

.tooltip-box {
    visibility: hidden;
    opacity: 0;
    position: absolute;
    z-index: 50;
    background: #f8f8f8;
    border: 1px solid #ccc;
    padding: 10px;
    white-space: pre;
    font-family: monospace;
    overflow: auto;

    max-width: 90vw;
    max-height: 70vh;

    top: 1.5em;
    left: 0;

    box-shadow: 0 3px 10px rgba(0,0,0,0.2);
    transition: opacity 0.15s ease-in-out;
}

/* IMPORTANT: tooltip only on KEY hover */
.field-label:hover + .tooltip-box {
    visibility: visible;
    opacity: 1;
}
</style>

</head>
<body>
<h1>Stage 2 Study Metadata Viewer</h1>
<p>Hover over any <b>term</b> to see full JSON structure (confidence, notes, evidence, etc.)</p>
""")

    # Tabs
    html_out.append('<div class="tab">')
    for i, path in enumerate(json_paths):
        fname = os.path.basename(path)
        cls = "active" if i == 0 else ""
        html_out.append(
            f'<button class="tablinks {cls}" onclick="openTab(event, \'tab{i}\')">{html.escape(fname)}</button>'
        )
    html_out.append("</div>")

    # Tab body
    for i, path in enumerate(json_paths):
        fname = os.path.basename(path)
        cls = "tabcontent active" if i == 0 else "tabcontent"
        html_out.append(f'<div id="tab{i}" class="{cls}">')
        html_out.append(f'<h2>{html.escape(fname)}</h2>')
        html_out.append(load_study_metadata_block(path))
        html_out.append("</div>")

    # JS
    html_out.append("""
<script>
function openTab(evt, tabName) {
    var i, tabcontent, tablinks;

    tabcontent = document.getElementsByClassName("tabcontent");
    for (i = 0; i < tabcontent.length; i++) {
        tabcontent[i].classList.remove("active");
    }

    tablinks = document.getElementsByClassName("tablinks");
    for (i = 0; i < tablinks.length; i++) {
        tablinks[i].classList.remove("active");
    }

    document.getElementById(tabName).classList.add("active");
    evt.currentTarget.classList.add("active");
}
</script>
""")

    html_out.append("</body></html>")

    # Write file
    with open(output_path, "w", encoding="utf-8") as f:
        f.write("".join(html_out))

    print(f"✅ HTML saved to {output_path}")


# -----------------------------
# CLI with --input --output
# -----------------------------
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Generate HTML viewer for stage2 metadata JSON files.")
    parser.add_argument("--input", required=True, help="Root directory containing stage2 JSONs.")
    parser.add_argument("--output", default="metadata_viewer.html", help="Output HTML filename.")
    args = parser.parse_args()

    generate_html(args.input, args.output)
