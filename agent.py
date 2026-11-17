import os
import re
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field

PRI = re.compile(r"^<(?P<pri>\d{1,3})>(?P<rest>.*)$")
TS = re.compile(
    r"(?P<ts>[A-Z][a-z]{2}\s{1,2}\d{1,2}\s+(?:\d{4}\s+)?\d{2}:\d{2}:\d{2}:?)(?P<rest>.*)$"
)
HOST = re.compile(r"(?P<host>\S+)(?P<rest>.*)$")
TAG_PATTERNS = (
    re.compile(r"(?P<tag>%[A-Z0-9]+-\d-\d+:\s*)(?P<rest>.*)$"),
    re.compile(r"(?P<tag>[A-Za-z0-9_.-]+\[\d+\]:\s*)(?P<rest>.*)$"),
    re.compile(r"(?P<tag>[A-Za-z0-9_.-]+:\s*)(?P<rest>.*)$"),
)
CEF_HEAD = re.compile(r"^CEF:\d+\|")
LEEF_HEAD = re.compile(r"^LEEF:[\d.]+\|")
KV_KEY = re.compile(r"(?:^|\s)(?P<key>[A-Za-z0-9_.-]+)=")


class LogField(BaseModel):
    name: str
    value: str
    note: str | None = None


class Decomposed(BaseModel):
    line: str
    wrapper: Literal["syslog", "none"]
    envelope: list[LogField]
    payload: str
    payload_format: Literal["cef", "leef", "kv", "csv", "freeform"]
    payload_fields: list[LogField]


def match_tag(rest: str):
    for pattern in TAG_PATTERNS:
        m = pattern.match(rest)
        if m:
            return m
    return None


def split_kv(text: str) -> list[LogField] | None:
    matches = list(KV_KEY.finditer(text))
    if len(matches) < 2:
        return None
    fields = []
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(text)
        value = text[m.end() : end].rstrip(" ")
        if value == "":
            return None
        fields.append(LogField(name=m.group("key"), value=value))
    return fields


def split_cef(payload: str) -> list[Field]:
    parts = payload.split("|")
    header_names = [
        "cef_version", "device_vendor", "device_product", "device_version",
        "signature_id", "name", "severity",
    ]
    fields = [LogField(name=n, value=v) for n, v in zip(header_names, parts[:7], strict=False)]
    extension = "|".join(parts[7:]) if len(parts) > 7 else ""
    kv = split_kv(extension)
    if kv:
        fields.extend(kv)
    return fields


def classify_payload(payload: str) -> str:
    if CEF_HEAD.match(payload):
        return "cef"
    if LEEF_HEAD.match(payload):
        return "leef"
    kv = split_kv(payload)
    if kv and len(kv) >= 3:
        return "kv"
    if payload.count(",") >= 8 and "=" not in payload.split(",", 1)[0]:
        return "csv"
    return "freeform"


def payload_fields(payload: str, fmt: str) -> list[Field]:
    if fmt == "cef":
        return split_cef(payload)
    if fmt in ("leef", "kv"):
        return split_kv(payload) or []
    if fmt == "csv":
        return [LogField(name=f"col_{i:02d}", value=v) for i, v in enumerate(payload.split(","))]
    return []


