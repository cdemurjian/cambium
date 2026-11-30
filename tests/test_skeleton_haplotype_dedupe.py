"""M21 (F15) — skeleton-level haplotype/canonical dedupe defense-in-depth."""
import pytest

from harness.pipeline.skeleton import dedupe_haplotype_bms_when_canonical_present


def test_demotes_meg_bms_when_plink_canonical_present():
    """When data_files includes both .ped and .meg, demote .meg BMs to analytical_summaries."""
    bms = [
        {"biologicalMaterialId": "AL004_DNA121", "source_file": "files/data/adriana118.ped"},
        {"biologicalMaterialId": "SEQ_ALAA20-1", "source_file": "files/data/Gene_sequences/COMT1.meg"},
        {"biologicalMaterialId": "SEQ_BGRA3a", "source_file": "files/data/Gene_sequences/TTG1.meg"},
    ]
    ous = [
        {"obsUnitId": "AL004_DNA121", "source_file": "files/data/adriana118.ped"},
        {"obsUnitId": "SEQ_ALAA20-1", "source_file": "files/data/Gene_sequences/COMT1.meg"},
    ]
    asums = []
    data_files = [
        {"file_name": "adriana118.ped"},
        {"file_name": "COMT1.meg"},
    ]
    linkage_notes = []

    kept_bms, kept_ous, asums = dedupe_haplotype_bms_when_canonical_present(
        bms, ous, asums, data_files, linkage_notes
    )
    assert len(kept_bms) == 1 and kept_bms[0]["biologicalMaterialId"] == "AL004_DNA121"
    assert len(kept_ous) == 1 and kept_ous[0]["obsUnitId"] == "AL004_DNA121"
    assert len(asums) == 3  # 2 BMs + 1 OU demoted
    assert any("M21 dedupe" in n.get("note", "") for n in linkage_notes)


def test_no_demotion_when_canonical_absent():
    """When data_files has no .ped/.vcf, leave .meg BMs alone (geraldes-style FASTA-only)."""
    bms = [
        {"biologicalMaterialId": "Tricho_10956", "source_file": "files/data/COMT1.fas"},
    ]
    ous = [
        {"obsUnitId": "Tricho_10956", "source_file": "files/data/COMT1.fas"},
    ]
    asums = []
    data_files = [
        {"file_name": "COMT1.fas"},  # no PLINK/VCF canonical source
    ]
    linkage_notes = []
    kept_bms, kept_ous, asums = dedupe_haplotype_bms_when_canonical_present(
        bms, ous, asums, data_files, linkage_notes
    )
    assert len(kept_bms) == 1, "FASTA-only studies should not trigger M21 demotion"
    assert len(asums) == 0
    assert linkage_notes == []


def test_no_demotion_when_no_derived_files():
    """When data_files has .ped but no .meg/.fasta/.nwk, nothing to demote."""
    bms = [
        {"biologicalMaterialId": "BM_001", "source_file": "files/data/adriana118.ped"},
    ]
    ous = []
    asums = []
    data_files = [{"file_name": "adriana118.ped"}]
    linkage_notes = []
    kept_bms, kept_ous, asums = dedupe_haplotype_bms_when_canonical_present(
        bms, ous, asums, data_files, linkage_notes
    )
    assert len(kept_bms) == 1
    assert linkage_notes == []
