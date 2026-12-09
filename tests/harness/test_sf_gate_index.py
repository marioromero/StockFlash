"""Read-only plan lookup and historical registry compatibility."""
import contextlib
import io
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import gates_legacy
import sf_verify
import sf_evidence
import sf_timeline


class GateIndexTests(unittest.TestCase):
    def lookup(self, *args):
        out = io.StringIO()
        with (mock.patch.object(sys, "argv", ["sf_verify.py", *args]),
              mock.patch.object(sf_verify, "run_shell") as shell,
              mock.patch.object(sf_verify, "gate_http_serve") as http,
              mock.patch.object(sf_verify, "write_report") as report,
              mock.patch.object(sf_evidence, "invalidate") as invalidate,
              mock.patch.object(sf_timeline, "begin_span") as span,
              contextlib.redirect_stdout(out)):
            rc = sf_verify.main()
            for action in (shell, http, report, invalidate, span):
                action.assert_not_called()
        return rc, out.getvalue()

    def test_mapping_keeps_existing_import_and_order(self):
        self.assertIs(sf_verify.GATES_BY_PACKET, gates_legacy.GATES_BY_PACKET)
        self.assertEqual(len(sf_verify.GATES_BY_PACKET["POSSTATION-001"]), 15)
        self.assertEqual(sf_verify.GATES_BY_PACKET["POSSTATION-001"][8]["cmd"],
                         ["php", "artisan", "test"])

    def test_compact_plan_excludes_inline_programs(self):
        rc, out = self.lookup("POSSTATION-001", "--describe-plan")
        self.assertEqual(rc, 0)
        self.assertEqual(len(out.splitlines()), 15)
        self.assertIn("PS9-suite-completa | mandatory | 1200s | php artisan test", out)
        self.assertNotIn("import pathlib", out)

    def test_single_exact_definition(self):
        rc, out = self.lookup("POSSTATION-001", "--show-gate", "PS3-rutas-middleware-dashboard-publicas")
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out), sf_verify.GATES_BY_PACKET["POSSTATION-001"][2])

    def test_unknown_packet_or_gate_is_failure(self):
        self.assertEqual(self.lookup("UNKNOWN-001", "--describe-plan")[0], 1)
        self.assertEqual(self.lookup("POSSTATION-001", "--show-gate", "UNKNOWN")[0], 1)


if __name__ == "__main__":
    unittest.main()
