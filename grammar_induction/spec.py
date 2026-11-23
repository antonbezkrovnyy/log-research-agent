from dataclasses import dataclass
from typing import Protocol

from .model import ObservableNode, ParseResult


class Expr(Protocol):
    pass


@dataclass(frozen=True, slots=True)
class Literal:
    text: str


@dataclass(frozen=True, slots=True)
class CharClass:
    kind: str
    min_length: int = 1
    max_length: int | None = None


@dataclass(frozen=True, slots=True)
class Quoted:
    quote: str
    escape: str
    escapable: str
    allow_empty: bool = False


@dataclass(frozen=True, slots=True)
class Seq:
    items: tuple[Expr, ...]


@dataclass(frozen=True, slots=True)
class Choice:
    items: tuple[Expr, ...]


@dataclass(frozen=True, slots=True)
class OptionalExpr:
    item: Expr


@dataclass(frozen=True, slots=True)
class Repeat:
    item: Expr
    min_count: int = 0
    max_count: int | None = None


@dataclass(frozen=True, slots=True)
class Capture:
    name: str
    item: Expr


@dataclass(frozen=True, slots=True)
class Group:
    name: str
    item: Expr


@dataclass(frozen=True, slots=True)
class GrammarSpec:
    root: Expr


@dataclass(frozen=True, slots=True)
class _State:
    pos: int
    nodes: tuple[ObservableNode, ...] = ()
    capture_span: tuple[int, int] | None = None


class Parser:
    def __init__(self, spec: GrammarSpec, max_states: int = 5000):
        self.spec = spec
        self.max_states = max_states

    def parse(self, raw: str) -> ParseResult:
        if not raw.isascii():
            return ParseResult("error", reason_code="non_ascii_benchmark_input")
        try:
            states = self._eval(self.spec.root, raw, _State(0))
        except _ResourceLimit:
            return ParseResult("error", reason_code="parse_state_limit")
        complete = [state for state in states if state.pos == len(raw)]
        if not complete:
            return ParseResult("no_match")
        distinct = {state.nodes for state in complete}
        if len(distinct) > 1:
            return ParseResult("ambiguous", reason_code="multiple_observable_trees")
        return ParseResult("matched", complete[0].nodes)

    def _eval(self, expr: Expr, raw: str, state: _State) -> tuple[_State, ...]:
        if isinstance(expr, Literal):
            if raw.startswith(expr.text, state.pos):
                return (_State(state.pos + len(expr.text), state.nodes),)
            return ()

        if isinstance(expr, CharClass):
            maximum = expr.max_length
            if maximum is None:
                maximum = len(raw) - state.pos
            results = []
            pos = state.pos
            while pos < len(raw) and pos - state.pos < maximum:
                if not self._matches_class(expr.kind, raw[pos]):
                    break
                pos += 1
                if pos - state.pos >= expr.min_length:
                    results.append(_State(pos, state.nodes))
            return tuple(results)

        if isinstance(expr, Quoted):
            if not raw.startswith(expr.quote, state.pos):
                return ()
            pos = state.pos + len(expr.quote)
            content_start = pos
            while pos < len(raw):
                if raw.startswith(expr.escape, pos):
                    next_pos = pos + len(expr.escape)
                    if next_pos >= len(raw) or raw[next_pos] not in expr.escapable:
                        return ()
                    pos = next_pos + 1
                    continue
                if raw.startswith(expr.quote, pos):
                    if not expr.allow_empty and pos == content_start:
                        return ()
                    end = pos + len(expr.quote)
                    return (
                        _State(
                            end,
                            state.nodes,
                            capture_span=(content_start, pos),
                        ),
                    )
                pos += 1
            return ()

        if isinstance(expr, Seq):
            states = (state,)
            for item in expr.items:
                states = tuple(
                    next_state
                    for current in states
                    for next_state in self._eval(item, raw, current)
                )
                states = self._deduplicate(states)
                if not states:
                    return ()
            return states

        if isinstance(expr, Choice):
            return self._deduplicate(
                tuple(
                    result
                    for item in expr.items
                    for result in self._eval(item, raw, state)
                )
            )

        if isinstance(expr, OptionalExpr):
            return self._deduplicate((state, *self._eval(expr.item, raw, state)))

        if isinstance(expr, Repeat):
            maximum = expr.max_count
            if maximum is None:
                maximum = len(raw) + 1
            accepted = []
            frontier = (state,)
            count = 0
            while frontier and count <= maximum:
                if count >= expr.min_count:
                    accepted.extend(frontier)
                next_frontier = tuple(
                    next_state
                    for current in frontier
                    for next_state in self._eval(expr.item, raw, current)
                    if next_state.pos > current.pos
                )
                next_frontier = self._deduplicate(next_frontier)
                if not next_frontier:
                    break
                frontier = next_frontier
                count += 1
            return self._deduplicate(tuple(accepted))

        if isinstance(expr, Capture):
            results = []
            for result in self._eval(expr.item, raw, _State(state.pos)):
                start, end = result.capture_span or (state.pos, result.pos)
                node = ObservableNode(
                    kind="capture",
                    start_byte=start,
                    end_byte=end,
                    lexeme=raw[start:end],
                    children=result.nodes,
                )
                results.append(_State(result.pos, state.nodes + (node,)))
            return tuple(results)

        if isinstance(expr, Group):
            results = []
            for result in self._eval(expr.item, raw, _State(state.pos)):
                node = ObservableNode(
                    kind="group",
                    start_byte=state.pos,
                    end_byte=result.pos,
                    lexeme=raw[state.pos : result.pos],
                    children=result.nodes,
                )
                results.append(_State(result.pos, state.nodes + (node,)))
            return tuple(results)

        raise TypeError(f"unsupported expression: {type(expr).__name__}")

    def _deduplicate(self, states: tuple[_State, ...]) -> tuple[_State, ...]:
        if len(states) > self.max_states:
            raise _ResourceLimit
        return tuple(dict.fromkeys(states))

    @staticmethod
    def _matches_class(kind: str, char: str) -> bool:
        if kind == "digit":
            return char.isdigit()
        if kind == "alpha":
            return char.isalpha()
        if kind == "alnum":
            return char.isalnum()
        if kind == "printable":
            return char.isprintable() and not char.isspace()
        raise ValueError(f"unknown character class: {kind}")


class _ResourceLimit(Exception):
    pass
