# Codelab: Hunting Priority Inversion & APS Starvation on QNX 8.0 with `kev-detective`

**Goal:** Reproduce a real QNX Neutrino 8.0 Priority Inversion & Adaptive Partitioning Scheduler (APS) budget bankruptcy, capture a kernel trace with `tracelogger`, inspect `.kev` binary headers, detect the failure automatically in CI, and verify the fix.

**Time required:** ~15 minutes  
**Target:** QNX SDP 8.0 (QEMU or Raspberry Pi 5 `aarch64le`) + Python 3.12+ host

---

## Step 1: Boot an Instrumented QNX 8.0 Kernel
Kernel tracing requires the instrumented microkernel (`procnto-smp-instr`). In your IFS buildfile (`.build`), ensure your boot image uses:
```text
PATH=/proc/boot procnto-smp-instr -v
```
Verify `tracelogger` and `aps` are available on your target:
```bash
which tracelogger traceprinter aps
```

---

## Step 2: Build the QNX 8.0 Priority Inversion Reproducer
Clone the repository and cross-compile `qnx_target/repro_inversion.c` with `qcc`:
```bash
git clone https://github.com/ronaksarda/kev-detective.git
cd kev-detective
make -C qnx_target
```

### Why `repro_inversion.c` Triggers Priority Inversion
The workload spawns three `SCHED_FIFO` threads pinned to CPU 0 (`ThreadCtl(_NTO_TCTL_RUNMASK, 0x01)`):
1. `low_server` (Priority **10**) creates a channel with **`_NTO_CHF_FIXED_PRIORITY`** — disabling QNX's automatic priority inheritance:
   ```c
   g_chid = ChannelCreate(_NTO_CHF_FIXED_PRIORITY);
   ```
2. `high_client` (Priority **63**) sends a synchronous `MsgSend()` to `low_server` and blocks.
3. `medium_worker` (Priority **25**) preempts `low_server`, starving `high_client` (Priority **63**) for milliseconds.

---

## Step 3: Configure APS Partitions & Capture a Wide Kernel Trace
Create two Adaptive Partitioning Scheduler (APS) partitions and capture a wide (`-w`) trace so `procnto-smp-instr` records partition IDs, priorities, and `APS_BANKRUPTCY` events:
```bash
aps create -b 60 -B 5ms SafetyCtrl
aps create -b 30 -B 2ms Infotainment

tracelogger -w -f /tmp/qnx_trace.kev &
./qnx_target/repro_inversion -n 5
slay -f tracelogger
```
*(Or run `sh qnx_target/capture.sh` to automate Steps 3–4.)*

---

## Step 4: Inspect `.kev` Metadata & Convert with `traceprinter`
Extract cycle rate (`TRACE_CYCLES_PER_SEC`), CPU count, and machine architecture directly from the binary `.kev` header:
```bash
python3 -m kev_detective inspect /tmp/qnx_trace.kev --json
```
Convert the binary `.kev` stream into `traceprinter` text format:
```bash
traceprinter -f /tmp/qnx_trace.kev -o /tmp/qnx_trace.txt
```

---

## Step 5: Analyze & Gate in CI (`--strict`)
Run `kev-detective` on the trace:
```bash
python3 -m kev_detective analyze /tmp/qnx_trace.txt -o report.html --strict
```
- **HTML Report (`report.html`):** Open in any browser to inspect the per-CPU SVG swimlane, red **Priority Inversion** intervals, amber **APS Bankruptcy** markers, and `MsgSend` → `MsgReply` min/avg/p95/max latencies.
- **CI Exit Code:** `--strict` exits with code **`2`** whenever a Priority Inversion or APS Bankruptcy is detected, blocking real-time regressions before merge.

---

## Step 6: Fix the Bugs & Verify
1. **Fix Priority Inversion:** Remove `_NTO_CHF_FIXED_PRIORITY` (`ChannelCreate(0)`) so QNX Neutrino boosts the server thread to Priority 63 during `MsgSend()`. For shared mutexes, enable `PTHREAD_PRIO_INHERIT`.
2. **Fix APS Bankruptcy:** Increase critical budget (`aps modify -b 60 -B 10ms SafetyCtrl`) or move non-critical logging (`logger_srv`) out of `SafetyCtrl`.
3. **Re-run `--strict`:** `kev-detective analyze` now exits **`0`** (`No real-time scheduling anomalies detected`).
