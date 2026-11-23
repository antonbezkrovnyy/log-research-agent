import json
from dataclasses import replace
from pathlib import Path

from log_research.domain import MappingRecord

from .json_files import replace_with_retry


class FileMappingRegistry:
    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)
        self._records: dict[str, MappingRecord] = {}
        if self._path.exists():
            stored = json.loads(self._path.read_text(encoding="utf-8"))
            for item in stored["mappings"]:
                record = MappingRecord.from_dict(item)
                self._records[record.mapping_id] = record

    def get(self, mapping_id: str) -> MappingRecord | None:
        return self._records.get(mapping_id)

    def get_by_parser(self, parser_id: str) -> MappingRecord | None:
        records = [
            record for record in self._records.values() if record.parser_id == parser_id
        ]
        if not records:
            return None
        return max(records, key=lambda record: record.revision)

    def register(self, record: MappingRecord) -> MappingRecord:
        existing = self.get_by_parser(record.parser_id)
        if existing is not None and existing.mapping_id != record.mapping_id:
            record = replace(record, revision=existing.revision + 1)
        self._records[record.mapping_id] = record
        self._save()
        return record

    def search(self, query: str) -> tuple[MappingRecord, ...]:
        terms = query.casefold().split()
        scored = []
        for record in self._records.values():
            searchable = f"{record.parser_id} {record.interpretation} {record.dictionary}".casefold()
            score = sum(searchable.count(term) for term in terms)
            if not terms or score:
                scored.append((score, record.mapping_id, record))
        scored.sort(key=lambda item: (-item[0], item[1]))
        return tuple(record for _, _, record in scored)

    def _save(self) -> None:
        records = sorted(
            (record.to_dict() for record in self._records.values()),
            key=lambda item: item["mapping_id"],
        )
        content = json.dumps(
            {"schema_version": 1, "mappings": records},
            ensure_ascii=False,
            indent=2,
        ) + "\n"
        self._path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._path.with_suffix(self._path.suffix + ".tmp")
        temporary.write_text(content, encoding="utf-8")
        replace_with_retry(temporary, self._path)
