from dataclasses import dataclass
import random
import string

from .model import ObservableNode, Observation


@dataclass(frozen=True, slots=True)
class FormatBenchmark:
    name: str
    train: tuple[Observation, ...]
    test: tuple[Observation, ...]
    negatives: tuple[str, ...]
    noise: tuple[str, ...]


class _GoldBuilder:
    def __init__(self):
        self.parts = []
        self.stack = [[]]
        self.group_starts = []

    @property
    def pos(self) -> int:
        return sum(len(part) for part in self.parts)

    def literal(self, text: str) -> None:
        self.parts.append(text)

    def capture(self, text: str) -> None:
        start = self.pos
        self.parts.append(text)
        self.stack[-1].append(
            ObservableNode("capture", start, self.pos, text)
        )

    def quoted_capture(self, value: str, quote: str = '"', escape: str = "\\") -> None:
        escapable = f'{quote}{escape};'
        encoded = "".join(
            escape + char if char in escapable else char
            for char in value
        )
        self.literal(quote)
        self.capture(encoded)
        self.literal(quote)

    def start_group(self) -> None:
        self.group_starts.append(self.pos)
        self.stack.append([])

    def end_group(self) -> None:
        children = tuple(self.stack.pop())
        start = self.group_starts.pop()
        end = self.pos
        raw = "".join(self.parts)[start:end]
        self.stack[-1].append(
            ObservableNode("group", start, end, raw, children)
        )

    def build(self) -> Observation:
        raw = "".join(self.parts)
        assert raw.isascii()
        return Observation(raw, tuple(self.stack[0]))


def make_benchmark(split: str, count: int = 200) -> tuple[FormatBenchmark, ...]:
    if split not in {"dev", "sealed"}:
        raise ValueError("split must be dev or sealed")
    base = 11000 if split == "dev" else 91000
    return tuple(
        _make_format(kind, base + index * 1000, count)
        for index, kind in enumerate(("kv_quoted", "nested", "optional_repeat"))
    )


def _make_format(kind: str, seed: int, count: int) -> FormatBenchmark:
    schema_rng = random.Random(seed)
    schema = {
        "kind": kind,
        "marker": _marker(schema_rng),
        "end": _marker(schema_rng),
        "key_a": _key(schema_rng),
        "key_b": _key(schema_rng),
        "meta": _marker(schema_rng),
    }
    train_rng = random.Random(seed + 1)
    test_rng = random.Random(seed + 2)
    negative_rng = random.Random(seed + 3)
    noise_rng = random.Random(seed + 4)
    train = tuple(_positive(schema, train_rng, False) for _ in range(count))
    test = tuple(_positive(schema, test_rng, True) for _ in range(count))
    negatives = _negatives(test, negative_rng, count)
    noise = tuple(_noise(noise_rng) for _ in range(count))
    return FormatBenchmark(kind, train, test, negatives, noise)


def _positive(schema: dict[str, str], rng: random.Random, test: bool) -> Observation:
    kind = schema["kind"]
    builder = _GoldBuilder()
    if kind == "kv_quoted":
        builder.literal(f'{schema["marker"]}|{schema["key_a"]}=')
        builder.quoted_capture(_free_text(rng, test))
        builder.literal(f';{schema["key_b"]}=')
        builder.quoted_capture(_free_text(rng, test))
        builder.literal(";count=")
        builder.capture(_digits(rng, 2, 6 if not test else 9))
        builder.literal(f'|{schema["end"]}')
        return builder.build()

    if kind == "nested":
        builder.literal(schema["marker"])
        _capture_list(builder, rng, test, "[", "]", ";")
        builder.literal(schema["meta"])
        builder.start_group()
        builder.literal("{")
        _capture_list(builder, rng, test, "[", "]", ";")
        builder.quoted_capture(_free_text(rng, test))
        builder.literal("}")
        builder.end_group()
        builder.literal(schema["end"])
        return builder.build()

    if kind == "optional_repeat":
        builder.literal(f'{schema["marker"]} id=')
        builder.capture(_digits(rng, 3, 6 if not test else 9))
        if rng.random() < 0.65:
            builder.literal(f' [{schema["key_a"]}=')
            builder.capture(_word(rng, test))
            builder.literal("]")
        builder.literal(" tags=")
        builder.capture(_word(rng, test))
        for _ in range(rng.randint(0, 3 if not test else 6)):
            builder.literal(",")
            builder.capture(_word(rng, test))
        if rng.random() < 0.55:
            builder.literal(f' [{schema["key_b"]}=')
            builder.quoted_capture(_free_text(rng, test))
            builder.literal("]")
        builder.literal(f' {schema["end"]}')
        return builder.build()

    raise ValueError(kind)


def _capture_list(
    builder: _GoldBuilder,
    rng: random.Random,
    test: bool,
    open_marker: str,
    close_marker: str,
    separator: str,
) -> None:
    builder.start_group()
    builder.literal(open_marker)
    builder.capture(_word(rng, test))
    for _ in range(rng.randint(0, 3 if not test else 6)):
        builder.literal(separator)
        builder.capture(_word(rng, test))
    builder.literal(close_marker)
    builder.end_group()


def _negatives(
    observations: tuple[Observation, ...],
    rng: random.Random,
    count: int,
) -> tuple[str, ...]:
    negatives = set()
    attempts = 0
    while len(negatives) < count and attempts < count * 20:
        attempts += 1
        raw = rng.choice(observations).raw
        operation = rng.randrange(5)
        if operation == 0:
            candidate = raw[:-1]
        elif operation == 1:
            candidate = "~" + raw[1:]
        elif operation == 2:
            candidate = raw + "!TRAILING"
        elif operation == 3:
            positions = [index for index, char in enumerate(raw) if char in '"]}']
            if not positions:
                continue
            position = rng.choice(positions)
            candidate = raw[:position] + raw[position + 1 :]
        else:
            if "=" not in raw:
                continue
            candidate = raw.replace("=", "~", 1)
        if candidate != raw:
            negatives.add(candidate)
    if len(negatives) != count:
        raise RuntimeError(f"could only generate {len(negatives)} negatives")
    return tuple(sorted(negatives))


def _free_text(rng: random.Random, test: bool) -> str:
    length = rng.randint(3, 12 if not test else 20)
    value = "".join(rng.choice(string.ascii_letters + " ") for _ in range(length)).strip()
    if not value:
        value = "x"
    special = rng.choice([';', '"', "\\"])
    position = rng.randint(0, len(value))
    return value[:position] + special + value[position:]


def _digits(rng: random.Random, minimum: int, maximum: int) -> str:
    length = rng.randint(minimum, maximum)
    return "".join(rng.choice(string.digits) for _ in range(length))


def _word(rng: random.Random, test: bool) -> str:
    length = rng.randint(2, 7 if not test else 12)
    return "".join(rng.choice(string.ascii_lowercase) for _ in range(length))


def _marker(rng: random.Random) -> str:
    return "".join(rng.choice(string.ascii_uppercase + string.digits) for _ in range(6))


def _key(rng: random.Random) -> str:
    return "k" + "".join(rng.choice(string.ascii_lowercase) for _ in range(4))


def _noise(rng: random.Random) -> str:
    alphabet = string.ascii_letters + string.digits + string.punctuation + " "
    return "".join(rng.choice(alphabet) for _ in range(rng.randint(8, 50)))
