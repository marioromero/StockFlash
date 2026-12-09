# CASHOPEN-001 — Cash session opening and branch control (P0)

status: APPROVED
approval_basis: existing_approved_contract_owner_delegation_2026-11-16
new_business_decisions: NONE
publication_mode: AUTO_GIT
execution_mode: ONE_SMALL_WAVE
stage: R6_POS_PREREQUISITE

## Scope
Part 1 §8.7 CSH-01/03, RN-33/36/74; Part 2 §3.3, §4.6, §4.14, §8.2 and §0.1. Reuse verified POSSTATION-001, branch configuration, module/license/RBAC, audit and document sequences. Deliver opening and scoped current-session viewing only. No closing, movement, payments, sales, drawer hardware, reports or fake cash settlement. CSH-05 closure follows once required dependencies exist.

## Acceptance
- Add only canonical cash_sessions table per §8.2, including nullable closure fields, timestamps, branch-number unique constraint, status index and generated nullable unique open_station_key/open_user_key. Preserve existing schema. Use portable equivalent CASE expressions on SQLite and canonical MariaDB semantics; test actual collision constraints with independent inserts, including closed rows and cross-branch same-user conflicts. Do not weaken constraints to make tests pass. No actual MariaDB execution.
- Use existing branch requires_cash_control toggle (already in BranchRequest/controller); verify UI and persistence, avoid duplicate settings. RN-36 disabled branch must not require/open a session for normal POS flow; expose a reusable explicit policy for later checkout, without implementing sales. Do not silently close sessions when control is disabled or station is revoked.
- Authenticated user with cash.open_close in the resolved active branch can open a session only for their valid active station resolved from existing device cookie, never from trusted client IDs alone. Revalidate station/token/branch/user authorization and state in transaction, including concurrency with station reassignment, deactivation/revocation. Missing/mismatched token, unauthorized branch, disabled POS, read-only license or disabled branch cash control reject writes. Cookie identifies station, never user. No token/hash exposure.
- Opening amount nonnegative exact DECIMAL(14,2), respect configured currency decimals without float arithmetic; reject malformed/overflow/forged values. Zero allowed. Derive user, branch, station, timestamps, open status and blind-close snapshot from trusted server context; use canonical configuration default cash_blind_close=true. No client-supplied closure totals/status. Allocate unique branch cash_session number via existing sequence service, within transaction; preserve max length and rollback correctness.
- DB uniqueness is final guard: at most one open session per station AND per user across branches. Concurrent duplicate fails safely without partial sequence/session/audit writes. Do not overwrite/reassign an open session. Existing sessions persist across login/logout/day boundaries. Provide clear Spanish status/error and view of current authorized session; restrict other users' details to existing cash.view_all in authorized branch. No arbitrary cross-branch listings.
- Audit opening atomically, using safe nonsecret IDs and appropriate financial amount; audit failure rolls back. No writes on GET. No token or PII in logs/props. Existing web CSRF and session guards apply. UI es-CL, accessible, dashboard link only for eligible actors; do not promise close functionality before delivery. Preserve public read-only roadmap/docs and protected setup.
- Tests: real isolated SQLite schema/unique constraints, FK, sequence and audit rollback, successful opening/zero, invalid money, forged IDs, module/license/branch/permission matrix, missing/revoked cookie, cross-user/station conflict, cross-branch user uniqueness, disabled cash policy and no forced session, GET read-only, no leakage, existing regression coverage. Explicitly defer MariaDB locking/concurrency and real browser UX; never claim production. Test coverage for acceptance-specific behavior in PHPUnit. Review exact-tree independently, full mandatory gates and exact published SHA full CI.
- User documentation in documentacion per template; flag GPT semantic HTML/metadata handoff. No edits to approved packet, central verifier, frozen legacy gate registry or GPT-owned HTML. Preserve contract and existing controls.

## Gates
Common mandatory gates plus PHPUnit cover all acceptance; no separate shell or duplicate test gates.

```stockflash-gates
[]
```

## Execution
Safe sync once via existing safe_git_pull.py; require SYNC_OK. Use compatible PHP 8.3; install reviewed dev dependencies from committed lockfile if needed; no system PHP changes. Run sf_verify.py CASHOPEN-001 --reuse-evidence; declarative common gates, independent read-only QA, exact-tree AUTO_GIT, exact SHA CI. No new audits, telemetry, recurring benchmarks or agents. No remote DB, real migration/seeding, secrets, deployment or new dependencies. Max three correction cycles. Return compact RESULT/BLOCK. 
