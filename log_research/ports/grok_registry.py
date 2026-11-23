from typing import Protocol

from log_research.domain import GrokPattern


class GrokRegistry(Protocol):
    def get(self, name: str) -> GrokPattern | None:
        ...

    def register(self, pattern: GrokPattern) -> GrokPattern:
        ...

    def search(self, query: str) -> tuple[GrokPattern, ...]:
        ...
