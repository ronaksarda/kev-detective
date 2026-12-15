"""Analyze QNX kernel trace events for Priority Inversion, APS bankruptcy, and IPC latency."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, dataclass, field

from .parser import KevHeader, TraceEvent


@dataclass(slots=True)
class PriorityInversion:
    high_pid: int
    high_name: str
    high_prio: int
    low_pid: int
    low_name: str
    low_prio: int
    start_ts: int
    end_ts: int
    duration_us: float
    reason: str


@dataclass(slots=True)
class ApsBankruptcy:
    part_id: int
    part_name: str
    timestamp: int
    critical_us: int


@dataclass(slots=True)
class IpcStat:
    client_pid: int
    client_name: str
    server_pid: int
    server_name: str
    count: int
    min_us: float
    avg_us: float
    p95_us: float
    max_us: float


@dataclass(slots=True)
class TimelineSpan:
    cpu: int
    pid: int
    name: str
    prio: int
    part_id: int
    start_ts: int
    end_ts: int


@dataclass(slots=True)
class AnalysisResult:
    total_events: int
    duration_us: float
    cpu_count: int
    context_switches: int
    interrupt_count: int
    partitions: dict[int, str]
    priority_inversions: list[PriorityInversion] = field(default_factory=list)
    aps_bankruptcies: list[ApsBankruptcy] = field(default_factory=list)
    ipc_stats: list[IpcStat] = field(default_factory=list)
    spans: list[TimelineSpan] = field(default_factory=list)
    recommendations: list[str] = field(default_factory=list)
    kev_header: KevHeader | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, int(round((pct / 100.0) * (len(sorted_vals) - 1))))
    return sorted_vals[idx]


def _build_recommendations(
    inversions: list[PriorityInversion],
    bankruptcies: list[ApsBankruptcy],
    ipc_stats: list[IpcStat],
) -> list[str]:
    recs: list[str] = []
    if inversions:
        recs.append(
            "Priority Inversion detected: enable PTHREAD_PRIO_INHERIT on shared mutexes or ensure QNX MsgSend/MsgReceive servers run with priority inheritance enabled (avoid _NTO_CHF_FIXED_PRIORITY)."
        )
    if bankruptcies:
        recs.append(
            "APS Partition Bankruptcy detected: increase partition critical budget (`aps modify -b <pct> -B <critical_ms>`) or offload non-critical work out of the Safety/Control partition."
        )
    if any(s.p95_us > 1000.0 for s in ipc_stats):
        recs.append(
            "High IPC p95 latency (>1ms): decouple synchronous MsgSend() calls on real-time threads using non-blocking MsgSendPulse() or dedicated worker threads."
        )
    if not recs:
        recs.append("No real-time scheduling anomalies detected. Trace meets deterministic RTOS bounds.")
    return recs


def analyze_events(
    events: list[TraceEvent],
    cycles_per_us: float = 1.0,
    kev_header: KevHeader | None = None,
) -> AnalysisResult:
    """Run Priority Inversion, APS Bankruptcy, and IPC latency analysis on parsed TraceEvents."""
    if not events:
        return AnalysisResult(0, 0.0, 0, 0, 0, {}, recommendations=["Empty trace."], kev_header=kev_header)

    min_ts = events[0].timestamp
    max_ts = events[-1].timestamp
    duration_us = (max_ts - min_ts) / max(cycles_per_us, 1e-9)

    proc_names: dict[int, str] = {}
    proc_prios: dict[int, int] = {}
    proc_parts: dict[int, int] = {}
    partitions: dict[int, str] = {0: "System"}

    # Active running thread per CPU: cpu -> (pid, prio, part_id, start_ts)
    cpu_running: dict[int, tuple[int, int, int, int]] = {}
    spans: list[TimelineSpan] = []

    # Track blocked high-prio IPC client waiting on lower-prio server:
    # rcvid -> (client_pid, client_prio, server_pid, start_ts)
    pending_ipc: dict[str, tuple[int, int, int, int]] = {}
    ipc_latencies: dict[tuple[int, int], list[float]] = defaultdict(list)

    # Track active priority inversion windows: server_pid -> (high_pid, high_prio, low_prio, start_ts, reason)
    active_inversions: dict[int, tuple[int, int, int, int, str]] = {}
    inversions: list[PriorityInversion] = []
    bankruptcies: list[ApsBankruptcy] = []

    cpus: set[int] = set()
    context_switches = 0
    interrupt_count = 0

    for ev in events:
        cpus.add(ev.cpu)
        pid = ev.get_int("pid")
        prio = ev.get_int("prio")
        part = ev.get_int("part")

        if pid is not None:
            if "name" in ev.params:
                proc_names[pid] = ev.params["name"]
            if prio is not None:
                proc_prios[pid] = prio
            if part is not None:
                proc_parts[pid] = part

        if ev.cls == "SYSTEM":
            if ev.event == "APS_NAME" and part is not None and "name" in ev.params:
                partitions[part] = ev.params["name"]
            elif ev.event == "APS_BANKRUPTCY" and part is not None:
                bankruptcies.append(
                    ApsBankruptcy(
                        part_id=part,
                        part_name=partitions.get(part, f"Part-{part}"),
                        timestamp=ev.timestamp,
                        critical_us=ev.get_int("critical_us", 0) or 0,
                    )
                )

        elif ev.cls == "INT" and ev.event == "INT_ENTR":
            interrupt_count += 1

        elif ev.cls == "THREAD" and ev.event == "THRUNNING" and pid is not None:
            context_switches += 1
            cur_prio = prio if prio is not None else proc_prios.get(pid, 10)
            cur_part = part if part is not None else proc_parts.get(pid, 0)

            prev = cpu_running.get(ev.cpu)
            if prev is not None:
                prev_pid, prev_prio, prev_part, prev_start = prev
                if ev.timestamp > prev_start:
                    spans.append(
                        TimelineSpan(
                            cpu=ev.cpu,
                            pid=prev_pid,
                            name=proc_names.get(prev_pid, f"pid-{prev_pid}"),
                            prio=prev_prio,
                            part_id=prev_part,
                            start_ts=prev_start,
                            end_ts=ev.timestamp,
                        )
                    )
            cpu_running[ev.cpu] = (pid, cur_prio, cur_part, ev.timestamp)

            # Check if a low-priority server runs while a higher-priority client is blocked on it
            for rcvid, (c_pid, c_prio, s_pid, send_ts) in pending_ipc.items():
                if pid == s_pid and cur_prio < c_prio and s_pid not in active_inversions:
                    active_inversions[s_pid] = (
                        c_pid,
                        c_prio,
                        cur_prio,
                        ev.timestamp,
                        f"Server pid:{s_pid} executing at prio {cur_prio} while blocking client pid:{c_pid} (prio {c_prio}) on MsgSend rcvid:{rcvid}",
                    )

        elif ev.cls == "COMM":
            rcvid = ev.params.get("rcvid")
            if ev.event == "SND_MESSAGE" and pid is not None and rcvid:
                s_pid = ev.get_int("server_pid")
                c_prio = proc_prios.get(pid, 10)
                if s_pid is not None:
                    pending_ipc[rcvid] = (pid, c_prio, s_pid, ev.timestamp)
            elif ev.event == "REPLY_MESSAGE" and rcvid and rcvid in pending_ipc:
                c_pid, c_prio, s_pid, send_ts = pending_ipc.pop(rcvid)
                lat_us = (ev.timestamp - send_ts) / max(cycles_per_us, 1e-9)
                ipc_latencies[(c_pid, s_pid)].append(lat_us)

                if s_pid in active_inversions:
                    hi_pid, hi_prio, lo_prio, inv_start, reason = active_inversions.pop(s_pid)
                    inversions.append(
                        PriorityInversion(
                            high_pid=hi_pid,
                            high_name=proc_names.get(hi_pid, f"pid-{hi_pid}"),
                            high_prio=hi_prio,
                            low_pid=s_pid,
                            low_name=proc_names.get(s_pid, f"pid-{s_pid}"),
                            low_prio=lo_prio,
                            start_ts=inv_start,
                            end_ts=ev.timestamp,
                            duration_us=(ev.timestamp - inv_start) / max(cycles_per_us, 1e-9),
                            reason=reason,
                        )
                    )

    # Flush final running spans
    for cpu, (prev_pid, prev_prio, prev_part, prev_start) in cpu_running.items():
        if max_ts > prev_start:
            spans.append(
                TimelineSpan(
                    cpu=cpu,
                    pid=prev_pid,
                    name=proc_names.get(prev_pid, f"pid-{prev_pid}"),
                    prio=prev_prio,
                    part_id=prev_part,
                    start_ts=prev_start,
                    end_ts=max_ts,
                )
            )

    ipc_stats: list[IpcStat] = []
    for (c_pid, s_pid), lats in ipc_latencies.items():
        s_lats = sorted(lats)
        ipc_stats.append(
            IpcStat(
                client_pid=c_pid,
                client_name=proc_names.get(c_pid, f"pid-{c_pid}"),
                server_pid=s_pid,
                server_name=proc_names.get(s_pid, f"pid-{s_pid}"),
                count=len(s_lats),
                min_us=round(s_lats[0], 2),
                avg_us=round(sum(s_lats) / len(s_lats), 2),
                p95_us=round(_percentile(s_lats, 95.0), 2),
                max_us=round(s_lats[-1], 2),
            )
        )
    ipc_stats.sort(key=lambda s: s.p95_us, reverse=True)

    return AnalysisResult(
        total_events=len(events),
        duration_us=round(duration_us, 2),
        cpu_count=len(cpus),
        context_switches=context_switches,
        interrupt_count=interrupt_count,
        partitions=partitions,
        priority_inversions=inversions,
        aps_bankruptcies=bankruptcies,
        ipc_stats=ipc_stats,
        spans=spans,
        recommendations=_build_recommendations(inversions, bankruptcies, ipc_stats),
        kev_header=kev_header,
    )
