from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ObservableNode:
    kind: str
    start_byte: int
    end_byte: int
    lexeme: str
    children: tuple["ObservableNode", ...] = ()


@dataclass(frozen=True, slots=True)
class Observation:
    raw: str
    gold: tuple[ObservableNode, ...]


@dataclass(frozen=True, slots=True)
class ParseResult:
    status: str
    nodes: tuple[ObservableNode, ...] = ()
    reason_code: str | None = None
