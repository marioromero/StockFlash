# POSSTATION-001 — POS stations and local device binding (P0)

status: VERIFIED
approval_basis: existing_approved_contract_owner_delegation_2026-11-16
new_business_decisions: NONE
publication_mode: AUTO_GIT
execution_mode: ONE_SMALL_WAVE
stage: R6_POS_PREREQUISITE
active: docs/work/CURRENT.md

## Why / canonical scope
SELLERS-001 and CUSCORE-001 are VERIFIED_TECH. Ahead of ticket sales, prepare station identity using approved Part 1 §8.6 POS-02 (device token) and §8.7 CSH-02 (station CRUD), §7.6 RN-33/RN-36 and Part 2 §4.13 pos_stations. **This table ALREADY EXISTS** in migration `database/migrations/2026_10_16_000013_create_pos_stations_table.php`; reuse it exactly and do not add/alter schema. CSH-01/03+ cash sessions, POS cart, sales/tickets, inventory reservations and fiscal belong to later packets. No readiness/production claim.

## Deliverable
1. Inspect current schema, branch/module/licensing guards and authorization patterns first. Implement minimal seller-independent `PosStation` model and isolated services for station management + device token identity, using only existing `pos_stations`: immutable unique case-normalized code VARCHAR(30), name VARCHAR(100), branch_id, nullable printer_profile thermal58/thermal80/a4, nullable device_token_hash VARCHAR(64), last_seen_at nullable, active flag, SD timestamps/soft deletion. No new tables/migrations/dependencies/permissions, no removal of old schema rows. Codes remain unique including soft-deleted; no hard deletion.
2. Authenticated branch-aware management UI in Spanish at `/settings/pos-stations` (and details as needed): list/search/filter/paginate, create, edit name/printer profile and permitted branch if safe, activate/deactivate, revoke/rebind device. Only users with existing `settings.manage` on the relevant active branch may manage it. Global admin acts across branches; branch-scoped manager cannot read/alter/assign unauthorized branches, cannot submit forged IDs, and cannot escalate by changing branch. Real server-side guards, not just hidden buttons.
3. POS module gating fail closed using current entitlement and installation module convention; do not make POS stations independently billable. License read-only blocks mutations but permits permitted reads. Ensure public /roadmap and /docs/, /setup one-time guard, CUSCORE privacy and SELLERS scope unchanged. Dashboard link only for authorized managers while enabled.
4. Device identity: provide **explicit authenticated administrator action** `bind this browser to station` to generate a cryptographically secure >=256-bit random token, store only its SHA-256 hex digest in `device_token_hash`, and set the raw token only as a `HttpOnly`, `SameSite=Strict` cookie (Secure in HTTPS; localhost dev HTTP handling consistent with existing application). No raw token in DB/HTML/Inertia props/JSON response/query URLs/logs/audit/redirects; do not display/copy it to an admin page. On rebind/revoke/deactivate/branch change invalidate the old token atomically. A read-only resolver must identify the station by cookie hash plus active station/branch for future authenticated POS flows; token identity NEVER authenticates a user or grants permissions. Do not auto-issue tokens on GET/login; no background heartbeat.
5. Access-scoped station listing/detail must never include `device_token_hash`, token or secret. Rotations and status mutations audited in same DB transaction as record changes (station ID, branch ID, changed field names, nonsecret flags only); if audit fails, rollback token changes, assignments and status. Device identification is read-only; `last_seen_at` remains null until an explicitly defined future POS event. Do not claim actual sales sessions are bound.
6. Verify on isolated SQLite `:memory:`: existing schema exact, code uniqueness incl. deleted/case, branch access/IDOR, active branch and module/license gating, allowed printer profiles, authenticated POST and CSRF, no writes on GET, token randomness/256-bit length and one-way hash, cookie attributes, no token leakage in Inertia/DB audit/logs/URLs, cross-browser absent cookie fails, wrong branch/inactive/deleted station fails, explicit rotate/revoke invalidates previous cookie, rollback on audit failure, no auth bypass; no regressions to CUSCORE/SELLERS/inventory or public docs/roadmap.
7. Use existing `scripts/sf_verify.py POSSTATION-001` mandatory deterministic gates/HQAEFF-002 (extend new future packet gate mapping normally, never add to HISTORICAL_PACKETS), independent read-only QA on exact fingerprint, safe AUTO_GIT and exact-SHA GitHub Actions CI 2/2 SUCCESS. No redundant complete reruns. Keep GPT-authored public/docs and resources/roadmap unchanged; technical metadata `GUIA_PENDIENTE_CHATGPT`/`ROADMAP_PENDIENTE_CHATGPT` after publication.

## Existing efficiency tools: passive assessment 1/3 (no new monitoring)
After normal RESULT only, summarize available `sf_verify` and existing timeline evidence: total feature duration, count full verification runs, successful/rejected reuse and reasons, verification duration and only evidenced avoidable reruns. If no token/inference-time data, say NOT_MEASURED; do NOT infer savings. No extra audit pass, no persistent telemetry, no agents, no new logs, no diagnostic mode. Normal feature testing remains mandatory. The next two features repeat this lightweight handoff assessment.

## Hard guards
No actual POS checkout/cart/tickets, sales/payments/cash_sessions, reservations, stock writes, commissions/reports, Fiscal/DTE/Woo, real browsers/devices beyond tests, real MariaDB, remote DB changes, .env/secrets access, unapproved schema, new cron/background jobs or deployment. Avoid technical owner questions; if commercial ambiguity blocks an action, isolate it and report. No force-reset/pull, safe sync once; max three correction rounds.

## External technical closure — 2026-12-09
status: VERIFIED_TECH
published_sha: 173df95c639096a593dde05e2233eab127075bcf
gates: 15/15 GATES_PASS, docs/work/POSSTATION-001-VERIFY-20261123-220309.md
qa: APROBADO independent, docs/work/POSSTATION-001-REVIEW-20261124-2209.md (blob acd26f30bdf8a1b66dd5a0555d93cd8bb72e32f9)
php: 988 tests / 10922 assertions
ci: exact published SHA 45303327858 and 45303327880 SUCCESS
scope: POS-02, CSH-02; 32 reviewed files; no migrations. MariaDB, real browsers/devices, actual installation and deployment NOT_RUN. No remote DB.
editorial: HTML guide, roadmap and Markdown manual updated in same closure commit; require exact editorial CI before next handoff.
