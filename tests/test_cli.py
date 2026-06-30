"""Tests for the command-line input and output surface."""

import json
import sys
from pathlib import Path

import pytest

from cli import main


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_CSV = PROJECT_ROOT / "sample_inputs" / "recruiter.csv"


def test_cli_successful_execution(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["cli.py", "--csv", str(SAMPLE_CSV)])

    main()

    output = json.loads(capsys.readouterr().out)
    assert len(output) == 2
    assert output[0]["full_name"] == "Asha Patel"
    assert "provenance" in output[0]


def test_cli_missing_required_inputs(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["cli.py"])

    with pytest.raises(SystemExit) as exc_info:
        main()

    assert exc_info.value.code == 2
    assert "At least one of --csv or --github" in capsys.readouterr().err


def test_cli_invalid_config_path(monkeypatch, capsys, tmp_path):
    missing_config = tmp_path / "missing.json"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "cli.py",
            "--csv",
            str(SAMPLE_CSV),
            "--config",
            str(missing_config),
        ],
    )

    with pytest.raises(SystemExit) as exc_info:
        main()

    assert exc_info.value.code == 1
    assert "Config file not found" in capsys.readouterr().err


def test_cli_invalid_github_url(monkeypatch, capsys):
    monkeypatch.setattr(
        sys, "argv", ["cli.py", "--github", "https://example.com/not-github"]
    )

    with pytest.raises(SystemExit) as exc_info:
        main()

    assert exc_info.value.code == 1
    assert "No valid records could be extracted" in capsys.readouterr().err
