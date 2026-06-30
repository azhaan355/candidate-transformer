"""Projects a canonical CandidateProfile into a runtime-config-defined shape.

This module is a pure, read-only transformation: it never mutates the
CandidateProfile it's given, and it never computes confidence,
provenance, or merged values -- those already exist on the profile by
the time projection happens. Its only job is reshaping.
"""

import re

from pipeline.normalizer import normalize_phone, normalize_skills
from pipeline.schema import CandidateProfile, FieldSpec, RuntimeConfig

# Matches "emails[0]" -> base="emails", index=0
_INDEX_PATTERN = re.compile(r"^(?P<base>\w+)\[(?P<index>\d+)\]$")

# Matches "skills[].name" -> base="skills", attr="name"
_LIST_PROJECTION_PATTERN = re.compile(r"^(?P<base>\w+)\[\]\.(?P<attr>\w+)$")

_SENTINEL_MISSING = object()


def _resolve_path(profile_dict: dict, path: str) -> object:
    """Resolve a single `from` path against the profile's dict form.

    Supports three shapes only, matching the assignment's example config:
    a plain field name ("full_name"), a single-index list access
    ("emails[0]"), and a list-projection ("skills[].name", returning the
    named attribute from every item in the list).

    Returns _SENTINEL_MISSING if the path does not resolve to a usable
    value (missing key, out-of-range index, or an empty source list).
    """
    index_match = _INDEX_PATTERN.match(path)
    if index_match:
        base = index_match.group("base")
        index = int(index_match.group("index"))
        values = profile_dict.get(base)
        if not isinstance(values, list) or index >= len(values):
            return _SENTINEL_MISSING
        return values[index]

    list_match = _LIST_PROJECTION_PATTERN.match(path)
    if list_match:
        base = list_match.group("base")
        attr = list_match.group("attr")
        values = profile_dict.get(base)
        if not isinstance(values, list):
            return _SENTINEL_MISSING
        return [item.get(attr) for item in values if attr in item]

    if path not in profile_dict:
        return _SENTINEL_MISSING

    return profile_dict[path]


def _resolve_field_value(profile_dict: dict, spec: FieldSpec) -> object:
    """Resolve a single FieldSpec's value from the profile, using `from`
    if remapped, otherwise the field's own path.
    """
    source_path = spec.from_ if spec.from_ is not None else spec.path
    return _resolve_path(profile_dict, source_path)


def _apply_normalization(value: object, normalization: str | None) -> object:
    """Apply an explicitly requested projection-time normalization."""
    if normalization is None:
        return value

    if normalization not in {"E164", "canonical"}:
        raise ValueError(f"Unsupported normalization: {normalization!r}")

    if value is _SENTINEL_MISSING or value is None:
        return value

    if normalization == "E164":
        if isinstance(value, list):
            return [normalize_phone(item) for item in value]
        if isinstance(value, str):
            return normalize_phone(value)
        raise ValueError(
            "E164 normalization requires a string or list of strings, "
            f"got {type(value).__name__}."
        )

    if isinstance(value, list):
        return normalize_skills(value)
    if isinstance(value, str):
        normalized = normalize_skills([value])
        return normalized[0] if normalized else None
    raise ValueError(
        "canonical normalization requires a string or list of strings, "
        f"got {type(value).__name__}."
    )


def _is_empty(value: object) -> bool:
    """Treat None and empty collections as "missing" for on_missing handling."""
    if value is None:
        return True
    if isinstance(value, (list, dict)) and len(value) == 0:
        return True
    return False


def _apply_field(
    output: dict, spec: FieldSpec, value: object, on_missing: str
) -> None:
    """Apply a single resolved field to the output dict, honoring the
    on_missing policy when the value is absent or empty.

    Raises:
        ValueError: If on_missing is "error" and the value is missing,
            or if the field is marked required and missing regardless
            of the configured on_missing policy.
    """
    missing = value is _SENTINEL_MISSING or _is_empty(value)

    if missing:
        if spec.required:
            raise ValueError(
                f"Required field '{spec.path}' is missing from the candidate profile."
            )
        if on_missing == "error":
            raise ValueError(
                f"Field '{spec.path}' is missing and on_missing policy is 'error'."
            )
        if on_missing == "omit":
            return
        output[spec.path] = None
        return

    output[spec.path] = value


def project_profile(profile: CandidateProfile, config: RuntimeConfig) -> dict:
    """Reshape a CandidateProfile into the output shape described by config.

    This function is read-only: `profile` is never modified. The output
    is a plain dict containing exactly the fields requested by
    `config.fields`, plus confidence and provenance if requested.

    Args:
        profile: The canonical candidate record to project.
        config: The runtime configuration describing the desired output.

    Returns:
        A plain dict shaped per the config.

    Raises:
        ValueError: If a required field is missing, or if a field is
            missing and config.on_missing is "error".
    """
    profile_dict = profile.model_dump()

    output: dict = {}
    for spec in config.fields:
        value = _resolve_field_value(profile_dict, spec)
        value = _apply_normalization(value, spec.normalize)
        _apply_field(output, spec, value, config.on_missing)

    if config.include_confidence:
        output["overall_confidence"] = profile.overall_confidence

    if config.include_provenance:
        output["provenance"] = profile_dict["provenance"]

    return output
