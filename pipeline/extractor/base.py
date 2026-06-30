"""Abstract contract that every source extractor must implement."""

from abc import ABC, abstractmethod

from pipeline.schema import RawRecord


class BaseExtractor(ABC):
    """Defines the single method every extractor must implement.

    Each concrete extractor (CSV, GitHub, and any future source such as
    LinkedIn or resume parsing) takes a source reference and returns a
    list of RawRecord objects. Enforcing this contract means the rest of
    the pipeline -- normalizer, merger -- never needs to know which
    source produced a record, and adding a new source later requires
    only a new subclass, not changes elsewhere.
    """

    @abstractmethod
    def extract(self, source: str) -> list[RawRecord]:
        """Extract raw candidate data from the given source.

        Args:
            source: A reference to the source, e.g. a file path or URL.

        Returns:
            A list of RawRecord objects, one per candidate found.
        """
        raise NotImplementedError