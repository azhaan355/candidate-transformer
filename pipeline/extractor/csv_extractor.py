"""Extractor for the Recruiter CSV source."""

import csv
from pathlib import Path

from pipeline.extractor.base import BaseExtractor
from pipeline.schema import RawRecord

# Columns mapped from the CSV into RawRecord.fields.
# Unmapped columns (e.g. "notes") are intentionally ignored.
_MAPPED_COLUMNS = (
    "full_name",
    "email",
    "phone",
    "current_company",
    "current_title",
    "city",
    "region",
    "country",
    "years_experience",
    "skills",
    "linkedin_url",
)


class RecruiterCSVExtractor(BaseExtractor):
    """Extracts raw candidate records from a Recruiter CSV export.

    Performs extraction only: values are copied exactly as they appear
    in the file. No normalization, splitting, or validation of field
    contents happens here -- that is the normalizer's responsibility.
    """

    def extract(self, source: str) -> list[RawRecord]:
        """Read a Recruiter CSV file and return one RawRecord per row.

        Args:
            source: Path to the recruiter CSV file.

        Returns:
            A list of RawRecord objects, one per candidate row, in file order.

        Raises:
            FileNotFoundError: If the file does not exist.
            ValueError: If the file is empty, missing required headers,
                or contains a malformed row.
        """
        path = Path(source)
        if not path.is_file():
            raise FileNotFoundError(f"Recruiter CSV not found: {source}")

        with path.open(newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)

            if reader.fieldnames is None:
                raise ValueError(f"Recruiter CSV is empty: {source}")

            missing = set(_MAPPED_COLUMNS) - set(reader.fieldnames)
            if missing:
                raise ValueError(
                    f"Recruiter CSV is missing required headers: {sorted(missing)}"
                )

            records: list[RawRecord] = []
            for row_number, row in enumerate(reader, start=1):
                if None in row or any(value is None for value in row.values()):
                    raise ValueError(
                        f"Malformed row {row_number} in {source}: "
                        f"column count does not match header"
                    )

                fields = {column: row[column] for column in _MAPPED_COLUMNS}

                records.append(
                    RawRecord(
                        source_type="recruiter_csv",
                        source_id=str(row_number),
                        fields=fields,
                    )
                )

            if not records:
                raise ValueError(f"Recruiter CSV has no data rows: {source}")

            return records