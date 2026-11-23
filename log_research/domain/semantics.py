from dataclasses import asdict, dataclass
from typing import Any, Literal, Self


SemanticConfidence = Literal["high", "medium", "low"]


@dataclass(frozen=True, slots=True)
class FieldSemanticProfile:
    capture_key: str
    description: str
    examples: tuple[str, ...] = ()
    confidence: SemanticConfidence = "low"

    def __post_init__(self) -> None:
        if not self.capture_key.strip():
            raise ValueError("capture_key must not be empty")
        if len(self.description.strip()) < 20:
            raise ValueError("semantic field description must contain at least 20 characters")
        if self.confidence not in ("high", "medium", "low"):
            raise ValueError(f"unknown semantic confidence: {self.confidence}")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> Self:
        return cls(
            capture_key=value["capture_key"],
            description=value["description"],
            examples=tuple(value.get("examples", [])),
            confidence=value.get("confidence", "low"),
        )


@dataclass(frozen=True, slots=True)
class EventSemanticProfile:
    event_description: str
    fields: tuple[FieldSemanticProfile, ...]
    source_description: str | None = None
    action_description: str | None = None
    subject_description: str | None = None
    object_description: str | None = None
    outcome_description: str | None = None

    def __post_init__(self) -> None:
        if len(self.event_description.strip()) < 20:
            raise ValueError("event_description must contain at least 20 characters")
        capture_keys = [field.capture_key for field in self.fields]
        if len(capture_keys) != len(set(capture_keys)):
            raise ValueError("duplicate capture_key in semantic profile")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> Self:
        return cls(
            event_description=value["event_description"],
            fields=tuple(
                FieldSemanticProfile.from_dict(item) for item in value.get("fields", [])
            ),
            source_description=value.get("source_description"),
            action_description=value.get("action_description"),
            subject_description=value.get("subject_description"),
            object_description=value.get("object_description"),
            outcome_description=value.get("outcome_description"),
        )
