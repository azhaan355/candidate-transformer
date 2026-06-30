"""Validation tests for RuntimeConfig and its field specifications."""

import pytest
from pydantic import ValidationError

from pipeline.projector import project_profile
from pipeline.schema import CandidateProfile, RuntimeConfig


def test_duplicate_output_paths_are_rejected():
    with pytest.raises(ValueError, match="Duplicate output paths"):
        RuntimeConfig.model_validate(
            {
                "fields": [
                    {"path": "full_name", "type": "string"},
                    {"path": "full_name", "type": "string"},
                ]
            }
        )


def test_invalid_normalization_is_rejected():
    with pytest.raises(ValidationError, match="Unsupported normalization"):
        RuntimeConfig.model_validate(
            {
                "fields": [
                    {
                        "path": "full_name",
                        "type": "string",
                        "normalize": "uppercase",
                    }
                ]
            }
        )


def test_malformed_source_path_is_rejected():
    with pytest.raises(ValidationError, match="Malformed source path"):
        RuntimeConfig.model_validate(
            {
                "fields": [
                    {
                        "path": "primary_email",
                        "from": "emails[abc]",
                        "type": "string",
                    }
                ]
            }
        )


def test_valid_config_still_projects_successfully():
    config = RuntimeConfig.model_validate(
        {
            "fields": [
                {"path": "full_name", "type": "string", "required": True},
                {
                    "path": "primary_email",
                    "from": "emails[0]",
                    "type": "string",
                },
            ],
            "include_confidence": False,
            "include_provenance": False,
        }
    )
    profile = CandidateProfile(
        candidate_id="candidate-1",
        full_name="Jane Doe",
        emails=["jane@example.com"],
        overall_confidence=0.8,
    )

    assert project_profile(profile, config) == {
        "full_name": "Jane Doe",
        "primary_email": "jane@example.com",
    }
