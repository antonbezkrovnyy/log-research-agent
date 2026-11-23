from log_research.application import LoadObservation
from log_research.domain import Observation, RawRef

from .log_file import LogFileObservationSource


class LogFileObservationResolver:
    def resolve(self, raw_ref: RawRef, *, dataset_id: str) -> Observation:
        source = LogFileObservationSource(raw_ref.path)
        return LoadObservation(source, dataset_id=dataset_id).execute(
            raw_ref.line_number
        )
