# Codelab: Hunting Priority Inversion & APS Starvation on QNX 8.0 with `kev-detective`

## 1. Enable Instrumented Kernel (`procnto-instr`) & Wide Tracing
In your QNX 8.0 IFS buildfile, boot `procnto-smp-instr` so `tracelogger` captures `THREAD`, `COMM`, `INT`, and `SYSTEM` (APS) events.

## 2. Capture a Kernel Trace with APS Metadata
```bash
# Create an APS partition for safety-critical control (60% budget, 5ms critical)
aps create -b 60 -B 5ms SafetyCtrl

# Start tracelogger in wide mode (-w) to record partition IDs and priorities
tracelogger -w -f /tmp/qnx_trace.kev &

# Run your MsgSend / APS workload
./lidar_fusion &

# Stop tracelogger and convert to text
slay tracelogger
traceprinter -f /tmp/qnx_trace.kev -o qnx_trace.txt
```

## 3. Run `kev-detective`
```bash
python -m kev_detective analyze qnx_trace.txt -o report.html --strict
```

## 4. Fix What It Finds
- **Priority Inversion (`MsgSend` blocking high-prio thread on low-prio server):** Ensure your QNX channel does **not** set `_NTO_CHF_FIXED_PRIORITY` so QNX priority inheritance boosts the server thread automatically; for mutexes, set `PTHREAD_PRIO_INHERIT`.
- **APS Bankruptcy:** Increase critical budget with `aps modify -b <pct> -B <ms> SafetyCtrl` or move non-critical logging into a separate partition.
