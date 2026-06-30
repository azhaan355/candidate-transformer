# Candidate Data Transformer

## Overview

This project transforms candidate information from multiple sources into a single canonical candidate profile and produces configurable JSON output.

By default, the CLI emits the complete canonical CandidateProfile. Supplying a runtime configuration projects the canonical profile into a custom output schema.

Supported sources:
- Recruiter CSV (structured)
- GitHub Profile via the GitHub REST API (unstructured)

---

## Requirements

- Python 3.11+
- pip

Install dependencies:

```bash
pip install -r requirements.txt
```

---

## Project Structure

```text
candidate_transformer/
|-- cli.py
|-- configs/
|   `-- runtime_config.json
|-- pipeline/
|-- sample_inputs/
|-- sample_outputs/
`-- tests/
```

---

## Running the Project

### Default Output (Complete Canonical Profile)

```bash
python cli.py --csv sample_inputs/recruiter.csv
```

### Custom Config Output

```bash
python cli.py --csv sample_inputs/recruiter.csv --config configs/runtime_config.json
```

### CSV + GitHub (Default Output)

```bash
python cli.py --csv sample_inputs/recruiter.csv --github https://github.com/<username> --pair-row 1
```

Add `--config configs/runtime_config.json` to the combined command to produce
the configured projection instead of the complete canonical profile.

Produced examples are checked in at
[`sample_outputs/default_output.json`](sample_outputs/default_output.json) and
[`sample_outputs/custom_output.json`](sample_outputs/custom_output.json).

---

## Runtime Configuration

When `--config` is supplied, the output format is controlled by
`configs/runtime_config.json`. Without it, the complete canonical profile is
returned.

Example:

```json
{
  "fields": [
    { "path": "full_name", "type": "string", "required": true },
    { "path": "primary_email", "from": "emails[0]", "type": "string" },
    { "path": "skills", "from": "skills[].name", "type": "string[]" }
  ],
  "include_confidence": true,
  "include_provenance": false,
  "on_missing": "null"
}
```

---

## Running Tests

```bash
python -m pytest
```

---

## Assumptions

- CSV rows represent distinct candidates; GitHub profiles are paired explicitly
  with `--pair-row` rather than by fuzzy name matching.
- Phone numbers without a country code use `US` as the parsing region.
- Recruiter CSV wins scalar conflicts because it is the structured source.

## Deliberately Descoped

- Automatic identity matching across sources.
- Authenticated GitHub requests and pagination beyond the first 100 repositories.
- ATS, LinkedIn, resume, education, and historical-experience extraction.
