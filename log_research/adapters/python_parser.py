import regex

from log_research.domain import (
    CapturedCoverage,
    ExtractedValue,
    NestedExecution,
    ParserExecution,
    ParserSpec,
    RawSpan,
    ResidueSpan,
    validate_extracted_values,
)
from log_research.ports import GrokRegistry

from .grok_compiler import RegexGrokCompiler
from .grok_registry import InMemoryGrokRegistry
from .parser_primitives import (
    StructuredParseError,
    parse_cef_values,
    parse_csv_values,
    parse_json_values,
    parse_kv_values,
    parse_leef_values,
)


_SYSLOG_PATTERNS = {
    "rfc3164": (
        r"^(?P<priority><\d{1,3}>)"
        r"(?P<timestamp>[A-Z][a-z]{2} [ 0-9]\d (?:\d{4} )?\d{2}:\d{2}:\d{2})"
        r"(?P<header_separator> )(?P<host>\S+)"
        r"(?P<payload_separator> )(?P<payload>[\s\S]+)$"
    ),
    "rfc5424": (
        r"^(?P<priority><\d{1,3}>)(?P<version>1)(?P<sp1> )"
        r"(?P<timestamp>\S+)(?P<sp2> )(?P<host>\S+)(?P<sp3> )"
        r"(?P<app_name>\S+)(?P<sp4> )(?P<proc_id>\S+)(?P<sp5> )"
        r"(?P<msg_id>\S+)(?P<sp6> )"
        r"(?P<structured_data>(?:\[(?:\\.|[^\]\\])*\]|-)+)"
        r"(?P<sp7> )(?P<payload>[\s\S]+)$"
    ),
}


class PythonParserExecutor:
    def __init__(self, grok_registry: GrokRegistry | None = None) -> None:
        registry = grok_registry or InMemoryGrokRegistry.with_builtins()
        self._grok_compiler = RegexGrokCompiler(registry)

    def execute(self, raw: bytes, parser: ParserSpec) -> ParserExecution:
        return self._execute_region(raw, parser, 0, len(raw), depth=0)

    def _execute_region(
        self,
        raw: bytes,
        parser: ParserSpec,
        start: int,
        end: int,
        *,
        depth: int,
    ) -> ParserExecution:
        if depth > 8:
            return _failure(raw, start, end, "invalid_spec", "nesting_limit_exceeded")

        if parser.kind == "grok":
            if not parser.pattern:
                return _failure(raw, start, end, "invalid_spec", "missing_grok_pattern")
            try:
                expanded = self._grok_compiler.compile(parser.pattern)
            except (ValueError, regex.error) as error:
                return _failure(raw, start, end, "invalid_spec", str(error))
            parser = ParserSpec(
                kind="regex",
                pattern=expanded,
                payload_field=parser.payload_field,
                payload=parser.payload,
                options=parser.options,
            )

        if parser.kind in ("regex", "syslog"):
            return self._execute_envelope(raw, parser, start, end, depth=depth)

        try:
            if parser.payload is not None:
                raise StructuredParseError("nested_payload_not_supported_here")
            if parser.kind == "json":
                values = parse_json_values(raw, start, end)
            elif parser.kind == "csv":
                values = parse_csv_values(raw, start, end, parser.options)
            elif parser.kind == "kv":
                values = parse_kv_values(raw, start, end, parser.options)
            elif parser.kind == "cef":
                values = parse_cef_values(raw, start, end)
            elif parser.kind == "leef":
                values = parse_leef_values(raw, start, end)
            else:
                return _failure(raw, start, end, "invalid_spec", "unknown_parser_kind")
        except (StructuredParseError, UnicodeDecodeError, ValueError) as error:
            reason = str(error) if str(error) else "structured_parse_failed"
            return _failure(raw, start, end, "no_match", reason)

        return _matched(raw, start, end, RawSpan(start, end), values, ())

    def _execute_envelope(
        self,
        raw: bytes,
        parser: ParserSpec,
        start: int,
        end: int,
        *,
        depth: int,
    ) -> ParserExecution:
        pattern = parser.pattern
        if parser.kind == "syslog" and pattern is None:
            variant = parser.options.get("variant", "rfc3164")
            pattern = _SYSLOG_PATTERNS.get(variant)
            if pattern is None:
                return _failure(raw, start, end, "invalid_spec", "unknown_syslog_variant")
        if not pattern:
            return _failure(raw, start, end, "invalid_spec", "missing_regex_pattern")

        try:
            expression = regex.compile(pattern.encode("utf-8"))
        except (regex.error, UnicodeEncodeError) as error:
            return ParserExecution(outcome="invalid_regex", reason_code=str(error))

        try:
            match = expression.search(raw[start:end], timeout=1.0)
        except TimeoutError:
            return ParserExecution(outcome="timeout", reason_code="regex_timeout")
        if match is None:
            return _failure(raw, start, end, "no_match", "regex_did_not_match")

        match_span = RawSpan(start + match.start(), start + match.end())
        payload_field = parser.payload_field or "payload"
        payload_span = None
        if parser.payload is not None:
            try:
                payload_match = match.group(payload_field)
                relative_span = match.span(payload_field)
            except (IndexError, regex.error):
                return _failure(raw, start, end, "invalid_spec", "missing_payload_group")
            if payload_match is None:
                return _failure(raw, start, end, "no_match", "payload_group_not_matched")
            payload_span = RawSpan(start + relative_span[0], start + relative_span[1])

        values = []
        captured_spans = []
        for field_key, lexeme in match.groupdict().items():
            if lexeme is None:
                continue
            if parser.payload is not None and field_key == payload_field:
                continue
            span = RawSpan(start + match.start(field_key), start + match.end(field_key))
            captured_spans.append(span)
            values.append(
                ExtractedValue(
                    field_key=field_key,
                    lexeme=lexeme.decode("utf-8"),
                    spans=(span,),
                )
            )

        nested = []
        if parser.payload is not None and payload_span is not None:
            nested_execution = self._execute_region(
                raw,
                parser.payload,
                payload_span.start_byte,
                payload_span.end_byte,
                depth=depth + 1,
            )
            nested.append(
                NestedExecution(
                    field_key=payload_field,
                    span=payload_span,
                    execution=nested_execution,
                )
            )
            values.extend(nested_execution.values)

        return _matched(raw, start, end, match_span, values, tuple(nested))


