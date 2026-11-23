from dataclasses import asdict, dataclass
from typing import Any, Literal


@dataclass(frozen=True, slots=True)
class RawRef:
    path: str
    line_number: int


@dataclass(frozen=True, slots=True)
class RawValue:
    kind: Literal["value", "empty", "null"]
    text: str | None
    encoding: Literal["utf-8"]
    byte_length: int | None

    @classmethod
    def from_bytes(cls, raw: bytes | None) -> "RawValue":
        if raw is None:
            return cls(kind="null", text=None, encoding="utf-8", byte_length=None)

        text = raw.decode("utf-8", errors="strict")
        return cls(
            kind="empty" if not raw else "value",
            text=text,
            encoding="utf-8",
            byte_length=len(raw),
        )


@dataclass(frozen=True, slots=True)
class Observation:
    observation_id: str
    dataset_id: str
    row_index: int
    raw_ref: RawRef
    raw: RawValue

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def observation_from_bytes(
    raw: bytes | None,
    *,
    dataset_id: str,
    row_index: int,
    raw_ref: RawRef,
) -> Observation:
    if not dataset_id:
        raise ValueError("dataset_id must not be empty")
    if row_index < 0:
        raise ValueError("row_index must be non-negative")

    return Observation(
        observation_id=f"{dataset_id}:{row_index}",
        dataset_id=dataset_id,
        row_index=row_index,
        raw_ref=raw_ref,
        raw=RawValue.from_bytes(raw),
    )
