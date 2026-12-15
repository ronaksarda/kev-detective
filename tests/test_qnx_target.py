import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
QNX_TARGET_DIR = ROOT / "qnx_target"
REPRO_C = QNX_TARGET_DIR / "repro_inversion.c"
MAKEFILE = QNX_TARGET_DIR / "Makefile"
CAPTURE_SH = QNX_TARGET_DIR / "capture.sh"


class TestQnxTarget(unittest.TestCase):
    def test_qnx_target_deliverables_exist(self) -> None:
        for path in (REPRO_C, MAKEFILE, CAPTURE_SH):
            self.assertTrue(path.is_file(), f"Missing QNX target deliverable: {path}")

    def test_repro_inversion_c_structure(self) -> None:
        self.assertTrue(REPRO_C.is_file(), f"Missing {REPRO_C}")
        source = REPRO_C.read_text(encoding="utf-8")

        required_tokens = [
            "<sys/neutrino.h>",
            "<sys/sched_aps.h>",
            "<sys/trace.h>",
            "ChannelCreate",
            "_NTO_CHF_FIXED_PRIORITY",
            "ConnectAttach",
            "MsgSend",
            "MsgReceive",
            "MsgReply",
            "TraceEvent",
            "_NTO_TRACE_INSERTUSRSTREVENT",
            "_NTO_TRACE_USERFIRST",
            "ThreadCtl",
            "_NTO_TCTL_RUNMASK",
            "SchedCtl",
            "SCHED_APS_CREATE_PARTITION",
            "SCHED_APS_LOOKUP",
            "SCHED_APS_JOIN_PARTITION",
            "SCHED_FIFO",
            "PTHREAD_EXPLICIT_SCHED",
        ]
        for token in required_tokens:
            self.assertIn(token, source, f"Missing required QNX construct in repro_inversion.c: {token}")

    def test_makefile_structure(self) -> None:
        self.assertTrue(MAKEFILE.is_file(), f"Missing {MAKEFILE}")
        content = MAKEFILE.read_text(encoding="utf-8")
        for token in ("qcc", "repro_inversion.c", "repro_inversion", "clean"):
            self.assertIn(token, content, f"Missing expected Makefile token: {token}")

    def test_capture_sh_structure(self) -> None:
        self.assertTrue(CAPTURE_SH.is_file(), f"Missing {CAPTURE_SH}")
        content = CAPTURE_SH.read_text(encoding="utf-8")
        self.assertTrue(content.startswith("#!/bin/sh"), "capture.sh must start with #!/bin/sh")
        for token in ("aps", "tracelogger", "traceprinter", "repro_inversion", "kev_detective"):
            self.assertIn(token, content, f"Missing expected capture.sh token: {token}")

    @unittest.skipIf(shutil.which("qcc") is None, "qcc not available in environment")
    def test_qcc_compile_repro_inversion(self) -> None:
        self.assertTrue(REPRO_C.is_file(), f"Missing {REPRO_C}")
        with tempfile.TemporaryDirectory() as tmp:
            out_bin = Path(tmp) / "repro_inversion"
            proc = subprocess.run(
                ["qcc", "-Wall", "-Wextra", "-O2", "-o", str(out_bin), str(REPRO_C)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            self.assertTrue(out_bin.is_file())


if __name__ == "__main__":
    unittest.main()
