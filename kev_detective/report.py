"""Render a self-contained interactive HTML report with SVG swimlanes."""

from __future__ import annotations

import html
from .analyzer import AnalysisResult

_PALETTE = [
    "#38bdf8",
    "#34d399",
    "#a78bfa",
    "#fbbf24",
    "#f472b6",
    "#2dd4bf",
    "#fb923c",
]


def _color_for_pid(pid: int) -> str:
    return _PALETTE[pid % len(_PALETTE)]


def _build_svg_timeline(result: AnalysisResult) -> str:
    if not result.spans:
        return '<svg width="960" height="80" xmlns="http://www.w3.org/2000/svg"><text x="20" y="45" fill="#94a3b8">No CPU execution spans recorded.</text></svg>'

    min_ts = min(s.start_ts for s in result.spans)
    max_ts = max(s.end_ts for s in result.spans)
    span_ts = max(max_ts - min_ts, 1)

    cpus = sorted({s.cpu for s in result.spans})
    width = 980
    left_pad = 90
    right_pad = 24
    plot_w = width - left_pad - right_pad
    row_h = 44
    top_pad = 30
    height = top_pad + len(cpus) * row_h + 36

    parts: list[str] = [
        f'<svg viewBox="0 0 {width} {height}" width="100%" xmlns="http://www.w3.org/2000/svg" style="background:#0f172a;border-radius:8px;font-family:ui-monospace,monospace;">'
    ]

    # CPU rows
    for idx, cpu in enumerate(cpus):
        y = top_pad + idx * row_h
        parts.append(
            f'<rect x="{left_pad}" y="{y}" width="{plot_w}" height="{row_h - 8}" fill="#1e293b" rx="4"/>'
        )
        parts.append(
            f'<text x="14" y="{y + 22}" fill="#cbd5e1" font-size="12">CPU:{cpu:02d}</text>'
        )

    # Execution spans
    cpu_row = {cpu: idx for idx, cpu in enumerate(cpus)}
    for s in result.spans:
        x = left_pad + ((s.start_ts - min_ts) / span_ts) * plot_w
        w = max(2.0, ((s.end_ts - s.start_ts) / span_ts) * plot_w)
        y = top_pad + cpu_row[s.cpu] * row_h + 4
        h = row_h - 16
        color = _color_for_pid(s.pid)
        part_name = html.escape(result.partitions.get(s.part_id, f"Part-{s.part_id}"))
        tip = html.escape(
            f"{s.name} (pid:{s.pid}, prio:{s.prio}, APS:{part_name}) | {s.end_ts - s.start_ts} cyc"
        )
        parts.append(
            f'<rect x="{x:.1f}" y="{y}" width="{w:.1f}" height="{h}" fill="{color}" fill-opacity="0.85" rx="3"><title>{tip}</title></rect>'
        )
        if w > 48:
            label = html.escape(s.name[:12])
            parts.append(
                f'<text x="{x + 5:.1f}" y="{y + 18}" fill="#0f172a" font-size="11" font-weight="bold">{label}</text>'
            )

    # Priority inversion overlays
    for inv in result.priority_inversions:
        x = left_pad + ((inv.start_ts - min_ts) / span_ts) * plot_w
        w = max(3.0, ((inv.end_ts - inv.start_ts) / span_ts) * plot_w)
        tip = html.escape(
            f"PRIORITY INVERSION: {inv.high_name}(prio {inv.high_prio}) blocked on {inv.low_name}(prio {inv.low_prio}) for {inv.duration_us:.1f} us"
        )
        parts.append(
            f'<rect x="{x:.1f}" y="{top_pad - 6}" width="{w:.1f}" height="{len(cpus) * row_h + 4}" fill="#ef4444" fill-opacity="0.22" stroke="#ef4444" stroke-width="1.5"><title>{tip}</title></rect>'
        )

    # APS bankruptcy markers
    for bk in result.aps_bankruptcies:
        x = left_pad + ((bk.timestamp - min_ts) / span_ts) * plot_w
        tip = html.escape(f"APS BANKRUPTCY: {bk.part_name} (critical_us:{bk.critical_us})")
        parts.append(
            f'<line x1="{x:.1f}" y1="{top_pad - 12}" x2="{x:.1f}" y2="{height - 20}" stroke="#f59e0b" stroke-width="2.5" stroke-dasharray="4,3"><title>{tip}</title></line>'
        )
        parts.append(
            f'<text x="{x + 4:.1f}" y="{top_pad - 14}" fill="#fbbf24" font-size="11" font-weight="bold">APS BANKRUPT</text>'
        )

    parts.append("</svg>")
    return "\n".join(parts)


