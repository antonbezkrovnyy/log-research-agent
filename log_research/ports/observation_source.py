from dataclasses import dataclass
from typing import Protocol

from log_research.domain import RawRef


@dataclass(frozen=True, slots=True)
class RawObservation:
    row_index: int
    raw: bytes | None
    raw_ref: RawRef


class ObservationSource(Protocol):
    def read(self, line_number: int) -> RawObservation:
        ...
