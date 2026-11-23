import json
from collections.abc import Iterable
from pathlib import Path

from log_research.domain import ParserRecord

from .json_files import replace_with_retry


class InMemoryParserRegistry:
    def __init__(self, records: Iterable[ParserRecord] = ()) -> None:
        self._records = {record.parser_id: record for record in records}

    def get(self, parser_id: str) -> ParserRecord | None:
        return self._records.get(parser_id)

    def register(self, record: ParserRecord) -> ParserRecord:
        return self.register_many([record])[0]

    def register_many(self, records: Iterable[ParserRecord]) -> tuple[ParserRecord, ...]:
        return tuple(self._merge(record) for record in records)

    def _merge(self, record: ParserRecord) -> ParserRecord:
        existing = self.get(record.parser_id)
        if existing is None:
            self._records[record.parser_id] = record
            return record

        evidence = list(existing.evidence)
        known = {item.observation_id for item in evidence}
        evidence.extend(
            item for item in record.evidence if item.observation_id not in known
        )
        merged = ParserRecord(
            parser_id=existing.parser_id,
            version=existing.version,
            spec=existing.spec,
            parser_description=existing.parser_description,
            interpretation=existing.interpretation,
            evidence=tuple(evidence),
            semantic_profile=existing.semantic_profile or record.semantic_profile,
            skeleton_digest=existing.skeleton_digest or record.skeleton_digest,
            based_on=existing.based_on,
            family_id=existing.family_id,
            revision=existing.revision,
            status=existing.status,
        )
        self._records[merged.parser_id] = merged
        return merged

    def search(self, query: str) -> tuple[ParserRecord, ...]:
        terms = query.casefold().split()
        scored = []
        for record in self._records.values():
            searchable = " ".join(
                (
                    record.parser_id,
                    record.parser_description,
                    record.interpretation,
                    record.spec.kind,
                    record.spec.pattern or "",
                )
            ).casefold()
            score = sum(searchable.count(term) for term in terms)
            if not terms or score:
                scored.append((score, record.parser_id, record))
        scored.sort(key=lambda item: (-item[0], item[1]))
        return tuple(record for _, _, record in scored)


class FileParserRegistry:
    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)
        records = []
        if self._path.exists():
            stored = json.loads(self._path.read_text(encoding="utf-8"))
            records = [ParserRecord.from_dict(item) for item in stored["parsers"]]
        self._memory = InMemoryParserRegistry(records)

    def get(self, parser_id: str) -> ParserRecord | None:
        return self._memory.get(parser_id)

    def register(self, record: ParserRecord) -> ParserRecord:
        return self.register_many([record])[0]

    def register_many(self, records: Iterable[ParserRecord]) -> tuple[ParserRecord, ...]:
        changed = False
        results = []
        for record in records:
            existing = self.get(record.parser_id)
            result = self._memory.register(record)
            results.append(result)
            if existing is None or result != existing:
                changed = True
        if changed:
            self._save()
        return tuple(results)

    def search(self, query: str) -> tuple[ParserRecord, ...]:
        return self._memory.search(query)

    def _save(self) -> None:
        records = [record.to_dict() for record in self._memory.search("")]
        records.sort(key=lambda item: item["parser_id"])
        content = json.dumps(
            {"schema_version": 1, "parsers": records},
            ensure_ascii=False,
            indent=2,
        ) + "\n"
        self._path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._path.with_suffix(self._path.suffix + ".tmp")
        temporary.write_text(content, encoding="utf-8")
        replace_with_retry(temporary, self._path)
