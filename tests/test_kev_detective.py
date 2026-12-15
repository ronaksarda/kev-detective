import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from kev_detective.analyzer import analyze_events
from kev_detective.demo_gen import generate_buggy_trace, generate_clean_trace
from kev_detective.parser import parse_trace_text
from kev_detective.report import render_html_report


SAMPLE_TRACE = """\
# QNX traceprinter sample (wide mode)
t:0x00000000 CPU:00 SYSTEM :APS_NAME part:0 name:System
t:0x00000010 CPU:00 SYSTEM :APS_NAME part:1 name:SafetyCtrl
t:0x00000020 CPU:00 SYSTEM :APS_NEW_BUDGET part:1 budget:60 critical_us:5000
t:0x00000100 CPU:00 THREAD :THCREATE pid:100 tid:1 prio:10 part:0 name:logger_srv
t:0x00000200 CPU:00 THREAD :THCREATE pid:200 tid:1 prio:63 part:1 name:lidar_fusion
t:0x00001000 CPU:00 THREAD :THRUNNING pid:100 tid:1 prio:10 part:0
t:0x00002000 CPU:00 THREAD :THRUNNING pid:200 tid:1 prio:63 part:1
t:0x00002500 CPU:00 COMM   :SND_MESSAGE pid:200 tid:1 rcvid:0x10 server_pid:100
t:0x00002510 CPU:00 THREAD :THSEND pid:200 tid:1 prio:63 part:1
t:0x00003000 CPU:00 THREAD :THRUNNING pid:100 tid:1 prio:10 part:0
t:0x00006000 CPU:00 SYSTEM :APS_BANKRUPTCY part:1 critical_us:5200
t:0x00010000 CPU:00 COMM   :REPLY_MESSAGE pid:100 tid:1 rcvid:0x10 client_pid:200
t:0x00010100 CPU:00 THREAD :THRUNNING pid:200 tid:1 prio:63 part:1
"""


class TestKevDetective(unittest.TestCase):
    def test_parse_traceprinter_lines(self) -> None:
        events = parse_trace_text(SAMPLE_TRACE)
        self.assertEqual(len(events), 13)
        self.assertEqual(events[0].cls, "SYSTEM")
        self.assertEqual(events[0].event, "APS_NAME")
        self.assertEqual(events[0].params["name"], "System")
        self.assertEqual(events[6].cpu, 0)
        self.assertEqual(events[6].timestamp, 0x2000)
        self.assertEqual(events[7].cls, "COMM")
        self.assertEqual(events[7].event, "SND_MESSAGE")

    def test_detects_priority_inversion_and_aps_bankruptcy(self) -> None:
        events = parse_trace_text(SAMPLE_TRACE)
        result = analyze_events(events, cycles_per_us=1.0)

        self.assertGreaterEqual(len(result.priority_inversions), 1)
        inv = result.priority_inversions[0]
        self.assertEqual(inv.high_pid, 200)
        self.assertEqual(inv.low_pid, 100)
        self.assertGreater(inv.duration_us, 0.0)

        self.assertEqual(len(result.aps_bankruptcies), 1)
        self.assertEqual(result.aps_bankruptcies[0].part_id, 1)
        self.assertEqual(result.aps_bankruptcies[0].part_name, "SafetyCtrl")

        self.assertGreaterEqual(len(result.ipc_stats), 1)
        self.assertEqual(result.ipc_stats[0].client_pid, 200)
        self.assertEqual(result.ipc_stats[0].server_pid, 100)

    def test_clean_trace_has_zero_anomalies(self) -> None:
        trace = generate_clean_trace()
        events = parse_trace_text(trace)
        result = analyze_events(events, cycles_per_us=1.0)
        self.assertEqual(len(result.priority_inversions), 0)
        self.assertEqual(len(result.aps_bankruptcies), 0)

    def test_buggy_demo_trace_triggers_findings(self) -> None:
        trace = generate_buggy_trace()
        events = parse_trace_text(trace)
        result = analyze_events(events, cycles_per_us=1.0)
        self.assertGreaterEqual(len(result.priority_inversions), 1)
        self.assertGreaterEqual(len(result.aps_bankruptcies), 1)

    def test_html_report_self_contained(self) -> None:
        events = parse_trace_text(SAMPLE_TRACE)
        result = analyze_events(events, cycles_per_us=1.0)
        html = render_html_report(result, title="Unit Test Report")
        self.assertIn("<!DOCTYPE html>", html)
        self.assertIn("Priority Inversion", html)
        self.assertIn("SafetyCtrl", html)
        self.assertIn("<svg", html)

    def test_cli_strict_exits_nonzero_on_anomalies(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            trace_file = tmp_path / "buggy.txt"
            out_html = tmp_path / "out.html"
            trace_file.write_text(generate_buggy_trace(), encoding="utf-8")

            proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "kev_detective",
                    "analyze",
                    str(trace_file),
                    "-o",
                    str(out_html),
                    "--strict",
                    "--json",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 2)
            self.assertTrue(out_html.exists())
            payload = json.loads(proc.stdout)
            self.assertGreaterEqual(len(payload["priority_inversions"]), 1)


if __name__ == "__main__":
    unittest.main()
