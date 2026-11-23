from dataclasses import dataclass

from .model import ParseResult
from .spec import (
    Capture,
    CharClass,
    Choice,
    GrammarSpec,
    Group,
    Literal,
    OptionalExpr,
    Parser,
    Quoted,
    Repeat,
    Seq,
)


@dataclass(frozen=True, slots=True)
class _Token:
    kind: str
    text: str
    quote: str = ""
    escape: str = "\\"
    escapable: str = ""
    allow_empty: bool = False


class InductionError(Exception):
    pass


class LearnedParser:
    def __init__(self, spec: GrammarSpec):
        self.spec = spec
        self.parser = Parser(spec)

    def parse(self, raw: str) -> ParseResult:
        return self.parser.parse(raw)


def induce(raw_observations: tuple[str, ...]) -> LearnedParser:
    if not raw_observations:
        raise InductionError("empty induction set")
    tokenized = [_tokenize(raw) for raw in raw_observations]
    structural = _structural_tokens(tokenized)
    reference_index = max(range(len(tokenized)), key=lambda index: len(tokenized[index]))
    reference = tokenized[reference_index]
    ordered = [reference_index] + [
        index for index in range(len(tokenized)) if index != reference_index
    ]
    columns = [[token] for token in reference]
    for observation_index in ordered[1:]:
        alignment = _align(reference, tokenized[observation_index], structural)
        previous_count = len(columns[0]) if columns else 1
        next_columns = []
        reference_position = 0
        for reference_token, observed_token in alignment:
            if reference_token is None:
                next_columns.append(
                    [None] * previous_count + [observed_token]
                )
            else:
                next_columns.append(
                    columns[reference_position] + [observed_token]
                )
                reference_position += 1
        columns = next_columns

    nodes = [_column_to_expr(column, index) for index, column in enumerate(columns)]
    nodes = _group_optional_columns(columns, nodes)
    nodes = _merge_literals(nodes)
    nodes = _infer_repetitions(nodes)
    nodes = _infer_delimited_groups(nodes)
    spec = GrammarSpec(Seq(tuple(nodes)))
    learned = LearnedParser(spec)
    failures = [raw for raw in raw_observations if learned.parse(raw).status != "matched"]
    if failures:
        raise InductionError(
            f"candidate failed on {len(failures)}/{len(raw_observations)} induction observations"
        )
    return learned


def _tokenize(raw: str) -> list[_Token]:
    tokens = []
    pos = 0
    while pos < len(raw):
        char = raw[pos]
        if char in {'"', "'"}:
            quoted = _read_quoted(raw, pos)
            if quoted is not None:
                tokens.append(quoted)
                pos += len(quoted.text)
                continue
        if char.isspace():
            end = pos + 1
            while end < len(raw) and raw[end].isspace():
                end += 1
            tokens.append(_Token("whitespace", raw[pos:end]))
            pos = end
            continue
        if char.isdigit():
            end = pos + 1
            while end < len(raw) and raw[end].isdigit():
                end += 1
            tokens.append(_Token("digit", raw[pos:end]))
            pos = end
            continue
        if char.isalpha():
            end = pos + 1
            while end < len(raw) and raw[end].isalpha():
                end += 1
            tokens.append(_Token("alpha", raw[pos:end]))
            pos = end
            continue
        if char.isalnum():
            end = pos + 1
            while end < len(raw) and raw[end].isalnum():
                end += 1
            tokens.append(_Token("alnum", raw[pos:end]))
            pos = end
            continue
        tokens.append(_Token("punct", char))
        pos += 1
    return tokens


def _read_quoted(raw: str, start: int) -> _Token | None:
    quote = raw[start]
    escape = "\\"
    pos = start + 1
    escapable = []
    while pos < len(raw):
        if raw[pos] == escape:
            if pos + 1 >= len(raw):
                return None
            escapable.append(raw[pos + 1])
            pos += 2
            continue
        if raw[pos] == quote:
            text = raw[start : pos + 1]
            return _Token(
                "quoted",
                text,
                quote=quote,
                escape=escape,
                escapable="".join(sorted(set(escapable))),
                allow_empty=pos == start + 1,
            )
        pos += 1
    return None


