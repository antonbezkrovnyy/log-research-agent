import re
from pathlib import Path

from log_research.domain import EventCategoryPath, TaxonomyField


class MarkdownTaxonomyRegistry:
    version = "mp-siem@8.0-26.1"

    def __init__(self, path: str | Path) -> None:
        text = Path(path).read_text(encoding="utf-8")
        self._fields = _parse_schema(text)
        values = _parse_enum_values(text)
        for key, descriptions in values.items():
            field = self._fields.get(key)
            if field is None:
                continue
            self._fields[key] = TaxonomyField(
                key=field.key,
                description=field.description,
                status=field.status,
                decision=field.decision,
                data_type=field.data_type,
                required=field.required,
                allowed_values=tuple(descriptions),
                automatic=field.automatic,
                allowed_value_descriptions=descriptions,
            )

    def get(self, key: str) -> TaxonomyField | None:
        return self._fields.get(key)

    def search(self, query: str) -> tuple[TaxonomyField, ...]:
        terms = query.casefold().split()
        scored = []
        for key, field in self._fields.items():
            searchable = " ".join(
                (
                    field.key,
                    field.description,
                    " ".join(field.allowed_values),
                    " ".join(field.allowed_value_descriptions.values()),
                )
            ).casefold()
            score = sum(searchable.count(term) for term in terms)
            if not terms or score:
                scored.append((score, key, field))
        scored.sort(key=lambda item: (-item[0], item[1]))
        return tuple(field for _, _, field in scored)


class MarkdownEventCategoryRegistry:
    def __init__(self, path: str | Path) -> None:
        self._paths = _parse_category_paths(Path(path).read_text(encoding="utf-8"))

    def search(self, query: str) -> tuple[EventCategoryPath, ...]:
        if not query:
            return self._paths
        terms = query.casefold().split()
        return tuple(
            path for path in self._paths
            if all(
                term in " ".join(
                    part for part in (path.generic, path.high, path.low) if part
                ).casefold()
                for term in terms
            )
        )

    def validate(self, path: EventCategoryPath) -> bool:
        return any(
            candidate.generic == path.generic
            and candidate.high == path.high
            and candidate.low == path.low
            for candidate in self._paths
        )


def _parse_schema(text: str) -> dict[str, TaxonomyField]:
    section = text.split("## 4. Схема полей событий", 1)[1].split(
        "## 5. Значения полей", 1
    )[0]
    fields = {}
    for line in section.splitlines():
        cells = _table_cells(line)
        if len(cells) != 4:
            continue
        keys = _code_values(cells[0])
        if not keys or cells[1] == "Обязательное":
            continue
        for key in _expand_field_keys(keys, cells[0]):
            requirement = cells[1]
            description = cells[3]
            automatic = requirement == "Авто" or description.startswith(
                ("Заполняется автоматически", "Заполняется на основании")
            )
            required = requirement in (
                "Да",
                "Нормализация",
                "Нормализация / авто при корреляции",
            )
            fields[key] = TaxonomyField(
                key=key,
                description=description,
                status="есть",
                decision="",
                data_type=cells[2].strip("`"),
                required=required,
                automatic=automatic,
            )
    return fields


def _parse_enum_values(text: str) -> dict[str, dict[str, str]]:
    section = text.split("## 5. Значения полей", 1)[1]
    result: dict[str, dict[str, str]] = {}
    current = None
    for line in section.splitlines():
        if line.startswith("#"):
            heading = _code_values(line)
            current = heading[0] if heading else None
            if current is not None:
                result.setdefault(current, {})
            continue
        if current is None:
            continue
        cells = _table_cells(line)
        if len(cells) != 2:
            continue
        values = _code_values(cells[0])
        if len(values) == 1:
            result[current][values[0]] = cells[1]
    return result


def _parse_category_paths(text: str) -> tuple[EventCategoryPath, ...]:
    paths = []
    generic = None
    high = None
    for line in text.splitlines():
        match = re.match(r"^(\s*)- `([^`]+)`\s*$", line)
        if match is None:
            continue
        level = len(match.group(1)) // 2
        value = match.group(2)
        if level == 0:
            generic = value
            high = None
        elif level == 1 and generic is not None:
            high = value
            paths.append(EventCategoryPath(generic, high))
        elif level == 2 and generic is not None and high is not None:
            paths.append(EventCategoryPath(generic, high, value))
    return tuple(paths)


def _table_cells(line: str) -> list[str]:
    if not line.startswith("|") or not line.endswith("|"):
        return []
    return [cell.strip() for cell in line[1:-1].split("|")]


def _code_values(value: str) -> list[str]:
    return re.findall(r"`([^`]+)`", value)


def _expand_field_keys(keys: list[str], cell: str) -> list[str]:
    if len(keys) == 2 and "…" in cell:
        first = re.fullmatch(r"([a-zA-Z]+)(\d+)", keys[0])
        last = re.fullmatch(r"([a-zA-Z]+)(\d+)", keys[1])
        if first and last and first.group(1) == last.group(1):
            return [
                f"{first.group(1)}{number}"
                for number in range(int(first.group(2)), int(last.group(2)) + 1)
            ]
    return keys
