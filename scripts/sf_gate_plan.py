#!/usr/bin/env python3
"""Resolve new packet plans without modifying the verifier or legacy registry."""
from __future__ import annotations

import json
import re
import subprocess
import sys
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
        if kind == "shell":
            cmd = gate.get("cmd")
            if set(gate) != common | {"cmd"} or not isinstance(cmd, list) or not cmd or not all(isinstance(v, str) and v for v in cmd):
                raise ValueError(f"invalid shell gate {gid}")
            if cmd[0] == "python":
                gate["cmd"] = [sys.executable, *cmd[1:]]
        elif kind == "http_serve":
            path = gate.get("path", "/")
            expect = gate.get("expect", ["StockFlash"])
            if (set(gate) - (common | {"path", "expect"}) or phase != "post"
                    or not isinstance(path, str) or not path.startswith("/") or path.startswith("//")
                    or not isinstance(expect, list) or not expect
                    or not all(isinstance(v, str) and v for v in expect)):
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


def check_packet(root: Path, packet: str) -> bool:
    path = packet_path(root, packet)
    header = path.read_text(encoding="utf-8-sig").split("\n## ", 1)[0]
    if re.findall(r"(?m)^status:[ \t]*(.*)$", header) != ["APPROVED"]:
        return False
    if re.search(r"(?m)^execution_mode:[ \t]*READ_ONLY[ \t]*$", header):
        return False
    current = (root / "docs/work/CURRENT.md").read_text(encoding="utf-8-sig")
    match = re.search(r"(?m)^## Feature activa[ \t]*\n([\s\S]*?)(?=^## |\Z)", current)
    if match is None or not re.search(r"(?<![A-Z0-9-])" + re.escape(packet) + r"(?![A-Z0-9-])", match.group(1)):
        return False
    # Existing owner/GPT-owned boundaries, including the approved packet.
    result = subprocess.run(
        ["git", "status", "--porcelain", "--untracked-files=all", "--",
         *PROTECTED, path.relative_to(root).as_posix()],
        cwd=root, capture_output=True, text=True, check=False,
    )
    return result.returncode == 0 and not result.stdout.strip()


if __name__ == "__main__":
    try:
        ok = len(sys.argv) == 2 and check_packet(ROOT, sys.argv[1])
    except (OSError, ValueError):
        ok = False
    print("PASS: approved active packet and protected paths" if ok else "FAIL: packet approval, active state or protected paths")
    sys.exit(0 if ok else 1)
