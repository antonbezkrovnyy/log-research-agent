from typing import Protocol


class GrokCompiler(Protocol):
    def compile(self, pattern: str) -> str:
        ...
