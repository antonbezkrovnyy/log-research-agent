import ipaddress
from datetime import datetime, timedelta, timezone
from typing import Any

from log_research.domain import MappingContext, TransformDefinition


class DeterministicTransformRegistry:
    _definitions = (
        TransformDefinition("identity", "Возвращает исходную строку без изменений."),
        TransformDefinition("lowercase", "Приводит строку к нижнему регистру Unicode."),
        TransformDefinition(
            "strip_non_alphanumeric",
            "Удаляет из строки все символы, кроме букв и цифр Unicode.",
        ),
        TransformDefinition("parse_integer", "Преобразует строку в целое число."),
        TransformDefinition("parse_ip", "Проверяет IPv4/IPv6 и возвращает каноническую строку."),
        TransformDefinition(
            "normalize_datetime",
            "Разбирает ISO 8601 или распространённые syslog-даты и возвращает ISO 8601 UTC; для naive-даты требуется source_timezone, для даты без года — default_year.",
        ),
    )

    def list(self) -> tuple[TransformDefinition, ...]:
        return self._definitions

    def apply(self, name: str, value: Any, context: MappingContext) -> Any:
        if name == "identity":
            return value
        if name == "lowercase":
            return str(value).lower()
        if name == "strip_non_alphanumeric":
            return "".join(character for character in str(value) if character.isalnum())
        if name == "parse_integer":
            return int(str(value).strip())
        if name == "parse_ip":
            return str(ipaddress.ip_address(str(value).strip()))
        if name == "normalize_datetime":
            return _normalize_datetime(str(value).strip(), context)
        raise ValueError(f"unknown transform: {name}")


def _normalize_datetime(value: str, context: MappingContext) -> str:
    parsed = _parse_datetime(value, context)
    if parsed.tzinfo is None:
        if context.source_timezone is None:
            raise ValueError("source_timezone is required for naive DateTime")
        parsed = parsed.replace(tzinfo=_parse_timezone(context.source_timezone))
    normalized = parsed.astimezone(timezone.utc)
    return normalized.isoformat().replace("+00:00", "Z")


def _parse_datetime(value: str, context: MappingContext) -> datetime:
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        pass
    formats = (
        ("%b %d %Y %H:%M:%S", False),
        ("%b %d %H:%M:%S", True),
        ("%Y/%m/%d %H:%M:%S", False),
        ("%d.%m.%y, %H:%M:%S", False),
        ("%d.%m.%Y, %H:%M:%S", False),
    )
    for format_, needs_year in formats:
        try:
            parsed = datetime.strptime(value, format_)
        except ValueError:
            continue
        if needs_year:
            if context.default_year is None:
                raise ValueError("default_year is required for DateTime without year")
            parsed = parsed.replace(year=context.default_year)
        return parsed
    raise ValueError(f"unsupported DateTime: {value!r}")


def _parse_timezone(value: str) -> timezone:
    if value in ("UTC", "Z", "+00:00", "-00:00"):
        return timezone.utc
    try:
        sign = -1 if value.startswith("-") else 1
        hours, minutes = value.lstrip("+-").split(":")
        offset = sign * timedelta(hours=int(hours), minutes=int(minutes))
    except (ValueError, TypeError) as error:
        raise ValueError(f"invalid source_timezone: {value!r}") from error
    return timezone(offset)
