"""Run the agent over a log file.

Usage: python run.py data/cisco.log --n 5 [--runs 3]
Each result is appended to results.jsonl immediately.
"""

import argparse
import json
import time
from pathlib import Path

from agent import Decomposed, Interpretation, interpret, recognize


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    ap.add_argument("--n", type=int, default=5)
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--out", default="results.jsonl")
    args = ap.parse_args()

    out = Path(args.out)
    lines = Path(args.file).read_text(encoding="utf-8", errors="replace").splitlines()[
        : args.n
    ]

    for i, line in enumerate(lines, 1):
        dec = recognize(line)
        record = {
            "line_no": i,
            "line": line,
            "wrapper": dec.wrapper,
            "payload_format": dec.payload_format,
            "envelope": [f.model_dump() for f in dec.envelope],
            "payload_fields": [f.model_dump() for f in dec.payload_fields],
            "runs": [],
        }
        print(f"[{i}/{len(lines)}] fmt={dec.payload_format} pf={len(dec.payload_fields)}", flush=True)
        for r in range(args.runs):
            t0 = time.time()
            try:
                interp = interpret(dec)
                record["runs"].append({"ok": True, "seconds": round(time.time() - t0, 1),
                                       "result": interp.model_dump()})
            except Exception as e:
                record["runs"].append({"ok": False, "seconds": round(time.time() - t0, 1),
                                       "error": str(e)})
                print(f"  run {r + 1}: FAIL {e}", flush=True)
        with out.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        ok = sum(1 for r in record["runs"] if r["ok"])
        print(f"  -> {ok}/{args.runs} ok, appended to {out}", flush=True)


if __name__ == "__main__":
    main()
