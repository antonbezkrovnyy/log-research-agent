from typing import Protocol

from log_research.domain import Observation, RawRef


class ObservationResolver(Protocol):
    def resolve(self, raw_ref: RawRef, *, dataset_id: str) -> Observation:
        ...
