import re
from dataclasses import asdict, dataclass
from typing import Any, Literal


@dataclass(frozen=True, slots=True)
class GrokPattern:
    name: str
    pattern: str
    description: str
    purpose: str
    tags: tuple[str, ...]
    examples: tuple[str, ...] = ()
    non_examples: tuple[str, ...] = ()
    source: Literal["builtin", "agent", "logstash_legacy"] = "agent"
    status: Literal["builtin", "candidate"] = "candidate"
    revision: int = 1

    def __post_init__(self) -> None:
        if not re.fullmatch(r"[A-Z][A-Z0-9_]*", self.name):
            raise ValueError("Grok name must match [A-Z][A-Z0-9_]*")
        if not self.pattern:
            raise ValueError("Grok pattern must not be empty")
        if self.source == "agent":
            if len(self.description.strip()) < 40:
                raise ValueError("Grok description must contain at least 40 characters")
            if len(self.purpose.strip()) < 15:
                raise ValueError("Grok purpose must contain at least 15 characters")
            if len(set(self.tags)) < 2:
                raise ValueError("Grok pattern requires at least two distinct search tags")
            if len(self.examples) < 2:
                raise ValueError("Grok pattern requires at least two positive examples")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "GrokPattern":
        return cls(
            name=value["name"],
            pattern=value["pattern"],
            description=value["description"],
            purpose=value["purpose"],
            tags=tuple(value.get("tags", [])),
            examples=tuple(value.get("examples", [])),
            non_examples=tuple(value.get("non_examples", [])),
            source=value.get("source", "agent"),
            status=value.get("status", "candidate"),
            revision=value.get("revision", 1),
        )
