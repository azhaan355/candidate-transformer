"""Validates projected output against the RuntimeConfig that produced it.

This module validates the final output dict from projector.py -- not
CandidateProfile, which Pydantic already validates at construction time.
Validation here is deterministic type and shape checking only; it makes
no business decisions and never modifies the output it's given.
"""

from pipeline.schema import FieldSpec, RuntimeConfig

# Maps a FieldSpec.type string to the Python type(s) it must satisfy.
# "<type>[]" (e.g. "string[]") is handled separately as a list-of-type
# check, matching the assignment's example config notation.
#
# Known limitation: Python's bool is a subclass of int, so a "boolean"
# value will pass an "integer" type check (isinstance(True, int) is
# True). The reverse does not happen -- a plain int correctly fails a
# "boolean" check. None of CandidateProfile's fields are booleans, so
# this asymmetry has no effect on real output, but it's worth knowing
# if a future field were added.
_TYPE_MAP: dict[str, type | tuple[type, ...]] = {
    "string": str,
    "integer": int,
    "float": (int, float),
    "boolean": bool,
    "object": dict,
    "array": list,
    "any": object,
}


def _expected_python_type(type_name: str) -> tuple[type | tuple[type, ...], bool]:
    """Resolve a FieldSpec type string into a Python type check and an
    is_array flag.

    Returns (element_type, is_array). For "string[]", returns (str, True).
    For "string", returns (str, False).

    Raises:
        ValueError: If type_name is not a recognized type.
    """
    if type_name.endswith("[]"):
        base = type_name[:-2]
        if base not in _TYPE_MAP:
            raise ValueError(f"Unsupported field type: {type_name!r}")
        return _TYPE_MAP[base], True

    if type_name not in _TYPE_MAP:
        raise ValueError(f"Unsupported field type: {type_name!r}")

    return _TYPE_MAP[type_name], False


def _validate_field_type(spec: FieldSpec, value: object) -> None:
    """Check a single field's value against its declared FieldSpec.type.

    A None value is always allowed regardless of declared type -- a
    missing-but-permitted field is a presence concern (handled by
    _validate_required), not a type-mismatch concern.

    Raises:
        ValueError: If the value's Python type does not match what
            FieldSpec.type declares.
    """
    if value is None:
        return

    expected_type, is_array = _expected_python_type(spec.type)

    if is_array:
        if not isinstance(value, list):
            raise ValueError(
                f"Field '{spec.path}' is declared as '{spec.type}' "
                f"but the output value is not a list: {value!r}"
            )
        for item in value:
            if not isinstance(item, expected_type):
                raise ValueError(
                    f"Field '{spec.path}' is declared as '{spec.type}' "
                    f"but contains a non-{expected_type} element: {item!r}"
                )
        return

    if not isinstance(value, expected_type):
        raise ValueError(
            f"Field '{spec.path}' is declared as '{spec.type}' but the "
            f"output value has type {type(value).__name__}: {value!r}"
        )


def _validate_required(spec: FieldSpec, output: dict) -> None:
    """Ensure a required field is present and non-null in the output.

    Raises:
        ValueError: If spec.required is True and the field is absent
            or null.
    """
    if not spec.required:
        return

    if spec.path not in output or output[spec.path] is None:
        raise ValueError(
            f"Required field '{spec.path}' is missing from the output."
        )


def validate_output(output: dict, config: RuntimeConfig) -> dict:
    """Validate a projected output dict against the RuntimeConfig that
    produced it.

    Checks that every required field is present and non-null, and that
    every present field's value matches its declared FieldSpec.type.
    Does not validate fields outside of `config.fields` (e.g.
    overall_confidence, provenance), since those are not user-declared
    typed fields.

    Args:
        output: The projected output dict, as returned by
            projector.project_profile.
        config: The RuntimeConfig the output was projected against.

    Returns:
        The same `output` dict, unchanged, if validation succeeds.

    Raises:
        ValueError: If any required field is missing, or any present
            field's type does not match its declaration.
    """
    for spec in config.fields:
        _validate_required(spec, output)
        if spec.path in output:
            _validate_field_type(spec, output[spec.path])

    return output