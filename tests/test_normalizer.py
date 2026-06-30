"""Tests for pipeline.normalizer.

These tests call the real normalizer functions directly against
representative and edge-case input. No mocking is used, since the
normalizer is pure and deterministic -- there is no external dependency
to isolate from.
"""

from pipeline.schema import Location, RawRecord
from pipeline.normalizer import (
    normalize_phone,
    normalize_date,
    normalize_years_experience,
    normalize_skills,
    normalize_link,
    normalize_github_location,
    normalize_record,
)


# --- normalize_phone ---------------------------------------------------


def test_normalize_phone_valid_us_number():
    assert normalize_phone("(415) 555-0182") == "+14155550182"


def test_normalize_phone_valid_us_number_with_surrounding_whitespace():
    assert normalize_phone("  (415) 555-0182  ") == "+14155550182"


def test_normalize_phone_already_e164():
    assert normalize_phone("+14155550182") == "+14155550182"


def test_normalize_phone_international_with_country_code():
    assert normalize_phone("+44 20 7946 0958") == "+442079460958"


def test_normalize_phone_none_returns_none():
    assert normalize_phone(None) is None


def test_normalize_phone_empty_string_returns_none():
    assert normalize_phone("") is None


def test_normalize_phone_whitespace_only_returns_none():
    assert normalize_phone("   ") is None


def test_normalize_phone_garbage_text_returns_none():
    assert normalize_phone("not a phone") is None


def test_normalize_phone_too_short_returns_none():
    assert normalize_phone("555-1234") is None


# --- normalize_date ------------------------------------------------------


def test_normalize_date_already_yyyy_mm():
    assert normalize_date("2020-05") == "2020-05"


def test_normalize_date_yyyy_mm_dd_truncated():
    assert normalize_date("2020-05-17") == "2020-05"


def test_normalize_date_year_only_preserved():
    assert normalize_date("2020") == "2020"


def test_normalize_date_none_returns_none():
    assert normalize_date(None) is None


def test_normalize_date_empty_string_returns_none():
    assert normalize_date("") is None


def test_normalize_date_ambiguous_text_returns_none():
    assert normalize_date("May 2020") is None


def test_normalize_date_invalid_calendar_date_returns_none():
    assert normalize_date("2020-02-30") is None
    assert normalize_date("2020-13") is None


# --- normalize_years_experience ------------------------------------------


def test_normalize_years_experience_valid_number():
    assert normalize_years_experience("7.5") == 7.5


def test_normalize_years_experience_invalid_value_returns_none():
    assert normalize_years_experience("many") is None
    assert normalize_years_experience(float("nan")) is None
    assert normalize_years_experience(-1) is None


# --- normalize_skills ------------------------------------------------------


def test_normalize_skills_semicolon_separated_string():
    result = normalize_skills("Python;SQL;Airflow;dbt")
    assert result == ["Python", "SQL", "Airflow", "dbt"]


def test_normalize_skills_aliases_canonicalized():
    result = normalize_skills("js;py;c++;node")
    assert result == ["JavaScript", "Python", "C++", "Node.js"]


def test_normalize_skills_alias_and_explicit_form_deduplicate():
    # "py" and "Python" canonicalize to the same value and must collapse
    # into a single entry, keeping the canonical casing.
    result = normalize_skills("py;Python")
    assert result == ["Python"]


def test_normalize_skills_list_input_with_duplicates():
    result = normalize_skills(["Python", "Go", "Python"])
    assert result == ["Python", "Go"]


def test_normalize_skills_none_returns_empty_list():
    assert normalize_skills(None) == []


def test_normalize_skills_empty_string_returns_empty_list():
    assert normalize_skills("") == []


def test_normalize_skills_whitespace_trimmed():
    result = normalize_skills("  Python  ;  SQL  ")
    assert result == ["Python", "SQL"]


def test_normalize_skills_unknown_skill_preserved_as_is():
    # An unrecognized skill is not invented or dropped -- it passes
    # through with its original (trimmed) text.
    result = normalize_skills("Kubernetes")
    assert result == ["Kubernetes"]


# --- normalize_link ------------------------------------------------------


def test_normalize_link_trailing_slash_removed():
    assert normalize_link("https://github.blog/") == "https://github.blog"


def test_normalize_link_whitespace_trimmed():
    assert normalize_link("  https://example.com  ") == "https://example.com"


def test_normalize_link_no_trailing_slash_unchanged():
    assert normalize_link("https://example.com") == "https://example.com"


def test_normalize_link_none_returns_none():
    assert normalize_link(None) is None


def test_normalize_link_empty_string_returns_none():
    assert normalize_link("") is None


def test_normalize_link_only_slash_returns_none():
    assert normalize_link("/") is None


# --- normalize_github_location --------------------------------------------


def test_normalize_github_location_city_and_region():
    result = normalize_github_location("San Francisco, CA")
    assert result == {"city": "San Francisco", "region": "CA", "country": None}


def test_normalize_github_location_three_part():
    result = normalize_github_location("San Francisco, CA, USA")
    assert result == {"city": "San Francisco", "region": "CA", "country": "USA"}


