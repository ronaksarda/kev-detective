import ast
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PKG_DIR = ROOT / "kev_detective"


def make_synthetic_kev(
    *,
    cycles_per_sec: str = "2000000000",
    cpu_num: str = "4",
    machine: str = "aarch64",
    sys_release: str = "8.0.0",
    little_endian: str = "TRUE",
    separator: bytes = b"\x00",
    space_after_colon: bool = False,
    include_markers: bool = True,
    payload: bytes = b"\x00\x01\x02\x03\xff\x00\xfe\x10\x00\x00\x00\x00",
) -> bytes:
    sep = ":: " if space_after_colon else "::"
    fields = [
        f"TRACE_CYCLES_PER_SEC{sep}{cycles_per_sec}".encode("ascii"),
        f"TRACE_CPU_NUM{sep}{cpu_num}".encode("ascii"),
        f"TRACE_MACHINE{sep}{machine}".encode("ascii"),
        f"TRACE_SYS_RELEASE{sep}{sys_release}".encode("ascii"),
        f"TRACE_LITTLE_ENDIAN{sep}{little_endian}".encode("ascii"),
    ]
    parts: list[bytes] = []
    if include_markers:
        parts.append(b"TRACE_HEADER_BEGIN")
    parts.extend(fields)
    if include_markers:
        parts.append(b"TRACE_HEADER_END")
    return separator.join(parts) + b"\x00" + payload


