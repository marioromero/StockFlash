"""Synthetic tests for conservative administrative CI reuse."""
import datetime as dt
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import sf_ci_impact as ci


def raw(path, old="100644", new="100644", status="M"):
    return f":{old} {new} 1111111 2222222 {status}\0{path}\0".encode()


class ImpactTests(unittest.TestCase):
    head = "a" * 40
    parent = "b" * 40
    now = dt.datetime(2026, 12, 8, tzinfo=dt.timezone.utc)

    def run_record(self):
        return {"id": 42, "head_sha": self.parent, "head_branch": "main", "event": "push",
                "status": "completed", "conclusion": "success", "path": ".github/workflows/ci.yml",
                "updated_at": self.now.isoformat()}

    def jobs(self):
        return [{"name": name, "conclusion": "success",
                 "steps": [{"name": step, "conclusion": "success"} for step in steps]}
                for name, steps in ci.FULL_JOBS.items()]

    def test_narrow_administrative_paths(self):
        self.assertTrue(ci.admin_diff(raw("docs/work/CURRENT.md")
            + raw("docs/work/features/NEW-001.md", old="000000", status="A")
            + raw("docs/work/NEW-001-REVIEW-20261208-1234.md")))
        for path in ("docs/work/GUIA-HTML-ESTADO.md", "docs/work/ROADMAP-HTML-ESTADO.md",
                     "public/docs/index.html", "resources/roadmap/index.html",
                     "resources/js/app.ts", "tests/Unit/ExampleTest.php", "AGENTS.md",
                     ".github/workflows/ci.yml", "docs/product/contract.md",
                     "docs/work/features/nested/NEW-001.md"):
            with self.subTest(path=path):
                self.assertFalse(ci.admin_diff(raw("docs/work/CURRENT.md") + raw(path)))

    def test_modes_deletions_invalid_and_empty_diffs(self):
        for data in (b"", b"\0", b"bad", raw("docs/work/CURRENT.md", new="120000"),
                     raw("docs/work/CURRENT.md", new="000000", status="D"),
                     raw("docs/work/CURRENT.md", new="100755")):
            self.assertFalse(ci.admin_diff(data))

    def test_exact_parent_push_and_recent_full_execution(self):
        self.assertTrue(ci.full_run(self.run_record(), self.parent, self.now))
        for change in ({"head_sha": self.head}, {"event": "pull_request"},
                       {"conclusion": "failure"}, {"updated_at": "2026-12-01T00:00:00Z"},
                       {"path": ".github/workflows/other.yml"}):
            self.assertFalse(ci.full_run(dict(self.run_record(), **change), self.parent, self.now))
        self.assertTrue(ci.full_jobs(self.jobs()))
        jobs = self.jobs()
        jobs[0]["conclusion"] = "skipped"
        self.assertFalse(ci.full_jobs(jobs))
        jobs = self.jobs()
        jobs[1]["steps"][0]["conclusion"] = "skipped"
        self.assertFalse(ci.full_jobs(jobs))

    def test_decision_never_reuses_a_skipped_parent(self):
        with mock.patch.object(ci, "git", side_effect=[
            self.head.encode(), self.parent.encode(), raw("docs/work/CURRENT.md")
        ]), mock.patch.object(ci, "api", side_effect=[
            {"workflow_runs": [self.run_record()]}, {"jobs": self.jobs()}
        ]):
            self.assertEqual(ci.decide("owner/repo", self.head, self.parent, self.now)[0], 42)
        jobs = self.jobs()
        jobs[0]["conclusion"] = "skipped"
        with mock.patch.object(ci, "git", side_effect=[
            self.head.encode(), self.parent.encode(), raw("docs/work/CURRENT.md")
        ]), mock.patch.object(ci, "api", side_effect=[
            {"workflow_runs": [self.run_record()]}, {"jobs": jobs}
        ]):
            self.assertEqual(ci.decide("owner/repo", self.head, self.parent, self.now),
                             (None, "parent CI job/step signature or execution mismatch"))

    def test_multi_commit_or_mixed_changes_do_not_query_api(self):
        with mock.patch.object(ci, "git", side_effect=[self.head.encode(), b"c" * 40]), \
                mock.patch.object(ci, "api") as api:
            self.assertIsNone(ci.decide("owner/repo", self.head, self.parent, self.now)[0])
            api.assert_not_called()
        with mock.patch.object(ci, "git", side_effect=[
            self.head.encode(), self.parent.encode(), raw("app/Model.php")
        ]), mock.patch.object(ci, "api") as api:
            self.assertIsNone(ci.decide("owner/repo", self.head, self.parent, self.now)[0])
            api.assert_not_called()


if __name__ == "__main__":
    unittest.main()
