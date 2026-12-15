# kev-detective

**Zero-dependency QNX 8.0 kernel trace analyzer & interactive swimlane visualizer.**

Detects **Priority Inversion** across QNX `MsgSend`/`MsgReply` IPC chains, **Adaptive Partitioning Scheduler (APS) critical-budget bankruptcies**, and **IPC p95 latency spikes** from QNX `traceprinter` dumps — outputting a single self-contained HTML report and optional CI gate (`--strict`).

## Why?
QNX Momentics System Profiler is a heavy desktop IDE. `kev-detective` runs anywhere Python 3.12+ runs (Linux, macOS, Windows, CI runners) with **zero external dependencies**.

## Quick Start (5 Seconds)

```bash
# 1. Run built-in QNX 8.0 automotive/robotics anomaly demo
python -m kev_detective demo -o demo_report.html

# 2. Open demo_report.html in any browser
```

## Analyze Real QNX 8.0 Traces

On your QNX 8.0 target (QEMU or Raspberry Pi 5):
```bash
tracelogger -w -f /tmp/trace.kev &
# ... run workload ...
slay tracelogger
traceprinter -f /tmp/trace.kev -o trace.txt
```

On your host or CI:
```bash
python -m kev_detective analyze trace.txt -o report.html --strict --json
```
- `--strict` exits with code `2` if any Priority Inversion or APS Bankruptcy is detected (use as a real-time regression gate in CI).
- `--cycles-per-us <float>` converts raw cycle timestamps to microseconds for your target CPU clock.

## Inspect Binary `.kev` Headers
```bash
python -m kev_detective inspect trace.kev --json
```
Extracts `TRACE_CYCLES_PER_SEC`, `TRACE_CPU_NUM`, and `TRACE_MACHINE` directly from QNX `.kev` headers and auto-derives `--cycles-per-us`.

## Reproduce on QNX 8.0 (`qnx_target/`)
```bash
make -C qnx_target
sh qnx_target/capture.sh
```
Compiles `repro_inversion.c` (`_NTO_CHF_FIXED_PRIORITY` IPC + `SCHED_FIFO` + APS partitions), captures `tracelogger -w` traces, and runs `kev-detective`.

## Run Tests
```bash
python -m unittest discover -s tests -v
```
