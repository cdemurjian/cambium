import os
import json
import html

def format_section(section_data):
    if not isinstance(section_data, dict):
        return "<i>Invalid section format</i>"

    html_output = "<ul>"
    for key, value in section_data.items():
        key_html = html.escape(str(key))
        if isinstance(value, list):
            items = "".join(f"<li>{html.escape(str(item))}</li>" for item in value)
            html_output += f"<li><strong>{key_html}:</strong><ul>{items}</ul></li>"
        else:
            value_html = html.escape(str(value))
            html_output += f"<li><strong>{key_html}:</strong> {value_html}</li>"
    html_output += "</ul>"
    return html_output

def load_json_sections(json_path):
    with open(json_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    section_html = ""
    for section in ["summary_section", "methods_section", "results_section"]:
        content = data.get(section, {})
        section_html += f"<h3>{section}</h3>\n"
        section_html += format_section(content)
    return section_html

def generate_html_from_jsons(input_dir, output_path="metadata_viewer.html"):
    json_files = sorted([f for f in os.listdir(input_dir) if f.endswith(".json")])
    if not json_files:
        print("No JSON files found.")
        return

    html_content = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>Metadata Viewer</title>
    <style>
        body { font-family: Arial, sans-serif; margin: 20px; }
        .tab { overflow: hidden; border-bottom: 2px solid #ccc; }
        .tab button { background-color: inherit; border: none; cursor: pointer; padding: 10px 20px; transition: 0.3s; font-size: 16px; }
        .tab button:hover { background-color: #ddd; }
        .tab button.active { background-color: #ccc; }
        .tabcontent { display: none; padding: 20px; border: 1px solid #ccc; border-top: none; }
        .tabcontent.active { display: block; }
        h3 { margin-top: 1.5em; }
    </style>
</head>
<body>
<h2>Formatted Metadata Viewer</h2>
<div class="tab">
"""

    for i, fname in enumerate(json_files):
        active_class = "active" if i == 0 else ""
        html_content += f'<button class="tablinks {active_class}" onclick="openTab(event, \'tab{i}\')">{fname}</button>\n'
    html_content += "</div>\n"

    for i, fname in enumerate(json_files):
        filepath = os.path.join(input_dir, fname)
        section_html = load_json_sections(filepath)
        display_class = "tabcontent active" if i == 0 else "tabcontent"
        html_content += f'<div id="tab{i}" class="{display_class}">\n{section_html}\n</div>\n'

    html_content += """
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
</body>
</html>
"""

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(html_content)

    print(f"✅ HTML saved to: {output_path}")

if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2 or len(sys.argv) > 3:
        print("Usage: python generate_metadata_html.py <directory_of_json_files> [output_filename.html]")
        sys.exit(1)

    directory = sys.argv[1]
    if not os.path.isdir(directory):
        print(f"❌ {directory} is not a valid directory.")
        sys.exit(1)

    output_file = sys.argv[2] if len(sys.argv) == 3 else "metadata_viewer.html"
    generate_html_from_jsons(directory, output_path=output_file)

