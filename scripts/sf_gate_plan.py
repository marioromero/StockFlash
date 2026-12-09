#!/usr/bin/env python3
"""Resolve new packet plans without modifying the verifier or legacy registry."""
from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from pathlib import Path

from sf_gate_policy import _npm_script_coverage, FULL_PHP, FULL_PHP_PARALLEL

ROOT = Path(__file__).resolve().parents[1]
PACKET_ID = re.compile(r"[A-Z0-9][A-Z0-9-]{2,63}")
GATE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}")
PROTECTED = (
    "AGENTS.md", "opencode.json", "docs/governance/CONSTITUTION.md",
    "docs/product", "docs/branding",
    "docs/harness/CHATGPT-ONLY-INSTRUCTIONS.md",
    "docs/harness/CONTEXTO-CHATGPT.md",
    "public/docs/index.html", "resources/roadmap/index.html",
)


def packet_path(root: Path, packet: str) -> Path:
    if not PACKET_ID.fullmatch(packet):
        raise ValueError("invalid packet ID")
    return root / "docs" / "work" / "features" / (packet + ".md")


def shell(gid: str, cmd: list[str], timeout: int) -> dict:
    return {"id": gid, "kind": "shell", "cmd": cmd,
            "mandatory": True, "timeout_s": timeout}


# Declarative extras are data, never executable commands. Product behavior
# needing executable logic belongs in the existing complete test suite.
STATIC_ROOTS = frozenset({"app", "config", "database", "docs", "documentacion",
                          "lang", "public", "resources", "routes", "tests"})
STATIC_ROOT_FILES = frozenset({"composer.json", "package.json", "phpunit.xml",
                               "vite.config.ts", "tsconfig.json"})
STATIC_SUFFIXES = frozenset({".php", ".js", ".jsx", ".ts", ".tsx", ".vue",
                             ".css", ".scss", ".html", ".md", ".json", ".xml",
                             ".yaml", ".yml", ".svg", ".txt"})
SMOKE_PATHS = frozenset({"/", "/docs/", "/roadmap"})
STATIC_PART = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.-]*")
STATIC_OPERATIONS = frozenset({"exists", "absent", "contains", "not_contains"})


def validate_file_check(gate: dict) -> None:
    path = gate.get("path")
    operation = gate.get("operation")
    if not isinstance(path, str) or len(path) > 300:
        raise ValueError("invalid file-check path")
    parts = path.split("/")
    if (not all(STATIC_PART.fullmatch(p) and not p.endswith(".") for p in parts)
            or not (path in STATIC_ROOT_FILES or len(parts) > 1 and parts[0] in STATIC_ROOTS)
            or Path(path).suffix.lower() not in STATIC_SUFFIXES
            or any(p.lower() in {"secret", "secrets", "credential", "credentials", "storage",
                                 "node_modules", "vendor"} or p.lower().split(".")[0] in
                   {"secret", "secrets", "credential", "credentials", "con", "prn", "aux", "nul",
                    *("com" + str(i) for i in range(1, 10)), *("lpt" + str(i) for i in range(1, 10))}
                   for p in parts)):
        raise ValueError("file-check path outside allowed source files")
    if not isinstance(operation, str) or operation not in STATIC_OPERATIONS:
        raise ValueError("invalid file-check operation")
    common = {"id", "kind", "mandatory", "timeout_s", "path", "operation"}
    if operation in {"contains", "not_contains"}:
        values = gate.get("literals")
        if (set(gate) != common | {"literals"} or not isinstance(values, list)
                or not 1 <= len(values) <= 32
                or not all(isinstance(v, str) and 0 < len(v) <= 1024 for v in values)):
            raise ValueError("invalid file-check literals")
    elif set(gate) != common:
        raise ValueError("unexpected file-check fields")


