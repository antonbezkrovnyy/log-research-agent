import csv
import json
import re

from log_research.domain import (
    CapturedCoverage,
    ExtractionIssue,
    ExtractionQuality,
    Observation,
    ParserExecution,
    ParserSpec,
    ResidueSpan,
)


_GREEDYDATA_RE = re.compile(r"%\{GREEDYDATA:([A-Za-z0-9_.]+)\}")
_WRAPPED_GREEDYDATA_RE = re.compile(
    r"\(\?P?<([A-Za-z0-9_.]+)>%\{GREEDYDATA\}\)"
)
_BROAD_GROUP_RE = re.compile(
    r"\(\?P?<([A-Za-z0-9_.]+)>(?:\.\*|\.\*\?|\[\\s\\S\]\+|\[\\s\\S\]\+\?)\)"
)


def assess_extraction(
    observation: Observation,
    parser: ParserSpec,
    execution: ParserExecution,
) -> ExtractionQuality:
    raw = (observation.raw.text or "").encode("utf-8")
    raw_coverage = execution.captured_coverage
    raw_full = (
        execution.outcome == "matched"
        and raw_coverage is not None
        and raw_coverage.full_coverage
    )
    issues = []
    structural_spans = []
    opaque_spans = []
    for value in execution.values:
        role = parser.capture_role(value.field_key)
        broad = is_broad_capture(parser, value.field_key)
        if role == "opaque":
            issues.append(
                ExtractionIssue(
                    "opaque_capture",
                    value.field_key,
                    "capture is explicitly marked as an opaque remainder",
                )
            )
            opaque_spans.extend(value.spans)
        elif role is None and broad:
            issues.append(
                ExtractionIssue(
                    "unclassified_broad_capture",
                    value.field_key,
                    "broad capture needs an explicit value or opaque role",
                )
            )
            opaque_spans.extend(value.spans)
        else:
            structural_spans.extend(value.spans)
        probe = _structured_value_probe(value.lexeme)
        value_fraction = len(value.lexeme.encode("utf-8")) / len(raw) if raw else 0
        if role != "opaque" and value_fraction > 0.25 and probe:
            issues.append(
                ExtractionIssue(
                    "structured_value_capture",
                    value.field_key,
                    "capture contains nested structure despite terminal role: "
                    + ",".join(probe),
                )
            )

    covered = _covered_bytes(structural_spans)
    total = len(raw)
    structural = CapturedCoverage(
        covered_bytes=covered,
        total_bytes=total,
        explained_fraction=(covered / total if total else None),
        full_coverage=(covered == total and not issues),
    )
    if not raw_full:
        issues.append(
            ExtractionIssue(
                "incomplete_raw_coverage",
                "",
                "parser does not have full RAW coverage",
            )
        )
    opaque = tuple(
        ResidueSpan(
            start_byte=start,
            end_byte=end,
            text=raw[start:end].decode("utf-8"),
        )
        for start, end in _merge_spans(opaque_spans)
    )
    complete = raw_full and structural.full_coverage and not issues
    return ExtractionQuality(
        complete=complete,
        raw_full_coverage=raw_full,
        structural_coverage=structural,
        opaque_spans=opaque,
        issues=tuple(issues),
    )


def is_broad_capture(parser: ParserSpec, field_key: str) -> bool:
    pattern = parser.pattern or ""
    if field_key in _GREEDYDATA_RE.findall(pattern):
        return True
    if field_key in _WRAPPED_GREEDYDATA_RE.findall(pattern):
        return True
    if field_key in _BROAD_GROUP_RE.findall(pattern):
        return True
    return parser.payload is not None and is_broad_capture(parser.payload, field_key)


def _structured_value_probe(lexeme: str) -> tuple[str, ...]:
    text = lexeme.strip()
    if not text:
        return ()
    probes = []
    if text.startswith(("{", "[")):
        try:
            json.loads(text)
        except json.JSONDecodeError:
            pass
        else:
            probes.append("json")
    if re.match(r"^CEF:\d+\|", text) and text.count("|") >= 6:
        probes.append("cef")
    if len(re.findall(r"(?:^|\s)[A-Za-z_][\w.]*=", text)) >= 3:
        probes.append("kv")
    if len(re.findall(r"(?:^|\s)[A-Za-z_][\w.-]*:\s*\S+", text)) >= 2:
        probes.append("key_value_colon")
    if len(re.findall(r"\b(?:\d{1,3}\.){3}\d{1,3}:\d+\b", text)) >= 2:
        probes.append("ip_port_pairs")
    if "," in text:
        try:
            fields = next(csv.reader([text]))
        except csv.Error:
            fields = []
        if len(fields) >= 4:
            probes.append("csv")
    return tuple(probes)


def requires_semantic_description(parser: ParserSpec, field_key: str) -> bool:
    return parser.capture_role(field_key) != "structural"


def _covered_bytes(spans) -> int:
    return sum(end - start for start, end in _merge_spans(spans))


def _merge_spans(spans) -> list[tuple[int, int]]:
    ordered = sorted((span.start_byte, span.end_byte) for span in spans)
    merged = []
    for start, end in ordered:
        if merged and start <= merged[-1][1]:
            previous_start, previous_end = merged[-1]
            merged[-1] = (previous_start, max(previous_end, end))
        else:
            merged.append((start, end))
    return merged
