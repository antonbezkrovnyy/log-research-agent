from typing import Protocol

from log_research.domain import TaxonomyField


class SemanticTaxonomySearch(Protocol):
    def search(self, query: str, *, limit: int = 8) -> tuple[TaxonomyField, ...]:
        ...
