"""Regression tests: new packet plans, legacy compatibility, existing coverage."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from sf_gate_plan import resolve_plan, check_packet, php_suite_command
from sf_gate_policy import check_final_plan
from gates_legacy import GATES_BY_PACKET


class DeclarativePlanTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.packet = self.root / "docs/work/features/FUTURE-001.md"
        self.packet.parent.mkdir(parents=True)
        (self.root / "phpunit.xml").write_text(
            '<phpunit><testsuites><testsuite name="Unit"><directory>tests/Unit</directory></testsuite>'
            '<testsuite name="Feature"><directory>tests/Feature</directory></testsuite></testsuites></phpunit>',
            encoding="utf-8",
        )
        self.scripts("vue-tsc --noEmit && vite build")
        (self.root / "docs/work/CURRENT.md").write_text(
            "## Feature activa\n- **FUTURE-001 — APPROVED**\n\n## Estados por feature\n",
            encoding="utf-8",
        )

    def scripts(self, build):
        (self.root / "package.json").write_text(json.dumps({"scripts": {
            "build": build, "typecheck": "vue-tsc --noEmit",
        }}), encoding="utf-8")

    def write(self, entries, status="APPROVED"):
        self.packet.write_text("# FUTURE-001\nstatus: " + status +
            "\n## Gates\n" + chr(96)*3 + "stockflash-gates\n" +
            json.dumps(entries) + "\n" + chr(96)*3 + "\n", encoding="utf-8")

    def plan(self):
        return resolve_plan("FUTURE-001", self.root, GATES_BY_PACKET)

    @staticmethod
    def extra(gid="EX-check", cmd=None):
        return {"id": gid, "kind": "shell", "cmd": cmd or ["python", "check.py"],
                "mandatory": True, "timeout_s": 60}

    def test_common_controls_without_editing_engine(self):
        self.write([])
        plan = self.plan()
        self.assertEqual([g["id"] for g in plan],
                         ["STD-packet", "STD-contracts", "STD-diff", "G3-npm-build", "STD-php-suite"])
        self.assertEqual(check_final_plan("FUTURE-001", plan, self.root), [])

    def test_parallel_selection_requires_matching_reviewed_installed_package(self):
        self.write([])
        self.assertEqual(php_suite_command(self.root), ["php", "artisan", "test"])
        record = {"name":"brianium/paratest","version":"v7.20.0","source":{"reference":"reviewed"}}
        (self.root / "composer.lock").write_text(json.dumps({"packages-dev":[record]}))
        installed = self.root / "vendor/composer/installed.json"
        installed.parent.mkdir(parents=True)
        installed.write_text(json.dumps({"packages":[record]}))
        binary = self.root / "vendor/brianium/paratest/bin/paratest"
        binary.parent.mkdir(parents=True)
        binary.touch()
        self.assertEqual(self.plan()[-1]["cmd"],
                         ["php","artisan","test","--parallel","--processes=4"])
        self.assertEqual(check_final_plan("FUTURE-001", self.plan(), self.root), [])
        installed.write_text(json.dumps({"packages":[dict(record, version="v7.21.0")]}))
        self.assertEqual(self.plan()[-1]["cmd"], ["php","artisan","test"])
        installed.write_text("not json")
        self.assertEqual(self.plan()[-1]["cmd"], ["php","artisan","test"])

    def test_extra_phases_and_http(self):
        post = dict(self.extra("EX-post"), phase="post")
        http = {"id":"EX-http", "kind":"http_serve", "mandatory":True, "timeout_s":90}
        self.write([self.extra(), post, http])
        ids = [g["id"] for g in self.plan()]
        self.assertLess(ids.index("EX-check"), ids.index("G3-npm-build"))
        self.assertLess(ids.index("G3-npm-build"), ids.index("EX-post"))
        self.assertLess(ids.index("G3-npm-build"), ids.index("EX-http"))

    def test_untyped_build_preserves_real_typecheck(self):
        self.scripts("vite build")
        self.write([])
        self.assertIn("STD-typecheck", [g["id"] for g in self.plan()])
        self.assertEqual(check_final_plan("FUTURE-001", self.plan(), self.root), [])

    def test_duplicate_commands_rejected_by_existing_policy(self):
        self.write([self.extra(cmd=["php", "artisan", "test"])])
        self.assertIn("FULL_PHP_SUITE_REQUIRED_ONCE",
                      check_final_plan("FUTURE-001", self.plan(), self.root))

    def test_missing_malformed_and_duplicate_gate_ids_fail(self):
        self.packet.write_text("# no declaration", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.plan()
        for entries in ({}, [self.extra("STD-diff")], [self.extra(), self.extra()],
                        [dict(self.extra(), timeout_s=True)]):
            with self.subTest(entries=entries):
                self.write(entries)
                with self.assertRaises(ValueError):
                    self.plan()

    def test_legacy_plans_are_exact_original_objects(self):
        self.assertIs(resolve_plan("POSSTATION-001", self.root, GATES_BY_PACKET),
                      GATES_BY_PACKET["POSSTATION-001"])

    def test_packet_preflight_preserves_approval_and_protected_paths(self):
        self.write([])
        with mock.patch("sf_gate_plan.subprocess.run") as git:
            git.return_value.returncode = 0
            git.return_value.stdout = ""
            self.assertTrue(check_packet(self.root, "FUTURE-001"))
            git.return_value.stdout = " M AGENTS.md\n"
            self.assertFalse(check_packet(self.root, "FUTURE-001"))
            self.write([], "DRAFT")
            self.assertFalse(check_packet(self.root, "FUTURE-001"))


if __name__ == "__main__":
    unittest.main()