PythonRegexExecutor = PythonParserExecutor


def _matched(
    raw: bytes,
    start: int,
    end: int,
    match_span: RawSpan,
    values: list[ExtractedValue],
    nested: tuple[NestedExecution, ...],
) -> ParserExecution:
    extracted_values = tuple(values)
    validate_extracted_values(raw, extracted_values)
    captured = _union(span for value in extracted_values for span in value.spans)
    whole_region = _non_empty_span(start, end)
    full_match = match_span.start_byte == start and match_span.end_byte == end

    return ParserExecution(
        outcome="matched",
        values=extracted_values,
        match_span=match_span,
        captured_coverage=_coverage(end - start, captured, full_match=full_match),
        uncaptured_match_spans=_subtract((match_span,), captured),
        unmatched_spans=_subtract(whole_region, (match_span,)),
        residue=_residue(raw, _subtract(whole_region, captured)),
        nested=nested,
    )


def _failure(
    raw: bytes,
    start: int,
    end: int,
    outcome: str,
    reason_code: str,
) -> ParserExecution:
    unmatched = _non_empty_span(start, end)
    return ParserExecution(
        outcome=outcome,
        reason_code=reason_code,
        captured_coverage=_coverage(end - start, (), full_match=False),
        unmatched_spans=unmatched,
        residue=_residue(raw, unmatched),
    )


def _non_empty_span(start_byte: int, end_byte: int) -> tuple[RawSpan, ...]:
    if end_byte <= start_byte:
        return ()
    return (RawSpan(start_byte, end_byte),)


def _union(spans) -> tuple[RawSpan, ...]:
    ordered = sorted(
        (span for span in spans if span.end_byte > span.start_byte),
        key=lambda span: (span.start_byte, span.end_byte),
    )
    merged: list[RawSpan] = []
    for span in ordered:
        if not merged or span.start_byte > merged[-1].end_byte:
            merged.append(span)
            continue
        previous = merged[-1]
        merged[-1] = RawSpan(previous.start_byte, max(previous.end_byte, span.end_byte))
    return tuple(merged)


def _subtract(
    spans: tuple[RawSpan, ...],
    removed: tuple[RawSpan, ...],
) -> tuple[RawSpan, ...]:
    remaining = _union(spans)
    for removal in _union(removed):
        next_remaining = []
        for span in remaining:
            if removal.end_byte <= span.start_byte or removal.start_byte >= span.end_byte:
                next_remaining.append(span)
                continue
            if span.start_byte < removal.start_byte:
                next_remaining.append(RawSpan(span.start_byte, removal.start_byte))
            if removal.end_byte < span.end_byte:
                next_remaining.append(RawSpan(removal.end_byte, span.end_byte))
        remaining = tuple(next_remaining)
    return remaining


def _coverage(
    total_bytes: int,
    captured: tuple[RawSpan, ...],
    *,
    full_match: bool,
) -> CapturedCoverage:
    covered_bytes = sum(span.end_byte - span.start_byte for span in captured)
    return CapturedCoverage(
        covered_bytes=covered_bytes,
        total_bytes=total_bytes,
        explained_fraction=(covered_bytes / total_bytes) if total_bytes else None,
        full_coverage=full_match and covered_bytes == total_bytes,
    )


def _residue(raw: bytes, spans: tuple[RawSpan, ...]) -> tuple[ResidueSpan, ...]:
    return tuple(
        ResidueSpan(
            start_byte=span.start_byte,
            end_byte=span.end_byte,
            text=raw[span.start_byte : span.end_byte].decode("utf-8"),
        )
        for span in spans
    )
