from log_research.domain import Observation, ParserExecution, ParserSpec
from log_research.ports import ParserExecutor


class ExecuteParser:
    def __init__(self, executor: ParserExecutor) -> None:
        self._executor = executor

    def execute(self, observation: Observation, parser: ParserSpec) -> ParserExecution:
        if observation.raw.text is None:
            raise ValueError("cannot execute parser against NULL RAW")

        return self._executor.execute(
            observation.raw.text.encode("utf-8"),
            parser,
        )
