from pathlib import Path

from log_research.domain import RawRef
from log_research.ports import RawObservation


class LogFileObservationSource:
    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)

    def read(self, line_number: int) -> RawObservation:
        if line_number < 1:
            raise ValueError("line_number must be positive")

        with self._path.open("rb") as lines:
            for current_line, line in enumerate(lines, start=1):
                if current_line == line_number:
                    raw = line.removesuffix(b"\n").removesuffix(b"\r")
                    return RawObservation(
                        row_index=line_number - 1,
                        raw=raw,
                        raw_ref=RawRef(
                            path=self._path.as_posix(),
                            line_number=line_number,
                        ),
                    )

        raise ValueError(
            f"line {line_number} does not exist in {self._path.as_posix()}"
        )
