import regex

from log_research.domain import GrokPattern
from log_research.ports import GrokCompiler, GrokRegistry


class RegisterGrokPattern:
    def __init__(self, registry: GrokRegistry, compiler: GrokCompiler) -> None:
        self._registry = registry
        self._compiler = compiler

    def execute(self, pattern: GrokPattern) -> GrokPattern:
        expanded = self._compiler.compile(pattern.pattern)
        expression = regex.compile(expanded.encode("utf-8"))

        for example in pattern.examples:
            if expression.fullmatch(example.encode("utf-8"), timeout=1.0) is None:
                raise ValueError(
                    f"Grok pattern {pattern.name} does not match example {example!r}"
                )
        for example in pattern.non_examples:
            if expression.fullmatch(example.encode("utf-8"), timeout=1.0) is not None:
                raise ValueError(
                    f"Grok pattern {pattern.name} unexpectedly matches negative example {example!r}"
                )

        return self._registry.register(pattern)
