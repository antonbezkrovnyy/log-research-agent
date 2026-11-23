import csv
import re

from log_research.domain import ParserSpec, RecordDisposition


def validate_no_top_level_payload_alternatives(
    parser: ParserSpec,
    *,
    _nested: bool = False,
) -> None:
    if parser.payload is not None:
        validate_no_top_level_payload_alternatives(parser.payload, _nested=True)
    if not _nested:
        return
    if parser.kind not in ("regex", "grok") or not parser.pattern:
        return
    if _has_top_level_alternative(parser.pattern):
        raise ValueError("split_required: incompatible payload alternatives")


def _has_top_level_alternative(pattern: str) -> bool:
    escaped = False
    in_character_class = False
    for char in pattern:
        if escaped:
            escaped = False
            continue
        if char == "\\":
            escaped = True
            continue
        if char == "[":
            in_character_class = True
        elif char == "]":
            in_character_class = False
        elif not in_character_class and char == "|":
            return True
    return False


_MESSAGE_ID_RE = re.compile(r"%[A-Z]+-\d+-(\d+)")
_ANCHOR_TOKEN_RE = re.compile(r"^[A-Z][A-Z0-9_]+:$")


def payload_anchor(raw: str) -> str | None:
    match = _MESSAGE_ID_RE.search(raw)
    if match:
        return match.group(1)

    if re.search(r"\bCEF:\d+\|", raw):
        return "CEF"

    csv_match = re.search(r"(?<!\S)(\d+,[^,]*,[^,]*,([A-Z]+),)", raw)
    if csv_match:
        try:
            fields = next(csv.reader([raw[csv_match.start(1):]]))
        except csv.Error:
            fields = []
        if fields:
            return f"CSV:{csv_match.group(2)}:{len(fields)}"

    for token in raw.split():
        if token in ("IP:", "TCP:", "UDP:"):
            continue
        if _ANCHOR_TOKEN_RE.fullmatch(token):
            return token.removesuffix(":")
    return None


def validate_population_coherence(dispositions: tuple[RecordDisposition, ...]) -> None:
    anchors = {
        anchor
        for item in dispositions
        if item.fate == "covered"
        if (anchor := payload_anchor(item.observation.raw.text or "")) is not None
    }
    if len(anchors) > 1:
        raise ValueError(
            "split_required: incompatible payload anchors " + ",".join(sorted(anchors))
        )
