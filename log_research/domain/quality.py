from dataclasses import asdict, dataclass
from typing import Any

from .extraction import CapturedCoverage, ResidueSpan


@dataclass(frozen=True, slots=True)
class ExtractionIssue:
    code: str
    capture_key: str
    message: str


@dataclass(frozen=True, slots=True)
class ExtractionQuality:
    complete: bool
    raw_full_coverage: bool
    structural_coverage: CapturedCoverage | None
    opaque_spans: tuple[ResidueSpan, ...]
    issues: tuple[ExtractionIssue, ...]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
