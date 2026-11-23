import json
from collections.abc import Iterable
from pathlib import Path
from threading import Lock

from log_research.domain import GrokPattern

from .json_files import replace_with_retry
from .logstash_patterns import load_logstash_legacy_patterns


class InMemoryGrokRegistry:
    def __init__(self, patterns: Iterable[GrokPattern] = ()) -> None:
        self._patterns = {pattern.name: pattern for pattern in patterns}

    @classmethod
    def with_builtins(cls) -> "InMemoryGrokRegistry":
        return cls(builtin_grok_patterns())

    def get(self, name: str) -> GrokPattern | None:
        return self._patterns.get(name)

    def register(self, pattern: GrokPattern) -> GrokPattern:
        existing = self.get(pattern.name)
        if existing is not None:
            if existing != pattern:
                raise ValueError(f"Grok pattern {pattern.name} already exists with different content")
            return existing
        self._patterns[pattern.name] = pattern
        return pattern

    def search(self, query: str) -> tuple[GrokPattern, ...]:
        terms = query.casefold().split()
        scored = []
        for pattern in self._patterns.values():
            searchable = " ".join(
                (
                    pattern.name,
                    pattern.description,
                    pattern.purpose,
                    " ".join(pattern.tags),
                    " ".join(pattern.examples),
                )
            ).casefold()
            score = sum(searchable.count(term) for term in terms)
            if not terms or score:
                scored.append((score, pattern.name, pattern))
        scored.sort(key=lambda item: (-item[0], item[1]))
        return tuple(pattern for _, _, pattern in scored)


class FileGrokRegistry:
    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)
        self._lock = Lock()
        patterns = list(builtin_grok_patterns())
        if self._path.exists():
            stored = json.loads(self._path.read_text(encoding="utf-8"))
            patterns.extend(GrokPattern.from_dict(item) for item in stored["patterns"])
        self._memory = InMemoryGrokRegistry(patterns)

    def get(self, name: str) -> GrokPattern | None:
        return self._memory.get(name)

    def register(self, pattern: GrokPattern) -> GrokPattern:
        with self._lock:
            existing = self.get(pattern.name)
            result = self._memory.register(pattern)
            if existing is None:
                self._save()
            return result

    def search(self, query: str) -> tuple[GrokPattern, ...]:
        return self._memory.search(query)

    def _save(self) -> None:
        custom = [
            pattern.to_dict()
            for pattern in self._memory.search("")
            if pattern.source == "agent"
        ]
        custom.sort(key=lambda item: item["name"])
        content = json.dumps(
            {"schema_version": 1, "patterns": custom},
            ensure_ascii=False,
            indent=2,
        ) + "\n"
        self._path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._path.with_suffix(self._path.suffix + ".tmp")
        temporary.write_text(content, encoding="utf-8")
        replace_with_retry(temporary, self._path)


def core_grok_patterns() -> tuple[GrokPattern, ...]:
    definitions = (
        (
            "POSINT",
            r"\d+",
            "Последовательность десятичных цифр без знака для счётчиков, портов и целых идентификаторов.",
            "Извлекать неотрицательные целые лексемы без преобразования типа.",
            ("integer", "digits", "number"),
            ("22", "14015"),
            ("-22", "12.5"),
        ),
        (
            "INT",
            r"[+-]?\d+",
            "Целое десятичное число с необязательным знаком плюс или минус в исходной текстовой форме.",
            "Распознавать знаковые целые значения внутри структурированной записи.",
            ("integer", "signed", "number"),
            ("42", "-17"),
            ("1.5", "abc"),
        ),
        (
            "IPV4",
            r"\d{1,3}(?:\.\d{1,3}){3}",
            "Четыре десятичных компонента, разделённые точками, в форме текстового IPv4-подобного адреса.",
            "Выделять IPv4-подобную лексему; диапазоны октетов требуют отдельной проверки.",
            ("ip", "ipv4", "network", "address"),
            ("10.0.0.1", "191.189.210.52"),
            ("::1", "10.0.0"),
        ),
        (
            "NOTSPACE",
            r"\S+",
            "Непустая последовательность символов без пробельных разделителей до ближайшего whitespace.",
            "Выделять компактный токен, hostname, идентификатор или другое значение без пробелов.",
            ("token", "word", "nonspace"),
            ("host1", "CSM_FW_ACL_"),
            ("two words", ""),
        ),
        (
            "WORD",
            r"[A-Za-z]+",
            "Непустая последовательность ASCII-букв без цифр, знаков подчёркивания и пробелов.",
            "Извлекать простое словесное значение или текстовый маркер без нормализации.",
            ("word", "letters", "text"),
            ("denied", "tcp"),
            ("hit-cnt", "word1"),
        ),
        (
            "SYSLOGTIMESTAMP",
            r"[A-Z][a-z]{2} [ 0-9]\d \d{2}:\d{2}:\d{2}",
            "Традиционный syslog timestamp с английским месяцем, днём и временем без календарного года.",
            "Разбирать временную лексему RFC3164-подобного заголовка без преобразования даты.",
            ("syslog", "timestamp", "rfc3164", "date"),
            ("Aug  1 00:02:47", "Nov 27 18:25:06"),
            ("Feb 12 2023 13:00:30", "2016-11-22"),
        ),
        (
            "GREEDYDATA",
            r"[\s\S]+",
            "Непустой произвольный фрагмент, включая пробелы и переводы строк, до установленной внешней границы.",
            "Обозначать ещё не разобранный payload; не считать эту группу доказательством внутренней структуры.",
            ("payload", "raw", "remainder", "unstructured"),
            ("free text", "CEF:0|a|b"),
            ("",),
        ),
    )
    return tuple(
        GrokPattern(
            name=name,
            pattern=pattern,
            description=description,
            purpose=purpose,
            tags=tags,
            examples=examples,
            non_examples=non_examples,
            source="builtin",
            status="builtin",
        )
        for name, pattern, description, purpose, tags, examples, non_examples in definitions
    )


def builtin_grok_patterns() -> tuple[GrokPattern, ...]:
    merged = {pattern.name: pattern for pattern in core_grok_patterns()}
    for pattern in load_logstash_legacy_patterns():
        merged[pattern.name] = pattern
    return tuple(merged[name] for name in sorted(merged))
