import json
import csv
import sys
import os
import shutil
import re
import tiktoken
from collections import defaultdict
from Levenshtein import distance as levenshtein_distance
from rdflib import Graph

def convert_owl_to_json(owl_file):
    """
    Converts OWL file to JSON-LD.
    """
    g = Graph()

    try:
        print("Starting OWL parsing...")
        g.parse(owl_file, format="xml")  # Try RDF/XML first
        print("Parsing successful!")

        json_output = os.path.splitext(owl_file)[0] + ".json"
        json_ld = g.serialize(format="json-ld", indent=2)
        
        with open(json_output, "w", encoding="utf-8") as f:
            f.write(json_ld)
        
        print(f"Converted '{owl_file}' to JSON-LD: Saved as '{json_output}'")
        return json_output
    except Exception as e:
        print(f"Error parsing OWL file: {e}")
        sys.exit(1)

def extract_definitions(input_file, ontology_prefix):
    ontology_prefix = ontology_prefix.upper()  # Convert to uppercase for consistency

    # Load the input JSON or JSON-LD file
    with open(input_file, "r", encoding="utf-8") as f:
        data = json.load(f)

    # Extract relevant terms
    rows = []

    # Check if the file is JSON-LD and contains '@graph' or is a list
    if isinstance(data, list):
        nodes = data
    elif "@graph" in data:
        nodes = data["@graph"]
    elif "graphs" in data and isinstance(data["graphs"], list) and "nodes" in data["graphs"][0]:
        nodes = data["graphs"][0]["nodes"]
    else:
        print("Unsupported JSON structure.")
        sys.exit(1)

    for term in nodes:
        term_label = term.get("lbl", term.get("http://www.w3.org/2000/01/rdf-schema#label", [{}])[0].get("@value", "")).strip()  # Extract label (Value)
        term_id = term.get("id", term.get("@id", "")).strip()  # Extract ID
        term_definition = term.get("meta", {}).get("definition", {}).get("val", term.get("http://purl.obolibrary.org/obo/IAO_0000115", [{}])[0].get("@value", "")).strip()  # Extract Definition
        is_obsolete = term.get("meta", {}).get("deprecated", term.get("http://www.w3.org/2002/07/owl#deprecated", [{}])[0].get("@value", False))

        # Clean ID: Remove "http://purl.obolibrary.org/obo/"
        if term_id.startswith("http://purl.obolibrary.org/obo/"):
            term_id = re.sub(r"http://purl.obolibrary.org/obo/", "", term_id)

        # Keep only non-obsolete terms with a valid ID and definition AND matching ontology prefix
        if term_label and term_id and term_definition and not is_obsolete:
            if term_id.startswith(ontology_prefix + "_"):  # Match ontology prefix (e.g., ENVO_)
                rows.append([term_label, term_id, term_definition])

    # Output CSV file name
    output_file = os.path.splitext(input_file)[0] + f"_{ontology_prefix.lower()}.csv"

    # Write to CSV
    with open(output_file, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["Value", "ID", "Definition"])  # Header
        writer.writerows(rows)

    print(f"Filtered {len(rows)} terms with prefix '{ontology_prefix}' and saved to {output_file}.")
    return output_file

def move_files_to_subdirectory(files, subdirectory):
    if not os.path.exists(subdirectory):
        os.makedirs(subdirectory)
    for file in files:
        shutil.move(file, os.path.join(subdirectory, os.path.basename(file)))
    print(f"Moved files to subdirectory '{subdirectory}'.")

# Define similarity threshold (lower = stricter, higher = looser)
SIMILARITY_THRESHOLD = 5  # Edit distance of 3 or less is considered similar

def merge_numeric_stages(terms):
    """
    Merges sequential numeric ontology terms into general categories.
    """
    stage_groups = defaultdict(list)

    for term in terms:
        match = re.match(r"([A-Z]+)\.(\d{2,}) (.+)", term)  # Match SE.00, SE.01 format
        if match:
            prefix, number, description = match.groups()
            stage_groups[(prefix, description)].append(int(number))
        else:
            stage_groups[(term, None)].append(None)  # Non-numeric terms

    merged_terms = []
    for (prefix, description), numbers in stage_groups.items():
        if description and len(numbers) > 3:  # If multiple numeric stages exist
            min_num, max_num = min(numbers), max(numbers)
            if max_num - min_num <= 10:  # Merge if numbers are closely spaced
                merged_terms.append(f"{prefix} {description} (stages {min_num}-{max_num})")
            else:
                merged_terms.append(f"{prefix} {description} (various stages)")
        else:
            merged_terms.append(prefix)  # Keep non-numeric terms unchanged

    return merged_terms

