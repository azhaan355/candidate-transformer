"""Deterministic, field-level normalization of a single RawRecord.

This module is stateless: every function takes a value and returns a
normalized value, with no dependency on any other record or call. It
performs no merging, confidence scoring, or provenance tracking -- those
are the merger's responsibility.
"""

import math
import re
from datetime import date

import phonenumbers

from pipeline.schema import Location, RawRecord

_SKILL_ALIASES: dict[str, str] = {
    "js": "JavaScript",
    "javascript": "JavaScript",
    "py": "Python",
    "python": "Python",
    "c++": "C++",
    "cpp": "C++",
    "node": "Node.js",
    "nodejs": "Node.js",
    "node.js": "Node.js",
}

_WHITESPACE_RUN = re.compile(r"\s+")

# Matches "City, ST, Country" or "City, Country" style strings, the
# common shape of GitHub's free-text location field. Anything that
# doesn't match this is left as raw text rather than guessed at.
_LOCATION_PATTERN = re.compile(
    r"^\s*(?P<city>[^,]+?)\s*,\s*(?P<rest>[^,]+?)\s*(?:,\s*(?P<country>[^,]+?))?\s*$"
)


def _clean_text(value: str | None) -> str | None:
    """Trim whitespace, collapse repeated spaces, and turn '' into None."""
    if value is None:
        return None
    cleaned = _WHITESPACE_RUN.sub(" ", value).strip()
    return cleaned or None


def normalize_phone(raw_phone: str | None) -> str | None:
    """Normalize a phone number to E.164 format.

    Assumes a US region as a parsing hint when the number has no
    explicit country code, since both implemented sources are US-biased
    sample data. Invalid input is treated as unknown rather than retained
    in the canonical E.164-only phone list.
    """
    cleaned = _clean_text(raw_phone)
    if cleaned is None:
        return None

    try:
        parsed = phonenumbers.parse(cleaned, "US")
    except phonenumbers.NumberParseException:
        return None

    if not phonenumbers.is_valid_number(parsed):
        return None

    return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)


def normalize_date(raw_date: str | None) -> str | None:
    """Normalize a date string to YYYY-MM where the month is determinable.

    Only accepts valid YYYY, YYYY-MM, and YYYY-MM-DD values. Full dates
    are reduced to YYYY-MM; malformed or impossible dates become None.
    """
    cleaned = _clean_text(raw_date)
    if cleaned is None:
        return None

    try:
        if re.fullmatch(r"\d{4}", cleaned):
            date(int(cleaned), 1, 1)
            return cleaned
        if re.fullmatch(r"\d{4}-\d{2}", cleaned):
            year, month = map(int, cleaned.split("-"))
            date(year, month, 1)
            return cleaned
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", cleaned):
            date.fromisoformat(cleaned)
            return cleaned[:7]
    except ValueError:
        return None

    return None


def normalize_years_experience(value: object) -> float | None:
    """Return a finite, non-negative years-of-experience value or None."""
    if value is None or isinstance(value, bool):
        return None

    try:
        normalized = float(value)
    except (TypeError, ValueError):
        return None

    if not math.isfinite(normalized) or normalized < 0:
        return None
    return normalized


def _canonicalize_skill_name(raw_skill: str) -> str:
    """Map a known alias to its canonical form, else title-case as-is."""
    key = raw_skill.strip().lower()
    return _SKILL_ALIASES.get(key, raw_skill.strip())


def normalize_skills(raw_skills: str | list[str] | None) -> list[str]:
    """Split, clean, deduplicate, and canonicalize a skills value.

    Accepts either a semicolon-separated string (Recruiter CSV shape) or
    a list of raw strings (GitHub repo-languages shape). Deduplication
    is case-insensitive but preserves the canonical casing.
    """
    if raw_skills is None:
        return []

    if isinstance(raw_skills, str):
        parts = raw_skills.split(";")
    else:
        parts = raw_skills

    seen: dict[str, str] = {}
    for part in parts:
        cleaned = _clean_text(part)
        if cleaned is None:
            continue
        canonical = _canonicalize_skill_name(cleaned)
        seen.setdefault(canonical.lower(), canonical)

    return list(seen.values())


def normalize_link(raw_link: str | None) -> str | None:
    """Trim whitespace and remove a single trailing slash from a URL."""
    cleaned = _clean_text(raw_link)
    if cleaned is None:
        return None
    return cleaned.rstrip("/") or None


def normalize_github_location(raw_location: str | None) -> dict[str, str | None] | None:
    """Best-effort parse of GitHub's free-text location into city/region/country.

    GitHub's location field is unstructured and ambiguous: "San
    Francisco, CA" is city+region, but "Berlin, Germany" is city+country
    -- the same comma-separated shape means two different things. Rather
    than guess which one a two-part value is, only a three-part
    "City, Region, Country" value is split into all three fields. A
    two-part value keeps its second part in `region`, since a US state
    or province abbreviation is the more common real-world case for
    developer profiles, but this is a known, named assumption rather
    than a silent guess. Anything that doesn't comma-split at all is
    preserved whole as `city` instead of being forced into a structure
    that isn't there.
    """
    cleaned = _clean_text(raw_location)
    if cleaned is None:
        return None

    match = _LOCATION_PATTERN.match(cleaned)
    if not match:
        return {"city": cleaned, "region": None, "country": None}

    city = match.group("city")
    rest = match.group("rest")
    country = match.group("country")

    if country is not None:
        return {"city": city, "region": rest, "country": country}

    return {"city": city, "region": rest, "country": None}


def normalize_record(record: RawRecord) -> RawRecord:
    """Apply field-level normalization to every recognized field in a RawRecord.

    Unrecognized field keys are passed through unchanged. This function
    does not merge across records, compute confidence, or assign
    provenance -- it only transforms the values already present in this
    single record's `fields`.
    """
    normalized_fields: dict[str, object] = dict(record.fields)

    if "phone" in normalized_fields:
        phone = normalize_phone(normalized_fields.pop("phone"))
        normalized_fields["phones"] = [phone] if phone else []

    if "email" in normalized_fields:
        email = _clean_text(normalized_fields.pop("email"))
        normalized_fields["emails"] = [email] if email else []

    for date_key in ("start", "end", "end_year"):
        if date_key in normalized_fields:
            normalized_fields[date_key] = normalize_date(normalized_fields[date_key])

    if "years_experience" in normalized_fields:
        normalized_fields["years_experience"] = normalize_years_experience(
            normalized_fields["years_experience"]
        )

    if "skills" in normalized_fields:
        normalized_fields["skills"] = normalize_skills(normalized_fields["skills"])

    if "links" in normalized_fields:
        normalized_fields["links"] = normalize_link(normalized_fields["links"])

    if "linkedin_url" in normalized_fields:
        normalized_fields["linkedin_url"] = normalize_link(
            normalized_fields["linkedin_url"]
        )

    if "github_url" in normalized_fields:
        normalized_fields["github_url"] = normalize_link(
            normalized_fields["github_url"]
        )

    if record.source_type == "github_profile" and "location" in normalized_fields:
        location_dict = normalize_github_location(normalized_fields["location"])
        normalized_fields["location"] = (
            Location(**location_dict) if location_dict else None
        )

    for text_key in ("full_name", "headline", "current_company", "current_title"):
        if text_key in normalized_fields and isinstance(
            normalized_fields[text_key], str
        ):
            normalized_fields[text_key] = _clean_text(normalized_fields[text_key])

    return RawRecord(
        source_type=record.source_type,
        source_id=record.source_id,
        fields=normalized_fields,
        raw_metadata=record.raw_metadata,
    )
