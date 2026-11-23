from typing import Any, Protocol

from log_research.domain import MappingContext, TransformDefinition


class TransformRegistry(Protocol):
    def list(self) -> tuple[TransformDefinition, ...]:
        ...

    def apply(self, name: str, value: Any, context: MappingContext) -> Any:
        ...
