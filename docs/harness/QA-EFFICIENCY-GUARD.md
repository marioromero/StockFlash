# QA Efficiency Guard — HQAEFF-001 Phase A

Reference: executable proof contract and historical HQAEFF-001 background. Routine instructions live in WORKFLOW-EFFICIENCY.

## Verified problem
INVREORDER-001 produced two complete 16-gate runs (194.9s and 195.1s) even though independent QA accepted the first tree. INVWRITE-001 had intervening security fixes, therefore its re-runs are not presumed waste. No claim of measured token savings.

## Executable safe reuse
- Normal sf_verify.py <ID> always executes all declared gates; opt-in sf_verify.py <ID> --reuse-evidence is the orchestrator entry point.
- No/corrupt/expired whole-tree proof, changed source or HEAD, altered/missing report, failed/interrupted attempt or uncertainty: execute the resolved plan, except for a separately validated narrow original-build proof described below.
- Only a real GATES_PASS report from sf_verify with one explicitly validated PASS verdict line, unchanged Git-visible files (tracked AND untracked), same HEAD, matching report checksum, and a finite, valid proof timestamp no older than two hours may be reused. A report containing a GATES_FAIL verdict or merely mentioning GATES_PASS elsewhere is rejected. Print explicit REUSED_PREVIOUS_EXECUTION and original report; do not fabricate another test run or write another report.
- Each real invocation invalidates any old proof at start, then writes one new proof atomically ONLY on genuine GATES_PASS and unchanged source across that invocation. When an initial fingerprint exists, a changed or no-longer-verifiable candidate at the end fails the gate verdict, even if individual commands passed.
- Generated same-feature VERIFY/REVIEW evidence is excluded from source fingerprint. All other Git-visible files are included conservatively. Never inspect .env or private keys, even for hashing.
- Local proof lives in gitignored docs/work/.run/<ID>.gate-evidence.json. Contains only run ID, hashes, timestamp, HEAD and report basename. No secrets, prompts, session history, cost estimates or extra tool/LLM polling.

## Narrow incremental build proof (new declarative packets)
The unchanged-tree guard remains the first lookup. If a full run is needed, the same `--reuse-evidence` flag can reuse an original successful typed build for corrections limited to PHP test sources, with exact reviewed frontend configuration, matching scoped source/runtime markers, original report checksum, original age and identical build artifacts. PHP, contracts, packet checks and every other mandatory gate still execute; some PHP tests inspect Vue and documentation files, so no generic frontend-to-PHP bypass exists. `REUSED_PASS` is not a new execution or timed gate. An actually successful build may be saved even when a later PHP gate fails; reused proof never extends its age. Unknown configurations, ambiguous dependencies, missing runtime/artifacts, or changed/expired proof run the build again. Without the reuse flag, execute the full plan. The aggregate exact-tree proof references its original build evidence and inherits its expiry. Existing legacy plans, independent QA and exact-SHA CI are unchanged.

## Limits and mandatory safeguards
- Short-lived local proof is not an unchanged runtime environment guarantee: changed PHP/Node toolchain, installed vendor/node_modules, test environment, external service, or suspicious failure requires unconditional full verification without reuse flag.
- The proof is not authenticated: anyone with local write access to both the proof and report can forge a matching PASS. It is only a local efficiency hint, NOT a security boundary. Proof symlinks are rejected, but cannot replace OS filesystem permissions.
- This is not a shared cross-machine build cache. Independent QA can reuse verified same-tree gate evidence but must still independently review and probe risks. Publisher still validates exact source and selects files; code-changing publication requires executed full CI. The separate administrative-only CI rule is in CI-001-OPERACION; it never replaces exact-SHA CI verification.
- Do not remove current packet gates, security/authorization checks, regression suite, independent reviewer, CI or privacy guards.

## Clean-up decisions
- Retain HTIME telemetry and 15 existing Python regression tests; they have genuine evidentiary and safety value.
- HOBS-001..004 and optional future Phase 1/2 collector are archived, not operational. No new audit agent, session parser, daemon, JSONL audit report or extra audit-only commit.
- Do not delete historical notes, QA evidence or RUN-REPORT proposal: they are not in the default reading path and their deletion would not save per-run model context.
- Phase B is implemented; see QA-EFFICIENCY-PHASE-B for historical measurements and coverage regression rationale. Do not repeat historical diagnostics.
