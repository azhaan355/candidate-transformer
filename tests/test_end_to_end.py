"""Deterministic end-to-end tests for supported pipeline input combinations."""

from pathlib import Path
from unittest.mock import Mock

from pipeline.pipeline import run_pipeline
from pipeline.schema import CandidateProfile, RuntimeConfig


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_CSV = PROJECT_ROOT / "sample_inputs" / "recruiter.csv"
GITHUB_URL = "https://github.com/janedoe"


def _response(status_code: int, payload: object) -> Mock:
    response = Mock()
    response.status_code = status_code
    response.json.return_value = payload
    return response


def _mock_github_get(url: str, **kwargs) -> Mock:
    if url.endswith("/repos"):
        return _response(
            200,
            [
                {"language": "Python"},
                {"language": "Go"},
                {"language": "Python"},
            ],
        )
    return _response(
        200,
        {
            "login": "janedoe",
            "name": "Jane Doe",
            "bio": "Backend engineer",
            "location": "Austin, TX",
            "blog": "https://janedoe.example",
            "public_repos": 3,
        },
    )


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
            ],
            "include_confidence": False,
            "include_provenance": False,
            "on_missing": "null",
        }
    )


def test_csv_only_default_output_end_to_end():
    results = run_pipeline(csv_path=str(SAMPLE_CSV), github_url=None)

    assert len(results) == 2
    assert set(results[0]) == set(CandidateProfile.model_fields)
    assert results[0]["full_name"] == "Asha Patel"
    assert results[0]["phones"] == ["+14155550182"]
    assert results[0]["provenance"]


def test_github_only_uses_mocked_http_and_returns_default_output(monkeypatch):
    monkeypatch.setattr(
        "pipeline.extractor.github_extractor.httpx.get", _mock_github_get
    )

    results = run_pipeline(csv_path=None, github_url=GITHUB_URL)

    assert len(results) == 1
    assert set(results[0]) == set(CandidateProfile.model_fields)
    assert results[0]["full_name"] == "Jane Doe"
    assert {skill["name"] for skill in results[0]["skills"]} == {"Python", "Go"}
    assert results[0]["links"] == [
        {"type": "github", "url": GITHUB_URL},
        {"type": "other", "url": "https://janedoe.example"},
    ]


def test_csv_and_github_pair_row_merge_into_one_candidate(monkeypatch):
    monkeypatch.setattr(
        "pipeline.extractor.github_extractor.httpx.get", _mock_github_get
    )

    results = run_pipeline(
        csv_path=str(SAMPLE_CSV),
        github_url=GITHUB_URL,
        github_pairs_with_csv_row=1,
    )

    assert len(results) == 2
    assert results[0]["full_name"] == "Asha Patel"
    assert {skill["name"] for skill in results[0]["skills"]} >= {"Python", "Go"}
    assert {link["type"] for link in results[0]["links"]} >= {
        "linkedin",
        "github",
    }
    assert results[1]["full_name"] == "Marcus Lee"


def test_custom_config_output_end_to_end():
    results = run_pipeline(
        csv_path=str(SAMPLE_CSV), github_url=None, config=_custom_config()
    )

    assert results == [
        {
            "full_name": "Asha Patel",
            "primary_email": "asha.patel@gmail.com",
        },
        {
            "full_name": "Marcus Lee",
            "primary_email": "marcus.lee@outlook.com",
        },
    ]
