from dataclasses import asdict, dataclass
from typing import Any, Literal

from .extraction import ParserExecution, ParserSpec
from .observations import Observation


Fate = Literal["covered", "unknown", "ambiguous", "error"]


@dataclass(frozen=True, slots=True)
class RecordDisposition:
    observation: Observation
    fate: Fate
    reason_code: str
    execution: ParserExecution
    parser_id: str | None = None


@dataclass(frozen=True, slots=True)
class FateCounts:
    covered: int = 0
    unknown: int = 0
    ambiguous: int = 0
    error: int = 0

    @property
    def total(self) -> int:
        return self.covered + self.unknown + self.ambiguous + self.error


@dataclass(frozen=True, slots=True)
class PopulationExecution:
    parser: ParserSpec
    dispositions: tuple[RecordDisposition, ...]
    fate_counts: FateCounts

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @property
    def residual(self) -> tuple[Observation, ...]:
        return tuple(
            item.observation
            for item in self.dispositions
            if item.fate != "covered"
        )


@dataclass(frozen=True, slots=True)
class ResearchStep:
    action: Literal["reuse", "extend", "new_root", "rejected"]
    parser: ParserSpec
    execution: PopulationExecution
    parser_id: str | None = None
    family_id: str | None = None
    reason_code: str | None = None


@dataclass(frozen=True, slots=True)
class ResearchResult:
    dispositions: tuple[RecordDisposition, ...]
    fate_counts: FateCounts
    steps: tuple[ResearchStep, ...]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
