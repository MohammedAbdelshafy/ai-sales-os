"""CLI tests for the offline client success review."""
import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from ai_sales_os.cli import main

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / "samples" / "clients.csv"


class TestClientSuccessCli(unittest.TestCase):
    def test_sample_generates_reports(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            stdout = io.StringIO()
            with redirect_stdout(stdout):
                code = main([
                    "client-success", "--clients", str(SAMPLE), "--out", str(out),
                    "--run-date", "2026-12-21",
                ])
            self.assertEqual(code, 0)
            self.assertTrue((out / "client_health.csv").is_file())
            self.assertTrue((out / "client_actions.csv").is_file())
            self.assertTrue((out / "client_success.md").is_file())
            self.assertIn("reviewed 3 clients", stdout.getvalue())

    def test_invalid_date_does_not_create_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            stderr = io.StringIO()
            with redirect_stderr(stderr):
                code = main([
                    "client-success", "--clients", str(SAMPLE), "--out", str(out),
                    "--run-date", "2026-99-99",
                ])
            self.assertEqual(code, 2)
            self.assertFalse(out.exists())
            self.assertIn("YYYY-MM-DD", stderr.getvalue())

    def test_missing_file_returns_clean_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            stderr = io.StringIO()
            with redirect_stderr(stderr):
                code = main([
                    "client-success", "--clients", str(Path(tmp) / "missing.csv"),
                    "--out", str(Path(tmp) / "out"), "--run-date", "2026-12-21",
                ])
            self.assertEqual(code, 2)
            self.assertIn("cannot read clients", stderr.getvalue())
            self.assertNotIn("Traceback", stderr.getvalue())


if __name__ == "__main__":
    unittest.main()
