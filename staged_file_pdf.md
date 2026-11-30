# Staged PDF Audit — `input_pdfs/`

Last updated: 2026-05-25 after Step 1 (rsync auto-fetched) + Step 2 (Zenodo archives) + manual drop of 5 Wiley Supporting Information bundles.

## READY for pipeline (staged supplements present)

### Phase 3 / Populus papers (`input_pdfs/<slug>.pdf`)

```
input_pdfs/bezemer-2016.pdf              (5 files)
input_pdfs/evans-2014.pdf               (15 files)  [trial study]
input_pdfs/geraldes-2011.pdf             (3 files)
input_pdfs/geraldes-2013.pdf             (3 files)  [Phase 3]
input_pdfs/geraldes-2014.pdf             (3 files)  [Phase 3]
input_pdfs/geraldes-2015.pdf            (20 files)  [trial study]
input_pdfs/gonzalez-2016.pdf             (1 file)
input_pdfs/guerra-2019.pdf               (8 files)  [trial study]
input_pdfs/jordan-2017.pdf               (6 files)
input_pdfs/mckown-2013.pdf               (2 files)  [Phase 3 — manual Wiley pull]
input_pdfs/mckown-2017.pdf               (4 files)  [Phase 3]
input_pdfs/mckown-2018.pdf               (3 files)  [Phase 3 — manual Wiley pull]
input_pdfs/mostert-o-neill-2020.pdf      (2 files)
input_pdfs/nagle-2023-regeneration.pdf   (4 files)  [Phase 3]
input_pdfs/nagle-2023-rooting.pdf        (3 files)  [Phase 3]
input_pdfs/piot-2020.pdf                 (1 file)
input_pdfs/resende-2017.pdf              (7 files)
input_pdfs/shu-2024.pdf                  (1 file)
input_pdfs/suarez-gonzalez-2016.pdf     (26 files)  [trial study]
input_pdfs/wieghill-2018.pdf             (1 file)
input_pdfs/zhang-2018.pdf                (1 file)   [Phase 3]
```

### Gold standard (`input_pdfs/gold_standard/<slug>/<slug>.pdf`)

```
input_pdfs/gold_standard/heuermann_2024/heuermann_2024.pdf      (6 files)   ✓ Wiley Supporting Info pulled
input_pdfs/gold_standard/hobby_2025/hobby_2025.pdf             (38 files)   ✓ fully covered (Zenodo)
input_pdfs/gold_standard/knoch_2024/knoch_2024.pdf             (11 files)   ✓ Wiley Supporting Info pulled
input_pdfs/gold_standard/le_floch_2026/le_floch_2026.pdf       (36 files)   ✓ fully covered (Zenodo ×5)
input_pdfs/gold_standard/papoutsoglou_2020/papoutsoglou_2020.pdf (215 files) partial — see sub-study note below
input_pdfs/gold_standard/schulthess_2022/schulthess_2022.pdf    (2 files)   partial — publisher PDFs only
input_pdfs/gold_standard/shi_2025/shi_2025.pdf                  (1 file)    partial — needs Elsevier Supplementary Materials
```

## NEEDS FILES (still missing)

### Phase 3

```
input_pdfs/mckown-2014-gwas.pdf       ⚠ DOI extraction collided with mckown-2014-stromata on 10.1111/mec.12969 — verify before pulling
input_pdfs/mckown-2014-stromata.pdf   ⚠ same — open both PDFs' first pages to confirm which is which
```

### Gold standard

```
input_pdfs/gold_standard/shi_2025/shi_2025.pdf
    → https://www.sciencedirect.com/science/article/pii/S2352340925006717
    → Supplementary Materials section
```

### Other Populus papers (out of Phase 3 scope but listed for completeness)

```
input_pdfs/chhatre-2018.pdf
input_pdfs/dillon-2015.pdf
input_pdfs/flores-renteria-2021.pdf
input_pdfs/jill-2010.pdf
input_pdfs/keller-2010.pdf
input_pdfs/merimans-2017.pdf
input_pdfs/soolan-2009.pdf
input_pdfs/soolan-2017.pdf
input_pdfs/tuskan-2018.pdf
input_pdfs/xie-2009.pdf
input_pdfs/xie-2012.pdf
input_pdfs/zhang-2019.pdf
```

---

## papoutsoglou_2020 sub-study structure

