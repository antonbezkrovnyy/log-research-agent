from log_research.domain import Observation, observation_from_bytes
from log_research.ports import ObservationSource


class LoadObservation:
    def __init__(self, source: ObservationSource, *, dataset_id: str) -> None:
        self._source = source
        self._dataset_id = dataset_id

    def execute(self, line_number: int = 1) -> Observation:
        record = self._source.read(line_number)
        return observation_from_bytes(
            record.raw,
            dataset_id=self._dataset_id,
            row_index=record.row_index,
            raw_ref=record.raw_ref,
        )
