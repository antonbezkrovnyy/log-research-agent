from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class StructuralSkeleton:
    digest: str
    format_chain: str
    skeleton: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