def clean_term(term):
    """
    Normalize terms: remove common suffixes, lowercase, strip.
    """
    term = term.lower().strip()
    term = re.sub(r"\b(?:increased|decreased|high|low|abnormal|normal|variant)\b", "", term)
    term = re.sub(r"\b(?:quality|trait|property|pattern|structure|process|state)\b", "", term)
    return term.strip()

def cluster_terms(terms):
    """
    Groups terms that are similar based on Levenshtein distance.
    """
    clusters = defaultdict(list)
    
    for term in terms:
        cleaned_term = clean_term(term)

        # Find if there's already a similar term in the cluster
        found_cluster = None
        for key in clusters.keys():
            if levenshtein_distance(cleaned_term, key) <= SIMILARITY_THRESHOLD:
                found_cluster = key
                break

        # If a similar cluster exists, add term to that cluster
        if found_cluster:
            clusters[found_cluster].append(term)
        else:
            clusters[cleaned_term].append(term)  # Create a new cluster

    return clusters

def trim_similar_terms(csv_file):
    output_file = csv_file.replace(".csv", "_trim.csv")
    
    # Read CSV terms
    with open(csv_file, "r", encoding="utf-8") as f:
        reader = csv.reader(f)
        header = next(reader)  # Keep the header row
        terms = [row[0].strip() for row in reader]

    # **Step 1: Merge numeric ontology stages**
    merged_terms = merge_numeric_stages(terms)

    # **Step 2: Cluster similar terms**
    term_clusters = cluster_terms(merged_terms)

    # **Step 3: Select representative term (shortest or most common)**
    final_terms = {min(cluster, key=len) for cluster in term_clusters.values()}

    # Write cleaned terms to new CSV
    with open(output_file, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(header)  # Keep header
        for term in sorted(final_terms):  # Sort for consistency
            writer.writerow([term])

    print(f"Trimmed and merged numeric stages. Saved to '{output_file}'.")
    return output_file

def calculate_openai_token_count(trim_csv_file):
    file_extension = os.path.splitext(trim_csv_file)[1].lower()

    # Load the file based on its extension
    if file_extension == ".json":
        with open(trim_csv_file, "r", encoding="utf-8") as f:
            data = json.load(f)
        text = json.dumps(data)
    elif file_extension == ".csv":
        with open(trim_csv_file, "r", encoding="utf-8") as f:
            reader = csv.reader(f)
            data = list(reader)
        text = "\n".join([",".join(row) for row in data])
    else:
        print("Unsupported file format. Please provide a JSON or CSV file.")
        sys.exit(1)

    # Get exact OpenAI token count
    num_tokens_openai = len(tiktoken.encoding_for_model("gpt-4").encode(text))

    print(f"OpenAI Token Count: {num_tokens_openai}")
    return num_tokens_openai

# Usage example:
if len(sys.argv) != 3:
    print("Usage: python ontology_etl_combined.py <input_owl_file> <ontology_prefix>")
    sys.exit(1)

input_owl_file = sys.argv[1]
ontology_prefix = sys.argv[2]

# Step 1: Convert OWL to JSON-LD
json_ld_file = convert_owl_to_json(input_owl_file)

# Step 2: Extract definitions
csv_file = extract_definitions(json_ld_file, ontology_prefix)

# Step 3: Trim similar terms in the CSV
trimmed_csv_file = trim_similar_terms(csv_file)

# Step 4: Calculate OpenAI token count for the trimmed CSV file
calculate_openai_token_count(trimmed_csv_file)

# Step 5: Move generated files to subdirectory
base_name = os.path.splitext(os.path.basename(input_owl_file))[0]
subdirectory = base_name.split("_")[0]
move_files_to_subdirectory([json_ld_file, csv_file, trimmed_csv_file], subdirectory)