Per the paper's Notes S1, papoutsoglou_2020 is a **MIAPPE 1.1 evaluation paper** that curates **6 distinct sub-datasets** from 5 organizations. The 215 files currently staged cover only **3 of the 6 sub-studies** (the VIB Maize ones from Zenodo).

| # | Sub-study | Organism | Notes ref | Source | DOI | Staged? |
|---|---|---|---|---|---|---|
| 1 | Cork oak (iBET) | *Quercus suber* | S1.1 | Portail Data INRAE | 10.15454/AH6U4A | ✗ |
| 2 | Arabidopsis (IPK) | *A. thaliana* | S1.2 | e!DAL | 10.5447/IPK/2020/3 | ✗ |
| 3 | Barley (IPK) | *Hordeum vulgare* | S1.3 | e!DAL | 10.5447/IPK/2020/4 | ✗ |
| 4 | Wheat (GnpIS) | *Triticum aestivum* | S1.4 | Portail Data INRAE | 10.15454/1AFKZ2 | ✗ |
| 5 | Poplar (GnpIS) ⭐ | *Populus × generosa* | S1.5 | Portail Data INRAE | 10.15454/EASUQV | ✗ TreeGenes-relevant |
| 6a | Maize biparental RIL | *Zea mays* | S1.6 | Zenodo 3553692 | 10.5281/zenodo.3553692 | ✓ (53 files) |
| 6b | Maize MAGIC field | *Zea mays* | S1.6 | Zenodo 3553749 | 10.5281/zenodo.3553749 | ✓ (5 files) |
| 6c | Maize MAGIC chamber | *Zea mays* | S1.6 | Zenodo 3553768 | 10.5281/zenodo.3553768 | ✓ (49 files) |

### Suggested representation options

**Option A — sub_studies/ subdir (keeps papoutsoglou as one paper):**
```
input_pdfs/gold_standard/papoutsoglou_2020/
├── papoutsoglou_2020.pdf
├── files/
│   ├── data/, publisher/   (auto-fetched, already in place)
│   └── supplemental/
│       ├── nph16544-sup-0001-notess1.pdf
│       ├── nph16544-sup-0002-tables1.pdf
│       └── zenodo_<id>/    (3 archives extracted, already in place)
└── sub_studies/
    ├── ibet_cork_oak/         # download from 10.15454/AH6U4A
    ├── ipk_arabidopsis/       # download from 10.5447/IPK/2020/3
    ├── ipk_barley/            # download from 10.5447/IPK/2020/4
    ├── gnpis_wheat/           # download from 10.15454/1AFKZ2
    ├── gnpis_poplar/          # download from 10.15454/EASUQV
    └── vib_maize/             # could symlink/move existing zenodo_*/ dirs here
```

**Option B — separate gold_standard slugs per sub-study:**

Treat each sub-study as its own gold-standard entry with the primary literature reference (e.g. `monclus_2012_poplar/` from BMC Plant Biology 12:173). This treats papoutsoglou as a curation paper but extracts the scientific value from each underlying study's primary literature. Best if the pipeline cares about per-study MIAPPE compliance rather than the meta-paper.

**Option C — leave as-is, treat papoutsoglou as one paper:**

Accept the current 215-file dump as "papoutsoglou's supplements." Pipeline extracts metadata about all 6 sub-studies from the meta-paper but doesn't separately characterize each underlying biological dataset. Simplest, but loses the per-sub-study cleanliness MIAPPE expects.

**Recommendation:** Option A keeps the paper-to-sub-study mapping explicit, lets the pipeline see all sub-study data in one place, and is reversible. Most useful for the gold-standard evaluation track.

---

## Browser-pull list (still needed)

```
mckown-2014-gwas / mckown-2014-stromata
    → Verify which PDF is which (DOI collision)
    → Visit each Wiley landing page → Supporting Information
    → Drop into input_pdfs/files/<correct slug>/supplemental/

shi_2025
    → https://www.sciencedirect.com/science/article/pii/S2352340925006717
    → Supplementary Materials
    → Drop into input_pdfs/gold_standard/shi_2025/files/supplemental/

papoutsoglou_2020 sub-studies (5 missing)
    → 10.15454/AH6U4A    (cork oak — INRAE)
    → 10.5447/IPK/2020/3 (arabidopsis — e!DAL)
    → 10.5447/IPK/2020/4 (barley — e!DAL)
    → 10.15454/1AFKZ2    (wheat — INRAE)
    → 10.15454/EASUQV    (poplar — INRAE)
    → See "papoutsoglou_2020 sub-study structure" section above
```
