import json
import re

from log_research.domain import ExtractedValue, RawSpan


class StructuredParseError(ValueError):
    pass


def parse_json_values(raw: bytes, start: int, end: int) -> tuple[ExtractedValue, ...]:
    try:
        text = raw[start:end].decode("utf-8")
        json.loads(text, parse_constant=_reject_json_constant)
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as error:
        raise StructuredParseError("invalid_json") from error

    values = []
    position = start
    token_index = 0
    while position < end:
        token_start = position
        byte = raw[position]
        if byte in b" \t\r\n":
            while position < end and raw[position] in b" \t\r\n":
                position += 1
        elif byte in b"{}[],:":
            position += 1
        elif byte == 34:
            position = _quoted_end(raw, position, end, quote=34, escape=92)
        elif byte == 45 or 48 <= byte <= 57:
            match = re.match(
                rb"-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?",
                raw[position:end],
            )
            if match is None:
                raise StructuredParseError("invalid_json_number")
            position += match.end()
        elif raw[position:end].startswith(b"true"):
            position += 4
        elif raw[position:end].startswith(b"false"):
            position += 5
        elif raw[position:end].startswith(b"null"):
            position += 4
        else:
            raise StructuredParseError("unexpected_json_token")

        values.append(_value(raw, f"json.token_{token_index:03d}", token_start, position))
        token_index += 1
    return tuple(values)


def parse_csv_values(
    raw: bytes,
    start: int,
    end: int,
    options: dict[str, str],
) -> tuple[ExtractedValue, ...]:
    delimiter = _single_byte_option(options, "delimiter", ",")
    quote = _single_byte_option(options, "quotechar", '"')
    escape_option = options.get("escapechar")
    escape = _optional_byte(escape_option) if escape_option else None
    doublequote = options.get("doublequote", "true").lower() == "true"

    values = []
    position = start
    field_start = start
    row = 0
    column = 0
    in_quotes = False
    ended_with_row_separator = False

    while position < end:
        byte = raw[position]
        if in_quotes:
            if escape is not None and byte == escape and position + 1 < end:
                position += 2
            elif byte == quote:
                if doublequote and position + 1 < end and raw[position + 1] == quote:
                    position += 2
                else:
                    in_quotes = False
                    position += 1
            else:
                position += 1
            continue

        if byte == quote and position == field_start:
            in_quotes = True
            position += 1
        elif byte == delimiter:
            values.append(_value(raw, f"csv.r{row}.c{column}", field_start, position))
            values.append(_value(raw, f"csv.r{row}.delimiter_{column}", position, position + 1))
            position += 1
            field_start = position
            column += 1
            ended_with_row_separator = False
        elif byte in (10, 13):
            values.append(_value(raw, f"csv.r{row}.c{column}", field_start, position))
            if byte == 13 and position + 1 < end and raw[position + 1] == 10:
                separator_end = position + 2
            else:
                separator_end = position + 1
            values.append(_value(raw, f"csv.r{row}.row_separator", position, separator_end))
            position = separator_end
            field_start = position
            row += 1
            column = 0
            ended_with_row_separator = True
        else:
            position += 1
            ended_with_row_separator = False

    if in_quotes:
        raise StructuredParseError("unterminated_csv_quote")
    if not ended_with_row_separator or field_start == start:
        values.append(_value(raw, f"csv.r{row}.c{column}", field_start, end))
    return tuple(values)


def parse_kv_values(
    raw: bytes,
    start: int,
    end: int,
    options: dict[str, str],
    *,
    prefix: str = "kv",
) -> tuple[ExtractedValue, ...]:
    pair_separator = options.get("pair_separator", " ").encode("utf-8")
    assignment = options.get("key_value_separator", "=").encode("utf-8")
    if not pair_separator or not assignment:
        raise StructuredParseError("empty_kv_separator")
    quote = _single_byte_option(options, "quotechar", '"')
    escape = _single_byte_option(options, "escapechar", "\\")

    values = []
    position = start
    pair_index = 0
    while position < end:
        separator_start = position
        while raw[position:end].startswith(pair_separator):
            position += len(pair_separator)
        if position > separator_start:
            values.append(_value(raw, f"{prefix}.separator_{pair_index}", separator_start, position))
        if position >= end:
            break

        key_start = position
        assignment_position = _find_unescaped(raw, position, end, assignment, escape)
        pair_end = _find_unescaped(raw, position, end, pair_separator, escape)
        if assignment_position < 0 or (pair_end >= 0 and pair_end < assignment_position):
            raise StructuredParseError("invalid_kv_key")
        key = raw[key_start:assignment_position].decode("utf-8")
        if not key:
            raise StructuredParseError("empty_kv_key")
        values.append(_value(raw, f"{prefix}.{key}.key", key_start, assignment_position))
        values.append(
            _value(
                raw,
                f"{prefix}.{key}.assignment",
                assignment_position,
                assignment_position + len(assignment),
            )
        )
        position = assignment_position + len(assignment)

        value_start = position
        if position < end and raw[position] == quote:
            position = _quoted_end(raw, position, end, quote=quote, escape=escape)
            if position < end and not raw[position:end].startswith(pair_separator):
                raise StructuredParseError("unexpected_kv_data_after_quote")
        else:
            next_separator = _find_unescaped(raw, position, end, pair_separator, escape)
            position = next_separator if next_separator >= 0 else end
        values.append(_value(raw, f"{prefix}.{key}.value", value_start, position))
        pair_index += 1
    return tuple(values)


