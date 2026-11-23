from collections import Counter
from dataclasses import asdict, dataclass

from .benchmark import FormatBenchmark
from .model import ObservableNode, ParseResult


@dataclass(frozen=True, slots=True)
class Metrics:
    positive_acceptance: float
    hard_negative_acceptance: float
    classification_precision: float
    classification_recall: float
    classification_f1: float
    span_precision: float
    span_recall: float
    span_f1: float
    exact_observable_parse_match: float
    unknown_on_noise: float

    def to_dict(self):
        return asdict(self)


class AcceptAllParser:
    def parse(self, raw: str) -> ParseResult:
        return ParseResult("matched")


class MemorizationParser:
    def __init__(self, raw_observations: tuple[str, ...]):
        self.raw_observations = frozenset(raw_observations)

    def parse(self, raw: str) -> ParseResult:
        if raw in self.raw_observations:
            return ParseResult("matched")
        return ParseResult("no_match")


def evaluate(parser, benchmark: FormatBenchmark) -> Metrics:
    positive_results = [parser.parse(observation.raw) for observation in benchmark.test]
    negative_results = [parser.parse(raw) for raw in benchmark.negatives]
    noise_results = [parser.parse(raw) for raw in benchmark.noise]

    true_positive = sum(result.status == "matched" for result in positive_results)
    false_positive = sum(result.status == "matched" for result in negative_results)
    false_negative = len(positive_results) - true_positive
    true_negative = len(negative_results) - false_positive

    classification_precision = _divide(
        true_positive, true_positive + false_positive
    )
    classification_recall = _divide(true_positive, true_positive + false_negative)

    predicted_spans = Counter()
    gold_spans = Counter()
    exact = 0
    for observation, result in zip(benchmark.test, positive_results, strict=True):
        predicted = (
            Counter(_capture_spans(result.nodes))
            if result.status == "matched"
            else Counter()
        )
        gold = Counter(_capture_spans(observation.gold))
        predicted_spans.update(predicted)
        gold_spans.update(gold)
        if result.status == "matched" and _canonical(
            result.nodes
        ) == _canonical(observation.gold):
            exact += 1

    span_true_positive = sum((predicted_spans & gold_spans).values())
    predicted_count = sum(predicted_spans.values())
    gold_count = sum(gold_spans.values())
    span_precision = _divide(span_true_positive, predicted_count)
    span_recall = _divide(span_true_positive, gold_count)

    return Metrics(
        positive_acceptance=_divide(true_positive, len(positive_results)),
        hard_negative_acceptance=_divide(false_positive, len(negative_results)),
        classification_precision=classification_precision,
        classification_recall=classification_recall,
        classification_f1=_f1(classification_precision, classification_recall),
        span_precision=span_precision,
        span_recall=span_recall,
        span_f1=_f1(span_precision, span_recall),
        exact_observable_parse_match=_divide(exact, len(positive_results)),
        unknown_on_noise=_divide(
            sum(result.status == "no_match" for result in noise_results),
            len(noise_results),
        ),
    )


def _capture_spans(nodes: tuple[ObservableNode, ...]):
    for node in nodes:
        if node.kind == "capture":
            yield (node.start_byte, node.end_byte, node.lexeme)
        yield from _capture_spans(node.children)


def _canonical(nodes: tuple[ObservableNode, ...]):
    canonical = []
    for node in nodes:
        children = _canonical(node.children)
        if node.kind == "group" and len(children) == 1:
            canonical.extend(children)
            continue
        canonical.append((node.kind, node.start_byte, node.end_byte, children))
    return tuple(canonical)


def _divide(numerator: int, denominator: int) -> float:
    return numerator / denominator if denominator else 0.0


def _f1(precision: float, recall: float) -> float:
    return _divide_float(2 * precision * recall, precision + recall)


def _divide_float(numerator: float, denominator: float) -> float:
    return numerator / denominator if denominator else 0.0
