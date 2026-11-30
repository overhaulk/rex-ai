"""Command-line entry point for governed capture and offline replay."""

import argparse
import json
import os
from pathlib import Path
import sqlite3
import sys
from uuid import uuid4

from .bench import DATASET, capture, evaluate, load_environments, write_results
from .governance import DEFAULT_DB, Governance, current_sid


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m rex_ai bench")
    parser.add_argument("--governance-db", type=Path, default=DEFAULT_DB)
    modes = parser.add_subparsers(dest="mode", required=True)
    capture_args = modes.add_parser("capture", help="Compile and capture the bundled benchmark fixture with Ghidra.")
    capture_args.add_argument("--ghidra", type=Path, help="Override GHIDRA_INSTALL_DIR.")
    replay = modes.add_parser("run", help="Replay the task suite and generate a policy comparison.")
    replay.add_argument("--dataset", type=Path, default=DATASET, help="Path to the captured environment snapshot.")
    replay.add_argument("--seed", type=int, default=42)
    replay.add_argument("--learned", action="store_true", help="Fit a small policy using only the training families.")
    for mode in (capture_args, replay):
        mode.add_argument("--output", type=Path, help="New direct child of the governed run directory.")
    args = parser.parse_args(argv)
    try:
        policy = Governance(args.governance_db, current_sid())
        output = args.output or policy.root / f"bench-{uuid4().hex[:12]}"
        with policy.run(output, None, 1234, None, resume=False) as (output, _, _):
            output.mkdir()
            if args.mode == "capture":
                installed = os.environ.get("GHIDRA_INSTALL_DIR")
                install = args.ghidra or (Path(installed) if installed else None)
                if install is None:
                    raise ValueError("Set GHIDRA_INSTALL_DIR or pass --ghidra to capture.")
                snapshot = output / "environments.json"
                snapshot.write_text(json.dumps(capture(install), indent=2) + "\n", encoding="utf-8", newline="\n")
                load_environments(snapshot)
                print(snapshot)
            else:
                write_results(output, evaluate(args.dataset, args.seed, learned=args.learned))
                print(output / "report.md")
    except (OSError, RuntimeError, ValueError, KeyError, TypeError, sqlite3.Error) as exc:
        print(f"REX-Bench failed: {exc}", file=sys.stderr)
        return 1
    return 0
