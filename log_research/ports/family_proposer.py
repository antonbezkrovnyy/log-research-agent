from typing import Protocol

from log_research.domain import Observation, ParserProposal


class FamilyParserProposer(Protocol):
    def propose_family(
        self,
        observations: tuple[Observation, ...],
        *,
        feedback: str | None = None,
        force_new_root: bool = False,
    ) -> ParserProposal:
        ...