def _structural_tokens(tokenized: list[list[_Token]]) -> set[tuple[str, str]]:
    counts = {}
    for tokens in tokenized:
        for key in {(token.kind, token.text) for token in tokens}:
            counts[key] = counts.get(key, 0) + 1
    threshold = max(3, len(tokenized) // 10)
    return {key for key, count in counts.items() if count >= threshold}


def _align(
    reference: list[_Token],
    observed: list[_Token],
    structural: set[tuple[str, str]],
):
    n = len(reference)
    m = len(observed)
    gap = -2
    scores = [[0] * (m + 1) for _ in range(n + 1)]
    moves = [[""] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        scores[i][0] = i * gap
        moves[i][0] = "up"
    for j in range(1, m + 1):
        scores[0][j] = j * gap
        moves[0][j] = "left"
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            candidates = (
                (
                    scores[i - 1][j - 1]
                    + _token_score(reference[i - 1], observed[j - 1], structural),
                    "diag",
                ),
                (scores[i - 1][j] + gap, "up"),
                (scores[i][j - 1] + gap, "left"),
            )
            scores[i][j], moves[i][j] = max(candidates, key=lambda item: item[0])
    alignment = []
    i, j = n, m
    while i or j:
        move = moves[i][j]
        if move == "diag":
            alignment.append((reference[i - 1], observed[j - 1]))
            i -= 1
            j -= 1
        elif move == "up":
            alignment.append((reference[i - 1], None))
            i -= 1
        else:
            alignment.append((None, observed[j - 1]))
            j -= 1
    alignment.reverse()
    return alignment


def _token_score(
    left: _Token,
    right: _Token,
    structural: set[tuple[str, str]],
) -> int:
    if left.text == right.text and left.kind == right.kind:
        return 5
    if left.kind == right.kind:
        if (left.kind, left.text) in structural or (
            right.kind,
            right.text,
        ) in structural:
            return -4
        return 2
    if _is_value(left) and _is_value(right):
        return 1
    return -4


def _is_value(token: _Token) -> bool:
    return token.kind in {"digit", "alpha", "alnum", "quoted"}


def _column_to_expr(column: list[_Token | None], index: int):
    tokens = [token for token in column if token is not None]
    optional = len(tokens) != len(column)
    texts = {token.text for token in tokens}
    kinds = {token.kind for token in tokens}
    if len(texts) == 1:
        text = tokens[0].text
        if tokens[0].kind == "quoted":
            expr = Capture(f"value_{index}", _quoted_expr(tokens))
        else:
            expr = Literal(text)
    elif len(kinds) == 1 and _is_value(tokens[0]):
        expr = Capture(f"value_{index}", _value_expr(tokens))
    elif all(_is_value(token) for token in tokens):
        expr = Capture(f"value_{index}", CharClass("alnum"))
    else:
        expr = Choice(
            tuple(Literal(text) for text in sorted(texts))
        )
    return OptionalExpr(expr) if optional else expr


def _value_expr(tokens: list[_Token]):
    kind = tokens[0].kind
    if kind == "quoted":
        return _quoted_expr(tokens)
    if kind == "digit":
        return CharClass("digit")
    if kind == "alpha":
        return CharClass("alpha")
    return CharClass("alnum")


def _quoted_expr(tokens: list[_Token]) -> Quoted:
    quotes = {token.quote for token in tokens}
    escapes = {token.escape for token in tokens}
    if len(quotes) != 1 or len(escapes) != 1:
        raise InductionError("inconsistent quoting conventions")
    escapable = "".join(
        sorted(set().union(*(set(token.escapable) for token in tokens)))
    )
    escapable = "".join(sorted(set(escapable + tokens[0].quote + tokens[0].escape)))
    return Quoted(
        quote=tokens[0].quote,
        escape=tokens[0].escape,
        escapable=escapable,
        allow_empty=any(token.allow_empty for token in tokens),
    )


def _group_optional_columns(columns: list[list[_Token | None]], nodes: list) -> list:
    grouped = []
    index = 0
    while index < len(nodes):
        node = nodes[index]
        if not isinstance(node, OptionalExpr):
            grouped.append(node)
            index += 1
            continue
        mask = tuple(token is not None for token in columns[index])
        items = [node.item]
        next_index = index + 1
        while next_index < len(nodes):
            next_node = nodes[next_index]
            next_mask = tuple(
                token is not None for token in columns[next_index]
            )
            if not isinstance(next_node, OptionalExpr) or next_mask != mask:
                break
            items.append(next_node.item)
            next_index += 1
        item = items[0] if len(items) == 1 else Seq(tuple(items))
        grouped.append(OptionalExpr(item))
        index = next_index
    return grouped


def _merge_literals(nodes: list) -> list:
    merged = []
    for node in nodes:
        if (
            merged
            and isinstance(node, Literal)
            and isinstance(merged[-1], Literal)
            and not _contains_delimiter(node.text + merged[-1].text)
        ):
            merged[-1] = Literal(merged[-1].text + node.text)
        else:
            merged.append(node)
    return merged


def _contains_delimiter(text: str) -> bool:
    return any(char in text for char in "[]{}()\"'")


def _infer_repetitions(nodes: list) -> list:
    best = None
    for start in range(len(nodes)):
        for width in range(1, min(8, len(nodes) - start) + 1):
            first = nodes[start : start + width]
            if not all(isinstance(node, OptionalExpr) for node in first):
                continue
            signature = [_node_key(node.item) for node in first]
            count = 1
            while nodes[
                start + count * width : start + (count + 1) * width
            ]:
                block = nodes[
                    start + count * width : start + (count + 1) * width
                ]
                if len(block) != width or not all(
                    isinstance(node, OptionalExpr) for node in block
                ):
                    break
                if [_node_key(node.item) for node in block] != signature:
                    break
                count += 1
            if count < 2:
                continue
            covered = count * width
            if best is None or covered > best[2]:
                best = (start, width, covered)
    if best is None:
        return [_infer_nested_repetitions(node) for node in nodes]
    start, width, covered = best
    base = tuple(node.item for node in nodes[start : start + width])
    item = base[0] if len(base) == 1 else Seq(base)
    replacement = Repeat(item, min_count=0)
    return _infer_repetitions(
        nodes[:start] + [replacement] + nodes[start + covered :]
    )


def _infer_nested_repetitions(node):
    if isinstance(node, Group) and isinstance(node.item, Seq):
        return Group(
            node.name,
            Seq(tuple(_infer_repetitions(list(node.item.items)))),
        )
    if isinstance(node, OptionalExpr) and isinstance(node.item, Seq):
        return OptionalExpr(
            Seq(tuple(_infer_repetitions(list(node.item.items))))
        )
    if isinstance(node, Repeat) and isinstance(node.item, Seq):
        return Repeat(
            Seq(tuple(_infer_repetitions(list(node.item.items)))),
            node.min_count,
            node.max_count,
        )
    if isinstance(node, Choice):
        return Choice(
            tuple(
                Seq(tuple(_infer_repetitions(list(item.items))))
                if isinstance(item, Seq)
                else item
                for item in node.items
            )
        )
    return node


def _node_key(node):
    if isinstance(node, Literal):
        return ("literal", node.text)
    if isinstance(node, Capture):
        return ("capture", _node_key(node.item))
    if isinstance(node, CharClass):
        return ("class", node.kind)
    if isinstance(node, Quoted):
        return ("quoted", node.quote, node.escape, node.escapable)
    if isinstance(node, Seq):
        return ("seq", tuple(_node_key(item) for item in node.items))
    if isinstance(node, Choice):
        return ("choice", tuple(_node_key(item) for item in node.items))
    if isinstance(node, OptionalExpr):
        return ("optional", _node_key(node.item))
    if isinstance(node, Repeat):
        return ("repeat", _node_key(node.item))
    if isinstance(node, Group):
        return ("group", _node_key(node.item))
    return (type(node).__name__, repr(node))


def _infer_delimited_groups(nodes: list) -> list:
    pairs = {"]": "[", "}": "{", ")": "("}
    for index in range(len(nodes)):
        node = nodes[index]
        if not isinstance(node, Literal) or node.text not in pairs:
            continue
        opening = pairs[node.text]
        for start in range(index - 1, -1, -1):
            if isinstance(nodes[start], Literal) and nodes[start].text == opening:
                region = Seq(tuple(nodes[start : index + 1]))
                return _infer_delimited_groups(
                    nodes[:start] + [Group("region", region)] + nodes[index + 1 :]
                )
    return nodes
