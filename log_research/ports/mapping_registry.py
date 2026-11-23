from typing import Protocol

from log_research.domain import MappingRecord


class MappingRegistry(Protocol):
    def get(self, mapping_id: str) -> MappingRecord | None:
        ...

    def get_by_parser(self, parser_id: str) -> MappingRecord | None:
        ...

    def register(self, record: MappingRecord) -> MappingRecord:
        ...

    def search(self, query: str) -> tuple[MappingRecord, ...]:
        ...
