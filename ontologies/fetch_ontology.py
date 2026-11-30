#!/usr/bin/env python3
"""
Fetch and process ontologies into CSV format for the NER pipeline.

Outputs CSV files with columns: Value, ID, Definition

Usage:
    python fetch_ontology.py co          # Fetch Crop Ontology
    python fetch_ontology.py co --url <url>  # Fetch from custom URL
    python fetch_ontology.py all         # Fetch all supported ontologies
    python fetch_ontology.py list        # List available ontologies

Supported ontologies:
    co   - Crop Ontology (trait terms for crops)
    to   - Trait Ontology (plant traits)
    uo   - Units of Measurement Ontology
"""

import argparse
import csv
import sys
from pathlib import Path

try:
    import pronto
except ImportError:
    print("Error: pronto is required. Install with: pip install pronto")
    sys.exit(1)

try:
    import requests
except ImportError:
    print("Error: requests is required. Install with: pip install requests")
    sys.exit(1)


# Known ontology sources
ONTOLOGY_SOURCES = {
    "to": {
        "name": "Trait Ontology (Plant Traits)",
        "url": "http://purl.obolibrary.org/obo/to.obo",
        "prefix": "TO:",
        "output_name": "co",  # Save as co.csv for pipeline compatibility
        "description": "Plant trait ontology - includes crop traits (TO namespace)",
    },
    "uo": {
        "name": "Units of Measurement Ontology",
        "url": "http://purl.obolibrary.org/obo/uo.obo",
        "prefix": "UO:",
        "output_name": "uo",
        "description": "Units of measurement for scientific data",
    },
    "peco": {
        "name": "Plant Experimental Conditions Ontology",
        "url": "http://purl.obolibrary.org/obo/peco.obo",
        "prefix": "PECO:",
        "output_name": "peco",
        "description": "Experimental conditions for plant studies",
    },
}

OUTPUT_DIR = Path(__file__).parent / "outputs"


def download_ontology(url: str, local_path: Path) -> bool:
    """Download ontology file from URL."""
    print(f"Downloading from {url}...")
    try:
        response = requests.get(url, timeout=60)
        response.raise_for_status()
        local_path.write_bytes(response.content)
        print(f"Downloaded to {local_path} ({len(response.content)} bytes)")
        return True
    except requests.RequestException as e:
        print(f"Error downloading: {e}")
        return False


def parse_obo_ontology(obo_path: Path, prefix: str) -> list[tuple[str, str, str]]:
    """Parse OBO ontology file and extract terms.

    Returns list of (label, id, definition) tuples.
    """
    print(f"Parsing {obo_path}...")

    try:
        # import_depth=0 prevents fetching remote imports (avoids SSL issues)
        onto = pronto.Ontology(str(obo_path), import_depth=0)
    except Exception as e:
        print(f"Error parsing ontology: {e}")
        return []

    terms = []
    skipped_prefix = 0
    skipped_obsolete = 0
    skipped_no_label = 0

    for term in onto.terms():
        # Get term ID
        term_id = term.id

        # Filter by prefix if specified
        if prefix and not term_id.startswith(prefix):
            skipped_prefix += 1
            continue

        # Skip obsolete terms
        if term.obsolete:
            skipped_obsolete += 1
            continue

        # Get label
        label = term.name
        if not label:
            skipped_no_label += 1
            continue

        # Get definition
        definition = term.definition or ""
        if hasattr(definition, 'text'):
            definition = definition.text or ""
        definition = str(definition).strip()

        # Clean up ID format (CO:0000001 -> CO_0000001)
        clean_id = term_id.replace(":", "_")

        terms.append((label, clean_id, definition))

    print(f"Extracted {len(terms)} terms with prefix '{prefix}'")
    if skipped_prefix > 0:
        print(f"  Skipped {skipped_prefix} terms with different prefix")
    if skipped_obsolete > 0:
        print(f"  Skipped {skipped_obsolete} obsolete terms")
    if skipped_no_label > 0:
        print(f"  Skipped {skipped_no_label} terms without labels")

    return terms


def write_csv(terms: list[tuple[str, str, str]], output_path: Path) -> None:
    """Write terms to CSV file."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["Value", "ID", "Definition"])
        for label, term_id, definition in sorted(terms, key=lambda x: x[1]):
            writer.writerow([label, term_id, definition])

    print(f"Wrote {len(terms)} terms to {output_path}")


def fetch_ontology(ont_key: str, custom_url: str = None) -> bool:
    """Fetch and process a single ontology."""
    if ont_key not in ONTOLOGY_SOURCES:
        print(f"Unknown ontology: {ont_key}")
        print(f"Available: {', '.join(ONTOLOGY_SOURCES.keys())}")
        return False

    config = ONTOLOGY_SOURCES[ont_key]
    url = custom_url or config["url"]
    prefix = config["prefix"]
    name = config["name"]
    output_name = config.get("output_name", ont_key)

    print(f"\n{'='*60}")
    print(f"Fetching {name}")
    print(f"{'='*60}")

    # Create temp file for download
    raw_dir = Path(__file__).parent / "raw_ontologies"
    raw_dir.mkdir(parents=True, exist_ok=True)
    local_path = raw_dir / f"{ont_key}.obo"

    # Download
    if not download_ontology(url, local_path):
        return False

    # Parse
    terms = parse_obo_ontology(local_path, prefix)
    if not terms:
        print(f"No terms extracted from {name}")
        return False

    # Write CSV
    output_path = OUTPUT_DIR / f"{output_name}.csv"
    write_csv(terms, output_path)

    # Summary
    terms_with_def = sum(1 for _, _, d in terms if d)
    print(f"\nSummary for {name}:")
    print(f"  Total terms: {len(terms)}")
    print(f"  With definitions: {terms_with_def}")
    print(f"  Output: {output_path}")

    return True


def list_ontologies():
    """List available ontologies and their status."""
    print("\nAvailable ontologies:")
    print("-" * 70)
    for key, config in ONTOLOGY_SOURCES.items():
        output_name = config.get("output_name", key)
        output_path = OUTPUT_DIR / f"{output_name}.csv"
        status = "✓ Downloaded" if output_path.exists() else "Not downloaded"
        print(f"  {key:6} - {config['name']:40} [{status}]")
        print(f"           {config['description']}")
        print(f"           Output: {output_name}.csv")
    print()
    print("Aliases:")
    print("  co     -> to (Trait Ontology saved as co.csv for pipeline compatibility)")
    print()


def main():
    parser = argparse.ArgumentParser(
        description="Fetch and process ontologies for the NER pipeline",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__
    )
    parser.add_argument(
        "ontology",
        nargs="?",
        default="list",
        help="Ontology to fetch (co, to, uo, all, list)"
    )
    parser.add_argument(
        "--url",
        help="Custom URL to fetch ontology from"
    )

    args = parser.parse_args()

    if args.ontology == "list":
        list_ontologies()
        return

    if args.ontology == "all":
        for ont_key in ONTOLOGY_SOURCES:
            fetch_ontology(ont_key)
        return

    # Handle 'co' alias -> redirect to 'to' which saves as co.csv
    ont_key = args.ontology
    if ont_key == "co":
        print("Note: 'co' is an alias for 'to' (Trait Ontology)")
        print("      The Trait Ontology includes plant/crop traits")
        ont_key = "to"

    if ont_key in ONTOLOGY_SOURCES:
        success = fetch_ontology(ont_key, args.url)
        sys.exit(0 if success else 1)
    else:
        print(f"Unknown ontology: {args.ontology}")
        list_ontologies()
        sys.exit(1)


if __name__ == "__main__":
    main()
