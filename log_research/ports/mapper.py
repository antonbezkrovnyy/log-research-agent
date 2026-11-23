from typing import Protocol

from log_research.domain import MappingProposal, ParserRecord


class Mapper(Protocol):
    def propose(
        self,
        record: ParserRecord,
        *,
        feedback: str | None = None,
    ) -> MappingProposal:
        ...