class TestKevHeader(unittest.TestCase):
    def test_parse_and_read_kev_header_extracts_fields(self) -> None:
        from kev_detective.parser import KevHeader, parse_kev_header, read_kev_header

        raw = make_synthetic_kev(space_after_colon=False)
        hdr = parse_kev_header(raw)
        self.assertIsInstance(hdr, KevHeader)
        self.assertEqual(hdr.cycles_per_sec, 2000000000)
        self.assertEqual(hdr.cpu_num, 4)
        self.assertEqual(hdr.machine, "aarch64")
        self.assertEqual(hdr.sys_release, "8.0.0")
        self.assertIs(hdr.little_endian, True)
        self.assertAlmostEqual(hdr.cycles_per_us, 2000.0)
        self.assertEqual(hdr.raw_fields.get("TRACE_MACHINE"), "aarch64")

        as_dict = hdr.to_dict()
        self.assertEqual(as_dict["cycles_per_sec"], 2000000000)
        self.assertEqual(as_dict["cpu_num"], 4)
        self.assertEqual(as_dict["machine"], "aarch64")
        self.assertAlmostEqual(float(as_dict["cycles_per_us"]), 2000.0)

        with tempfile.TemporaryDirectory() as tmp:
            kev_path = Path(tmp) / "capture.kev"
            kev_path.write_bytes(make_synthetic_kev(space_after_colon=True))
            file_hdr = read_kev_header(kev_path)
            self.assertEqual(file_hdr.cycles_per_sec, 2000000000)
            self.assertEqual(file_hdr.cpu_num, 4)
            self.assertEqual(file_hdr.machine, "aarch64")
            self.assertAlmostEqual(file_hdr.cycles_per_us, 2000.0)

            with self.assertRaises(FileNotFoundError):
                read_kev_header(Path(tmp) / "nonexistent.kev")

    def test_parse_kev_header_rejects_invalid_and_bounds_scan_to_64kib(self) -> None:
        from kev_detective.parser import parse_kev_header

        with self.assertRaises(ValueError):
            parse_kev_header(b"")

        with self.assertRaises(ValueError):
            parse_kev_header(b"\x00\x01\x02\x03NO_QNX_METADATA_HERE\xff\x00")

        # Metadata past 64 KiB boundary must NOT be scanned.
        past_limit = (b"\x00" * 65540) + make_synthetic_kev()
        with self.assertRaises(ValueError):
            parse_kev_header(past_limit)

        # Metadata inside first 64 KiB must succeed even with large binary tail.
        within_limit = make_synthetic_kev(payload=b"\x00\xab" * 50000)
        hdr = parse_kev_header(within_limit)
        self.assertEqual(hdr.cycles_per_sec, 2000000000)
        self.assertEqual(hdr.cpu_num, 4)
        self.assertEqual(hdr.machine, "aarch64")

    def test_is_kev_binary_classification(self) -> None:
        from kev_detective.parser import is_kev_binary

        self.assertTrue(is_kev_binary(make_synthetic_kev(), Path("trace.kev")))
        self.assertTrue(is_kev_binary(b"abc\x00def", Path("trace.txt")))
        self.assertTrue(is_kev_binary(b"TRACE_HEADER_BEGIN\nTRACE_CPU_NUM::4\n", None))

        # traceprinter text files must not be misclassified even if given a .kev suffix
        for sample in (
            b"t:0x00001000 CPU:00 THREAD :THRUNNING pid:1 tid:1 prio:10\n",
            b"# QNX traceprinter comment\nt:0x10 CPU:00 THREAD :THRUNNING pid:1 tid:1 prio:10\n",
            b"TRACEPRINTER output\n",
            b"-- HEADER --\nTRACE_CPU_NUM::4\n",
        ):
            self.assertFalse(is_kev_binary(sample, Path("misnamed.kev")))

    def test_load_trace_and_load_trace_file_behavior(self) -> None:
        from kev_detective.parser import TraceData, load_trace, load_trace_file

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            kev_file = tmp_path / "sample.kev"
            kev_file.write_bytes(make_synthetic_kev())

            data = load_trace(kev_file)
            self.assertIsInstance(data, TraceData)
            self.assertTrue(data.is_binary_kev)
            self.assertEqual(data.events, [])
            self.assertIsNotNone(data.kev_header)
            assert data.kev_header is not None
            self.assertEqual(data.kev_header.cycles_per_sec, 2000000000)
            self.assertEqual(data.kev_header.cpu_num, 4)
            self.assertEqual(data.kev_header.machine, "aarch64")

            with self.assertRaises(ValueError) as ctx:
                load_trace_file(kev_file)
            err_msg = str(ctx.exception)
            self.assertIn("2000000000", err_msg)
            self.assertIn("4", err_msg)
            self.assertIn("aarch64", err_msg)
            self.assertIn("traceprinter", err_msg)

            txt_file = tmp_path / "sample.txt"
            txt_file.write_text(
                "t:0x00001000 CPU:00 THREAD :THRUNNING pid:10 tid:1 prio:10 part:0\n",
                encoding="utf-8",
            )
            txt_data = load_trace(txt_file)
            self.assertFalse(txt_data.is_binary_kev)
            self.assertEqual(len(txt_data.events), 1)
            self.assertEqual(len(load_trace_file(txt_file)), 1)

    def test_cli_inspect_and_analyze_on_binary_kev(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            kev_file = tmp_path / "target.kev"
            kev_file.write_bytes(make_synthetic_kev())

            # inspect --json -> exit 0 with header JSON
            proc_json = subprocess.run(
                [sys.executable, "-m", "kev_detective", "inspect", str(kev_file), "--json"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc_json.returncode, 0, msg=proc_json.stderr)
            payload = json.loads(proc_json.stdout)
            self.assertEqual(payload["cycles_per_sec"], 2000000000)
            self.assertEqual(payload["cpu_num"], 4)
            self.assertEqual(payload["machine"], "aarch64")
            self.assertAlmostEqual(payload["cycles_per_us"], 2000.0)

            # inspect (human-readable) -> exit 0 and surfaces fields
            proc_text = subprocess.run(
                [sys.executable, "-m", "kev_detective", "inspect", str(kev_file)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc_text.returncode, 0, msg=proc_text.stderr)
            self.assertIn("2000000000", proc_text.stdout)
            self.assertIn("4", proc_text.stdout)
            self.assertIn("aarch64", proc_text.stdout)

            # analyze <fixture.kev> --json --strict -> exit 1 with kev_header + conversion_hint
            out_html = tmp_path / "should_not_pass.html"
            proc_analyze_json = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "kev_detective",
                    "analyze",
                    str(kev_file),
                    "-o",
                    str(out_html),
                    "--strict",
                    "--json",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc_analyze_json.returncode, 1, msg=proc_analyze_json.stderr)
            err_payload = json.loads(proc_analyze_json.stdout)
            self.assertTrue(err_payload["is_binary_kev"])
            self.assertEqual(err_payload["kev_header"]["cycles_per_sec"], 2000000000)
            self.assertEqual(err_payload["kev_header"]["cpu_num"], 4)
            self.assertEqual(err_payload["kev_header"]["machine"], "aarch64")
            self.assertIn("traceprinter", err_payload["conversion_hint"])
            self.assertIn("traceprinter", proc_analyze_json.stderr)

            # analyze <fixture.kev> --strict (non-json) -> exit 1 with header + traceprinter hint on stderr
            proc_analyze = subprocess.run(
                [sys.executable, "-m", "kev_detective", "analyze", str(kev_file), "--strict"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc_analyze.returncode, 1)
            self.assertIn("2000000000", proc_analyze.stderr)
            self.assertIn("aarch64", proc_analyze.stderr)
            self.assertIn("traceprinter", proc_analyze.stderr)

    def test_auto_derives_cycles_per_us_and_renders_header_in_html(self) -> None:
        from kev_detective.analyzer import analyze_events
        from kev_detective.parser import parse_kev_header, parse_trace_text
        from kev_detective.report import render_html_report

        trace_text = (
            "# TRACE_CYCLES_PER_SEC:: 2000000\n"
            "# TRACE_CPU_NUM:: 4\n"
            "# TRACE_MACHINE:: aarch64\n"
            "t:0x00000000 CPU:00 THREAD :THCREATE pid:10 tid:1 prio:20 part:0 name:worker\n"
            "t:0x00000000 CPU:00 THREAD :THRUNNING pid:10 tid:1 prio:20 part:0\n"
            "t:0x00002710 CPU:00 THREAD :THREADY pid:10 tid:1 prio:20 part:0\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            trace_file = tmp_path / "header_trace.txt"
            html_file = tmp_path / "report.html"
            trace_file.write_text(trace_text, encoding="utf-8")

            # Omitting --cycles-per-us auto-derives 2.0 cycles/us -> 10000 / 2.0 == 5000.0 us
            proc_auto = subprocess.run(
                [sys.executable, "-m", "kev_detective", "analyze", str(trace_file), "-o", str(html_file), "--json"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc_auto.returncode, 0, msg=proc_auto.stderr)
            auto_payload = json.loads(proc_auto.stdout)
            self.assertAlmostEqual(auto_payload["duration_us"], 5000.0)

            # Explicit --cycles-per-us 4.0 overrides header -> 10000 / 4.0 == 2500.0 us
            proc_override = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "kev_detective",
                    "analyze",
                    str(trace_file),
                    "-o",
                    str(html_file),
                    "--cycles-per-us",
                    "4.0",
                    "--json",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc_override.returncode, 0, msg=proc_override.stderr)
            override_payload = json.loads(proc_override.stdout)
            self.assertAlmostEqual(override_payload["duration_us"], 2500.0)

        hdr = parse_kev_header(make_synthetic_kev())
        events = parse_trace_text(trace_text)
        result = analyze_events(events, cycles_per_us=2.0, kev_header=hdr)
        html = render_html_report(result, title="Header Metadata Report")
        self.assertIn("aarch64", html)
        self.assertIn("2000000000", html)
        self.assertIn("4", html)

    def test_kev_detective_uses_stdlib_only_imports(self) -> None:
        allowed = set(sys.stdlib_module_names) | {"kev_detective"}
        for py_file in sorted(PKG_DIR.glob("*.py")):
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        self.assertIn(top, allowed, f"Non-stdlib import {alias.name!r} in {py_file.name}")
                elif isinstance(node, ast.ImportFrom):
                    if node.level > 0 or node.module is None:
                        continue
                    top = node.module.split(".")[0]
                    self.assertIn(top, allowed, f"Non-stdlib import {node.module!r} in {py_file.name}")


if __name__ == "__main__":
    unittest.main()
