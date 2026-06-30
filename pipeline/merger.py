"""Merges normalized RawRecords into a canonical CandidateProfile.

This is the only module responsible for candidate matching, conflict
resolution, confidence scoring, candidate_id generation, and provenance.
These are inherently cross-source decisions -- no earlier stage has
visibility into more than one source at a time, so none of them can be
made correctly anywhere else.
"""

import hashlib

from pipeline.schema import (
    CandidateProfile,
    EducationEntry,
    ExperienceEntry,
    Link,
    Location,
    ProvenanceEntry,
    RawRecord,
    Skill,
)

# Source priority for scalar fields where sources may disagree. Higher
# number wins. Recruiter CSV is directly transcribed, structured data;
# GitHub is self-reported and unverified by anyone in the hiring process.
_SOURCE_PRIORITY: dict[str, int] = {
    "recruiter_csv": 2,
    "github_profile": 1,
}

# Base confidence per source, used both for scalar field confidence and
# as the starting point for skill confidence. Deliberately simple, round
# constants -- not derived from any data -- chosen to be explainable in
# one sentence rather than tuned for accuracy.
_BASE_CONFIDENCE: dict[str, float] = {
    "recruiter_csv": 0.9,
    "github_profile": 0.6,
}

_MULTI_SOURCE_BOOST = 0.1


def _source_label(record: RawRecord) -> str:
    """Build a human-readable provenance source identifier."""
    return f"{record.source_type}:{record.source_id}"


def _pick_highest_priority(
    records: list[RawRecord], field_key: str
) -> tuple[object, RawRecord] | None:
    """Among records that have a non-empty value for field_key, return the
    value from the highest-priority source, along with that record.

    Returns None if no record has a usable value for this field.
    """
    candidates = [
        r for r in records if r.fields.get(field_key) not in (None, "", [])
    ]
    if not candidates:
        return None

    winner = max(
        candidates, key=lambda r: _SOURCE_PRIORITY.get(r.source_type, 0)
    )
    return winner.fields[field_key], winner


def _merge_scalar_field(
    records: list[RawRecord],
    field_key: str,
    profile_field: str,
    method: str = "direct",
) -> tuple[object | None, ProvenanceEntry | None]:
    """Apply source-priority resolution to a single scalar field.

    Returns the winning value (or None if no source had it) and a
    matching ProvenanceEntry (or None if nothing was set).
    """
    result = _pick_highest_priority(records, field_key)
    if result is None:
        return None, None

    value, winning_record = result
    provenance = ProvenanceEntry(
        field=profile_field,
        source=_source_label(winning_record),
        method=method,
    )
    return value, provenance


def _merge_list_field(
    records: list[RawRecord], field_key: str, profile_field: str
) -> tuple[list[str], list[ProvenanceEntry]]:
    """Union and deduplicate a list-valued field (emails, phones) across
    every record that has it, preserving first-seen order.

    Each contributing source gets its own provenance entry, since unlike
    a scalar field there is no single "winner" -- every value that makes
    it into the list is independently attributable.
    """
    seen: dict[str, str] = {}
    provenance: list[ProvenanceEntry] = []

    for record in records:
        values = record.fields.get(field_key) or []
        if isinstance(values, str):
            values = [values]
        for value in values:
            if not value:
                continue
            key = value.lower()
            if key not in seen:
                seen[key] = value
                provenance.append(
                    ProvenanceEntry(
                        field=profile_field,
                        source=_source_label(record),
                        method="direct",
                    )
                )

    return list(seen.values()), provenance


def _merge_location(
    records: list[RawRecord],
) -> tuple[Location | None, ProvenanceEntry | None]:
    """Apply source-priority resolution to location, which is structured
    differently per source: CSV provides flat city/region/country keys,
    while the normalizer already converts GitHub's into a Location model.
    """
    csv_candidates = [
        r
        for r in records
        if r.source_type == "recruiter_csv"
        and any(r.fields.get(k) for k in ("city", "region", "country"))
    ]
    github_candidates = [
        r
        for r in records
        if r.source_type == "github_profile" and r.fields.get("location")
    ]

    if csv_candidates:
        record = csv_candidates[0]
        location = Location(
            city=record.fields.get("city"),
            region=record.fields.get("region"),
            country=record.fields.get("country"),
        )
        provenance = ProvenanceEntry(
            field="location", source=_source_label(record), method="direct"
        )
        return location, provenance

    if github_candidates:
        record = github_candidates[0]
        location = record.fields["location"]
        provenance = ProvenanceEntry(
            field="location", source=_source_label(record), method="normalized"
        )
        return location, provenance

    return None, None


