from typing import Protocol

from log_research.domain import TaxonomyField


class TaxonomyRegistry(Protocol):
    def get(self, key: str) -> TaxonomyField | None:
        ...

    def search(self, query: str) -> tuple[TaxonomyField, ...]:
        ...
