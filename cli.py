"""Command-line entry point for the candidate data transformer.

This module contains no business logic. It only parses arguments, optionally
loads the runtime config, calls run_pipeline(), and writes or prints the result.
"""

import argparse
import json
import sys

from pydantic import ValidationError

from pipeline.pipeline import run_pipeline
from pipeline.schema import RuntimeConfig


def _build_parser() -> argparse.ArgumentParser:
    """Construct the CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="candidate-transformer",
        description="Transform Recruiter CSV and GitHub profile data into "
        "one canonical, configurable candidate output.",
    )
    parser.add_argument("--csv", metavar="PATH", help="Path to a Recruiter CSV file.")
    parser.add_argument("--github", metavar="URL", help="A GitHub profile URL.")
    parser.add_argument(
        "--config",
        metavar="PATH",
        help="Optional path to a runtime configuration JSON file. If omitted, "
        "the complete canonical profile is returned.",
    )
    parser.add_argument(
        "--output", metavar="PATH", help="Path to write the output JSON file."
    )
    parser.add_argument(
        "--pair-row",
        metavar="INTEGER",
        type=int,
        default=None,
        help="1-indexed CSV row that the --github profile belongs to, if known.",
    )
    return parser


def _load_config(config_path: str) -> RuntimeConfig:
    """Load and validate a RuntimeConfig from a JSON file.

    Raises:
        FileNotFoundError: If the config file does not exist.
        ValueError: If the file is not valid JSON or fails RuntimeConfig validation.
    """
    try:
        with open(config_path, encoding="utf-8") as f:
            raw = json.load(f)
    except FileNotFoundError:
        raise FileNotFoundError(f"Config file not found: {config_path}")
    except json.JSONDecodeError as exc:
        raise ValueError(f"Config file is not valid JSON: {config_path} ({exc})")

    try:
        return RuntimeConfig.model_validate(raw)
    except ValidationError as exc:
        raise ValueError(f"Invalid runtime config: {exc}")


def main() -> None:
    """Parse arguments, run the pipeline, and emit the result."""
    parser = _build_parser()
    args = parser.parse_args()

    if args.csv is None and args.github is None:
        parser.error("At least one of --csv or --github must be provided.")

    try:
        config = _load_config(args.config) if args.config is not None else None
        results = run_pipeline(
            csv_path=args.csv,
            github_url=args.github,
            config=config,
            github_pairs_with_csv_row=args.pair_row,
        )
    except (FileNotFoundError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)

    output_json = json.dumps(results, indent=2)

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(output_json)
    else:
        print(output_json)


if __name__ == "__main__":
    main()
