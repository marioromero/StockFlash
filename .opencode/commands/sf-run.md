---
description: Run an approved active packet with delegated implementation, deterministic gates, independent QA and safe publication.
agent: stockflash-orchestrator
---

This is the single routine entry point for approved active Feature Packet `$ARGUMENTS`. Delegate to `stockflash-orchestrator`. **The orchestrator performs the one required safe sync**, so do NOT add another automatic pre-command sync here.

Preflight: packet `status: APPROVED`; active in `docs/work/CURRENT.md`; base exact-SHA CI gate satisfied. STOP on mismatch, missing approval, real owner decision, unsafe remote DB or deployment need.

For newly authored product packets, the approved `stockflash-gates` extras list and shared gates supply the final plan. Do not edit the verifier or historical registry. Missing/malformed declarations block verification; correct via GPT approval, not by improvising or waiving gates. `scripts/sf_gate_policy.py` rejects missing coverage or duplication; historic packets retain their existing mandatory gates. See `docs/harness/QA-EFFICIENCY-PHASE-B.md`.

Delegate `stockflash-implementer` -> `py -3 scripts/sf_verify.py $ARGUMENTS --reuse-evidence` (all mandatory gates) -> read-only `stockflash-reviewer` -> `stockflash-publisher` after matching GATES_PASS and APROBADO. Default AUTO_GIT; only explicit OWNER_GATE needs separate authorization. Max three correction rounds. Checkpoint `docs/work/.run/$ARGUMENTS.json`. Revalidate the resolved final plan and independent QA after changes; only deterministic proof reuse allowed. Publisher checks Git HEAD/origin/main and CI exact SHA. No local `/init`, production, staging, real installation, secrets, DB operations or destructive Git.

The orchestrator owns non-verification stage timing; the verifier writes its own native span. Do not duplicate verification timing. Read-only `sf_timeline.py status <ID>` plus checkpoint is available for recovery only.

Follow `docs/harness/WORKFLOW-EFFICIENCY.md`; historical audits are closed and not routine context.

User guide `public/docs/index.html`, roadmap `resources/roadmap/index.html` and ChatGPT-only context are GPT-authored: OpenCode only checks integration/metadata and flags pending updates. Follow `docs/harness/WORKFLOW-EFFICIENCY.md` to avoid duplicate reads/full QA tests. Owner-facing chat es-CL and normally exactly `OK`; full evidence remains in GitHub.

**After changing .opencode command definitions, do not assume an already running OpenCode session reloaded the file.** If stale behavior is proven, restart the CLI once on a clean checkpoint; do not force/lose work.
