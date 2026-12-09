#!/usr/bin/env python3
"""Bounded administrative-only CI proof; uncertainty always runs full CI."""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import subprocess
from pathlib import Path

SHA = re.compile(r"[0-9a-f]{40}")
PACKET = re.compile(r"docs/work/features/[A-Z0-9][A-Z0-9-]{2,63}\.md")
REPORT = re.compile(
    r"docs/work/[A-Z0-9][A-Z0-9-]{2,63}-(?:VERIFY|REVIEW|EXTERNAL-REVIEW|NOTES|CLOSURE)-"
    r"[0-9]{8}(?:-[0-9]{4}(?:[0-9]{2})?)?\.md"
)
FULL_JOBS = {
    "PHP 8.3 test": ("Run PHP tests",),
    "Node 24 typecheck + build + smoke": ("Typecheck and build frontend", "Serve and check GET /"),
    "Harness Python telemetry tests": ("Run telemetry unit tests",),
}
MAX_AGE = dt.timedelta(hours=24)


def admin_path(path: str) -> bool:
    return bool(path == "docs/work/CURRENT.md" or PACKET.fullmatch(path)
                or REPORT.fullmatch(path))


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], check=True, capture_output=True, timeout=15).stdout


def admin_diff(raw: bytes) -> bool:
    """Git raw -z, no renames; reject deletes, symlinks and mode changes."""
    records = raw.split(b"\0")
    if not records or records[-1] != b"":
        return False
    records.pop()
    if not records or len(records) % 2:
        return False
    for i in range(0, len(records), 2):
        try:
            meta = records[i].decode("ascii").split()
            path = records[i + 1].decode("utf-8")
        except UnicodeError:
            return False
        if len(meta) != 5 or not admin_path(path):
            return False
        old_mode, new_mode, _, _, status = meta
        if new_mode != "100644":
            return False
        if not ((status == "M" and old_mode == ":100644")
                or (status == "A" and old_mode == ":000000")):
            return False
    return True


def api(endpoint: str) -> dict:
    result = subprocess.run(["gh", "api", endpoint], check=True, capture_output=True, timeout=15)
    return json.loads(result.stdout)


def full_run(run: dict, parent: str, now: dt.datetime) -> bool:
    if (run.get("head_sha") != parent or run.get("head_branch") != "main"
            or run.get("event") != "push" or run.get("status") != "completed"
            or run.get("conclusion") != "success"
            or run.get("path", "").split("@", 1)[0] != ".github/workflows/ci.yml"
            or type(run.get("id")) is not int):
        return False
    try:
        finished = dt.datetime.fromisoformat(run["updated_at"].replace("Z", "+00:00"))
        age = now - finished
        return dt.timedelta(0) <= age <= MAX_AGE
    except (KeyError, TypeError, ValueError):
        return False


def full_jobs(jobs: list[dict]) -> bool:
    for name, steps in FULL_JOBS.items():
        matches = [j for j in jobs if j.get("name") == name]
        if len(matches) != 1 or matches[0].get("conclusion") != "success":
            return False
        for step in steps:
            observed = [s for s in matches[0].get("steps", []) if s.get("name") == step]
            if len(observed) != 1 or observed[0].get("conclusion") != "success":
                return False
    return True


def decide(repo: str, head: str, before: str, now: dt.datetime) -> tuple[int | None, str]:
    if not SHA.fullmatch(head) or not SHA.fullmatch(before):
        return None, "unavailable exact SHA"
    if git("rev-parse", "HEAD").decode().strip() != head:
        return None, "checkout mismatch"
    parents = git("show", "-s", "--format=%P", head).decode().split()
    if parents != [before]:
        return None, "not a direct single-parent push"
    if not admin_diff(git("diff", "--raw", "-z", "--no-renames", before, head, "--")):
        return None, "non-administrative or unknown changes"
    runs = api(f"repos/{repo}/actions/workflows/ci.yml/runs?head_sha={before}&event=push&branch=main&status=success&per_page=20")
    signature_mismatch = False
    for run in runs.get("workflow_runs", []):
        if not full_run(run, before, now):
            continue
        run_id = run["id"]
        jobs = api(f"repos/{repo}/actions/runs/{run_id}/jobs?filter=latest&per_page=100")
        if full_jobs(jobs.get("jobs", [])):
            return run_id, "exact parent full CI"
        signature_mismatch = True
    return None, ("parent CI job/step signature or execution mismatch"
                  if signature_mismatch else "no recent fully executed parent CI")


def main() -> None:
    head, before = os.environ.get("GITHUB_SHA", ""), os.environ.get("SF_BEFORE", "")
    run_id, reason = None, "full CI required"
    try:
        if os.environ.get("GITHUB_EVENT_NAME") == "push" and os.environ.get("GITHUB_REF") == "refs/heads/main":
            run_id, reason = decide(os.environ["GITHUB_REPOSITORY"], head, before,
                                    dt.datetime.now(dt.timezone.utc))
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
        reason = "proof unavailable"
    reused = run_id is not None
    summary = (
        f"REUSED_ADMIN_ONLY: candidate={head}; exact parent={before}; original full CI run={run_id}. "
        "PHP and frontend/smoke not executed now. Contracts and harness run for this SHA."
        if reused else f"FULL_CI_REQUIRED: {reason}"
    )
    print(summary)
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as stream:
        stream.write(f"reuse={'true' if reused else 'false'}\n")
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as stream:
        stream.write(summary + "\n")


if __name__ == "__main__":
    main()
