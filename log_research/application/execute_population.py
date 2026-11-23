from log_research.domain import (
    FateCounts,
    Observation,
    ParserSpec,
    PopulationExecution,
    RecordDisposition,
)

from .execute_parser import ExecuteParser
from .extraction_quality import assess_extraction


class ExecuteParserOnPopulation:
    def __init__(self, execute_parser: ExecuteParser) -> None:
        self._execute_parser = execute_parser

    def execute(
        self,
        observations: tuple[Observation, ...],
        parser: ParserSpec,
        *,
        parser_id: str | None = None,
    ) -> PopulationExecution:
        dispositions = []
        for observation in observations:
            execution = self._execute_parser.execute(observation, parser)
            quality = assess_extraction(observation, parser, execution)
            if execution.outcome == "timeout":
                fate = "error"
                reason = "parser_timeout"
            elif quality.complete and _has_structural_granularity(execution):
                fate = "covered"
                reason = "validated_parse"
            elif quality.issues:
                fate = "unknown"
                reason = quality.issues[0].code
            else:
                fate = "unknown"
                reason = "insufficient_granularity"
            dispositions.append(
                RecordDisposition(
                    observation=observation,
                    fate=fate,
                    reason_code=reason,
                    execution=execution,
                    parser_id=parser_id if fate == "covered" else None,
                )
            )

        counts = FateCounts(
            covered=sum(item.fate == "covered" for item in dispositions),
            unknown=sum(item.fate == "unknown" for item in dispositions),
            ambiguous=sum(item.fate == "ambiguous" for item in dispositions),
            error=sum(item.fate == "error" for item in dispositions),
        )
        return PopulationExecution(
            parser=parser,
            dispositions=tuple(dispositions),
            fate_counts=counts,
        )


def _has_structural_granularity(execution) -> bool:
    return len({value.field_key for value in execution.values}) >= 2
