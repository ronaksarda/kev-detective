"""CLI entrypoint for kev-detective."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .analyzer import analyze_events
from .demo_gen import generate_buggy_trace
from .parser import load_trace, parse_trace_text, read_kev_header
from .report import render_html_report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="kev-detective",
        description="QNX 8.0 kernel trace analyzer for Priority Inversion, APS bankruptcy, and IPC bottlenecks.",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_analyze = sub.add_parser("analyze", help="Analyze a traceprinter text file")
    p_analyze.add_argument("trace_file", help="Path to traceprinter output (.txt)")
    p_analyze.add_argument("-o", "--out", default="kev_report.html", help="Output HTML report path")
    p_analyze.add_argument(
        "--cycles-per-us",
        type=float,
        default=None,
        help="Timestamp cycles per microsecond (defaults to TRACE_CYCLES_PER_SEC/1e6 if present, else 1.0)",
    )
    p_analyze.add_argument("--json", action="store_true", help="Print JSON summary to stdout")
    p_analyze.add_argument("--strict", action="store_true", help="Exit 2 if Priority Inversion or APS Bankruptcy found")

    p_inspect = sub.add_parser("inspect", help="Inspect QNX .kev binary or trace header metadata")
    p_inspect.add_argument("trace_file", help="Path to .kev binary or traceprinter file")
    p_inspect.add_argument("--json", action="store_true", help="Print extracted header metadata as JSON")

    p_demo = sub.add_parser("demo", help="Generate a buggy QNX 8.0 demo trace and HTML report")
    p_demo.add_argument("-o", "--out", default="demo_report.html", help="Output HTML report path")
    p_demo.add_argument("--trace-out", default="demo_trace.txt", help="Save generated traceprinter text")

    args = parser.parse_args(argv)

    if args.cmd == "demo":
        trace_text = generate_buggy_trace()
        Path(args.trace_out).write_text(trace_text, encoding="utf-8")
        events = parse_trace_text(trace_text)
        result = analyze_events(events, cycles_per_us=1.0)
        Path(args.out).write_text(render_html_report(result, title="kev-detective Demo Report"), encoding="utf-8")
        print(
            f"Demo complete: {len(result.priority_inversions)} priority inversion(s), "
            f"{len(result.aps_bankruptcies)} APS bankruptcy(s). Report -> {args.out}"
        )
        return 0

    if args.cmd == "inspect":
        try:
            header = read_kev_header(args.trace_file)
        except (FileNotFoundError, ValueError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

        if args.json:
            print(json.dumps(header.to_dict(), indent=2))
        else:
            cycles_us = f"{header.cycles_per_us:.3f}" if header.cycles_per_us is not None else "unknown"
            print(
                f"KEV Header ({Path(args.trace_file).name}):\n"
                f"  TRACE_CYCLES_PER_SEC : {header.cycles_per_sec if header.cycles_per_sec is not None else 'unknown'}\n"
                f"  TRACE_CPU_NUM        : {header.cpu_num if header.cpu_num is not None else 'unknown'}\n"
                f"  TRACE_MACHINE        : {header.machine or 'unknown'}\n"
                f"  cycles_per_us        : {cycles_us}"
            )
        return 0

    try:
        trace_data = load_trace(args.trace_file)
    except (FileNotFoundError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if trace_data.is_binary_kev:
        trace_name = Path(args.trace_file).name
        conversion_hint = f"traceprinter -f {trace_name} -o trace.txt"
        hdr = trace_data.kev_header
        hdr_dict = hdr.to_dict() if hdr is not None else None
        msg = (
            f"Binary .kev file detected ({trace_name}); cannot analyze raw binary events directly. "
            f"Convert first with `{conversion_hint}`."
        )
        if hdr is not None:
            cycles_us = f"{hdr.cycles_per_us:.3f}" if hdr.cycles_per_us is not None else "unknown"
            stderr_msg = (
                f"Error: {msg} "
                f"TRACE_CYCLES_PER_SEC={hdr.cycles_per_sec}, "
                f"TRACE_CPU_NUM={hdr.cpu_num}, "
                f"TRACE_MACHINE={hdr.machine}, "
                f"cycles_per_us={cycles_us}"
            )
        else:
            stderr_msg = f"Error: {msg}"

        if args.json:
            print(
                json.dumps(
                    {
                        "error": msg,
                        "file": str(args.trace_file),
                        "is_binary_kev": True,
                        "kev_header": hdr_dict,
                        "conversion_hint": conversion_hint,
                    },
                    indent=2,
                )
            )
        print(stderr_msg, file=sys.stderr)
        return 1

    effective_cycles_per_us = (
        args.cycles_per_us
        if args.cycles_per_us is not None
        else (
            trace_data.kev_header.cycles_per_us
            if trace_data.kev_header is not None and trace_data.kev_header.cycles_per_us is not None
            else 1.0
        )
    )

    result = analyze_events(
        trace_data.events,
        cycles_per_us=effective_cycles_per_us,
        kev_header=trace_data.kev_header,
    )
    Path(args.out).write_text(render_html_report(result, title=f"kev-detective: {Path(args.trace_file).name}"), encoding="utf-8")

    if args.json:
        print(json.dumps(result.to_dict(), indent=2))
    else:
        print(
            f"Analyzed {result.total_events} events ({result.duration_us} us) -> {args.out}\n"
            f"  Priority Inversions : {len(result.priority_inversions)}\n"
            f"  APS Bankruptcies    : {len(result.aps_bankruptcies)}\n"
            f"  IPC Pairs           : {len(result.ipc_stats)}"
        )

    if args.strict and (result.priority_inversions or result.aps_bankruptcies):
        return 2
    return 0