def test_normalize_github_location_city_and_country_known_limitation():
    # Known, documented limitation: a two-part value always assigns the
    # second part to `region`, even when it's actually a country (e.g.
    # "Berlin, Germany"). This is a stated assumption, not a silent bug.
    result = normalize_github_location("Berlin, Germany")
    assert result == {"city": "Berlin", "region": "Germany", "country": None}


def test_normalize_github_location_no_comma_preserved_as_city():
    result = normalize_github_location("Remote")
    assert result == {"city": "Remote", "region": None, "country": None}


def test_normalize_github_location_none_returns_none():
    assert normalize_github_location(None) is None


def test_normalize_github_location_empty_string_returns_none():
    assert normalize_github_location("") is None


# --- normalize_record ------------------------------------------------------


def test_normalize_record_csv_shape():
    record = RawRecord(
        source_type="recruiter_csv",
        source_id="1",
        fields={
            "full_name": "  Asha   Patel  ",
            "email": "asha.patel@gmail.com",
            "phone": "(415) 555-0182",
            "skills": "Python;SQL;Airflow;dbt",
            "linkedin_url": "https://linkedin.com/in/ashapatel/",
        },
    )
    result = normalize_record(record)

    assert result.fields["full_name"] == "Asha Patel"
    assert result.fields["emails"] == ["asha.patel@gmail.com"]
    assert result.fields["phones"] == ["+14155550182"]
    assert result.fields["skills"] == ["Python", "SQL", "Airflow", "dbt"]
    assert result.fields["linkedin_url"] == "https://linkedin.com/in/ashapatel"


def test_normalize_record_csv_missing_phone_yields_empty_list_not_invented():
    record = RawRecord(
        source_type="recruiter_csv",
        source_id="2",
        fields={"email": "marcus.lee@outlook.com", "phone": ""},
    )
    result = normalize_record(record)

    assert result.fields["phones"] == []
    assert result.fields["emails"] == ["marcus.lee@outlook.com"]


def test_normalize_record_invalid_phone_is_omitted_from_canonical_list():
    record = RawRecord(
        source_type="recruiter_csv",
        source_id="2",
        fields={"phone": "not a phone"},
    )
    result = normalize_record(record)

    assert result.fields["phones"] == []


def test_normalize_record_invalid_years_experience_becomes_none():
    record = RawRecord(
        source_type="recruiter_csv",
        source_id="2",
        fields={"years_experience": "unknown"},
    )
    result = normalize_record(record)

    assert result.fields["years_experience"] is None


def test_normalize_record_github_shape_location_becomes_location_model():
    record = RawRecord(
        source_type="github_profile",
        source_id="octocat",
        fields={
            "login": "octocat",
            "github_url": "https://github.com/octocat/",
            "full_name": "  The   Octocat  ",
            "headline": "Builds things",
            "location": "San Francisco, CA",
            "links": "  https://github.blog/  ",
            "skills": ["Python", "Go", "Python"],
        },
    )
    result = normalize_record(record)

    assert result.fields["full_name"] == "The Octocat"
    assert result.fields["github_url"] == "https://github.com/octocat"
    assert result.fields["links"] == "https://github.blog"
    assert result.fields["skills"] == ["Python", "Go"]
    assert isinstance(result.fields["location"], Location)
    assert result.fields["location"] == Location(
        city="San Francisco", region="CA", country=None
    )


def test_normalize_record_csv_location_not_touched():
    # Recruiter CSV already provides structured city/region/country --
    # normalize_record must not attempt GitHub-style location parsing
    # on a CSV record.
    record = RawRecord(
        source_type="recruiter_csv",
        source_id="1",
        fields={"city": "Austin", "region": "TX", "country": "US"},
    )
    result = normalize_record(record)

    assert result.fields["city"] == "Austin"
    assert result.fields["region"] == "TX"
    assert result.fields["country"] == "US"


def test_normalize_record_unrecognized_field_passes_through_unchanged():
    record = RawRecord(
        source_type="recruiter_csv",
        source_id="3",
        fields={"mystery_field": "untouched"},
    )
    result = normalize_record(record)

    assert result.fields["mystery_field"] == "untouched"


def test_normalize_record_does_not_mutate_original():
    record = RawRecord(
        source_type="recruiter_csv",
        source_id="4",
        fields={"skills": "Python;Go"},
    )
    normalize_record(record)

    assert record.fields["skills"] == "Python;Go"


def test_normalize_record_is_stateless_across_calls():
    record_a = RawRecord(
        source_type="recruiter_csv", source_id="1", fields={"phone": "(415) 555-0182"}
    )
    record_b = RawRecord(
        source_type="recruiter_csv", source_id="2", fields={"phone": "garbage"}
    )

    result_a_first = normalize_record(record_a)
    normalize_record(record_b)
    result_a_second = normalize_record(record_a)

    assert result_a_first.fields == result_a_second.fields


def test_normalize_record_preserves_source_type_and_id():
    record = RawRecord(source_type="github_profile", source_id="octocat", fields={})
    result = normalize_record(record)

    assert result.source_type == "github_profile"
    assert result.source_id == "octocat"
