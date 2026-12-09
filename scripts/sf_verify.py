#!/usr/bin/env python3
"""Verificador determinista de gates por Feature Packet (harness QA StockFlash).

Uso:
    py -3 scripts/sf_verify.py BOOT-001 [--port 18733] [--no-build]

Gates BOOT-001 (todos obligatorios, en orden):
    G1 composer validate --no-check-publish --no-check-all --strict
    G2 php artisan test
    G3 npm run build
    G4 servidor temporal php artisan serve 127.0.0.1:<puerto> + GET / -> 200
        con cierre garantizado del servidor (try/finally + kill).

Consultar un plan sin ejecutar gates:
    py -3 scripts/sf_verify.py <ID> --describe-plan
    py -3 scripts/sf_verify.py <ID> --show-gate <GATE-ID>
Definiciones históricas: scripts/gates_legacy.py (GATES_BY_PACKET).

Reglas:
- Falla (exit 1) ante cualquier gate obligatorio fallido.
- Nunca declara VERIFIED: el veredicto es GATES_PASS / GATES_FAIL.
- No ejecuta migraciones/seeders, no lee ni registra .env/secretos,
  no hace commit/push/deploy, no modifica contratos v2.2.
- Registra comandos, exit codes y extractos acotados de salida
  en docs/work/<PACKET>-VERIFY-<timestamp>.md (sin secretos).
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORT_DIR = ROOT / "docs" / "work"

# Evitar UnicodeEncodeError en consolas Windows (cp1252) al imprimir handoff.
try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

# Patrones a redactar si aparecieran en salidas (defensa en profundidad;
# el verificador nunca lee .env ni vuelca entorno).
REDACT_PATTERNS = [
    r"(?i)(api[_-]?key\s*[:=]\s*)([^\s\"']+)",
    r"(?i)(secret\s*[:=]\s*)([^\s\"']+)",
    r"(?i)(token\s*[:=]\s*)([^\s\"']+)",
    r"(?i)(password\s*[:=]\s*)([^\s\"']+)",
    r"(?i)(APP_KEY\s*=\s*)([^\s]+)",
]

FORBIDDEN_SUBSTRINGS = ("migrate", "db:seed", "db:", "tinker")


def redact(text: str) -> str:
    out = text
    for pat in REDACT_PATTERNS:
        out = re.sub(pat, r"\1***", out)
    return out


def tail(text: str, limit: int = 4000) -> str:
    text = text or ""
    if len(text) <= limit:
        return text
    return "...[truncado]...\n" + text[-limit:]


def clean_extract(text: str) -> str:
    """Normaliza extractos del reporte: sin trailing whitespace por linea.

    Higiene determinista (BOOT-001): evita `git diff --check` en reportes
    generados sin alterar el contenido informativo.
    """
    return "\n".join(line.rstrip() for line in (text or "").split("\n"))


def assert_not_forbidden(cmd: list[str]) -> None:
    joined = " ".join(cmd).lower()
    for bad in FORBIDDEN_SUBSTRINGS:
        if bad in joined:
            raise SystemExit(f"BLOQUEADO: comando prohibido en verificador: {' '.join(cmd)}")


def resolve_exec(cmd: list[str]) -> list[str]:
    """Resuelve el ejecutable via PATH; en Windows los .bat/.cmd/.ps1
    se invocan con cmd /c porque CreateProcess no los ejecuta directo."""
    resolved = shutil.which(cmd[0])
    if resolved is None:
        return cmd  # el error FileNotFound quedara registrado en el gate
    if os.name == "nt" and resolved.lower().endswith((".bat", ".cmd", ".ps1")):
        return ["cmd", "/c", resolved, *cmd[1:]]
    return [resolved, *cmd[1:]]


def run_shell(cmd: list[str], timeout_s: int) -> dict:
    assert_not_forbidden(cmd)
    argv = resolve_exec(cmd)
    started = time.time()
    try:
        proc = subprocess.run(
            argv,
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_s,
            check=False,
        )
        ok = proc.returncode == 0
        return {
            "cmd": " ".join(cmd),
            "exit": proc.returncode,
            "ok": ok,
            "elapsed_s": round(time.time() - started, 1),
            "stdout": redact(tail(proc.stdout or "")),
            "stderr": redact(tail(proc.stderr or "")),
        }
    except subprocess.TimeoutExpired as exc:
        out = ""
        err = ""
        if exc.stdout:
            out = exc.stdout.decode("utf-8", "replace") if isinstance(exc.stdout, bytes) else str(exc.stdout)
        if exc.stderr:
            err = exc.stderr.decode("utf-8", "replace") if isinstance(exc.stderr, bytes) else str(exc.stderr)
        return {
            "cmd": " ".join(cmd),
            "exit": 124,
            "ok": False,
            "elapsed_s": round(time.time() - started, 1),
            "stdout": redact(tail(out)),
            "stderr": redact(tail("TIMEOUT %ss\n" % timeout_s + err)),
        }


def find_free_port(preferred: int) -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", preferred))
            return preferred
        except OSError:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]


def gate_http_serve(port: int, timeout_s: int = 90, path: str = "/", expect: tuple[str, ...] = ("StockFlash",), *, record_body: bool = True) -> dict:
    """Levanta php artisan serve temporal, hace GET <path> y lo cierra siempre."""
    cmd = ["php", "artisan", "serve", f"--host=127.0.0.1", f"--port={port}"]
    assert_not_forbidden(cmd)
    started = time.time()
    proc = subprocess.Popen(
        resolve_exec(cmd),
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    url = f"http://127.0.0.1:{port}{path}"
    status: int | None = None
    body = ""
    body_head = ""
    err_note = ""
    deadline = time.time() + timeout_s
    try:
        # Espera activa hasta que el puerto responde o expira el timeout.
        last_exc = ""
        while time.time() < deadline:
            if proc.poll() is not None:
                rest = ""
                try:
                    rest = proc.communicate(timeout=5)[0] or ""
                except Exception:
                    rest = ""
                err_note = f"servidor termino prematuramente (exit={proc.returncode}). {tail(rest, 1500)}"
                break
            try:
                if record_body:
                    response = urllib.request.urlopen(url, timeout=5)
                else:
                    class NoRedirect(urllib.request.HTTPRedirectHandler):
                        def redirect_request(self, req, fp, code, msg, headers, newurl):
                            return None
                    response = urllib.request.build_opener(
                        urllib.request.ProxyHandler({}), NoRedirect()).open(url, timeout=5)
                with response as resp:
                    status = resp.status
                    raw = resp.read(200000).decode("utf-8", "replace")
                    body = raw
                    body_head = raw[:2000]
                break
            except Exception as exc:  # puerto aun no listo
                last_exc = str(exc)[:300]
                time.sleep(1.0)
        else:
            err_note = "TIMEOUT esperando respuesta del servidor temporal."
        if status is None and not err_note:
            err_note = f"sin respuesta HTTP. Ultimo error: {last_exc[:300]}"
        checks = {"http_200": status == 200}
        for marker in expect:
            checks[f"has_{marker}"] = marker in body
        ok = all(checks.values())
        if not ok and not err_note:
            err_note = f"checks={checks} status={status}"
        return {
            "cmd": " ".join(cmd) + f"  +  GET {path}",
            "exit": 0 if ok else 1,
            "ok": ok,
            "elapsed_s": round(time.time() - started, 1),
            "stdout": (redact(f"GET {url} -> status={status} checks={checks}\nbody[:1200]={body_head[:1200]}")
                       if record_body else f"GET {path} -> status={status}; criteria={'PASS' if ok else 'FAIL'}"),
            "stderr": redact(tail(err_note, 2000)) if record_body else ("" if ok else "local smoke criteria not satisfied"),
        }
    finally:
        # Cierre garantizado del servidor temporal.
        try:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=10)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        try:
            if proc.stdout:
                proc.stdout.close()
        except Exception:
            pass



# Historical plans, including "HTIME-001", live in gates_legacy.py.
# Keep the exported mapping for existing policy and regression tests.
from gates_legacy import GATES_BY_PACKET



def _changed_ui_files() -> list[str]:
    """Rutas de UI modificadas en el arbol de trabajo (solo lectura)."""
    prefixes = (
        "resources/js/",
        "resources/views/",
        "routes/web.php",
        "app/Http/Controllers/",
    )
    files: list[str] = []
    try:
        status_out = subprocess.run(
            ["git", "status", "--porcelain=v1", "--untracked-files=all"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        ).stdout
        for line in status_out.splitlines():
            if len(line) < 4:
                continue
            path = line[3:].strip()
            if " -> " in path:
                path = path.split(" -> ")[-1]
            if path.startswith(prefixes):
                files.append(path)
    except Exception:
        pass
    return sorted(set(files))


def _doc_handoff(
    state_path: Path,
    status_field: str,
    pending_field: str,
    integrated_marker: str,
    updated_status: str,
    pending_status: str,
    sha_fields: tuple[str, ...],
    label: str,
    instruction: str,
) -> dict:
    """Estado documental comun para GUIA y ROADMAP (no redacta contenido)."""
    result = {
        "status": pending_status,
        "covered": "",
        "sha": "",
        "pending": "",
        "ui_files": _changed_ui_files(),
        "instruction": instruction,
        "label": label,
    }
    if not state_path.exists():
        result["pending"] = f"Falta {state_path.name}"
        return result

    text = state_path.read_text(encoding="utf-8")

    def field(name: str) -> str:
        match = re.search(rf"^{re.escape(name)}:\s*(.+)$", text, re.M)
        return match.group(1).strip() if match else ""

    result["covered"] = field("covered_features")
    result["sha"] = next((field(name) for name in sha_fields if field(name)), "")
    result["pending"] = field(pending_field)

    pending_norm = result["pending"].upper()
    no_pending = pending_norm in ("", "NINGUNO", "NINGUNA", "NO APLICA", "NO_APLICA")
    if integrated_marker in field(status_field).upper() and no_pending:
        result["status"] = updated_status
        result["instruction"] = "Documento integrado; no hay pendientes de redaccion declarados."
    else:
        result["status"] = pending_status
        if not result["pending"]:
            result["pending"] = "Estado documental no integrado o sin metadatos suficientes."

    return result


def guide_handoff(packet: str) -> dict:
    result = _doc_handoff(
        ROOT / "docs" / "work" / "GUIA-HTML-ESTADO.md",
        "guide_status",
        "pending_docs",
        "INTEGRADA_EN_MAIN",
        "GUIA_ACTUALIZADA",
        "GUIA_PENDIENTE_CHATGPT",
        ("latest_covered_code_sha", "last_guide_integration_sha"),
        "GUIA",
        "Comparte este cierre con ChatGPT para actualizar /docs/.",
    )
    result["packet"] = packet
    return result


def roadmap_handoff(packet: str) -> dict:
    result = _doc_handoff(
        ROOT / "docs" / "work" / "ROADMAP-HTML-ESTADO.md",
        "roadmap_content_status",
        "pending",
        "INTEGRADA_EN_MAIN",
        "ROADMAP_ACTUALIZADA",
        "ROADMAP_PENDIENTE_CHATGPT",
        ("baseline_code_sha", "roadmap_integration_sha"),
        "ROADMAP",
        "Comparte este cierre con ChatGPT para actualizar el roadmap.",
    )
    result["packet"] = packet
    return result


def _bounded_detail(path: Path, results: list[dict]) -> tuple[str, str] | None:
    """Keep existing sanitized extracts locally; never store raw extra output."""
    detail = path.parent / ".run" / (path.stem + ".extracts.json")
    try:
        payload = json.dumps([
            {"id": r["id"], "stdout": clean_extract(redact(r["stdout"][:4000])),
             "stderr": clean_extract(redact(r["stderr"][:2000]))}
            for r in results
        ], ensure_ascii=False, indent=2).encode("utf-8")
        detail.parent.mkdir(parents=True, exist_ok=True)
        with detail.open("xb") as stream:
            stream.write(payload)
        return ".run/" + detail.name, hashlib.sha256(payload).hexdigest()
    except (OSError, ValueError, TypeError):
        return None  # retain the usual report extracts if local detail fails


def _compact_stdout(result: dict) -> str:
    source = clean_extract(result["stdout"][:4000])
    if len(source) <= 1200:
        return source
    lines = source.splitlines()
    # Preserve observed test totals and assertion counts, not inferred counts.
    totals = [line for line in lines if re.search(r"(?i)\b(?:tests:|tests,|assertions|assertions:|duration:)\b|\bTests:", line)]
    final = "\n".join(lines[-8:])[-1000:]
    return "\n".join(dict.fromkeys([*totals[-4:], final]))[:1800]


def write_report(packet: str, results: list[dict], verdict: str, guide: dict, roadmap: dict, *, candidate: dict | None = None) -> Path:
    ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    path = REPORT_DIR / f"{packet}-VERIFY-{ts}.md"
    # Historical packets and failed attempts retain their original detail format.
    detail = _bounded_detail(path, results) if packet not in GATES_BY_PACKET and verdict == "GATES_PASS" else None
    lines = [
        f"# {packet} — Reporte de verificacion de gates ({ts})",
        "",
        f"Veredicto: **{verdict}** (GATES_PASS/GATES_FAIL; nunca VERIFIED).",
        "Ejecutor: `scripts/sf_verify.py` (determinista, separado del reviewer).",
        "Note: PASS/FAIL are evaluated now; REUSED_PASS references original execution; NOT_RUN indicates no execution. No reported-only results.",
        "",
        "## Gates",
    ]
    if candidate is not None:
        lines += [f"Candidate HEAD: {candidate.get('head', 'UNKNOWN')}",
                  f"Candidate fingerprint: {candidate.get('digest', 'UNKNOWN')}", ""]
    if detail is not None:
        lines += [f"Local bounded extracts: `{detail[0]}` (SHA256 {detail[1]}); not committed.", ""]
    for r in results:
        mark = ("NOT_RUN" if r.get("not_run") else "REUSED_PASS" if r.get("reused_from") else "PASS" if r["ok"] else "FAIL")
        lines += [
            f"### {r['id']} — {mark} (exit={r['exit']}, {r['elapsed_s']}s)",
            f"Comando: `{r['cmd']}`",
            *([f"Original executed evidence: {r['reused_from']} (SHA256 {r['reused_sha256']})."] if r.get("reused_from") else []),
            "stdout (extracto):",
            "```",
            (_compact_stdout(r) if detail is not None and r["ok"] and not r.get("reused_from") else clean_extract(r["stdout"][:4000])) or "(vacio)",
            "```",
            "stderr/nota (extracto):",
            "```",
            clean_extract(r["stderr"][:2000]) or "(vacio)",
            "```",
            "",
        ]
    lines += ["## Estado documental (GUIA y ROADMAP)"]
    for doc in (guide, roadmap):
        lines += [
            f"### {doc.get('label', 'DOC')}",
            f"- Estado: **{doc.get('status')}**",
            f"- Cobertura declarada: {doc.get('covered') or '(no declarada)'}",
            f"- SHA de referencia: {doc.get('sha') or '(no declarado)'}",
            f"- Pendientes de redacción ChatGPT: {doc.get('pending') or 'NINGUNO'}",
            f"- Archivos UI modificados: {', '.join(doc.get('ui_files', [])) or '(ninguno detectado)'}",
            f"- Handoff: {doc.get('instruction')}",
            "",
        ]
    lines += [
        "## Restricciones respetadas",
        "- Sin migraciones/seeders, sin lectura de .env, sin secretos registrados.",
        "- Sin commit/push/deploy, sin cambios a contratos v2.2.",
        "- Servidor temporal cerrado al terminar (try/finally).",
    ]
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def describe_plan(gates: list[dict], gate_id: str | None = None) -> int:
    """Read-only plan lookup: bounded metadata, or one exact gate definition."""
    if gate_id is not None:
        selected = [g for g in gates if g["id"] == gate_id]
        if len(selected) != 1:
            print(f"FAIL: unknown or ambiguous gate: {gate_id}")
            return 1
        print(json.dumps(selected[0], ensure_ascii=False, indent=2))
        return 0
    for gate in gates:
        cmd = gate.get("cmd", [])
        # Omit inline programs and arguments in the routine index.
        label = " ".join(cmd[:3]) if cmd and "-c" not in cmd else (cmd[0] + " (inline)" if cmd else gate["kind"])
        required = "mandatory" if gate["mandatory"] else "optional"
        print(f"{gate['id']} | {required} | {gate['timeout_s']}s | {label}")
    return 0


def main() -> int:
    # Telemetria local best-effort: nunca altera gates, exit codes ni reporte.
    begin_span = end_span = record_gate = None
    try:
        sys.path.insert(0, str(ROOT / "scripts"))
        from sf_timeline import begin_span as _begin_span
        from sf_timeline import end_span as _end_span
        from sf_timeline import record_gate as _record_gate
        begin_span, end_span, record_gate = _begin_span, _end_span, _record_gate
    except Exception:
        begin_span = end_span = record_gate = None

    ap = argparse.ArgumentParser(description="Verificador determinista de gates StockFlash.")
    ap.add_argument("packet", help="ID de Feature Packet (p. ej. BOOT-001)")
    ap.add_argument("--port", type=int, default=18733)
    ap.add_argument("--no-build", action="store_true", help="Omitir G3 (solo depuracion; el gate queda como SKIP=FAIL si es obligatorio)")
    ap.add_argument("--reuse-evidence", action="store_true", help="Reutilizar PASS solo si la evidencia local y el fingerprint exacto siguen validos")
    lookup = ap.add_mutually_exclusive_group()
    lookup.add_argument("--describe-plan", action="store_true", help="Show only gate IDs and metadata; execute nothing")
    lookup.add_argument("--show-gate", metavar="GATE_ID", help="Show one exact gate definition; execute nothing")
    args = ap.parse_args()

    packet = args.packet.strip().upper()
    try:
        from sf_gate_plan import resolve_plan
        gates = resolve_plan(packet, ROOT, GATES_BY_PACKET)
    except (OSError, ValueError) as exc:
        print(f"FAIL: GATE_PLAN_INVALID: {exc}")
        return 1
    if args.describe_plan or args.show_gate is not None:
        if args.no_build or args.reuse_evidence:
            ap.error("plan lookup cannot be combined with execution flags")
        return describe_plan(gates, args.show_gate)

    # Phase B: enforce complete test coverage and remove future redundant
    # FINAL-gate plans. This validates first; it NEVER silently skips a gate.
    # Historic approved packets remain byte-for-byte unchanged.
    try:
        from sf_gate_policy import check_final_plan
        plan_errors = check_final_plan(packet, gates, ROOT)
    except Exception:
        print("FAIL: PHASE_B_GATE_PLAN_UNVERIFIABLE; no gates were skipped.")
        return 1
    if plan_errors:
        print("FAIL: PHASE_B_FINAL_GATE_PLAN: " + ", ".join(plan_errors))
        print("Keep targeted tests during implementation; final candidates require "
              "one complete PHP suite and proven TS+Vite build.")
        return 1

    if packet != "BOOT-001":
        print(f"Nota: verificando {packet} con definicion declarativa correspondiente.")

    # A deliberate opt-in: never silently bypass a full verification. Fail closed.
    evidence = None
    evidence_before = None
    try:
        import sf_evidence as evidence
        if args.reuse_evidence and not args.no_build:
            reusable, why, original = evidence.check(packet, ROOT)
            if reusable:
                print(f"GATES_PASS (REUSED_PREVIOUS_EXECUTION; original={original}; reason={why})")
                print("No gates executed now. Exact-tree proof is local, <=2h; QA and CI remain mandatory.")
                return 0
            print(f"FULL_GATES_REQUIRED: {why}")
        # Always invalidate before computing the new fingerprint: a failed
        # fingerprint must never leave a prior PASS proof eligible for reuse.
        evidence.invalidate(packet, ROOT)
        evidence_before = evidence.fingerprint(packet, ROOT)
    except Exception:
        evidence_before = None  # Evidence is optional; gates still execute in full.
        print("EVIDENCE_UNAVAILABLE: executing all mandatory gates (fail closed).")

    incremental = None
    build_before = None
    build_proof = None
    reused_build = None
    executed_build = False
    if packet not in GATES_BY_PACKET:
        try:
            import sf_incremental as incremental
            # Consume any previous proof before attempting input discovery.
            # Failure to discover inputs must not leave stale proof on disk.
            previous_build = incremental.load(packet, ROOT) if args.reuse_evidence and not args.no_build else None
            incremental.invalidate(packet, ROOT)
            if args.reuse_evidence and not args.no_build and evidence_before is not None:
                build_before = incremental.input_state(packet, ROOT)
                if incremental.valid_proof(packet, previous_build, ROOT, inputs=build_before):
                    build_proof = previous_build
        except Exception:
            build_before = build_proof = None

    def record_gate_result(gate_id: str, result: dict) -> None:
        if record_gate is None:
            return
        try:
            record_gate(
                packet,
                gate_id,
                outcome="PASS" if result["ok"] else "FAIL",
                duration_ms=int(round(float(result["elapsed_s"]) * 1000)),
            )
        except Exception:
            pass

    results: list[dict] = []
    verdict = "GATES_FAIL"
    telemetry_started = False
    telemetry_closed = False
    telemetry_span = None
    try:
        if begin_span is not None:
            try:
                started = begin_span(packet, "verification", "verifier", source="native_gate_runner")
                telemetry_started = started is not None
                if isinstance(started, dict):
                    telemetry_span = started.get("span")
            except Exception:
                telemetry_started = False
        blocked_by = None
        for gate in gates:
            gid = gate["id"]
            command = (" ".join(gate["cmd"]) if gate["kind"] == "shell"
                       else "file_check " + gate["operation"] + " " + gate["path"]
                       if gate["kind"] == "file_check" else "serve-temporal + GET " + gate.get("path", "/"))
            if blocked_by is not None:
                results.append({"id": gid, "cmd": command, "mandatory": gate["mandatory"],
                                "exit": None, "ok": False, "elapsed_s": 0.0, "stdout": "",
                                "stderr": f"Not executed: mandatory gate {blocked_by} failed.", "not_run": True})
                print(f"-- {gid} NOT_RUN (blocked by {blocked_by})")
                continue
            print(f"== {gid} :: {command[:160] if len(command) <= 160 else 'see exact command in report'}")
            if args.no_build and (gid.startswith("G3-") or gate.get("cmd") == ["npm", "run", "build"]):
                skip = {"id": gid, "cmd": "npm run build (omitido por --no-build)",
                        "exit": 99, "ok": False, "elapsed_s": 0.0,
                        "stdout": "", "stderr": "omitido; gate obligatorio => FAIL",
                        "mandatory": True, "not_run": True}
                results.append(skip)
                blocked_by = gid
                print(f"-- {gid} NOT_RUN (--no-build; treated as mandatory failure)")
                continue
            if incremental is not None and incremental.is_build(gate) and build_proof is not None:
                # Reuse only an original executed build, never an arbitrary PASS.
                if incremental.valid_proof(packet, build_proof, ROOT):
                    reused_build = build_proof
                    r = {"id": gid, "cmd": "npm run build", "mandatory": True,
                         "exit": 0, "ok": True, "elapsed_s": 0.0, "stdout": "",
                         "stderr": "REUSED_PASS: no command executed in this attempt.",
                         "reused_from": build_proof["report"], "reused_sha256": build_proof["report_sha256"]}
                    results.append(r)
                    print(f"-- {gid} REUSED_PASS (original={build_proof['report']})")
                    continue
            if gate["kind"] == "shell":
                r = run_shell(gate["cmd"], gate["timeout_s"])
                if incremental is not None and incremental.is_build(gate) and r["ok"]:
                    executed_build = True
            elif gate["kind"] == "file_check":
                from sf_gate_plan import run_file_check
                r = run_file_check(gate, ROOT)
            elif gate["kind"] == "http_serve":
                port = find_free_port(args.port)
                if port != args.port:
                    print(f"-- puerto {args.port} ocupado, usando {port}")
                r = gate_http_serve(
                    port,
                    gate["timeout_s"],
                    gate.get("path", "/"),
                    tuple(gate.get("expect", ("StockFlash",))),
                    **({} if packet in GATES_BY_PACKET else {"record_body": False}),
                )
            else:
                r = {"cmd": gid, "exit": 99, "ok": False, "elapsed_s": 0.0,
                     "stdout": "", "stderr": f"kind desconocido: {gate['kind']}"}
            r["id"] = gid
            r["mandatory"] = gate["mandatory"]
            results.append(r)
            record_gate_result(gid, r)
            print(f"-- {gid} {'PASS' if r['ok'] else 'FAIL'} (exit={r['exit']})")
            if r["mandatory"] and not r["ok"]:
                blocked_by = gid

        mandatory_fail = [r for r in results if r.get("mandatory") and not r["ok"]]
        verdict = "GATES_PASS" if not mandatory_fail else "GATES_FAIL"
        if verdict == "GATES_PASS" and evidence_before is not None:
            try:
                if evidence_before != evidence.fingerprint(packet, ROOT):
                    verdict = "GATES_FAIL"
                    print("FAIL: candidate changed during verification; rerun full gates.")
                elif reused_build is not None and not incremental.valid_proof(packet, reused_build, ROOT):
                    verdict = "GATES_FAIL"
                    print("FAIL: original build proof changed or expired; rerun full gates.")
            except Exception:
                verdict = "GATES_FAIL"
                print("FAIL: candidate identity no longer verifiable; rerun full gates.")
    except BaseException:
        if telemetry_started and end_span is not None:
            try:
                end_span(packet, "verification", "verifier", status="FAIL", span=telemetry_span, source="native_gate_runner")
                telemetry_closed = True
            except Exception:
                pass
        raise
    finally:
        if telemetry_started and not telemetry_closed and end_span is not None:
            try:
                end_span(
                    packet,
                    "verification",
                    "verifier",
                    status="PASS" if verdict == "GATES_PASS" else "FAIL",
                    span=telemetry_span,
                    source="native_gate_runner",
                )
            except Exception:
                pass
    guide = guide_handoff(packet)
    roadmap = roadmap_handoff(packet)
    if packet not in GATES_BY_PACKET:
        report = write_report(packet, results, verdict, guide, roadmap, candidate=evidence_before)
    else:
        report = write_report(packet, results, verdict, guide, roadmap)
    # Only original executed build results seed the short-lived per-gate cache.
    # A PHP failure after a successful build does not discard that build result.
    if incremental is not None and build_before is not None:
        try:
            if executed_build and evidence_before == evidence.fingerprint(packet, ROOT):
                incremental.record(packet, build_before, report, ROOT)
            elif reused_build is not None and incremental.valid_proof(packet, reused_build, ROOT):
                incremental.save(packet, reused_build, ROOT)  # preserve original timestamp, never refresh
        except Exception:
            print("BUILD_EVIDENCE_UNAVAILABLE: future build will run.")
    if verdict == "GATES_PASS" and evidence is not None and evidence_before is not None:
        try:
            if reused_build is None:
                saved = evidence.record_success(packet, evidence_before, report, ROOT)
            else:
                saved = evidence.record_success(packet, evidence_before, report, ROOT, reused_build=reused_build)
            if not saved:
                print("EVIDENCE_NOT_REUSABLE: source changed during verification.")
        except Exception:
            print("EVIDENCE_UNAVAILABLE: PASS remains valid; future run must verify again.")
    for doc in (guide, roadmap):
        print(f"Estado documental {doc['label']}: {doc['status']}")
        if doc["status"] in ("GUIA_PENDIENTE_CHATGPT", "ROADMAP_PENDIENTE_CHATGPT"):
            print(f"Pendiente ChatGPT ({doc['label']}): {doc['pending']}")
            print(f"Handoff ({doc['label']}): {doc['instruction']}")
    print(f"Reporte: {report}")
    print(f"Veredicto: {verdict}")
    if verdict != "GATES_PASS":
        print("FAIL: al menos un gate obligatorio fallo; no presentar como PASS.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
