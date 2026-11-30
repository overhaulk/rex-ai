"""Administrative entry point for the local governance policy."""

import argparse
import json
from pathlib import Path
import sqlite3
import sys

from .governance import DEFAULT_DB, Governance, current_sid


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m rex_ai governance")
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help="Workspace governance database.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init", help="Give the current Windows account the first owner role.")
    commands.add_parser("whoami", help="Show the current Windows account SID.")
    roles = commands.add_parser("role", help="Assign or remove an account role.")
    roles.add_argument("sid")
    roles.add_argument("role", choices=("owner", "analyst", "reviewer", "none"))
    request = commands.add_parser("request", help="Request local model use for one run directory.")
    request.add_argument("--output", required=True, type=Path)
    request.add_argument("--model", required=True)
    request.add_argument("--lm-port", type=int, default=1234)
    approval = commands.add_parser("approve", help="Approve a pending request for a limited time.")
    approval.add_argument("id")
    approval.add_argument("--minutes", type=int, default=60)
    revoke = commands.add_parser("revoke", help="Revoke an approval.")
    revoke.add_argument("id")
    audit = commands.add_parser("audit", help="Show newest governance decisions as JSON.")
    audit.add_argument("--limit", type=int, default=20)
    retention = commands.add_parser("retention", help="Preview or retire registered runs past the retention period.")
    retention.add_argument("--days", type=int, default=30)
    retention.add_argument("--apply", action="store_true", help="Delete the eligible registered runs.")
    args = parser.parse_args(argv)
    try:
        owner = current_sid()
        store = Governance(args.db, owner)
        match args.command:
            case "init":
                store.initialize()
                print("Governance initialized for this Windows account.")
            case "whoami":
                print(owner)
            case "role":
                store.grant(args.sid, args.role)
            case "request":
                print(store.request(args.output, args.model, args.lm_port))
            case "approve":
                store.review(args.id, args.minutes)
            case "revoke":
                store.review(args.id, None)
            case "audit":
                print(json.dumps(store.audit(args.limit), indent=2))
            case "retention":
                print(json.dumps(store.retention(args.days, apply=args.apply), indent=2))
    except (OSError, RuntimeError, sqlite3.Error) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0
