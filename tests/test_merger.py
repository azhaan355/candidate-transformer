"""Tests for pipeline.merger.merge_records().

These tests exercise the real merge_records() implementation against the
real schema models. They assert on observable behaviour (which source
wins, what gets deduplicated, that provenance/confidence are populated
and internally consistent, determinism, and non-mutation) rather than on
specific numeric constants that aren't part of the documented contract,
except where the merger module itself exposes them as the documented
basis for a computation (e.g. relative ordering of confidence boosts).
"""

import copy

import pytest

from pipeline.merger import merge_records
from pipeline.schema import CandidateProfile, RawRecord


# ---------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------


def make_csv_record(source_id="1", **fields):
    return RawRecord(source_type="recruiter_csv", source_id=source_id, fields=fields)


def make_github_record(source_id="1", **fields):
    return RawRecord(source_type="github_profile", source_id=source_id, fields=fields)


# ---------------------------------------------------------------------
# CSV-only merge
# ---------------------------------------------------------------------


def test_csv_only_merge_returns_candidate_profile():
    record = make_csv_record(
        full_name="Jane Doe",
        emails=["jane@example.com"],
        phones=["+15551234567"],
        current_company="Acme",
        current_title="Engineer",
    )

    profile = merge_records([record])

    assert isinstance(profile, CandidateProfile)
    assert profile.full_name == "Jane Doe"
    assert profile.emails == ["jane@example.com"]
    assert profile.phones == ["+15551234567"]


def test_csv_location_is_assembled_from_flat_fields():
    record = make_csv_record(city="Austin", region="TX", country="US")

    profile = merge_records([record])

    assert profile.location is not None
    assert profile.location.city == "Austin"
    assert profile.location.region == "TX"
    assert profile.location.country == "US"


# ---------------------------------------------------------------------
# GitHub-only merge
# ---------------------------------------------------------------------


def test_github_only_merge_returns_candidate_profile():
    record = make_github_record(
        full_name="Jane Doe",
        emails=["jane@github.example"],
        skills=["Python", "Rust"],
        github_url="https://github.com/janedoe",
    )

    profile = merge_records([record])

    assert profile.full_name == "Jane Doe"
    assert profile.emails == ["jane@github.example"]
    skill_names = {s.name for s in profile.skills}
    assert skill_names == {"Python", "Rust"}


def test_github_only_produces_no_experience_entries():
    # The merger documents that experience is only ever built from CSV's
    # current_company/current_title; GitHub does not feed it.
    record = make_github_record(full_name="Jane Doe")

    profile = merge_records([record])

    assert profile.experience == []


def test_github_only_location_uses_normalized_method():
    from pipeline.schema import Location

    record = make_github_record(location=Location(city="Berlin", country="DE"))

    profile = merge_records([record])

    assert profile.location is not None
    assert profile.location.city == "Berlin"
    location_prov = [p for p in profile.provenance if p.field == "location"]
    assert len(location_prov) == 1
    assert location_prov[0].method == "normalized"


# ---------------------------------------------------------------------
# CSV + GitHub merge / source priority
# ---------------------------------------------------------------------


def test_csv_and_github_merge_combines_distinct_fields():
    csv_record = make_csv_record(full_name="Jane Doe", emails=["jane@csv.example"])
    github_record = make_github_record(
        emails=["jane@github.example"], skills=["Python"]
    )

    profile = merge_records([csv_record, github_record])

    assert profile.full_name == "Jane Doe"
    assert set(profile.emails) == {"jane@csv.example", "jane@github.example"}
    assert {s.name for s in profile.skills} == {"Python"}


def test_csv_wins_scalar_field_conflict_with_github():
    csv_record = make_csv_record(full_name="Jane Doe")
    github_record = make_github_record(full_name="J. Doe")

    profile = merge_records([csv_record, github_record])

    # recruiter_csv has higher source priority than github_profile, so it
    # should win on a scalar field both sources provide.
    assert profile.full_name == "Jane Doe"


def test_scalar_field_falls_back_to_only_available_source():
    csv_record = make_csv_record(full_name="Jane Doe")
    github_record = make_github_record(headline="I write code")

    profile = merge_records([csv_record, github_record])

    assert profile.full_name == "Jane Doe"
    assert profile.headline == "I write code"


def test_csv_location_wins_over_github_location():
    from pipeline.schema import Location

    csv_record = make_csv_record(city="Austin", region="TX", country="US")
    github_record = make_github_record(location=Location(city="Berlin", country="DE"))

    profile = merge_records([csv_record, github_record])

    assert profile.location.city == "Austin"
    assert profile.location.country == "US"


# ---------------------------------------------------------------------
# Deduplication: emails, phones, links, skills
# ---------------------------------------------------------------------


