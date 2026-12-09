"""Real source/artifact proofs and verifier lifecycle; no PHP/Node execution."""
from __future__ import annotations

import contextlib
import datetime
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import sf_evidence as ev
import sf_incremental as inc
import sf_timeline
import sf_verify


class IncrementalIntegrationTests(unittest.TestCase):
    feature = "FUTURE-001"
    report_name = "FUTURE-001-VERIFY-20261209-120000.md"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        outer = Path(tmp.name)
        self.root = outer / "repo"
        self.root.mkdir()
        self.git("init", "-q")
        self.git("config", "core.autocrlf", "false")
        for name in inc.CONFIGS:
            (self.root / name).write_bytes((ROOT / name).read_bytes())
        self.write(".gitignore", "/node_modules/\n/public/build/\n/docs/work/.run/\n")
        self.write("package.json", json.dumps({"scripts": {"build": "vue-tsc --noEmit && vite build"}}))
        self.write("phpunit.xml", '<phpunit><testsuites><testsuite name="Unit"><directory>tests/Unit</directory></testsuite>'
                   '<testsuite name="Feature"><directory>tests/Feature</directory></testsuite></testsuites></phpunit>')
        self.write("resources/js/app.ts", "const pages = import.meta.glob('./Pages/**/*.vue', { eager: true });")
        self.write("tests/Feature/ExampleTest.php", "<?php // synthetic test one\n")
        self.write("docs/work/features/FUTURE-001.md", "# FUTURE-001\nstatus: APPROVED\n\n## Gates\n"
                   + chr(96)*3 + "stockflash-gates\n[]\n" + chr(96)*3 + "\n")
        self.write("docs/work/CURRENT.md", "## Feature activa\n- FUTURE-001 — APPROVED\n")
        self.git("add", ".")
        self.git("-c", "user.name=QA", "-c", "user.email=qa@example.invalid", "commit", "-qm", "fixture")
        self.write("node_modules/.package-lock.json", '{"packages":{}}')
        self.write("public/build/manifest.json", '{"entry":"assets/main.js"}')
        self.write("public/build/assets/main.js", "original")
        tools = outer / "tools"
        tools.mkdir()
        for name in ("node", "npm"):
            (tools / name).write_text("synthetic executable marker", encoding="utf-8")
        # Only executable lookup is simulated; actual file stats, dependency
        # marker, config hashes, Git-visible fingerprint and output hashes run.
        patch = mock.patch.object(inc.shutil, "which", side_effect=lambda name: str(tools / name))
        patch.start()
        self.addCleanup(patch.stop)

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.root), *args], check=True, capture_output=True)

    def write(self, name, content):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def test_real_input_guards_and_artifact_hashes(self):
        before = inc.input_state(self.feature, self.root)
        report = self.write("docs/work/" + self.report_name,
                            "Veredicto: GATES_FAIL\n### G3-npm-build — PASS (exit=0, 8.5s)\n")
        self.assertTrue(inc.record(self.feature, before, report, self.root))
        proof = inc.load(self.feature, self.root)
        self.assertTrue(inc.valid_proof(self.feature, proof, self.root))
        self.write("tests/Feature/ExampleTest.php", "<?php // corrected test\n")
        self.assertTrue(inc.valid_proof(self.feature, proof, self.root))

        for name, content in (
            ("vite.config.ts", "unreviewed"),
            ("tsconfig.json", "{}"),
            ("postcss.config.js", "unreviewed"),
            ("resources/js/Other.ts", "import data from '../../tests/Example.php?raw';"),
            ("package.json", json.dumps({"scripts": {"build": "vue-tsc --noEmit && vite build", "prebuild": "echo changed"}})),
            ("public/hot", "http://localhost:5173"),
        ):
            with self.subTest(name=name):
                path = self.root / name
                original = path.read_bytes() if path.exists() else None
                self.write(name, content)
                self.assertFalse(inc.valid_proof(self.feature, proof, self.root))
                if original is None:
                    path.unlink()
                else:
                    path.write_bytes(original)
        self.assertTrue(inc.valid_proof(self.feature, proof, self.root))
        self.write("public/build/assets/main.js", "changed output")
        self.assertFalse(inc.valid_proof(self.feature, proof, self.root))
        self.write("public/build/assets/main.js", "original")
        self.assertTrue(inc.valid_proof(self.feature, proof, self.root))
        self.write("node_modules/.package-lock.json", '{"packages":{"changed":{}}}')
        self.assertFalse(inc.valid_proof(self.feature, proof, self.root))

    def test_verifier_reuses_only_original_build_and_then_whole_tree(self):
        calls = []
        fail_php = True
        def shell(cmd, timeout):
            calls.append(tuple(cmd))
            ok = not (cmd[:3] == ["php", "artisan", "test"] and fail_php)
            if cmd == ["npm", "run", "build"]:
                self.write("public/build/assets/main.js", "original")
            return {"cmd": " ".join(cmd), "exit": 0 if ok else 1, "ok": ok,
                    "elapsed_s": 0.1, "stdout": "", "stderr": ""}

        stamps = iter([datetime.datetime(2026, 12, 9, 12, 0, 0),
                       datetime.datetime(2026, 12, 9, 12, 1, 0),
                       datetime.datetime(2026, 12, 9, 12, 2, 0)])
        clock = SimpleNamespace(datetime=SimpleNamespace(now=lambda: next(stamps)))
        doc = {"label":"DOC","status":"NO_APLICA"}
        report_dir = self.root / "docs/work"
        with (mock.patch.object(sf_verify, "ROOT", self.root),
              mock.patch.object(sf_verify, "REPORT_DIR", report_dir),
              mock.patch.object(sf_verify, "datetime", clock),
              mock.patch.object(sf_verify, "run_shell", side_effect=shell),
              mock.patch.object(sf_verify, "guide_handoff", return_value=doc),
              mock.patch.object(sf_verify, "roadmap_handoff", return_value=doc),
              mock.patch.object(sf_timeline, "begin_span", return_value=None),
              mock.patch.object(sf_timeline, "record_gate"),
              mock.patch.object(sys, "argv", ["sf_verify.py", self.feature, "--reuse-evidence"]),
              contextlib.redirect_stdout(io.StringIO()) as output):
            self.assertEqual(sf_verify.main(), 1)
            self.assertIn(("npm", "run", "build"), calls)
            original = inc.load(self.feature, self.root)
            self.assertIsNotNone(original)
            self.assertEqual(original["report"], self.report_name)
            self.assertFalse(ev.check(self.feature, self.root)[0])

            calls.clear()
            fail_php = False
            self.write("tests/Feature/ExampleTest.php", "<?php // corrected test\n")
            self.assertEqual(sf_verify.main(), 0)
            self.assertNotIn(("npm", "run", "build"), calls)
            self.assertIn(("php", "artisan", "test"), calls)
            reused = inc.load(self.feature, self.root)
            self.assertEqual(reused["created_at"], original["created_at"])
            self.assertEqual(reused["report"], original["report"])
            report = report_dir / "FUTURE-001-VERIFY-20261209-120100.md"
            self.assertIn("### G3-npm-build — REUSED_PASS", report.read_text(encoding="utf-8"))
            self.assertTrue(ev.check(self.feature, self.root)[0])

            calls.clear()
            self.assertEqual(sf_verify.main(), 0)
            self.assertEqual(calls, [])
            self.assertIn("REUSED_PREVIOUS_EXECUTION", output.getvalue())

            self.write("public/build/assets/main.js", "tampered")
            self.assertEqual(sf_verify.main(), 0)
            self.assertIn(("npm", "run", "build"), calls)
            self.assertIn(("php", "artisan", "test"), calls)
            self.assertIn("### G3-npm-build — PASS", (report_dir /
                "FUTURE-001-VERIFY-20261209-120200.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
