"""Regression tests for fail-fast verification; no PHP, Node, Git, or real DB."""
from __future__ import annotations

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import sf_verify
import sf_evidence
import sf_timeline


class FailFastTests(unittest.TestCase):
    def run_plan(self, gates, failures=(), extra_args=(), source_changes=False):
        feature = "TEST-001"
        guide = {"label": "GUIA", "status": "GUIA_ACTUALIZADA"}
        roadmap = {"label": "ROADMAP", "status": "ROADMAP_ACTUALIZADA"}
        calls = []
        reports = []

        def shell(cmd, timeout):
            name = cmd[0]
            calls.append(name)
            ok = name not in failures
            return {"cmd": name, "exit": 0 if ok else 1, "ok": ok,
                    "elapsed_s": 0.1, "stdout": "", "stderr": ""}

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            original_report = sf_verify.write_report

            def report(packet, results, verdict, guide, roadmap):
                path = original_report(packet, results, verdict, guide, roadmap)
                reports.append((results, verdict, path.read_text(encoding="utf-8")))
                return path

            with (mock.patch.object(sf_verify, "ROOT", root),
                  mock.patch.object(sf_verify, "REPORT_DIR", root),
                  mock.patch.dict(sf_verify.GATES_BY_PACKET, {feature: gates}),
                  mock.patch.object(sf_verify, "run_shell", side_effect=shell),
                  mock.patch.object(sf_verify, "gate_http_serve") as http,
                  mock.patch.object(sf_verify, "guide_handoff", return_value=guide),
                  mock.patch.object(sf_verify, "roadmap_handoff", return_value=roadmap),
                  mock.patch.object(sf_verify, "write_report", side_effect=report),
                  mock.patch.object(sf_evidence, "invalidate") as invalidate,
                  mock.patch.object(sf_evidence, "fingerprint", side_effect=[{"fixture": True}, {"fixture": not source_changes}]),
                  mock.patch.object(sf_evidence, "record_success", return_value=True) as proof,
                  mock.patch.object(sf_timeline, "begin_span", return_value=None),
                  mock.patch.object(sf_timeline, "record_gate") as timed,
                  mock.patch.object(sys, "argv", ["sf_verify.py", feature, *extra_args]),
                  contextlib.redirect_stdout(io.StringIO())):
                rc = sf_verify.main()
                invalidate.assert_called_once()
                http.assert_not_called()
                timed_ids = [c.args[1] for c in timed.call_args_list]
                proof_written = proof.called
        results, verdict, report_text = reports[0]
        return rc, calls, results, verdict, report_text, timed_ids, proof_written

    @staticmethod
    def gate(name, mandatory=True):
        return {"id": name, "kind": "shell", "cmd": [name],
                "mandatory": mandatory, "timeout_s": 1}

    def test_mandatory_failure_blocks_remaining_gates_and_proof(self):
        gates = [self.gate("STATIC"), self.gate("PHP"),
                 {"id": "HTTP", "kind": "http_serve", "mandatory": True,
                  "timeout_s": 1}]
        rc, calls, results, verdict, report, timed, proof = self.run_plan(gates, ["STATIC"])
        self.assertEqual((rc, calls, verdict, timed, proof),
                         (1, ["STATIC"], "GATES_FAIL", ["STATIC"], False))
        self.assertEqual([r.get("not_run", False) for r in results], [False, True, True])
        self.assertIn("### PHP — NOT_RUN", report)
        self.assertIn("### HTTP — NOT_RUN", report)
        self.assertNotIn("### PHP — PASS", report)

    def test_optional_failure_does_not_stop_mandatory_gates(self):
        gates = [self.gate("OPTIONAL", False), self.gate("PHP")]
        rc, calls, results, verdict, report, timed, proof = self.run_plan(gates, ["OPTIONAL"])
        self.assertEqual((rc, calls, verdict, timed, proof),
                         (0, ["OPTIONAL", "PHP"], "GATES_PASS", ["OPTIONAL", "PHP"], True))

    def test_success_executes_every_gate_in_declared_order(self):
        gates = [self.gate("STATIC"), self.gate("PHP"), self.gate("BUILD")]
        rc, calls, results, verdict, report, timed, proof = self.run_plan(gates)
        self.assertEqual((rc, calls, verdict, timed, proof),
                         (0, ["STATIC", "PHP", "BUILD"], "GATES_PASS",
                          ["STATIC", "PHP", "BUILD"], True))
        self.assertTrue(all(r["ok"] for r in results))

    def test_source_change_during_successful_gates_blocks_verdict_and_proof(self):
        rc, calls, results, verdict, report, timed, proof = self.run_plan(
            [self.gate("STATIC"), self.gate("PHP")], source_changes=True)
        self.assertEqual((rc, calls, verdict, proof), (1, ["STATIC", "PHP"], "GATES_FAIL", False))
        self.assertTrue(all(r["ok"] for r in results))
        self.assertIn("Veredicto: **GATES_FAIL**", report)

    def test_explicit_no_build_cannot_pass_or_write_proof(self):
        gates = [self.gate("G3-build"), self.gate("LATER")]
        rc, calls, results, verdict, report, timed, proof = self.run_plan(
            gates, extra_args=["--no-build"])
        self.assertEqual((rc, calls, verdict, timed, proof),
                         (1, [], "GATES_FAIL", [], False))
        self.assertTrue(all(r.get("not_run") for r in results))


if __name__ == "__main__":
    unittest.main()