def test_emails_deduplicated_case_insensitively_across_sources():
    csv_record = make_csv_record(emails=["Jane@Example.com"])
    github_record = make_github_record(emails=["jane@example.com"])

    profile = merge_records([csv_record, github_record])

    assert len(profile.emails) == 1


def test_emails_deduplicated_within_a_single_source():
    record = make_csv_record(emails=["jane@example.com", "jane@example.com"])

    profile = merge_records([record])

    assert profile.emails == ["jane@example.com"]


def test_phones_deduplicated_across_sources():
    csv_record = make_csv_record(phones=["+15551234567"])
    github_record = make_github_record(phones=["+15551234567"])

    profile = merge_records([csv_record, github_record])

    assert profile.phones == ["+15551234567"]


def test_links_deduplicated_by_url():
    csv_record = make_csv_record(linkedin_url="https://linkedin.com/in/janedoe")
    github_record = make_github_record(
        github_url="https://github.com/janedoe",
        links="https://github.com/janedoe",
    )

    profile = merge_records([csv_record, github_record])

    urls = [link.url for link in profile.links]
    assert urls.count("https://github.com/janedoe") == 1
    assert "https://linkedin.com/in/janedoe" in urls


def test_links_capture_distinct_types():
    csv_record = make_csv_record(linkedin_url="https://linkedin.com/in/janedoe")
    github_record = make_github_record(github_url="https://github.com/janedoe")

    profile = merge_records([csv_record, github_record])

    types = {link.type for link in profile.links}
    assert types == {"linkedin", "github"}


def test_skills_deduplicated_case_insensitively():
    record = make_github_record(skills=["Python", "python", "PYTHON"])

    profile = merge_records([record])

    assert len(profile.skills) == 1
    assert profile.skills[0].name == "Python"  # first-seen casing is kept


def test_skill_seen_in_multiple_sources_records_both_sources():
    csv_record = make_csv_record(source_id="1", skills=["Python"])
    github_record = make_github_record(source_id="2", skills=["python"])

    profile = merge_records([csv_record, github_record])

    assert len(profile.skills) == 1
    skill = profile.skills[0]
    assert len(skill.sources) == 2


# ---------------------------------------------------------------------
# Skill / overall confidence behaviour
# ---------------------------------------------------------------------


def test_skill_confidence_increases_when_confirmed_by_second_source():
    single_source_record = make_github_record(skills=["Python"])
    single_profile = merge_records([single_source_record])
    single_confidence = single_profile.skills[0].confidence

    csv_record = make_csv_record(source_id="1", skills=["Python"])
    github_record = make_github_record(source_id="2", skills=["python"])
    multi_profile = merge_records([csv_record, github_record])
    multi_confidence = multi_profile.skills[0].confidence

    assert multi_confidence > single_confidence


def test_skill_confidence_is_bounded_by_one():
    # Many sources confirming the same skill should never push confidence
    # above the documented upper bound of the Skill model.
    records = [
        RawRecord(source_type="recruiter_csv", source_id=str(i), fields={"skills": ["Python"]})
        for i in range(20)
    ]

    profile = merge_records(records)

    assert profile.skills[0].confidence <= 1.0


def test_overall_confidence_is_within_valid_range():
    csv_record = make_csv_record(full_name="Jane Doe", emails=["jane@example.com"])
    github_record = make_github_record(skills=["Python"])

    profile = merge_records([csv_record, github_record])

    assert 0.0 <= profile.overall_confidence <= 1.0


def test_overall_confidence_zero_when_nothing_populated():
    record = RawRecord(source_type="recruiter_csv", source_id="1", fields={})

    profile = merge_records([record])

    assert profile.overall_confidence == 0.0
    assert profile.provenance == []


def test_overall_confidence_excludes_unset_fields():
    # A record that only ever populates one field should produce the same
    # overall_confidence whether or not other fields exist to be null,
    # since null fields contribute no provenance entries and therefore no
    # weight to the average.
    sparse_record = make_csv_record(full_name="Jane Doe")
    profile = merge_records([sparse_record])

    assert profile.overall_confidence > 0.0


# ---------------------------------------------------------------------
# Provenance generation
# ---------------------------------------------------------------------


def test_provenance_entries_reference_a_source_for_the_field():
    record = make_csv_record(source_id="row-42", full_name="Jane Doe")

    profile = merge_records([record])

    name_prov = [p for p in profile.provenance if p.field == "full_name"]
    assert len(name_prov) >= 1
    assert isinstance(name_prov[0].source, str)
    assert name_prov[0].source != ""


def test_provenance_generated_for_every_populated_field():
    record = make_csv_record(
        full_name="Jane Doe",
        emails=["jane@example.com"],
        phones=["+15551234567"],
    )

    profile = merge_records([record])

    fields_with_provenance = {p.field for p in profile.provenance}
    assert {"full_name", "emails", "phones"} <= fields_with_provenance