def render_html_report(result: AnalysisResult, title: str = "kev-detective QNX 8.0 Trace Report") -> str:
    """Render a standalone HTML diagnostic report."""
    inv_rows = "".join(
        f"<tr><td>{html.escape(i.high_name)} (pid:{i.high_pid}, p{i.high_prio})</td>"
        f"<td>{html.escape(i.low_name)} (pid:{i.low_pid}, p{i.low_prio})</td>"
        f"<td class='bad'>{i.duration_us:.2f} µs</td>"
        f"<td>{html.escape(i.reason)}</td></tr>"
        for i in result.priority_inversions
    ) or "<tr><td colspan='4' class='ok'>None detected</td></tr>"

    aps_rows = "".join(
        f"<tr><td>{b.part_id}</td><td>{html.escape(b.part_name)}</td>"
        f"<td>{b.timestamp}</td><td class='warn'>{b.critical_us} µs</td></tr>"
        for b in result.aps_bankruptcies
    ) or "<tr><td colspan='4' class='ok'>No APS bankruptcies detected</td></tr>"

    ipc_rows = "".join(
        f"<tr><td>{html.escape(s.client_name)} ({s.client_pid})</td>"
        f"<td>{html.escape(s.server_name)} ({s.server_pid})</td>"
        f"<td>{s.count}</td><td>{s.min_us}</td><td>{s.avg_us}</td><td>{s.p95_us}</td><td>{s.max_us}</td></tr>"
        for s in result.ipc_stats
    ) or "<tr><td colspan='7'>No MsgSend/MsgReply pairs recorded</td></tr>"

    recs_html = "".join(f"<li>{html.escape(r)}</li>" for r in result.recommendations)
    svg = _build_svg_timeline(result)

    header_strip = ""
    if result.kev_header is not None:
        hdr = result.kev_header
        machine_val = html.escape(hdr.machine or "unknown")
        cpu_val = html.escape(str(hdr.cpu_num) if hdr.cpu_num is not None else "unknown")
        cycles_val = html.escape(str(hdr.cycles_per_sec) if hdr.cycles_per_sec is not None else "unknown")
        header_strip = (
            '<div class="meta-strip">'
            f"<span><strong>TRACE_MACHINE:</strong> {machine_val}</span>"
            f"<span><strong>TRACE_CPU_NUM:</strong> {cpu_val}</span>"
            f"<span><strong>TRACE_CYCLES_PER_SEC:</strong> {cycles_val}</span>"
            "</div>"
        )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<title>{html.escape(title)}</title>
<style>
  body {{ margin:0; padding:24px; background:#020617; color:#e2e8f0; font-family:system-ui,-apple-system,sans-serif; }}
  h1 {{ margin:0 0 4px 0; font-size:24px; color:#38bdf8; }}
  .sub {{ color:#94a3b8; margin-bottom:20px; font-size:14px; }}
  .meta-strip {{ display:flex; flex-wrap:wrap; gap:16px; margin:-10px 0 20px 0; padding:8px 12px; background:#0f172a; border:1px solid #1e293b; border-radius:6px; font-size:13px; color:#cbd5e1; font-family:ui-monospace,monospace; }}
  .meta-strip strong {{ color:#38bdf8; }}
  .grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(170px,1fr)); gap:12px; margin-bottom:24px; }}
  .card {{ background:#0f172a; border:1px solid #1e293b; border-radius:8px; padding:14px; }}
  .card .k {{ font-size:12px; color:#94a3b8; text-transform:uppercase; }}
  .card .v {{ font-size:24px; font-weight:700; margin-top:4px; }}
  .bad {{ color:#f87171; font-weight:600; }}
  .warn {{ color:#fbbf24; font-weight:600; }}
  .ok {{ color:#34d399; font-weight:600; }}
  h2 {{ font-size:16px; margin:24px 0 10px 0; color:#f8fafc; border-bottom:1px solid #1e293b; padding-bottom:6px; }}
  table {{ width:100%; border-collapse:collapse; background:#0f172a; border-radius:8px; overflow:hidden; font-size:13px; }}
  th, td {{ padding:10px 12px; text-align:left; border-bottom:1px solid #1e293b; }}
  th {{ background:#1e293b; color:#cbd5e1; }}
  ul {{ background:#0f172a; border:1px solid #1e293b; border-radius:8px; padding:14px 28px; line-height:1.6; }}
</style>
</head>
<body>
  <h1>{html.escape(title)}</h1>
  <div class="sub">QNX 8.0 Kernel Trace Analysis — Priority Inversion, APS Starvation &amp; MsgSend IPC Profiler</div>
  {header_strip}
  <div class="grid">
    <div class="card"><div class="k">Total Events</div><div class="v">{result.total_events}</div></div>
    <div class="card"><div class="k">Duration</div><div class="v">{result.duration_us} µs</div></div>
    <div class="card"><div class="k">CPUs / Switches</div><div class="v">{result.cpu_count} / {result.context_switches}</div></div>
    <div class="card"><div class="k">Priority Inversions</div><div class="v {'bad' if result.priority_inversions else 'ok'}">{len(result.priority_inversions)}</div></div>
    <div class="card"><div class="k">APS Bankruptcies</div><div class="v {'warn' if result.aps_bankruptcies else 'ok'}">{len(result.aps_bankruptcies)}</div></div>
  </div>

  <h2>CPU &amp; APS Execution Swimlane (hover spans for details)</h2>
  {svg}

  <h2>Priority Inversion Chains</h2>
  <table><thead><tr><th>Blocked High-Prio Thread</th><th>Blocking Low-Prio Server</th><th>Duration</th><th>Detail</th></tr></thead><tbody>{inv_rows}</tbody></table>

  <h2>Adaptive Partitioning (APS) Bankruptcies</h2>
  <table><thead><tr><th>Part ID</th><th>Partition</th><th>Timestamp</th><th>Critical Budget Used</th></tr></thead><tbody>{aps_rows}</tbody></table>

  <h2>IPC Latency (MsgSend → MsgReply)</h2>
  <table><thead><tr><th>Client</th><th>Server</th><th>Count</th><th>Min (µs)</th><th>Avg (µs)</th><th>p95 (µs)</th><th>Max (µs)</th></tr></thead><tbody>{ipc_rows}</tbody></table>

  <h2>QNX 8.0 Remediation</h2>
  <ul>{recs_html}</ul>
</body>
</html>
"""
