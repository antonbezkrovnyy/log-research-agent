from log_research.domain import Observation, ParserAttempt
from log_research.ports import ParserProposer

from .execute_parser import ExecuteParser
from .register_parser import RegisterParser


class ProposeParser:
    def __init__(
        self,
        proposer: ParserProposer,
        execute_parser: ExecuteParser,
        register_parser: RegisterParser | None = None,
    ) -> None:
        self._proposer = proposer
        self._execute_parser = execute_parser
        self._register_parser = register_parser

    def execute(self, observation: Observation) -> ParserAttempt:
        proposal = self._proposer.propose(observation)
        execution = self._execute_parser.execute(observation, proposal.parser)
        parser_id = None
        family_id = None
        coverage = execution.captured_coverage
        if (
            self._register_parser is not None
            and execution.outcome == "matched"
            and coverage is not None
            and coverage.full_coverage
        ):
            record = self._register_parser.execute(proposal, observation, execution)
            parser_id = record.parser_id
            family_id = record.family_id

        return ParserAttempt(
            observation_id=observation.observation_id,
            parser=proposal.parser,
            execution=execution,
            interpretation=proposal.interpretation,
            parser_description=proposal.parser_description,
            parser_id=parser_id,
            family_id=family_id,
            semantic_profile=proposal.semantic_profile,
        )
