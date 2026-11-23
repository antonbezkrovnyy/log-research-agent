import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from log_research import (
    ExecuteParser,
    ExecuteParserOnPopulation,
    FileGrokRegistry,
    FileParserRegistry,
    LangChainParserProposer,
    LoadObservation,
    LogFileObservationResolver,
    LogFileObservationSource,
    PythonParserExecutor,
    RegisterParser,
    ResearchPopulation,
)


INPUTS = (
    "data/artifact_cisco_firewall.log",
    "data/artifact_edr_av.log",
    "data/artifact_juniper.log",
    "data/artifact_paloalto.log",
    "data/auditd_linux.log",
    "data/crypto_kontinent.log",
    "data/cybercamp_art_audit.log",
    "data/cybercamp_art_unix.log",
    "data/mail_communigate.log",
    "data/os_solaris.log",
    "data/web_nginx.log",
)


def show_event(event):
    for node, update in event.items():
        print(f"\n--- {node} ---", flush=True)
        if not isinstance(update, dict):
            print(str(update)[:4000], flush=True)
            continue
        for message in update.get("messages", []):
            if message.content:
                print(
                    f"{message.__class__.__name__}: {str(message.content)[:4000]}",
                    flush=True,
                )
            for call in getattr(message, "tool_calls", []):
                args = json.dumps(call["args"], ensure_ascii=False)
                print(f"TOOL {call['name']}: {args[:4000]}", flush=True)
        if "structured_response" in update:
            payload = json.dumps(update["structured_response"], ensure_ascii=False)
            print(f"STRUCTURED: {payload[:12000]}", flush=True)


def counts(dispositions):
    return {
        "covered": sum(item.fate == "covered" for item in dispositions),
        "unknown": sum(item.fate == "unknown" for item in dispositions),
        "ambiguous": sum(item.fate == "ambiguous" for item in dispositions),
        "error": sum(item.fate == "error" for item in dispositions),
    }


def save_progress(manifest, completed, results, path):
    dispositions = [item for result in results for item in result.dispositions]
    path.write_text(
        json.dumps(
            {
                "manifest": manifest,
                "completed_files": completed,
                "aggregate": counts(dispositions),
                "updated_at": datetime.now(timezone.utc).isoformat(),
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Research all raw log files with a shared Parser Registry")
    parser.add_argument("--resume", type=int, default=0)
    parser.add_argument("--run-id", default="all-files-v1")
    parser.add_argument("--inputs", default=",".join(INPUTS))
    parser.add_argument("--max-rounds", type=int, default=50)
    parser.add_argument("--registry", default="data/all_files_parser_registry.json")
    parser.add_argument("--grok-registry", default="data/all_files_grok_registry.json")
    parser.add_argument("--progress", default="data/all_files_progress.json")
    parser.add_argument("--final", default="data/all_files_research_result.json")
    args = parser.parse_args()

    progress_path = Path(args.progress)
    final_path = Path(args.final)
    inputs = tuple(path.strip() for path in args.inputs.split(",") if path.strip())
    if not inputs:
        raise ValueError("at least one input file is required")
    grok = FileGrokRegistry(args.grok_registry)
    parsers = FileParserRegistry(args.registry)
    execute = ExecuteParser(PythonParserExecutor(grok))
    proposer = LangChainParserProposer.from_env(
        execute,
        event_sink=show_event,
        grok_registry=grok,
        parser_registry=parsers,
    )
    research = ResearchPopulation(
        proposer,
        ExecuteParserOnPopulation(execute),
        parsers,
        RegisterParser(parsers, execute, LogFileObservationResolver()),
        family_mode="hybrid",
        max_rounds=args.max_rounds,
    )
    manifest = {
        "run_id": args.run_id,
        "resume": args.resume,
        "mode": "hybrid",
        "registry": args.registry,
        "files": [
            {"path": path, "dataset_id": f"{args.run_id}:{Path(path).stem}"}
            for path in inputs
        ],
    }
    results = []
    completed = []
    save_progress(manifest, completed, results, progress_path)

    for path in inputs:
        stem = Path(path).stem
        dataset_id = f"{args.run_id}:{stem}"
        started = datetime.now(timezone.utc)
        print(f"\n========== FILE_BEGIN {path} ==========", flush=True)
        source = LogFileObservationSource(path)
        with open(path, "rb") as stream:
            line_count = sum(1 for _ in stream)
        load = LoadObservation(source, dataset_id=dataset_id)
        observations = tuple(load.execute(line) for line in range(1, line_count + 1))
        print(f"LOADED {path} rows={len(observations)}", flush=True)
        result = research.execute(observations)
        results.append(result)
        completed.append(
            {
                "path": path,
                "dataset_id": dataset_id,
                "rows": len(observations),
                "fate_counts": counts(result.dispositions),
                "steps": [
                    {
                        "action": step.action,
                        "parser_id": step.parser_id,
                        "family_id": step.family_id,
                        "covered": step.execution.fate_counts.covered,
                        "reason_code": step.reason_code,
                    }
                    for step in result.steps
                ],
                "seconds": (datetime.now(timezone.utc) - started).total_seconds(),
            }
        )
        save_progress(manifest, completed, results, progress_path)
        print(
            f"FILE_DONE {path} counts={counts(result.dispositions)} "
            f"parsers={len(parsers.search(''))} seconds={completed[-1]['seconds']:.1f}",
            flush=True,
        )

    all_dispositions = [item for result in results for item in result.dispositions]
    output = {
        "manifest": manifest,
        "completed_files": completed,
        "aggregate": counts(all_dispositions),
        "parser_count": len(parsers.search("")),
        "results": [result.to_dict() for result in results],
    }
    final_path.write_text(
        json.dumps(output, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        f"ALL_DONE aggregate={output['aggregate']} parsers={output['parser_count']}",
        flush=True,
    )


if __name__ == "__main__":
    main()
