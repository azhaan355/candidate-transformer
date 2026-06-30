"""Tests for runtime-config normalization in the projection layer."""

import pytest

from pipeline.projector import project_profile
from pipeline.schema import CandidateProfile, RuntimeConfig, Skill


def _profile() -> CandidateProfile:
    return CandidateProfile(
        candidate_id="candidate-1",
        full_name="Jane Doe",
        phones=["(415) 555-0182"],
        skills=[Skill(name="py", confidence=0.8, sources=["recruiter_csv:1"])],
        overall_confidence=0.8,
    )


def _config(field: dict) -> RuntimeConfig:
    return RuntimeConfig.model_validate(
        {
            "fields": [field],
            "include_confidence": False,
            "include_provenance": False,
        }
    )


def test_e164_normalization_is_applied_during_projection():
    config = _config(
        {
            "path": "phone",
            "from": "phones[0]",
            "type": "string",
            "normalize": "E164",
        }
    )

    assert project_profile(_profile(), config) == {"phone": "+14155550182"}


def test_canonical_normalization_is_applied_during_projection():
    config = _config(
        {
            "path": "skills",
            "from": "skills[].name",
            "type": "string[]",
            "normalize": "canonical",
        }
    )

    assert project_profile(_profile(), config) == {"skills": ["Python"]}


def test_unsupported_normalization_is_rejected_by_config():
    with pytest.raises(ValueError, match="Unsupported normalization"):
        _config(
            {
                "path": "full_name",
                "type": "string",
                "normalize": "uppercase",
            }
        )


def test_omitted_normalization_preserves_existing_projection_behavior():
    config = _config(
        {"path": "skills", "from": "skills[].name", "type": "string[]"}
    )

    assert project_profile(_profile(), config) == {"skills": ["py"]}
