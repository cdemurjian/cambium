"""Run once to produce isa.study.xlsx fixture for Variant E tests."""
from pathlib import Path
from openpyxl import Workbook

wb = Workbook()
wb.remove(wb.active)

isa_study = wb.create_sheet("isa_study")
isa_study.append(["Investigation Title", "Le Floch test fixture"])
isa_study.append(["Investigation Identifier", "TESTE001"])
isa_study.append(["Comment[License]", "CC BY 4.0"])

material = wb.create_sheet("Material")
material.append([
    "Input [Source Name]",
    "Characteristic [Organism]", "Term Source REF (MIAPPE:0041)", "Term Accession Number (MIAPPE:0041)",
    "Characteristic [Genus]",
    "Characteristic [Species]",
    "Characteristic [Infraspecific name]",
    "Characteristic [Biological material latitude]",
    "Characteristic [Biological material longitude]",
    "Characteristic [Material source DOI]",
    "Output [Sample Name]",
])
material.append([
    "src1",
    "Populus trichocarpa", "NCBITaxon", "3694",
    "Populus",
    "trichocarpa",
    "Nisqually-1",
    "48.45",
    "-122.30",
    "10.1234/material",
    "sample1",
])

out = Path(__file__).parent / "isa.study.xlsx"
wb.save(out)
print(f"Wrote {out}")