def _merge_links(
    records: list[RawRecord],
) -> tuple[list[Link], list[ProvenanceEntry]]:
    """Union links across sources by URL. CSV contributes a linkedin_url,
    GitHub contributes a github_url and an optional blog/portfolio link
    (stored under "links" by the normalizer).
    """
    seen_urls: set[str] = set()
    links: list[Link] = []
    provenance: list[ProvenanceEntry] = []

    link_sources: list[tuple[str, str]] = []
    for record in records:
        if record.fields.get("linkedin_url"):
            link_sources.append(("linkedin", record.fields["linkedin_url"]))
        if record.fields.get("github_url"):
            link_sources.append(("github", record.fields["github_url"]))
        if record.fields.get("links"):
            link_sources.append(("other", record.fields["links"]))

        for link_type, url in link_sources:
            if url in seen_urls:
                continue
            seen_urls.add(url)
            links.append(Link(type=link_type, url=url))
            provenance.append(
                ProvenanceEntry(
                    field="links", source=_source_label(record), method="direct"
                )
            )
        link_sources.clear()

    return links, provenance


def _merge_skills(
    records: list[RawRecord],
) -> tuple[list[Skill], list[ProvenanceEntry]]:
    """Union skills across sources by canonical name, boosting confidence
    when a skill is confirmed by more than one source.
    """
    by_name: dict[str, Skill] = {}
    provenance: list[ProvenanceEntry] = []

    for record in records:
        raw_skills = record.fields.get("skills") or []
        base = _BASE_CONFIDENCE.get(record.source_type, 0.5)
        source_label = _source_label(record)

        for skill_name in raw_skills:
            key = skill_name.lower()
            if key in by_name:
                existing = by_name[key]
                existing.sources.append(source_label)
                existing.confidence = min(
                    1.0, existing.confidence + _MULTI_SOURCE_BOOST
                )
            else:
                by_name[key] = Skill(
                    name=skill_name, confidence=base, sources=[source_label]
                )
                provenance.append(
                    ProvenanceEntry(
                        field="skills", source=source_label, method="direct"
                    )
                )

    return list(by_name.values()), provenance


def _merge_experience(
    records: list[RawRecord],
) -> tuple[list[ExperienceEntry], list[ProvenanceEntry]]:
    """Build experience entries from CSV's current_company/current_title.

    GitHub does not currently surface structured experience, so this is
    effectively CSV-only for now -- a known scope limitation rather than
    a gap in the merge logic itself.
    """
    entries: list[ExperienceEntry] = []
    provenance: list[ProvenanceEntry] = []

    for record in records:
        if record.source_type != "recruiter_csv":
            continue
        company = record.fields.get("current_company")
        title = record.fields.get("current_title")
        if not company and not title:
            continue
        entries.append(ExperienceEntry(company=company, title=title, end=None))
        provenance.append(
            ProvenanceEntry(
                field="experience", source=_source_label(record), method="direct"
            )
        )

    return entries, provenance


def _compute_overall_confidence(provenance: list[ProvenanceEntry]) -> float:
    """Average confidence across every field that was actually populated.

    Fields left null are excluded entirely -- an honestly-empty field
    should not drag down confidence in what is actually known.
    """
    if not provenance:
        return 0.0

    weights = [
        _BASE_CONFIDENCE.get(entry.source.split(":")[0], 0.5) for entry in provenance
    ]
    return round(sum(weights) / len(weights), 4)


def _generate_candidate_id(records: list[RawRecord]) -> str:
    """Derive a deterministic candidate_id from the matched group's primary
    email if one exists, otherwise fall back to a stable hash of every
    source identifier in the group.

    Never derived from a single source's native ID, since sources don't
    share an ID space.
    """
    for record in records:
        emails = record.fields.get("emails") or []
        if emails:
            return hashlib.sha256(emails[0].lower().encode()).hexdigest()[:16]

    fallback_key = "|".join(sorted(_source_label(r) for r in records))
    return hashlib.sha256(fallback_key.encode()).hexdigest()[:16]


def merge_records(records: list[RawRecord]) -> CandidateProfile:
    """Merge a group of normalized RawRecords belonging to the same
    candidate into one canonical CandidateProfile.

    Callers are responsible for candidate matching (grouping RawRecords
    that belong to the same person) before calling this function -- it
    assumes every record passed in already represents one candidate.
    """
    full_name, prov_name = _merge_scalar_field(records, "full_name", "full_name")
    emails, prov_emails = _merge_list_field(records, "emails", "emails")
    phones, prov_phones = _merge_list_field(records, "phones", "phones")
    location, prov_location = _merge_location(records)
    links, prov_links = _merge_links(records)
    headline, prov_headline = _merge_scalar_field(records, "headline", "headline")
    years_experience, prov_years = _merge_scalar_field(
        records, "years_experience", "years_experience"
    )
    skills, prov_skills = _merge_skills(records)
    experience, prov_experience = _merge_experience(records)
    education: list[EducationEntry] = []  # No implemented source provides this.

    provenance = [
        p
        for p in (
            prov_name,
            prov_location,
            prov_headline,
            prov_years,
            *prov_emails,
            *prov_phones,
            *prov_links,
            *prov_skills,
            *prov_experience,
        )
        if p is not None
    ]

    return CandidateProfile(
        candidate_id=_generate_candidate_id(records),
        full_name=full_name,
        emails=emails,
        phones=phones,
        location=location,
        links=links,
        headline=headline,
        years_experience=(
            float(years_experience) if years_experience is not None else None
        ),
        skills=skills,
        experience=experience,
        education=education,
        provenance=provenance,
        overall_confidence=_compute_overall_confidence(provenance),
    )