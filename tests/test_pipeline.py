"""End-to-end tests for default and configured pipeline output."""

from pathlib import Path

from cli import _build_parser
from pipeline.pipeline import run_pipeline
from pipeline.schema import CandidateProfile, RuntimeConfig


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_CSV = PROJECT_ROOT / "sample_inputs" / "recruiter.csv"


def _custom_config() -> RuntimeConfig:
    return RuntimeConfig.model_validate(
        {
            "fields": [
                {"path": "full_name", "type": "string", "required": True},
                {
                    "path": "primary_email",
                    "from": "emails[0]",
                    "type": "string",
                },
                {
                    "path": "skills",
                    "from": "skills[].name",
                    "type": "string[]",
                },
            ],
            "include_confidence": True,
            "include_provenance": False,
            "on_missing": "null",
        }
    )


def test_cli_config_is_optional():
    args = _build_parser().parse_args(["--csv", str(SAMPLE_CSV)])

    assert args.config is None


def test_default_output_returns_complete_canonical_profiles():
    results = run_pipeline(csv_path=str(SAMPLE_CSV), github_url=None)

    assert len(results) == 2
    assert set(results[0]) == set(CandidateProfile.model_fields)
    assert results[0]["full_name"] == "Asha Patel"
    assert results[0]["phones"] == ["+14155550182"]
    assert results[0]["overall_confidence"] == 0.9
    assert results[0]["provenance"]


def test_config_output_preserves_existing_projection_behavior():
    results = run_pipeline(
        csv_path=str(SAMPLE_CSV), github_url=None, config=_custom_config()
    )

    assert results == [
        {
            "full_name": "Asha Patel",
            "primary_email": "asha.patel@gmail.com",
            "skills": ["Python", "SQL", "Airflow", "dbt"],
            "overall_confidence": 0.9,
        },
        {
            "full_name": "Marcus Lee",
            "primary_email": "marcus.lee@outlook.com",
            "skills": ["Go", "PostgreSQL", "Docker"],
            "overall_confidence": 0.9,
        },
    ]


def test_config_remains_accepted_as_third_positional_argument():
    config = _custom_config()

    keyword_results = run_pipeline(
        csv_path=str(SAMPLE_CSV), github_url=None, config=config
    )
    positional_results = run_pipeline(str(SAMPLE_CSV), None, config)

    assert positional_results == keyword_results
