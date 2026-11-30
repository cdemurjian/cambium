"""
Tier-0 test: verify that the field names the obsunit prompt instructs the LLM
to emit can be validated first-pass by ObsUnitLLMOutput without a repair call.

No API calls are made.  The payload is built from the field casing in the
prompt's output example (obsunit_samples_prompt.txt) so we know exactly what
the LLM would produce if it followed the prompt literally.

Phase A: build the payload in the LEGACY (snake_case) casing the OLD prompt
         used → expect ValidationError (documents the bug).
Phase B: build the payload in the CORRECT (camelCase) casing that the NEW
         prompt should instruct → expect success (documents the fix).
"""

import pytest
from pydantic import ValidationError

from harness.pipeline.llm import ObsUnitLLMOutput


# ---------------------------------------------------------------------------
# Representative payload using the LEGACY snake_case field names that the OLD
# prompt emitted (and that the model rejects).
# ---------------------------------------------------------------------------
LEGACY_SNAKE_CASE_PAYLOAD = {
    # top-level key the old prompt used instead of experimental_factors /
    # observed_variables
    "trait_methods": [
        {
            "traitName": "tree height",
            "methodName": "laser hypsometer",
            "methodDesc": "Height measured using a Haglöf laser hypsometer to nearest 0.1 m",
            "scaleName": "m",
            "scaleType": "Numerical",
        }
    ],
    "experimental_design": {
        # snake_case field names the old prompt used
        "design_type": "randomized complete block design",
        "design_type_accession": "AGRO:00000340",
        "total_observation_units": 461,
        "replication": {
            "type": "clonal",
            "replicates_per_unit": "4-20",
            "notes": "Variable replication across accessions",
        },
        "blocking": {
            "present": True,
            "num_blocks": 2,
            "block_factor": "site",
        },
        "factors": [
            {"name": "genotype", "levels": 461, "type": "biological"},
        ],
        "evidence_text": "Plants were arranged in 2 blocks.",
        "confidence": "High",
    },
    "observation_units": [
        {
            # snake_case field names the old prompt used
            "unit_type": "plant",
            "unit_type_definition": "Individual tree in common garden",
            "total_count": 461,
            "identifier_pattern": "accession ID",
            "spatial_info": "Common gardens at Surrey and Terrace, BC",
            "notes": "Accessions represent distinct provenances",
        }
    ],
    "samples": [
        {
            # snake_case field names the old prompt used
            "sample_type": "leaf tissue",
            "anatomical_entity": "leaf",
            "anatomical_entity_accession": "PO:0009025",
            "development_stage": None,
            "collection_date": "spring 2008",
            "collection_method": "branch cuttings",
            "purpose": "DNA extraction for SNP genotyping",
            "samples_per_unit": 1,
            "total_samples": None,
            "storage_method": None,
            "evidence_text": "Samples were taken from these sites in spring 2008",
            "confidence": "Medium",
        }
    ],
}


# ---------------------------------------------------------------------------
# Representative payload using the CORRECT camelCase field names that the NEW
# prompt instructs — must validate first-pass.
# ---------------------------------------------------------------------------
CORRECT_CAMEL_CASE_PAYLOAD = {
    # Top-level keys match ObsUnitLLMOutput exactly
    "experimental_design": {
        "expeDesignType": "randomized complete block design",
        "expeDesignTypeAccession": "AGRO:00000340",
        "expeDesignDesc": "Clonal field trial with 2 common-garden sites as blocks.",
        "totalObservationUnits": 461,
        "obsUnitLevelHierarchy": "plant > genotype",
        "obsUnitDesc": "Individual planted tree (ramet)",
        "replication": {
            "type": "clonal",
            "replicates_per_unit": "4-20",
            "notes": "Variable replication across accessions",
        },
        "blocking": {
            "present": True,
            "num_blocks": 2,
            "block_factor": "site",
        },
        "evidence_text": "Plants were arranged in 2 blocks.",
        "confidence": "High",
        "notes": None,
    },
    "experimental_factors": [
        {
            "expeFactorType": "genotype",
            "expeFactorDesc": "Distinct poplar genotypes/provenances",
            "expeFactorValues": ["genotype A", "genotype B"],
            "evidence_text": "461 distinct accessions were tested.",
            "confidence": "High",
            "notes": None,
        }
    ],
    "observation_units": [
        {
            "obsUnitType": "plant",
            "obsUnitDescription": "Individual tree in common garden",
            "totalCount": 461,
            "identifierPattern": "accession ID",
            "spatialDistribution": ["Common gardens at Surrey and Terrace, BC"],
            "obsUnitFactorValue": [],
            "isPhysicalUnit": True,
            "isAnalyticalUnit": False,
            "evidence_text": "461 individual trees planted at 2 sites.",
            "confidence": "High",
            "notes": "Accessions represent distinct provenances",
        }
    ],
    "samples": [
        {
            "sampleType": "leaf tissue",
            "sampleDesc": "Fresh leaf tissue for DNA extraction",
            "anatomicalEntity": "vascular leaf",
            "anatomicalEntityAccession": "PO:0009025",
            "developmentStage": None,
            "developmentStageAccession": None,
            "collectionDate": "spring 2008",
            "collectionMethod": "branch cuttings",
            "storageMethod": None,
            "purpose": "DNA extraction for SNP genotyping",
            "sourceObservationUnit": "plant",
            "sourceBiologicalMaterial": None,
            "samplesPerUnit": 1,
            "totalSamples": None,
            "evidence_text": "Samples were taken from these sites in spring 2008",
            "confidence": "Medium",
            "notes": None,
        }
    ],
    "observed_variables": [
        {
            "variableId": "PH_001",
            "variableName": "tree height",
            "traitName": "plant height",
            "traitEntity": "plant",
            "traitEntityAccessionNumber": "PO:0000003",
            "traitCharacteristic": "height",
            "traitCharacteristicAccessionNumber": None,
            "methodName": "laser hypsometer",
            "methodDesc": "Height measured using a Haglöf laser hypsometer to nearest 0.1 m",
            "methodRef": None,
            "scaleName": "m",
            "scaleType": "Numerical",
            "timeScale": None,
            "recordedOn": None,
            "sourceSample": None,
            "sourceObservationUnit": "plant",
            "evidence_text": "Height was measured with a laser hypsometer.",
            "confidence": "High",
            "notes": None,
        }
    ],
}


class TestObsUnitSchemaAlignment:
    def test_legacy_snake_case_payload_fails_validation(self):
        """The OLD prompt's snake_case output must NOT validate — documents the bug."""
        with pytest.raises(ValidationError):
            ObsUnitLLMOutput.model_validate(LEGACY_SNAKE_CASE_PAYLOAD)

    def test_correct_camel_case_payload_passes_first_pass(self):
        """The NEW prompt's camelCase output must validate without repair."""
        result = ObsUnitLLMOutput.model_validate(CORRECT_CAMEL_CASE_PAYLOAD)
        assert result.observation_units[0].obsUnitType == "plant"
        assert result.samples[0].sampleType == "leaf tissue"
        assert result.observed_variables[0].variableName == "tree height"
        assert result.experimental_factors[0].expeFactorType == "genotype"
        assert result.experimental_design.expeDesignType == "randomized complete block design"