def run_file_check(gate: dict, root: Path) -> dict:
    """Read only a bounded Git-visible source file; never emit file contents."""
    started = time.monotonic()
    command = "file_check " + gate["operation"] + " " + gate["path"]
    ok, reason = False, "file check failed"
    try:
        validate_file_check(gate)
        root = root.resolve()
        path = root / gate["path"]
        # Reject redirected source paths (including Windows junctions), even
        # if they happen to point at another file within the worktree.
        if path.resolve() != path or any(p.is_symlink() for p in
                [path, *path.parents] if p != root and root in p.parents):
            raise ValueError("redirected path")
        operation = gate["operation"]
        if operation == "absent":
            ok = not path.exists()
        else:
            if path.is_file():
                visible = subprocess.run(["git", "ls-files", "--cached", "--others",
                    "--exclude-standard", "-z", "--", gate["path"]], cwd=root,
                    capture_output=True, timeout=min(15, gate["timeout_s"]), check=False)
                listed = visible.stdout.split(b"\\0")
                if visible.returncode or gate["path"].encode("utf-8") not in listed:
                    raise ValueError("source not Git-visible")
                if operation == "exists":
                    ok = True
                else:
                    if path.stat().st_size > 2 * 1024 * 1024:
                        raise ValueError("source file exceeds check limit")
                    with path.open("rb") as stream:
                        data = stream.read(2 * 1024 * 1024 + 1)
                    if len(data) > 2 * 1024 * 1024:
                        raise ValueError("source file exceeds check limit")
                    source = data.decode("utf-8-sig").replace("\\r\\n", "\\n")
                    present = [v.replace("\\r\\n", "\\n") in source for v in gate["literals"]]
                    ok = all(present) if operation == "contains" else not any(present)
        reason = "all declared file criteria satisfied" if ok else "declared file criteria not satisfied"
    except (OSError, ValueError, RuntimeError, TypeError, subprocess.SubprocessError):
        reason = "invalid, redirected, ignored, unreadable or oversized source file"
    return {"cmd": command, "exit": 0 if ok else 1, "ok": ok,
            "elapsed_s": round(time.monotonic() - started, 3),
            "stdout": reason if ok else "", "stderr": "" if ok else reason}


def packet_extras(text: str) -> tuple[list[dict], list[dict]]:
    # A missing block is NOT equivalent to an approved empty list.
    fence = chr(96) * 3
    blocks = re.findall(r"(?m)^" + fence + r"stockflash-gates[ \t]*\n([\s\S]*?)^" + fence + r"[ \t]*$", text)
    if len(blocks) != 1:
        raise ValueError("expected exactly one stockflash-gates JSON block")
    try:
        entries = json.loads(blocks[0])
    except json.JSONDecodeError as exc:
        raise ValueError("invalid stockflash-gates JSON") from exc
    if not isinstance(entries, list):
        raise ValueError("stockflash-gates must be a list")
    pre, post = [], []
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("gate must be an object")
        gate = dict(entry)
        gid, kind = gate.get("id"), gate.get("kind")
        if not isinstance(gid, str) or not GATE_ID.fullmatch(gid):
            raise ValueError("invalid gate ID")
        if type(gate.get("mandatory")) is not bool or type(gate.get("timeout_s")) is not int or gate["timeout_s"] <= 0:
            raise ValueError(f"invalid mandatory/timeout for {gid}")
        phase = gate.pop("phase", "post" if kind == "http_serve" else "pre")
        if phase not in ("pre", "post"):
            raise ValueError(f"invalid gate phase for {gid}")
        common = {"id", "kind", "mandatory", "timeout_s"}
        if kind == "file_check":
            validate_file_check(gate)
        elif kind == "http_serve":
            path = gate.get("path", "/")
            expect = gate.get("expect", ["StockFlash"])
            if (set(gate) - (common | {"path", "expect"}) or phase != "post"
                    or not isinstance(path, str) or path not in SMOKE_PATHS
                    or not isinstance(expect, list) or not 1 <= len(expect) <= 16
                    or not all(isinstance(v, str) and 0 < len(v) <= 256 for v in expect)):
                raise ValueError(f"invalid HTTP gate {gid}")
        else:
            raise ValueError(f"unknown gate kind for {gid}")
        (pre if phase == "pre" else post).append(gate)
    return pre, post


