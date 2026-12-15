#!/bin/sh
set -u

KEV_FILE="${1:-/tmp/repro_inversion.kev}"
TXT_FILE="${2:-/tmp/repro_inversion.txt}"
BIN="${BIN:-./repro_inversion}"
ROUNDS="${ROUNDS:-5}"

echo "[1/5] Configuring APS partitions (non-fatal if unavailable)..."
aps create -b 60 -B 5ms SafetyCtrl 2>/dev/null || true
aps create -b 30 -B 2ms Infotainment 2>/dev/null || true
aps show || true

echo "[2/5] Starting tracelogger in wide mode (-w) -> ${KEV_FILE}"
tracelogger -w -f "${KEV_FILE}" &
TRACE_PID=$!
sleep 1

echo "[3/5] Running ${BIN} -n ${ROUNDS}..."
"${BIN}" -n "${ROUNDS}"
WORKLOAD_RC=$?

echo "[4/5] Stopping tracelogger..."
slay -f tracelogger 2>/dev/null || kill "${TRACE_PID}" 2>/dev/null || true
wait "${TRACE_PID}" 2>/dev/null || true

if [ "${WORKLOAD_RC}" -ne 0 ]; then
    echo "error: ${BIN} exited with status ${WORKLOAD_RC}" >&2
    exit "${WORKLOAD_RC}"
fi

echo "[5/5] Converting ${KEV_FILE} -> ${TXT_FILE} via traceprinter..."
traceprinter -f "${KEV_FILE}" -o "${TXT_FILE}"

echo "Running kev-detective inspection and strict analysis:"
echo "  python3 -m kev_detective inspect \"${KEV_FILE}\""
echo "  python3 -m kev_detective analyze \"${TXT_FILE}\" -o report.html --strict"

if command -v python3 >/dev/null 2>&1; then
    python3 -m kev_detective inspect "${KEV_FILE}" || true
    python3 -m kev_detective analyze "${TXT_FILE}" -o report.html --strict || true
fi