def recognize(line: str) -> Decomposed:
    rest = line.rstrip("\n")
    envelope: list[LogField] = []
    wrapper = "none"

    m = PRI.match(rest)
    if m:
        wrapper = "syslog"
        pri = int(m.group("pri"))
        envelope.append(LogField(name="pri", value=m.group("pri")))
        envelope.append(LogField(name="facility", value=str(pri // 8), note="derived: pri // 8"))
        envelope.append(LogField(name="severity", value=str(pri % 8), note="derived: pri % 8"))
        rest = m.group("rest").lstrip(" ")
        m = TS.match(rest)
        if m:
            envelope.append(LogField(name="timestamp", value=m.group("ts")))
            rest = m.group("rest").lstrip(" ")
            if not (CEF_HEAD.match(rest) or LEEF_HEAD.match(rest)):
                tm = match_tag(rest)
                if not tm:
                    hm = HOST.match(rest)
                    if hm:
                        envelope.append(LogField(name="host", value=hm.group("host")))
                        rest = hm.group("rest").lstrip(" ").lstrip(":").lstrip(" ")
                        if not (CEF_HEAD.match(rest) or LEEF_HEAD.match(rest)):
                            tm = match_tag(rest)
                if tm:
                    tag = tm.group("tag").rstrip(" ")
                    envelope.append(LogField(name="tag", value=tag))
                    pid = re.search(r"\[(\d+)\]", tag)
                    if pid:
                        envelope.append(LogField(name="tag_pid", value=pid.group(1)))
                    rest = tm.group("rest").lstrip(" ")

    fmt = classify_payload(rest)
    return Decomposed(
        line=line.rstrip("\n"), wrapper=wrapper, envelope=envelope, payload=rest,
        payload_format=fmt, payload_fields=payload_fields(rest, fmt),
    )


PROMPT = (Path(__file__).parent / "prompt.md").read_text("utf-8")


class FieldNote(BaseModel):
    name: str
    description: str = Field(min_length=25)
    importance: Literal["key", "context", "noise"]


class Piece(BaseModel):
    text: str
    kind: Literal["field", "literal", "noise"]
    name: str | None = None
    description: str = Field(min_length=25)
    value_type: Literal["string", "integer", "float", "ip", "timestamp", "identifier"] | None = None


class Interpretation(BaseModel):
    vendor_hypothesis: str | None = None
    product_hypothesis: str | None = None
    event_summary: str = Field(min_length=40)
    significance: str | None = None
    field_notes: list[FieldNote]
    pieces: list[Piece] | None = None
    uncertainties: list[str] = []


def check_tiling(payload: str, pieces: list[Piece]) -> list[str]:
    errors = []
    pos = 0
    for i, p in enumerate(pieces):
        if not p.text:
            errors.append(f"pieces[{i}]: empty text")
            continue
        if p.kind == "field" and not p.name:
            errors.append(f"pieces[{i}]: field without name")
        if not payload.startswith(p.text, pos):
            errors.append(
                f"pieces[{i}] {p.text[:40]!r} not at offset {pos};"
                f" payload there: {payload[pos:pos + 40]!r}"
            )
            continue
        pos += len(p.text)
    if pos < len(payload):
        errors.append(f"uncovered tail ({len(payload) - pos} chars): {payload[pos:pos + 60]!r}")
    return errors


def validate_interp(interp: Interpretation, dec: Decomposed) -> list[str]:
    errors: list[str] = []
    expected = [f.name for f in dec.envelope] + [f.name for f in dec.payload_fields]
    given = list(dict.fromkeys(n.name for n in interp.field_notes))
    missing = [n for n in expected if n not in given]
    if missing:
        errors.append(f"field_notes missing: {missing}")
    unknown = [n for n in given if n not in expected]
    if unknown:
        errors.append(f"field_notes unknown: {unknown}")
    if dec.payload_format == "freeform":
        if not interp.pieces:
            errors.append("freeform payload requires pieces")
        else:
            errors.extend(f"tiling: {e}" for e in check_tiling(dec.payload, interp.pieces))
    elif interp.pieces is not None:
        errors.append("pieces allowed only for freeform payload")
    return errors


def make_model() -> ChatOpenAI:
    load_dotenv()
    return ChatOpenAI(
        model=os.getenv("PARSER_AI_MODEL", "qwen3.8-flash-next-ru-noreason"),
        base_url=os.getenv("PARSER_AI_BASE_URL", "https://api.neuraldeep.ru/v1"),
        api_key=os.getenv("PARSER_AI_API_KEY"),
        temperature=0, max_tokens=8_192,
    )


def interpret(dec: Decomposed) -> Interpretation:
    user = (
        f"payload_format: {dec.payload_format}\n"
        f"envelope fields:\n"
        + "\n".join(f"  {f.name} = {f.value!r}" for f in dec.envelope)
        + "\npayload fields:\n"
        + (
            "\n".join(f"  {f.name} = {f.value!r}" for f in dec.payload_fields)
            if dec.payload_fields
            else "  (none — payload is freeform, decompose it into pieces)"
        )
        + f"\n\npayload:\n{dec.payload!r}\n\nfull record:\n{dec.line!r}"
    )
    model = make_model().with_structured_output(Interpretation, include_raw=True)
    messages = [SystemMessage(content=PROMPT), HumanMessage(content=user)]
    errors: list[str] = []
    for _ in range(3):
        raw = model.invoke(messages)
        result = raw["parsed"]
        errors = [] if result is None else validate_interp(result, dec)
        if not errors:
            return result
        messages.append(AIMessage(content=raw["raw"].content or ""))
        messages.append(HumanMessage(
            content="Validation errors:\n" + "\n".join(errors) + "\nReturn the full corrected result."
        ))
    raise RuntimeError(f"3 attempts failed: {errors}")
