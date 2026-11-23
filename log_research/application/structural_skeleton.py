import hashlib
import ipaddress
import re
import uuid
from datetime import datetime

from log_research.domain import Observation, ParserExecution, ParserSpec, StructuralSkeleton


def build_structural_skeleton(
    observation: Observation,
    parser: ParserSpec,
    execution: ParserExecution,
) -> StructuralSkeleton:
    raw = (observation.raw.text or "").encode("utf-8")
    spans = sorted(
        (span.start_byte, span.end_byte, value.field_key, value.lexeme)
        for value in execution.values
        for span in value.spans
    )
    parts = []
    cursor = 0
    for start, end, field_key, lexeme in spans:
        if end <= cursor:
            continue
        if start < cursor:
            start = cursor
        if start > cursor:
            parts.append(raw[cursor:start].decode("utf-8"))
        role = parser.capture_role(field_key) or "value"
        if role == "structural":
            parts.append(raw[start:end].decode("utf-8"))
        elif role == "opaque":
            parts.append("%OPAQUE%")
        else:
            parts.append(f"%VALUE:{_value_kind(lexeme)}%")
        cursor = end
    if cursor < len(raw):
        parts.append(raw[cursor:].decode("utf-8"))
    chain = _format_chain(parser)
    skeleton = "".join(parts)
    canonical = f"{chain}\n{skeleton}".encode("utf-8")
    return StructuralSkeleton(
        digest=f"sha256:{hashlib.sha256(canonical).hexdigest()}",
        format_chain=chain,
        skeleton=skeleton,
    )


def _format_chain(parser: ParserSpec) -> str:
    if parser.payload is None:
        return parser.kind
    return f"{parser.kind}>{_format_chain(parser.payload)}"


def _value_kind(value: str) -> str:
    if value == "":
        return "empty"
    if re.fullmatch(r"[+-]?\d+", value):
        return "integer"
    if re.fullmatch(r"0x[0-9A-Fa-f]+", value):
        return "hex"
    try:
        ipaddress.ip_address(value)
    except ValueError:
        pass
    else:
        return "ip"
    try:
        uuid.UUID(value)
    except ValueError:
        pass
    else:
        return "uuid"
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        pass
    else:
        return "datetime"
    if re.fullmatch(r"\S+", value):
        return "token"
    return "text"
