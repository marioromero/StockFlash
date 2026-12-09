#!/usr/bin/env python3
"""Conservative build-only incremental proof for new declarative packets.

No PHP suite bypass: some PHP tests read Vue and documentation sources.
Only independently reviewed PHP-test-source changes may spare a frontend build.
The existing exact-tree proof and mandatory independent QA/CI remain in place.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import time
import uuid
from pathlib import Path

import sf_evidence as ev

VERSION = 1
# Exact reviewed config blobs, normalized for Windows CRLF. Unknown future
# build configuration is supported normally; only the optional reuse is disabled.
CONFIGS = {
    "vite.config.ts": "d1f1e7dad7e508511964a850da3049b7f19ff0ec",
    "tsconfig.json": "26d1e2f2abb2a0bb9ae5b78da438fd39d18aea5f",
}
GATE_ID = "G3-npm-build"


def is_build(gate: dict) -> bool:
    return (gate.get("id") == GATE_ID and gate.get("kind") == "shell"
            and gate.get("mandatory") is True and gate.get("cmd") == ["npm", "run", "build"])


def _blob(path: Path) -> str:
    data = path.read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha1(b"blob " + str(len(data)).encode("ascii") + b"\0" + data).hexdigest()


def _sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _stamp(path: Path) -> list:
    stat = path.stat()
    return [stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns]


def _runtime(root: Path) -> dict:
    runtime = {}
    for name in ("node", "npm"):
        located = shutil.which(name)
        if not located:
            raise ValueError("runtime unavailable")
        path = Path(located).resolve()
        runtime[name] = [str(path), _stamp(path)]
    deps = root / "node_modules"
    lock = deps / ".package-lock.json"
    if deps.is_symlink() or lock.is_symlink() or not lock.is_file():
        raise ValueError("installed dependency marker unavailable")
    dep_stat = deps.stat()
    runtime["deps"] = [[dep_stat.st_dev, dep_stat.st_ino], _stamp(lock), _sha(lock)]
    # Existing local proof contract: never read .env or credentials; known
    # environment/toolchain changes require execution without --reuse-evidence.
    return runtime


def input_state(feature: str, root: Path) -> dict:
    root = Path(root)
    for name, digest in CONFIGS.items():
        path = root / name
        if path.is_symlink() or _blob(path) != digest:
            raise ValueError("unreviewed build configuration")
    # Dynamic/raw imports or PHP/test references mean the narrow scope cannot
    # be justified. Also refuse alternate build config files.
    for pattern in ("vite.config.*", "tsconfig*.json", "postcss.config.*", ".postcssrc*"):
        for path in root.glob(pattern):
            if path.name not in CONFIGS:
                raise ValueError("unreviewed additional build configuration")
    for path in (root / "resources").rglob("*"):
        if path.is_symlink():
            raise ValueError("unreviewed resource link")
        if path.is_file() and path.suffix.lower() in (".ts", ".tsx", ".js", ".jsx", ".vue", ".css", ".scss", ".json"):
            text = path.read_text(encoding="utf-8-sig").lower()
            # The canonical Inertia entrypoint only discovers local Vue pages.
            if path.relative_to(root).as_posix() == "resources/js/app.ts":
                text = text.replace("import.meta.glob('./pages/**/*.vue', { eager: true })", "")
            # Ignore full-line JS comments (the unused legacy app.js only
            # documents app.blade.php); executable PHP references still block.
            text = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("//"))
            if any(marker in text for marker in ("tests/", "tests\\", ".php", "import.meta.glob", "?raw", "?url")):
                raise ValueError("ambiguous frontend dependency")
    scripts = json.loads((root / "package.json").read_text(encoding="utf-8"))["scripts"]
    if scripts.get("build") != "vue-tsc --noEmit && vite build" or any(name in scripts for name in ("prebuild", "postbuild")):
        raise ValueError("unreviewed build command")
    return {"source": ev.fingerprint(feature, root, build_scope=True), "runtime": _runtime(root)}


def artifacts(root: Path) -> dict:
    root = Path(root)
    build = root / "public/build"
    if (root / "public/hot").exists() or build.is_symlink() or not (build / "manifest.json").is_file():
        raise ValueError("no reusable production build")
    result = {}
    for path in sorted(build.rglob("*")):
        if path.is_symlink():
            raise ValueError("build output link")
        if path.is_file():
            result[path.relative_to(build).as_posix()] = _sha(path)
    if not result:
        raise ValueError("empty build")
    return result


def _cache(feature: str, root: Path) -> Path:
    ev._valid_feature(feature)
    return Path(root) / "docs/work/.run" / (feature + ".build-evidence.json")


def invalidate(feature: str, root: Path) -> None:
    _cache(feature, root).unlink(missing_ok=True)


def load(feature: str, root: Path) -> dict | None:
    try:
        path = _cache(feature, root)
        return None if path.is_symlink() else json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def save(feature: str, proof: dict, root: Path) -> None:
    path = _cache(feature, root)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        with tmp.open("x", encoding="utf-8") as stream:
            json.dump(proof, stream, sort_keys=True, separators=(",", ":"))
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _executed_build(report: bytes) -> bool:
    text = report.decode("utf-8")
    headings = [line for line in text.splitlines() if line.startswith("### " + GATE_ID + " — ")]
    return len(headings) == 1 and headings[0].startswith("### " + GATE_ID + " — PASS (exit=0, ")


def valid_proof(feature: str, proof: dict | None, root: Path, *, inputs: dict | None = None, now: float | None = None) -> bool:
    try:
        if not isinstance(proof, dict) or proof.get("version") != VERSION or proof.get("feature") != feature:
            return False
        created = proof.get("created_at")
        now = time.time() if now is None else now
        if any(type(value) not in (int, float) or not (0 < value < 2**53) or not math.isfinite(value) for value in (created, now)):
            return False
        if not -30 <= now - created <= ev.MAX_AGE_SECONDS:
            return False
        name = proof.get("report")
        if not isinstance(name, str) or not ev._report_name(feature, name):
            return False
        report = Path(root) / "docs/work" / name
        if report.is_symlink():
            return False
        data = report.read_bytes()
        if hashlib.sha256(data).hexdigest() != proof.get("report_sha256") or not _executed_build(data):
            return False
        current = input_state(feature, root) if inputs is None else inputs
        return proof.get("inputs") == current and proof.get("artifacts") == artifacts(root)
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, subprocess.SubprocessError):
        return False


def record(feature: str, before: dict, report: Path, root: Path) -> bool:
    root = Path(root).resolve()
    if before != input_state(feature, root):
        return False
    report = Path(report).resolve()
    if report.parent != root / "docs/work" or not ev._report_name(feature, report.name):
        return False
    data = report.read_bytes()
    if not _executed_build(data):
        return False
    proof = {"version": VERSION, "feature": feature, "created_at": time.time(),
             "report": report.name, "report_sha256": hashlib.sha256(data).hexdigest(),
             "inputs": before, "artifacts": artifacts(root)}
    save(feature, proof, root)
    return True
