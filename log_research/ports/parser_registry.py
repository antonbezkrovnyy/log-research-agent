from collections.abc import Iterable
from typing import Protocol

from log_research.domain import ParserRecord


class ParserRegistry(Protocol):
    def get(self, parser_id: str) -> ParserRecord | None:
        ...

    def register(self, record: ParserRecord) -> ParserRecord:
        ...

    def register_many(self, records: Iterable[ParserRecord]) -> tuple[ParserRecord, ...]:
        ...

    def search(self, query: str) -> tuple[ParserRecord, ...]:
        ...
