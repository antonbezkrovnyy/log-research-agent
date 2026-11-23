from typing import Protocol

from log_research.domain import EventCategoryPath


class EventCategoryRegistry(Protocol):
    def search(self, query: str) -> tuple[EventCategoryPath, ...]:
        ...

    def validate(self, path: EventCategoryPath) -> bool:
        ...