def test_list_field_with_multiple_values_produces_provenance():
    record = make_csv_record(emails=["a@example.com", "b@example.com"])

    profile = merge_records([record])

    email_prov = [p for p in profile.provenance if p.field == "emails"]
    assert len(email_prov) >= 1


def test_no_provenance_for_fields_no_source_supplied():
    record = make_csv_record(full_name="Jane Doe")

    profile = merge_records([record])

    headline_prov = [p for p in profile.provenance if p.field == "headline"]
    assert headline_prov == []
    assert profile.headline is None


# ---------------------------------------------------------------------
# candidate_id determinism
# ---------------------------------------------------------------------


def test_candidate_id_is_deterministic_for_same_email():
    record_a = make_csv_record(source_id="1", emails=["jane@example.com"])
    record_b = make_csv_record(source_id="2", emails=["jane@example.com"])

    profile_a = merge_records([record_a])
    profile_b = merge_records([record_b])

    assert profile_a.candidate_id == profile_b.candidate_id


def test_candidate_id_is_case_insensitive_on_email():
    record_a = make_csv_record(emails=["Jane@Example.com"])
    record_b = make_csv_record(emails=["jane@example.com"])

    profile_a = merge_records([record_a])
    profile_b = merge_records([record_b])

    assert profile_a.candidate_id == profile_b.candidate_id


def test_candidate_id_differs_for_different_emails():
    record_a = make_csv_record(emails=["jane@example.com"])
    record_b = make_csv_record(emails=["john@example.com"])

    profile_a = merge_records([record_a])
    profile_b = merge_records([record_b])

    assert profile_a.candidate_id != profile_b.candidate_id


def test_candidate_id_falls_back_when_no_email_present():
    record = make_csv_record(source_id="row-7", full_name="Jane Doe")

    profile = merge_records([record])

    assert isinstance(profile.candidate_id, str)
    assert profile.candidate_id != ""


def test_candidate_id_fallback_is_deterministic_across_records_without_email():
    record_a = make_csv_record(source_id="row-7", full_name="Jane Doe")
    record_b = make_csv_record(source_id="row-7", full_name="Jane Doe")

    profile_a = merge_records([record_a])
    profile_b = merge_records([record_b])

    assert profile_a.candidate_id == profile_b.candidate_id


# ---------------------------------------------------------------------
# Partial records
# ---------------------------------------------------------------------


def test_partial_record_only_populates_available_fields():
    record = make_csv_record(full_name="Jane Doe")

    profile = merge_records([record])

    assert profile.full_name == "Jane Doe"
    assert profile.emails == []
    assert profile.phones == []
    assert profile.location is None


def test_record_with_empty_fields_dict_does_not_raise():
    record = RawRecord(source_type="github_profile", source_id="1", fields={})

    profile = merge_records([record])

    assert profile.full_name is None
    assert profile.skills == []


# ---------------------------------------------------------------------
# No mutation of inputs
# ---------------------------------------------------------------------


def test_merge_records_does_not_mutate_input_fields():
    original_fields = {
        "full_name": "Jane Doe",
        "emails": ["jane@example.com"],
        "skills": ["Python"],
    }
    record = RawRecord(
        source_type="recruiter_csv", source_id="1", fields=copy.deepcopy(original_fields)
    )
    snapshot = copy.deepcopy(record.fields)

    merge_records([record])

    assert record.fields == snapshot


def test_merge_records_does_not_mutate_input_list():
    record = make_csv_record(full_name="Jane Doe")
    records = [record]

    merge_records(records)

    assert records == [record]
    assert len(records) == 1


# ---------------------------------------------------------------------
# Deterministic repeated calls
# ---------------------------------------------------------------------


def test_repeated_calls_with_same_input_produce_equal_output():
    csv_record = make_csv_record(
        source_id="1",
        full_name="Jane Doe",
        emails=["jane@example.com"],
        current_company="Acme",
        current_title="Engineer",
    )
    github_record = make_github_record(
        source_id="2", skills=["Python", "Rust"], emails=["jane@github.example"]
    )
    records = [csv_record, github_record]

    profile_1 = merge_records(records)
    profile_2 = merge_records(records)

    assert profile_1 == profile_2


def test_repeated_calls_produce_equal_provenance_order():
    record = make_csv_record(
        full_name="Jane Doe", emails=["a@example.com", "b@example.com"]
    )

    profile_1 = merge_records([record])
    profile_2 = merge_records([record])

    assert [p.model_dump() for p in profile_1.provenance] == [
        p.model_dump() for p in profile_2.provenance
    ]