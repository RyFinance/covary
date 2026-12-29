"""Covary · find and independently replay three-way interactions."""

import argparse
import csv
import json
import sys
import webbrowser
from pathlib import Path

from .panel import Input
from .run import replay, run


def main(argv=None):
    parser = argparse.ArgumentParser(prog="covary", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    desktop = sub.add_parser("desktop", help="Open the native research workstation.")
    desktop.add_argument(
        "--instance", help="Select an existing desktop instance on launch."
    )
    app = sub.add_parser("app", help="Open the local research workspace.")
    app.add_argument(
        "--port", type=int, default=8731, help="Local port, or 0 for a free port."
    )
    app.add_argument(
        "--runs", type=Path, default=Path("runs"), help="Local run library."
    )
    app.add_argument("--no-open", action="store_true", help="Do not launch a browser.")
    demo = sub.add_parser(
        "demo", help="Run the bundled 2000–2025 Federal Reserve currency panel offline."
    )
    local = sub.add_parser(
        "run", help="Search a local CSV with date and 3–15 series columns."
    )
    local.add_argument("csv", type=Path)
    local.add_argument(
        "--units",
        choices=["prices", "returns"],
        required=True,
        help="Returns are fractional, e.g. 0.01 for one percent.",
    )
    local.add_argument(
        "--source",
        default="",
        help="Source and observation convention to preserve in the report.",
    )
    local.add_argument(
        "--simulation",
        action="store_true",
        help="Label the input and all evidence as simulated.",
    )
    for cmd in (demo, local):
        cmd.add_argument(
            "-o",
            "--output",
            type=Path,
            help="New run directory (default runs/<UTC timestamp>).",
        )
        cmd.add_argument(
            "--open",
            action="store_true",
            help="Open the completed report in your browser.",
        )
    check = sub.add_parser(
        "replay",
        help="Check a run's files, recompute and compare its scientific records.",
    )
    check.add_argument("directory", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "desktop":
            from .desktop import main as desktop

            return desktop(args.instance)
        if args.command == "app":
            from .web import serve

            if not 0 <= args.port <= 65535:
                raise ValueError("Port must be between 0 and 65535.")
            serve(args.runs, args.port, not args.no_open)
            return 0
        if args.command == "replay":
            replay(args.directory)
            return 0
        data = (
            Input.demo()
            if args.command == "demo"
            else Input.local(
                args.csv,
                args.units,
                "simulation" if args.simulation else "historical",
                args.source,
            )
        )
        print(
            "Covary  /  "
            + (
                "SIMULATED DATA"
                if data.kind == "simulation"
                else "Historical diagnostic"
            )
        )
        dest, result = run(data, args.output, lambda msg: print(msg, flush=True))
        candidates = json.loads((dest / "search.json").read_bytes())["candidates"]
        verdicts = {v["id"]: v for v in result["verdicts"]}
        if not candidates:
            print("No candidates passed selection.")
        for candidate in candidates:
            status = verdicts[candidate["id"]]["status"].replace("_", " ")
            label = candidate["id"] if status == "unsupported" else candidate["title"]
            print(f"  {label}  ·  {status}")
        if candidates:
            print("Shared market factors can produce these associations.")
        print("Diagnostic replay only. No independently verified claims.")
        report = (dest / "report.html").as_uri()
        print(report)
        if args.open:
            webbrowser.open(report)
        return 0
    except (ValueError, OSError, csv.Error, ImportError, KeyError, RuntimeError) as exc:
        print(f"covary: {exc}", file=sys.stderr)
        return 1