def php_suite_command(root: Path) -> list[str]:
    """Use the reviewed dev-only parallel runner when it is installed.

    Missing or unknown dependency metadata selects the complete sequential
    suite before execution; a failing parallel command is never auto-retried.
    No dependency installation, environment reads or extra tool calls.
    """
    try:
        lock = json.loads((root / "composer.lock").read_text(encoding="utf-8"))
        installed = json.loads((root / "vendor/composer/installed.json").read_text(encoding="utf-8"))
        pinned = [p for p in lock["packages-dev"] if p.get("name") == "brianium/paratest"]
        actual = [p for p in installed["packages"] if p.get("name") == "brianium/paratest"]
        if (len(pinned) == len(actual) == 1
                and pinned[0]["version"] == actual[0]["version"] == "v7.20.0"
                and pinned[0]["source"]["reference"] == actual[0]["source"]["reference"]
                and (root / "vendor/brianium/paratest/bin/paratest").is_file()):
            return list(FULL_PHP_PARALLEL)
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        pass
    return list(FULL_PHP)


def resolve_plan(packet: str, root: Path, historical: dict[str, list[dict]]) -> list[dict]:
    if packet in historical:
        return historical[packet]
    path = packet_path(root, packet)
    if not path.is_file():
        raise ValueError(f"no gate plan for {packet}")
    pre, post = packet_extras(path.read_text(encoding="utf-8-sig"))
    plan = [
        shell("STD-packet", [sys.executable, "scripts/sf_gate_plan.py", packet], 60),
        shell("STD-contracts", [sys.executable, "scripts/check_contracts.py"], 120),
        shell("STD-diff", ["git", "diff", "--check", "HEAD"], 60),
        *pre,
    ]
    _, typed_build, _ = _npm_script_coverage(root)
    if not typed_build:
        # Policy will reject unknown/no-op scripts, never silently waive TS.
        plan.append(shell("STD-typecheck", ["npm", "run", "typecheck"], 600))
    plan += [
        shell("G3-npm-build", ["npm", "run", "build"], 600),
        *post,
        shell("STD-php-suite", php_suite_command(root), 1200),
    ]
    ids = [g["id"] for g in plan]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate gate ID (including common gates)")
    return plan


def packet_error(root: Path, packet: str) -> str | None:
    path = packet_path(root, packet)
    relative = path.relative_to(root).as_posix()
    header = path.read_text(encoding="utf-8-sig").split("\n## ", 1)[0]
    if re.findall(r"(?m)^status:[ \t]*(.*)$", header) != ["APPROVED"]:
        return "APPROVED status required: " + relative
    if re.search(r"(?m)^execution_mode:[ \t]*READ_ONLY[ \t]*$", header):
        return "READ_ONLY packet cannot execute product gates: " + relative
    current = (root / "docs/work/CURRENT.md").read_text(encoding="utf-8-sig")
    match = re.search(r"(?m)^## Feature activa[ \t]*\n([\s\S]*?)(?=^## |\Z)", current)
    if match is None or not re.search(r"(?<![A-Z0-9-])" + re.escape(packet) + r"(?![A-Z0-9-])", match.group(1)):
        return "packet is not active in docs/work/CURRENT.md"
    # The architect commits the approved packet before implementation;
    # OpenCode must not alter that approval or GPT-owned paths locally.
    committed = subprocess.run(
        ["git", "cat-file", "-e", "HEAD:" + relative],
        cwd=root, capture_output=True, timeout=15, check=False,
    )
    if committed.returncode:
        return "approved packet must already be committed: " + relative
    result = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=all", "--",
         *PROTECTED, relative],
        cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=30, check=False,
    )
    if result.returncode:
        return "Git status unavailable"
    if result.stdout.strip():
        return "approved packet must already be committed; protected paths must be clean: " + "; ".join(result.stdout.splitlines())[:1200]
    return None


def check_packet(root: Path, packet: str) -> bool:
    return packet_error(root, packet) is None


if __name__ == "__main__":
    try:
        error = packet_error(ROOT, sys.argv[1]) if len(sys.argv) == 2 else "packet ID required"
    except (OSError, ValueError, subprocess.SubprocessError):
        error = "packet or Git status unavailable"
    print("PASS: approved active packet and protected paths" if error is None else "FAIL: " + error)
    sys.exit(0 if error is None else 1)
