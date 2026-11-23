from dataclasses import asdict, dataclass, field
from fnmatch import fnmatchcase
from typing import Any, Literal, Self


ParserKind = Literal["regex", "grok", "syslog", "json", "csv", "kv", "cef", "leef"]
CaptureRole = Literal["value", "structural", "opaque"]


@dataclass(frozen=True, slots=True)
class ParserSpec:
    pattern: str | None = None
    kind: ParserKind = "regex"
    payload_field: str | None = None
    payload: "ParserSpec | None" = None
    options: dict[str, str] = field(default_factory=dict)
    capture_roles: dict[str, CaptureRole] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.pattern is not None and len(self.pattern) > 20000:
            raise ValueError("pattern must not exceed 20000 characters")
        invalid_roles = set(self.capture_roles.values()) - {"value", "structural", "opaque"}
        if invalid_roles:
            raise ValueError(f"unknown capture roles: {sorted(invalid_roles)}")

    def capture_role(self, field_key: str) -> CaptureRole | None:
        if self.payload is not None:
            nested = self.payload.capture_role(field_key)
            if nested is not None:
                return nested
        if field_key in self.capture_roles:
            return self.capture_roles[field_key]
        matches = [
            (pattern, role)
            for pattern, role in self.capture_roles.items()
            if fnmatchcase(field_key, pattern)
        ]
        if not matches:
            return None
        matches.sort(key=lambda item: len(item[0]), reverse=True)
        return matches[0][1]

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> Self:
        payload = value.get("payload")
        return cls(
            pattern=value.get("pattern"),
            kind=value.get("kind", "regex"),
            payload_field=value.get("payload_field"),
            payload=cls.from_dict(payload) if isinstance(payload, dict) else None,
            options=dict(value.get("options", {})),
            capture_roles=dict(value.get("capture_roles", {})),
        )

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        if self.payload is not None:
            data["payload"] = self.payload.to_dict()
        if not self.capture_roles:
            data.pop("capture_roles")
        return data


@dataclass(frozen=True, slots=True)
class RawSpan:
    start_byte: int
    end_byte: int


@dataclass(frozen=True, slots=True)
class ExtractedValue:
    field_key: str
    lexeme: str
    spans: tuple[RawSpan, ...]


@dataclass(frozen=True, slots=True)
class CapturedCoverage:
    covered_bytes: int
    total_bytes: int
    explained_fraction: float | None
    full_coverage: bool


@dataclass(frozen=True, slots=True)
class ResidueSpan:
    start_byte: int
    end_byte: int
    text: str


@dataclass(frozen=True, slots=True)
class NestedExecution:
    field_key: str
    span: RawSpan
    execution: "ParserExecution"


@dataclass(frozen=True, slots=True)
class ParserExecution:
    outcome: Literal["matched", "no_match", "invalid_regex", "invalid_spec", "timeout"]
    values: tuple[ExtractedValue, ...] = ()
    reason_code: str | None = None
    match_span: RawSpan | None = None
    captured_coverage: CapturedCoverage | None = None
    uncaptured_match_spans: tuple[RawSpan, ...] = ()
    unmatched_spans: tuple[RawSpan, ...] = ()
    residue: tuple[ResidueSpan, ...] = ()
    nested: tuple[NestedExecution, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> Self:
        match_span = value.get("match_span")
        coverage = value.get("captured_coverage")
        return cls(
            outcome=value["outcome"],
            values=tuple(
                ExtractedValue(
                    field_key=item["field_key"],
                    lexeme=item["lexeme"],
                    spans=tuple(RawSpan(**span) for span in item["spans"]),
                )
                for item in value.get("values", [])
            ),
            reason_code=value.get("reason_code"),
            match_span=RawSpan(**match_span) if match_span else None,
            captured_coverage=CapturedCoverage(**coverage) if coverage else None,
            uncaptured_match_spans=tuple(
                RawSpan(**span) for span in value.get("uncaptured_match_spans", [])
            ),
            unmatched_spans=tuple(
                RawSpan(**span) for span in value.get("unmatched_spans", [])
            ),
            residue=tuple(ResidueSpan(**span) for span in value.get("residue", [])),
            nested=tuple(
                NestedExecution(
                    field_key=item["field_key"],
                    span=RawSpan(**item["span"]),
                    execution=cls.from_dict(item["execution"]),
                )
                for item in value.get("nested", [])
            ),
        )


RegexExecution = ParserExecution


from .semantics import EventSemanticProfile


@dataclass(frozen=True, slots=True)
class ParserProposal:
    parser: ParserSpec
    interpretation: str
    parser_description: str
    based_on: str | None = None
    semantic_profile: EventSemanticProfile | None = None

    def __post_init__(self) -> None:
        if len(self.interpretation.strip()) < 20:
            raise ValueError("interpretation must contain at least 20 characters")
        if len(self.parser_description.strip()) < 40:
            raise ValueError("parser_description must contain at least 40 characters")


@dataclass(frozen=True, slots=True)
class ParserAttempt:
    observation_id: str
    parser: ParserSpec
    execution: ParserExecution
    interpretation: str
    parser_description: str
    parser_id: str | None = None
    family_id: str | None = None
    semantic_profile: EventSemanticProfile | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def validate_extracted_values(raw: bytes, values: tuple[ExtractedValue, ...]) -> None:
    for value in values:
        if not value.spans:
            raise ValueError(f"field {value.field_key!r} has no spans")

        extracted = bytearray()
        for span in value.spans:
            if span.start_byte < 0 or span.end_byte < span.start_byte:
                raise ValueError(f"field {value.field_key!r} has invalid span bounds")
            if span.end_byte > len(raw):
                raise ValueError(f"field {value.field_key!r} span exceeds RAW")
            extracted.extend(raw[span.start_byte : span.end_byte])

        if bytes(extracted) != value.lexeme.encode("utf-8"):
            raise ValueError(f"field {value.field_key!r} lexeme differs from RAW")
