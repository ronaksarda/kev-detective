"""Parse QNX traceprinter text output and read raw .kev binary TRACE_HEADER metadata."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger(__name__)

MAX_KEV_HEADER_BYTES = 65536

_KEV_BEGIN_MARKER = b"TRACE_HEADER_BEGIN"
_KEV_END_MARKER = b"TRACE_HEADER_END"
_KEV_FIELD_RE = re.compile(rb"TRACE_([A-Z0-9_]+)::([^\x00\r\n]*)")
_TEXT_PREFIXES = (b"t:", b"#", b"TRACEPRINTER", b"-- HEADER")

# Matches: t:0x00002000 CPU:00 THREAD :THRUNNING pid:200 tid:1 prio:63 ...
_LINE_RE = re.compile(
    r"^\s*t:(?P<ts>(?:0x)?[0-9a-fA-F]+)\s+"
    r"CPU:(?P<cpu>\d+)\s+"
    r"(?P<cls>[A-Z_]+)\s*:\s*(?P<event>[A-Z0-9_]+)"
    r"(?:\s+(?P<rest>.*))?$"
)
_KV_RE = re.compile(r"([A-Za-z0-9_]+):(\S+)")


def _parse_positive_int(raw_val: str | None) -> int | None:
    if not raw_val:
        return None
    text = raw_val.strip()
    try:
        value = int(text, 16) if text.lower().startswith("0x") else int(text, 10)
    except ValueError:
        return None
    return value if value > 0 else None


def _parse_bool(raw_val: str | None) -> bool | None:
    if not raw_val:
        return None
    norm = raw_val.strip().upper()
    if norm in ("TRUE", "1"):
        return True
    if norm in ("FALSE", "0"):
        return False
    return None


@dataclass(slots=True)
class KevHeader:
    """Metadata extracted from a QNX TRACE_HEADER block."""

    cycles_per_sec: int | None = None
    cpu_num: int | None = None
    machine: str | None = None
    sysname: str | None = None
    sys_release: str | None = None
    nodename: str | None = None
    little_endian: bool | None = None
    raw_fields: dict[str, str] = field(default_factory=dict)

    @property
    def cycles_per_us(self) -> float | None:
        if self.cycles_per_sec is not None and self.cycles_per_sec > 0:
            return self.cycles_per_sec / 1_000_000.0
        return None

    def to_dict(self) -> dict[str, object]:
        return {
            "cycles_per_sec": self.cycles_per_sec,
            "cpu_num": self.cpu_num,
            "machine": self.machine,
            "cycles_per_us": self.cycles_per_us,
            "sysname": self.sysname,
            "sys_release": self.sys_release,
            "nodename": self.nodename,
            "little_endian": self.little_endian,
            "raw_fields": dict(self.raw_fields),
        }


@dataclass(slots=True)
class TraceEvent:
    """Single parsed QNX kernel trace event."""

    timestamp: int
    cpu: int
    cls: str
    event: str
    params: dict[str, str] = field(default_factory=dict)

    def get_int(self, key: str, default: int | None = None) -> int | None:
        raw = self.params.get(key)
        if raw is None:
            return default
        try:
            return int(raw, 16) if raw.startswith(("0x", "0X")) else int(raw)
        except ValueError:
            return default


@dataclass(slots=True)
class TraceData:
    """Loaded trace content paired with optional extracted KevHeader metadata."""

    events: list[TraceEvent] = field(default_factory=list)
    kev_header: KevHeader | None = None
    is_binary_kev: bool = False


def is_kev_binary(raw: bytes, path: Path | None = None) -> bool:
    """Return True when raw bytes/path represent a binary QNX .kev capture rather than traceprinter text."""
    head = raw[:4096]
    if b"\x00" in head or _KEV_BEGIN_MARKER in head:
        return True
    if path is not None and path.suffix.lower() == ".kev" and not raw.lstrip().startswith(_TEXT_PREFIXES):
        return True
    return False


def parse_kev_header(raw: bytes) -> KevHeader:
    """Extract QNX TRACE_<KEY>::<VALUE> metadata from the first 64 KiB of a trace buffer."""
    window = raw[:MAX_KEV_HEADER_BYTES]
    begin_idx = window.find(_KEV_BEGIN_MARKER)
    end_idx = window.find(_KEV_END_MARKER)
    if begin_idx != -1 and end_idx != -1 and begin_idx < end_idx:
        scan_slice = window[begin_idx + len(_KEV_BEGIN_MARKER) : end_idx]
    else:
        scan_slice = window

    raw_fields: dict[str, str] = {}
    for key_bytes, val_bytes in _KEV_FIELD_RE.findall(scan_slice):
        key = f"TRACE_{key_bytes.decode('ascii')}"
        val = val_bytes.decode("utf-8", errors="replace").strip()
        raw_fields[key] = val

    if not raw_fields:
        raise ValueError("No QNX TRACE_*:: header metadata found within first 64 KiB.")

    return KevHeader(
        cycles_per_sec=_parse_positive_int(raw_fields.get("TRACE_CYCLES_PER_SEC")),
        cpu_num=_parse_positive_int(raw_fields.get("TRACE_CPU_NUM")),
        machine=raw_fields.get("TRACE_MACHINE") or None,
        sysname=raw_fields.get("TRACE_SYSNAME") or None,
        sys_release=raw_fields.get("TRACE_SYS_RELEASE") or None,
        nodename=raw_fields.get("TRACE_NODENAME") or None,
        little_endian=_parse_bool(raw_fields.get("TRACE_LITTLE_ENDIAN")),
        raw_fields=raw_fields,
    )


def read_kev_header(path: str | Path) -> KevHeader:
    """Read up to 64 KiB from path and parse its QNX TRACE_HEADER metadata."""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Trace file not found: {p}")

    with p.open("rb") as fh:
        prefix = fh.read(MAX_KEV_HEADER_BYTES)
    return parse_kev_header(prefix)


def parse_trace_text(text: str) -> list[TraceEvent]:
    """Parse QNX traceprinter text lines into chronological TraceEvent objects."""
    events: list[TraceEvent] = []
    for line_no, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        match = _LINE_RE.match(stripped)
        if not match:
            logger.debug("Skipped unparsed trace line %d", line_no)
            continue

        ts_raw = match.group("ts")
        ts = int(ts_raw, 16) if ts_raw.startswith(("0x", "0X")) else int(ts_raw)
        rest = match.group("rest") or ""
        params = {k: v for k, v in _KV_RE.findall(rest)}
        events.append(
            TraceEvent(
                timestamp=ts,
                cpu=int(match.group("cpu")),
                cls=match.group("cls"),
                event=match.group("event"),
                params=params,
            )
        )
    events.sort(key=lambda e: e.timestamp)
    return events


def load_trace(path: str | Path) -> TraceData:
    """Load a traceprinter text file or inspect a binary .kev capture header."""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Trace file not found: {p}")

    with p.open("rb") as fh:
        prefix = fh.read(MAX_KEV_HEADER_BYTES)

    if is_kev_binary(prefix, p):
        header = parse_kev_header(prefix)
        return TraceData(events=[], kev_header=header, is_binary_kev=True)

    raw = p.read_bytes() if len(prefix) == MAX_KEV_HEADER_BYTES else prefix
    try:
        header: KevHeader | None = parse_kev_header(prefix)
    except ValueError:
        header = None

    events = parse_trace_text(raw.decode("utf-8", errors="replace"))
    return TraceData(events=events, kev_header=header, is_binary_kev=False)


def _format_header_summary(header: KevHeader | None) -> str:
    if header is None:
        return "no header fields"
    parts: list[str] = []
    if header.cycles_per_sec is not None:
        parts.append(f"TRACE_CYCLES_PER_SEC={header.cycles_per_sec}")
    if header.cpu_num is not None:
        parts.append(f"TRACE_CPU_NUM={header.cpu_num}")
    if header.machine is not None:
        parts.append(f"TRACE_MACHINE={header.machine}")
    return ", ".join(parts) if parts else "no core header fields"


def load_trace_file(path: str | Path) -> list[TraceEvent]:
    """Load a traceprinter text dump (or detect binary .kev and instruct conversion)."""
    p = Path(path)
    data = load_trace(p)
    if data.is_binary_kev:
        summary = _format_header_summary(data.kev_header)
        raise ValueError(
            f"Binary .kev detected ({p.name}; {summary}). "
            f"Run `traceprinter -f {p.name} -o trace.txt` on QNX SDP 8.0 and pass trace.txt."
        )

    return data.events
