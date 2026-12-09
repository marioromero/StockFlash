"""Regression tests for local, original-execution build proof."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import sf_evidence as ev
import sf_incremental as inc


class IncrementalTests(unittest.TestCase):
    feature = "FUTURE-001"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.git("init", "-q")
        self.write("tests/Feature/ExampleTest.php", "test one")
        self.write("resources/js/app.ts", "frontend")
        self.write("docs/work/marker.md", "notes")
        self.git("add", ".")
        self.git("-c", "user.name=QA", "-c", "user.email=qa@example.invalid", "commit", "-qm", "fixture")
        self.report = self.write("docs/work/FUTURE-001-VERIFY-20261208-120000.md",
                                 "Veredicto: GATES_FAIL\n### G3-npm-build — PASS (exit=0, 8.5s)\n")
        self.state = mock.patch.object(inc, "input_state", side_effect=lambda f, r: {
            "source": ev.fingerprint(f, r, build_scope=True), "runtime": {"fixture": 1}})
        self.state.start()
        self.addCleanup(self.state.stop)
        self.output = {"manifest.json": "one"}
        self.artifacts = mock.patch.object(inc, "artifacts", side_effect=lambda r: dict(self.output))
        self.artifacts.start()
        self.addCleanup(self.artifacts.stop)

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True)

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def stamp(self):
        self.assertTrue(inc.record(self.feature, inc.input_state(self.feature, self.root), self.report, self.root))
        return inc.load(self.feature, self.root)

    def valid(self, proof, **kwargs):
        return inc.valid_proof(self.feature, proof, self.root, **kwargs)

    def test_build_from_failed_full_attempt_can_be_reused_after_php_test_change(self):
        proof = self.stamp()
        whole = ev.fingerprint(self.feature, self.root)
        self.write("tests/Feature/ExampleTest.php", "test two")
        self.write("tests/Unit/NewTest.php", "new test")
        self.assertNotEqual(whole, ev.fingerprint(self.feature, self.root))
        self.assertTrue(self.valid(proof))

    def test_frontend_backend_docs_and_unknown_changes_invalidate(self):
        proof = self.stamp()
        for name in ("resources/js/app.ts", "app/Model.php", "docs/work/marker.md", "unknown.txt"):
            with self.subTest(name=name):
                path = self.root / name
                original = path.read_text() if path.exists() else None
                self.write(name, "changed")
                self.assertFalse(self.valid(proof))
                if original is None:
                    path.unlink()
                else:
                    self.write(name, original)

    def test_artifact_and_runtime_change_invalidate(self):
        proof = self.stamp()
        self.output["manifest.json"] = "changed"
        self.assertFalse(self.valid(proof))
        self.output["manifest.json"] = "one"
        with mock.patch.object(inc, "input_state", return_value={"runtime": "changed"}):
            self.assertFalse(self.valid(proof))

    def test_expiry_and_original_report_tampering(self):
        proof = self.stamp()
        self.assertFalse(self.valid(proof, now=proof["created_at"] + ev.MAX_AGE_SECONDS + 1))
        self.report.write_text(self.report.read_text() + "changed", encoding="utf-8")
        self.assertFalse(self.valid(proof))

    def test_reused_report_never_becomes_original(self):
        self.report.write_text("Veredicto: GATES_PASS\n### G3-npm-build — REUSED_PASS (exit=0, 0.0s)\n", encoding="utf-8")
        self.assertFalse(inc.record(self.feature, inc.input_state(self.feature, self.root), self.report, self.root))

    def test_aggregate_proof_keeps_original_expiry_and_dependency(self):
        proof = self.stamp()
        self.write("tests/Feature/ExampleTest.php", "fixed test")
        report = self.write("docs/work/FUTURE-001-VERIFY-20261208-120100.md",
                            "Veredicto: GATES_PASS\n### G3-npm-build — REUSED_PASS (exit=0, 0.0s)\n")
        self.assertTrue(ev.record_success(self.feature, ev.fingerprint(self.feature, self.root),
                                         report, self.root, reused_build=proof))
        whole = json.loads(ev._cache_path(self.feature, self.root).read_text())
        self.assertEqual(whole["created_at"], proof["created_at"])
        self.assertTrue(ev.check(self.feature, self.root)[0])
        self.report.unlink()
        self.assertEqual(ev.check(self.feature, self.root)[1], "REUSED_BUILD_UNVERIFIED")


if __name__ == "__main__":
    unittest.main()
