import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import kev_detective
from kev_detective.demo_gen import generate_clean_trace

ROOT = Path(__file__).resolve().parent.parent
CI_YML = ROOT / ".github" / "workflows" / "ci.yml"
GITIGNORE = ROOT / ".gitignore"


class TestCiAndCleanup(unittest.TestCase):
    def test_ci_workflow_exists_and_runs_unittest_and_strict_gate(self) -> None:
        self.assertTrue(CI_YML.is_file(), f"Missing CI workflow: {CI_YML}")
        content = CI_YML.read_text(encoding="utf-8")
        self.assertIn("python -m unittest discover -s tests -v", content)
        self.assertIn("python -m kev_detective", content)
        self.assertIn("--strict", content)

    def test_init_does_not_define_unused_version(self) -> None:
        self.assertFalse(
            hasattr(kev_detective, "__version__"),
            "kev_detective/__init__.py must not define unused __version__",
        )

    def test_gitignore_ignores_generated_artifacts(self) -> None:
        self.assertTrue(GITIGNORE.is_file(), f"Missing {GITIGNORE}")
        content = GITIGNORE.read_text(encoding="utf-8")
        for entry in ("demo_report.html", "demo_trace.txt", "__pycache__/"):
            self.assertIn(entry, content, f".gitignore must contain {entry}")

    def test_cli_strict_gate_exits_zero_on_clean_trace(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            clean_trace = tmp_path / "clean_trace.txt"
            out_html = tmp_path / "clean_report.html"
            clean_trace.write_text(generate_clean_trace(), encoding="utf-8")

            proc = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "kev_detective",
                    "analyze",
                    str(clean_trace),
                    "-o",
                    str(out_html),
                    "--strict",
                    "--json",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            self.assertTrue(out_html.is_file())
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["priority_inversions"], [])
            self.assertEqual(payload["aps_bankruptcies"], [])


if __name__ == "__main__":
    unittest.main()
