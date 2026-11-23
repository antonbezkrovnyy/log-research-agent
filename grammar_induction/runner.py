import argparse
import json
from pathlib import Path
import statistics

from .benchmark import FormatBenchmark, make_benchmark
from .evaluate import AcceptAllParser, MemorizationParser, evaluate
from .inductor import InductionError, induce
from .model import ParseResult


class _RejectAllParser:
    def parse(self, raw: str) -> ParseResult:
        return ParseResult("no_match")


def run(split: str, count: int) -> dict:
    results = []
    for benchmark in make_benchmark(split, count):
        results.append(_run_format(benchmark))
    learned = [result["learned"]["metrics"] for result in results]
    macro = {
        key: statistics.fmean(metrics[key] for metrics in learned)
        for key in learned[0]
    }
    gates = {
        "span_f1_at_least_0_90": all(
            result["learned"]["metrics"]["span_f1"] >= 0.90
            for result in results
        ),
        "hard_negative_acceptance_at_most_0_05": all(
            result["learned"]["metrics"]["hard_negative_acceptance"] <= 0.05
            for result in results
        ),
        "unknown_on_all_noise": all(
            result["learned"]["metrics"]["unknown_on_noise"] == 1.0
            for result in results
        ),
        "all_candidates_constructed": all(
            result["learned"]["status"] == "candidate" for result in results
        ),
    }
    return {
        "protocol": {
            "split": split,
            "observations_per_partition": count,
            "llm_used": False,
            "gold_available_to_inductor": False,
            "negative_examples_available_to_inductor": False,
        },
        "formats": results,
        "macro_learned_metrics": macro,
        "gates": gates,
        "decision": "expand" if all(gates.values()) else "stop_or_redesign",
    }


def _run_format(benchmark: FormatBenchmark) -> dict:
    train_raw = tuple(observation.raw for observation in benchmark.train)
    try:
        learned = induce(train_raw)
        learned_status = "candidate"
        learned_error = None
    except InductionError as error:
        learned = _RejectAllParser()
        learned_status = "unknown"
        learned_error = str(error)

    accept_all = evaluate(AcceptAllParser(), benchmark)
    memorization = evaluate(MemorizationParser(train_raw), benchmark)
    return {
        "name": benchmark.name,
        "learned": {
            "status": learned_status,
            "error": learned_error,
            "metrics": evaluate(learned, benchmark).to_dict(),
        },
        "baselines": {
            "accept_all": {
                "status": "rejected_by_design",
                "metrics": accept_all.to_dict(),
            },
            "memorization": {
                "status": "control",
                "metrics": memorization.to_dict(),
            },
            "drain": _run_drain(train_raw),
        },
    }


def _run_drain(raw_observations: tuple[str, ...]) -> dict:
    from drain3 import TemplateMiner

    miner = TemplateMiner()
    for raw in raw_observations:
        miner.add_log_message(raw)
    templates = sorted(cluster.get_template() for cluster in miner.drain.clusters)
    return {
        "status": "template_control",
        "template_count": len(templates),
        "executable_parse_tree": False,
        "span_metrics_comparable": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run grammar induction experiment without LLM")
    parser.add_argument("--split", choices=("dev", "sealed"), default="dev")
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = run(args.split, args.count)
    encoded = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(encoded, encoding="utf-8")
    for format_result in result["formats"]:
        metrics = format_result["learned"]["metrics"]
        print(
            f'{format_result["name"]}: '
            f'span-F1={metrics["span_f1"]:.3f}, '
            f'exact={metrics["exact_observable_parse_match"]:.3f}, '
            f'negative-accept={metrics["hard_negative_acceptance"]:.3f}, '
            f'noise-unknown={metrics["unknown_on_noise"]:.3f}, '
            f'status={format_result["learned"]["status"]}'
        )
    print(f'Decision: {result["decision"]}')
    if args.output:
        print(f'Result: {args.output}')


if __name__ == "__main__":
    main()
