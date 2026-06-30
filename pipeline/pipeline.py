"""Orchestrates the complete candidate data transformation pipeline.

This module contains no business logic of its own. It only coordinates
calls into the already-implemented extractors, normalizer, merger,
projector, and validator, in the order defined by the architecture.
"""

from pipeline.extractor.csv_extractor import RecruiterCSVExtractor
from pipeline.extractor.github_extractor import GitHubExtractor
from pipeline.merger import merge_records
from pipeline.normalizer import normalize_record
from pipeline.projector import project_profile
from pipeline.schema import RawRecord, RuntimeConfig
from pipeline.validator import validate_output


def _extract_csv(csv_path: str) -> list[RawRecord]:
    """Run the Recruiter CSV extractor, returning an empty list on failure
    rather than raising, so the caller can apply graceful degradation.
    """
    try:
        return RecruiterCSVExtractor().extract(csv_path)
    except (FileNotFoundError, ValueError):
        return []


def _extract_github(github_url: str) -> list[RawRecord]:
    """Run the GitHub extractor, returning an empty list on failure rather
    than raising, so the caller can apply graceful degradation.
    """
    try:
        return GitHubExtractor().extract(github_url)
    except (ValueError, LookupError, ConnectionError, RuntimeError):
        return []


def _group_by_candidate(
    csv_records: list[RawRecord],
    github_records: list[RawRecord],
    github_pairs_with_csv_row: int | None,
) -> list[list[RawRecord]]:
    """Group normalized RawRecords into one list per candidate.

    Every CSV row is always its own candidate -- a recruiter export never
    needs cross-row merging within itself. GitHub records cannot be
    automatically matched to a CSV row: our GitHub extractor has no
    access to a candidate's email, the one reliable shared key our
    sources could use, so attempting any other automatic match (e.g.
    fuzzy name matching) would risk silently merging two different
    people. Per the finalized merge design, the caller may instead state
    explicitly which CSV row a GitHub profile belongs to via
    `github_pairs_with_csv_row` (1-indexed, matching RawRecord.source_id
    from the CSV extractor). If no pairing is given, GitHub records form
    their own separate, unmatched candidate group -- an honest, correctly
    separate profile rather than a guessed merge.
    """
    groups: list[list[RawRecord]] = [[record] for record in csv_records]

    if not github_records:
        return groups

    if github_pairs_with_csv_row is not None:
        target_index = github_pairs_with_csv_row - 1
        if 0 <= target_index < len(groups):
            groups[target_index].extend(github_records)
            return groups

    groups.extend([record] for record in github_records)
    return groups


def run_pipeline(
    csv_path: str | None,
    github_url: str | None,
    config: RuntimeConfig | None = None,
    github_pairs_with_csv_row: int | None = None,
) -> list[dict]:
    """Run the pipeline, optionally projecting through a runtime config.

    At least one of csv_path or github_url must be provided. If both are
    provided and one source fails (missing file, network error, rate
    limit, etc.), the pipeline continues using the remaining successful
    source. It only fails if every requested source fails.

    Every CSV row is treated as its own candidate. If github_url is also
    provided, github_pairs_with_csv_row may be used to explicitly state
    which CSV row (1-indexed) that GitHub profile belongs to; without
    it, the GitHub profile is returned as its own separate, unmatched
    candidate, since no source-internal signal can safely establish that
    link automatically.

    Args:
        csv_path: Path to a Recruiter CSV file, or None to skip this source.
        github_url: A GitHub profile URL, or None to skip this source.
        config: Optional runtime configuration controlling the output shape.
            If omitted, the complete canonical CandidateProfile is returned.
        github_pairs_with_csv_row: 1-indexed CSV row this GitHub profile
            belongs to, if known. Ignored if github_url is not provided.

    Returns:
        One output dict per candidate: complete canonical profiles when config is
        omitted, otherwise validated projections shaped by config.

    Raises:
        ValueError: If neither source is provided, or if every provided
            source fails to extract any records.
    """
    if csv_path is None and github_url is None:
        raise ValueError("At least one of csv_path or github_url must be provided.")

    csv_records = _extract_csv(csv_path) if csv_path is not None else []
    github_records = _extract_github(github_url) if github_url is not None else []

    if not csv_records and not github_records:
        raise ValueError(
            "No valid records could be extracted from any provided source."
        )

    normalized_csv = [normalize_record(record) for record in csv_records]
    normalized_github = [normalize_record(record) for record in github_records]

    candidate_groups = _group_by_candidate(
        normalized_csv, normalized_github, github_pairs_with_csv_row
    )

    results: list[dict] = []
    for group in candidate_groups:
        profile = merge_records(group)
        if config is None:
            results.append(profile.model_dump())
        else:
            output = project_profile(profile, config)
            results.append(validate_output(output, config))

    return results
