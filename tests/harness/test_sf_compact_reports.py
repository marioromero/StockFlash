"""Report compression keeps provenance and bounded diagnostics."""
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import sf_verify as verify


class CompactReportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.output = "x" * 2300 + "\nTests: 988 passed (10922 assertions)\nDuration: 32.4s\n"
        self.result = {"id": "STD-php-suite", "cmd": "php artisan test", "exit": 0,
                       "ok": True, "elapsed_s": 32.4, "stdout": self.output, "stderr": ""}
        self.doc = {"label": "DOC", "status": "OK"}
        self.patch = mock.patch.object(verify, "REPORT_DIR", self.root)
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def test_success_summary_and_local_checksum(self):
        path = verify.write_report("FUTURE-001", [self.result], "GATES_PASS", self.doc,
                                   self.doc, candidate={"head":"a"*40,"digest":"b"*64})
        text = path.read_text(encoding="utf-8")
        detail = self.root / ".run" / (path.stem + ".extracts.json")
        self.assertIn("Tests: 988 passed (10922 assertions)", text)
        self.assertIn("php artisan test", text)
        self.assertIn("Candidate fingerprint: " + "b"*64, text)
        self.assertIn(hashlib.sha256(detail.read_bytes()).hexdigest(), text)
        self.assertNotIn("x"*1500, text)
        self.assertEqual(json.loads(detail.read_text(encoding="utf-8"))[0]["stdout"].strip(), self.output.strip())

    def test_failure_preserves_diagnostics(self):
        result = dict(self.result, ok=False, exit=1)
        path = verify.write_report("FUTURE-001", [result], "GATES_FAIL", self.doc, self.doc)
        self.assertIn("x"*2000, path.read_text(encoding="utf-8"))
        self.assertFalse((self.root/".run").exists())

    def test_local_write_failure_preserves_old_extract(self):
        with mock.patch.object(verify, "_bounded_detail", return_value=None):
            path = verify.write_report("FUTURE-001", [self.result], "GATES_PASS", self.doc, self.doc)
        self.assertIn("x"*2000, path.read_text(encoding="utf-8"))

    def test_legacy_format_not_compacted(self):
        path = verify.write_report("POSSTATION-001", [self.result], "GATES_PASS", self.doc, self.doc)
        self.assertIn("x"*2000, path.read_text(encoding="utf-8"))
        self.assertFalse((self.root/".run").exists())


if __name__ == "__main__":
    unittest.main()
