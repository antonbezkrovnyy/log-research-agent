from typing import Protocol

from log_research.domain import Observation, ParserExecution, ParserProposal, ParserSpec


class ParserExecutor(Protocol):
    def execute(self, raw: bytes, parser: ParserSpec) -> ParserExecution:
        ...


RegexExecutor = ParserExecutor


class ParserProposer(Protocol):
    def propose(self, observation: Observation) -> ParserProposal:
        ...
