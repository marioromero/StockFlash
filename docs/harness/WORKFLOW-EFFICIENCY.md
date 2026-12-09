# OpenCode workflow efficiency — behavior-preserving controls

**Goal:** reduce context and repeat work, not reduce verification. This is the routine entry point; read QA-EFFICIENCY-GUARD/PHASE-B only for proof or coverage-policy details. This file is subordinate to AGENTS.md, the packet and deterministic gate definitions. It guides the orchestrator, implementer, independent reviewer and publisher.

## Reading and investigation
1. Start from active packet, exact diff (tracked **and untracked**), changed-file manifest, current SHA and previous unresolved findings. Search limited target paths and dependency calls before using repository-wide glob. Expand if justified, not on a fixed checklist.
2. Prefer native read/grep/glob and narrow ranges; no redundant Get-Content/Select-String/Python scanning when the same content is already in context. Do not repeatedly read the same file unless its fingerprint changed or a specific question remains.
3. Always distinguish Unicode code points from encoding corruption. Ordinary accents such as á, ñ, ó are expected; check for invalid UTF-8 or U+FFFD/mojibake instead of flagging every U+00C3. One precise scan of changed source files suffices unless evidence shows another problem.
4. Write a short evidence pointer + filename/line and bounded terminal output, not a full 10,000-line log in model context. Keep complete command output in safe local evidence when required, with sanitized report excerpts in Git.
5. Never require the model to reread the long historical harness docs or the entire v2.2 contract on every task. Use MAPA-DE-LECTURA and only task-relevant skill sections.

## Tests, gates and QA

Gate plan discovery is read-only: `py -3 scripts/sf_verify.py <ID> --describe-plan` lists only IDs, mandatory/optional status, timeouts and command families. `--show-gate <GATE-ID>` returns a single definition when needed. Use these only for an actual question; normal `/sf-run` needs neither. Historical definitions live in `scripts/gates_legacy.py`; `sf_verify.py` remains the same execution entry point and exports the existing mapping for compatibility.
For new code-changing product packets the approved packet is the only per-feature plan source. Include exactly one fenced block (JSON, no comments):

```stockflash-gates
[{"id":"EX-schema","kind":"shell","cmd":["python","scripts/check_example.py"],"mandatory":true,"timeout_s":60}]
```

This is a schema example, not a real command. Declare `[]` if the common plan plus PHPUnit covers all acceptance. `id` must be unique; `kind` is `shell` or `http_serve`; `mandatory` is a boolean; `timeout_s` is a positive integer. A shell gate requires `cmd` (argument array); a smoke gate can set `path` and `expect` (list of strings). Shell extras run before build by default; use `phase: "post"` (JSON key/value) for checks needing built assets. HTTP extras run after build. Shared preflight (active APPROVED packet and existing protected paths), contract check, Git diff hygiene, typed build and complete PHP suite are added automatically; separate real typecheck is added if required by the package scripts. Preserve packet-specific scope, secret, schema, documentation-ledger and smoke controls wherever applicable; the reviewer checks acceptance coverage. No implicit waiver or policy override. Old approved plans use the original registry. Do not edit Python for routine packets, or add new entries to the historical registry.

6. Use targeted tests during implementation. Run the complete resolved final plan once per candidate via `py -3 scripts/sf_verify.py <ID> --reuse-evidence`. Valid exact-tree proof may be reused; new declarative packets may reuse only a proven original typed build under the narrow policy in QA-EFFICIENCY-GUARD. Unknown or changed relevant inputs require execution. Fail fast on mandatory failure; remaining gates are NOT_RUN, never PASS.
7. Shared final coverage is one complete mandatory PHP Unit + Feature suite (`php artisan test --parallel --processes=4` when the reviewed ParaTest dev dependency is installed; otherwise sequential `php artisan test`) and one mandatory Vite build including real TypeScript checks (or a separate mandatory typecheck if necessary). `sf_gate_policy.py` validates coverage and rejects duplicates before execution. Never silently waive acceptance-specific gates. Legacy definitions are unchanged.
8. The independent reviewer must inspect changed/untracked files, attack surfaces and acceptance criteria; it **can reuse successful deterministic gate evidence with identical verified fingerprints** instead of routinely rerunning the same full test suite. It may run targeted adversarial repro tests to challenge evidence. Reviewer never approves its own changes or relies on an unverified handoff.
9. Correct previous QA findings and inspect the affected radius. Revalidate the final plan on the changed candidate, with only deterministic authorized evidence reuse, then obtain new independent QA.
10. Publisher compares staged inventory + untracked list + fingerprints with the exact files covered by gates and QA. Rerun only if an actual source/verified evidence mutation occurred; do not rerun the full suite just to restate an unchanged checked SHA. Exact-SHA CI after push remains mandatory. Only the narrow administrative proof described in CI-001-OPERACION permits reuse; code-changing pushes run full CI.
11. No infinite retries, no competing subagent review trees, no repeated diagnosis without a new signal. Maximum correction rounds per active packet remains three; stop with concrete BLOCK when a contract/owner decision or tool permission is genuinely missing.
12. Treat time-consuming local commands and model token consumption separately. Do not claim savings until native metered counts or a controlled A/B with explicit limitations exists.

## Report and publication evidence
For new packets, successful VERIFY reports keep exact gate commands, verdicts, timings, candidate fingerprint, bounded summary and observed PHP totals; additional already-sanitized bounded extracts stay local in `.run` with a checksum. Failed attempts keep normal diagnostics. If local detail cannot be written, the report keeps the original extracts. Publish the final matching VERIFY and REVIEW plus any original VERIFY report referenced by REUSED_PASS; leave unrelated failed attempts local. Never rewrite or delete historical committed evidence. Do not read full local extracts unless QA needs a specific gate.

## Historical audit, no automatic observer
HOBS-001/002/003/004 are closed diagnostics; its Phase 1/2 future collector design is archived, not routine work. Retain native HTIME timing and the minimal local proof guard only. Do not start a session export, audit agent, continuous watcher, second event logger or automatic audit-only publication.

## Stage timing
15. `sf_verify.py` writes its own verification span and gate durations. Do not wrap it in a second orchestrator verification span. Record begin/end only for other genuine delegated stages (implementation, QA, correction, publication, CI wait) once. Timing stays in ignored `.run`; read-only status/summary are optional, and timing never authorizes skipping checks.

On-demand read-only telemetry shortcuts: `/sf-time-status <ID>` and `/sf-time-summary <ID>` wrap the existing local Python CLI. Keep both dormant unless a person or a specific authorized diagnosis invokes them; **do not add automatic model or tool invocations** to ordinary feature runs. The native verifier owns verification timing; do not duplicate it.

## Do not optimize away
RBAC and entitlement checks, CSRF/session/bootstrap guards, transaction/locking tests, privacy and security adversarial review, exact-SHA CI, safe Git, separate read-only QA, owner decisions for deployment/remote DB, and completeness of the final release gates.