def parse_cef_values(raw: bytes, start: int, end: int) -> tuple[ExtractedValue, ...]:
    if not raw[start:end].startswith(b"CEF:"):
        raise StructuredParseError("missing_cef_marker")

    values = [_value(raw, "cef.marker", start, start + 4)]
    position = start + 4
    fields = (
        "version",
        "device_vendor",
        "device_product",
        "device_version",
        "device_event_class_id",
        "name",
        "severity",
    )
    for index, field in enumerate(fields):
        delimiter = _find_unescaped(raw, position, end, b"|", 92)
        if delimiter < 0:
            raise StructuredParseError("incomplete_cef_header")
        values.append(_value(raw, f"cef.{field}", position, delimiter))
        values.append(_value(raw, f"cef.pipe_{index}", delimiter, delimiter + 1))
        position = delimiter + 1

    values.extend(_parse_cef_extension(raw, position, end))
    return tuple(values)


def parse_leef_values(raw: bytes, start: int, end: int) -> tuple[ExtractedValue, ...]:
    if not raw[start:end].startswith(b"LEEF:"):
        raise StructuredParseError("missing_leef_marker")

    values = [_value(raw, "leef.marker", start, start + 5)]
    position = start + 5
    fields = ("version", "vendor", "product", "product_version", "event_id")
    version = ""
    for index, field in enumerate(fields):
        delimiter = _find_unescaped(raw, position, end, b"|", 92)
        if delimiter < 0:
            raise StructuredParseError("incomplete_leef_header")
        if field == "version":
            version = raw[position:delimiter].decode("ascii", errors="strict")
        values.append(_value(raw, f"leef.{field}", position, delimiter))
        values.append(_value(raw, f"leef.pipe_{index}", delimiter, delimiter + 1))
        position = delimiter + 1

    if version == "2.0":
        delimiter_end = _find_unescaped(raw, position, end, b"|", 92)
        if delimiter_end < 0:
            raise StructuredParseError("missing_leef2_delimiter")
        pair_separator = raw[position:delimiter_end].decode("utf-8")
        if not pair_separator:
            raise StructuredParseError("empty_leef2_delimiter")
        values.append(_value(raw, "leef.extension_delimiter", position, delimiter_end))
        values.append(_value(raw, "leef.delimiter_pipe", delimiter_end, delimiter_end + 1))
        position = delimiter_end + 1
    elif version == "1.0":
        pair_separator = "\t"
    else:
        raise StructuredParseError("unsupported_leef_version")

    values.extend(
        parse_kv_values(
            raw,
            position,
            end,
            {"pair_separator": pair_separator, "escapechar": "\\"},
            prefix="leef.extension",
        )
    )
    return tuple(values)


def _parse_cef_extension(raw: bytes, start: int, end: int) -> list[ExtractedValue]:
    values = []
    position = start
    pair_index = 0
    while position < end:
        separator_start = position
        while position < end and raw[position] in (32, 9):
            position += 1
        if position > separator_start:
            values.append(_value(raw, f"cef.extension.separator_{pair_index}", separator_start, position))
        if position >= end:
            break

        key_start = position
        assignment = _find_unescaped(raw, position, end, b"=", 92)
        if assignment < 0:
            raise StructuredParseError("invalid_cef_extension_key")
        key = raw[key_start:assignment].decode("utf-8")
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", key):
            raise StructuredParseError("invalid_cef_extension_key")
        values.append(_value(raw, f"cef.extension.{key}.key", key_start, assignment))
        values.append(_value(raw, f"cef.extension.{key}.assignment", assignment, assignment + 1))

        value_start = assignment + 1
        boundary = re.search(rb"[ \t]+[A-Za-z][A-Za-z0-9_]*=", raw[value_start:end])
        value_end = value_start + boundary.start() if boundary else end
        values.append(_value(raw, f"cef.extension.{key}.value", value_start, value_end))
        position = value_end
        pair_index += 1
    return values


def _value(raw: bytes, field_key: str, start: int, end: int) -> ExtractedValue:
    return ExtractedValue(
        field_key=field_key,
        lexeme=raw[start:end].decode("utf-8"),
        spans=(RawSpan(start, end),),
    )


def _find_unescaped(raw: bytes, start: int, end: int, needle: bytes, escape: int) -> int:
    position = start
    while position < end:
        if raw[position] == escape and position + 1 < end:
            position += 2
            continue
        if raw[position:end].startswith(needle):
            return position
        position += 1
    return -1


def _quoted_end(raw: bytes, start: int, end: int, *, quote: int, escape: int) -> int:
    position = start + 1
    while position < end:
        if raw[position] == escape and position + 1 < end:
            position += 2
        elif raw[position] == quote:
            return position + 1
        else:
            position += 1
    raise StructuredParseError("unterminated_quoted_value")


def _single_byte_option(options: dict[str, str], key: str, default: str) -> int:
    value = options.get(key, default).encode("utf-8")
    if len(value) != 1:
        raise StructuredParseError(f"{key}_must_be_one_byte")
    return value[0]


def _optional_byte(value: str) -> int:
    encoded = value.encode("utf-8")
    if len(encoded) != 1:
        raise StructuredParseError("escapechar_must_be_one_byte")
    return encoded[0]


def _reject_json_constant(value: str) -> None:
    raise ValueError(f"non-standard JSON constant: {value}")
