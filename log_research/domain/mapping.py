from dataclasses import asdict, dataclass, field
from typing import Any, Literal

from .semantics import EventSemanticProfile


@dataclass(frozen=True, slots=True)
class TaxonomyField:
    key: str
    description: str
    status: str
    decision: str
    data_type: str | None = None
    required: bool = False
    allowed_values: tuple[str, ...] = ()
    automatic: bool = False
    allowed_value_descriptions: dict[str, str] = field(default_factory=dict)

    @property
    def available(self) -> bool:
        return self.status.strip().startswith("есть")


@dataclass(frozen=True, slots=True)
class MappingContext:
    namespace: str | None = None
    transport: str | None = None
    source_timezone: str | None = None
    default_year: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class TransformDefinition:
    name: str
    description: str


@dataclass(frozen=True, slots=True)
class EventCategoryPath:
    generic: str
    high: str
    low: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class FieldMapping:
    capture_key: str
    taxonomy_key: str
    value: str | None = None
    rationale: str = ""
    transform_refs: tuple[str, ...] = ()
    evidence_observation_ids: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class UnmappedCapture:
    capture_key: str
    reason: str


@dataclass(frozen=True, slots=True)
class MappingIssue:
    code: str
    message: str
    taxonomy_key: str | None = None


@dataclass(frozen=True, slots=True)
class MappingProposal:
    fields: tuple[FieldMapping, ...]
    interpretation: str
    taxonomy_version: str = ""
    unmapped: tuple[UnmappedCapture, ...] = ()
    issues: tuple[MappingIssue, ...] = ()


@dataclass(frozen=True, slots=True)
class NormalizedEventPreview:
    observation_id: str
    event: dict[str, Any]


@dataclass(frozen=True, slots=True)
class MappingValidation:
    valid: bool
    complete: bool
    evidence_total: int
    evidence_succeeded: int
    errors: tuple[MappingIssue, ...] = ()


MappingStatus = Literal["candidate", "confirmed", "inconclusive", "ambiguous"]


@dataclass(frozen=True, slots=True)
class MappingRecord:
    mapping_id: str
    parser_id: str
    family_id: str | None
    dictionary: str
    fields: tuple[FieldMapping, ...]
    status: MappingStatus
    interpretation: str
    evidence_observation_ids: tuple[str, ...]
    revision: int = 1
    semantic_profile: EventSemanticProfile | None = None
    unmapped: tuple[UnmappedCapture, ...] = ()
    issues: tuple[MappingIssue, ...] = ()
    validation: MappingValidation | None = None
    normalized_samples: tuple[NormalizedEventPreview, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "MappingRecord":
        from .semantics import EventSemanticProfile

        from .semantics import EventSemanticProfile

        validation = value.get("validation")
        return cls(
            mapping_id=value["mapping_id"],
            parser_id=value["parser_id"],
            family_id=value.get("family_id"),
            dictionary=value["dictionary"],
            fields=tuple(
                FieldMapping(
                    capture_key=item["capture_key"],
                    taxonomy_key=item["taxonomy_key"],
                    value=item.get("value"),
                    rationale=item.get("rationale", ""),
                    transform_refs=tuple(item.get("transform_refs", [])),
                    evidence_observation_ids=tuple(
                        item.get("evidence_observation_ids", [])
                    ),
                )
                for item in value["fields"]
            ),
            status=value["status"],
            interpretation=value["interpretation"],
            evidence_observation_ids=tuple(value.get("evidence_observation_ids", [])),
            revision=value.get("revision", 1),
            semantic_profile=(
                EventSemanticProfile.from_dict(value["semantic_profile"])
                if value.get("semantic_profile")
                else None
            ),
            unmapped=tuple(
                UnmappedCapture(**item) for item in value.get("unmapped", [])
            ),
            issues=tuple(MappingIssue(**item) for item in value.get("issues", [])),
            validation=(
                MappingValidation(
                    valid=validation["valid"],
                    complete=validation["complete"],
                    evidence_total=validation["evidence_total"],
                    evidence_succeeded=validation["evidence_succeeded"],
                    errors=tuple(
                        MappingIssue(**item) for item in validation.get("errors", [])
                    ),
                )
                if validation
                else None
            ),
            normalized_samples=tuple(
                NormalizedEventPreview(**item)
                for item in value.get("normalized_samples", [])
            ),
        )
