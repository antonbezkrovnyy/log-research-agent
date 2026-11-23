from dataclasses import asdict, dataclass
from typing import Any, Literal

from .extraction import ParserExecution, ParserSpec
from .observations import RawRef
from .semantics import EventSemanticProfile


@dataclass(frozen=True, slots=True)
class ParserEvidence:
    observation_id: str
    dataset_id: str
    raw_ref: RawRef
    execution: ParserExecution


@dataclass(frozen=True, slots=True)
class ParserRecord:
    parser_id: str
    version: int
    spec: ParserSpec
    parser_description: str
    interpretation: str
    evidence: tuple[ParserEvidence, ...]
    semantic_profile: EventSemanticProfile | None = None
    skeleton_digest: str | None = None
    based_on: str | None = None
    family_id: str | None = None
    revision: int = 1
    status: Literal["candidate"] = "candidate"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "ParserRecord":
        return cls(
            parser_id=value["parser_id"],
            version=value["version"],
            spec=ParserSpec.from_dict(value["spec"]),
            parser_description=value["parser_description"],
            interpretation=value["interpretation"],
            evidence=tuple(
                ParserEvidence(
                    observation_id=item["observation_id"],
                    dataset_id=item["dataset_id"],
                    raw_ref=RawRef(**item["raw_ref"]),
                    execution=ParserExecution.from_dict(item["execution"]),
                )
                for item in value.get("evidence", [])
            ),
            semantic_profile=(
                EventSemanticProfile.from_dict(value["semantic_profile"])
                if value.get("semantic_profile")
                else None
            ),
            based_on=value.get("based_on"),
            skeleton_digest=value.get("skeleton_digest"),
            family_id=value.get("family_id", value["parser_id"]),
            revision=value.get("revision", 1),
            status=value.get("status", "candidate"),
        )
