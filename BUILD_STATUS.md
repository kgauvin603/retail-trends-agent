# BUILD STATUS — 2026-09-15 UTC

- Runtime: `.venv` editable install; `./.venv/bin/pytest -q` = **8 passed**.
- Isolated fixture demo: imported two native Google Trends daily CSVs into `/tmp/retail-trends-demo/data/retail.sqlite`; research → validate → report produced verified 7-day `widget` top-1. Missing 30/365 history was warned per claim and did not suppress 7-day verification.
- Validator: independently re-aggregates SQLite observations and exact date windows; rejects altered numeric growth/windows, raw-file hash mismatch, missing provenance/URL, and Amazon multi-day claims. It independently sorts and limits verified rankings.
- Ingestion: generic licensed CSV, native Google metadata/Day-or-Week CSV, and Amazon authorized snapshot CSV all persist observations, absolute raw-file paths, SHA-256, source URLs, UTC retrieval time, metric/unit, geography and coverage. Examples are under `examples/` and are synthetic/documentation only.
- Live smoke: no Census API key was configured. The official key-gated API was not queried with a fabricated credential. The free official MRTS fallback page was reached and returned these official Excel links: `https://www.census.gov/retail/mrts/www/mrtssales92-present.xls` and `https://www.census.gov/mtis/www/mrtsinv92-present.xls`. The tool reports `manual_download_required` because it will not silently scrape/parse legacy XLS; convert/download explicitly and use CSV import. With `CENSUS_API_KEY`, collection parses returned JSON into SQLite category-context observations.
- Google Trends and Amazon collection: manual-export/snapshot only; no official public collection API was found/used, no scraping or robots bypass attempted. Circana, NIQ, Similarweb: configured/import-only; no credentials or subscriptions supplied. Similarweb is digital intelligence, not POS.
- Hook exit 127: no repository was present (`git status` says not a repository), no `core.hooksPath`, hook directory, or hook/127 reference was found under the workspace metadata. This does not affect Python runtime, installed CLI, tests, or smoke paths. No global hooks were modified.
- Scope: CSV/watchlist evidence analyzer, **not** autonomous product discovery. Census output is displayed/labelled as separate category context, never SKU product ranking evidence.

## Publication preflight — 2026-09-15 UTC

- Initialized a new local Git repository in this project only on branch `main`; no global Git settings or hooks were changed.
- Staged only source, sanitized configuration/examples, dependency files, tests, and documentation. `.env`, `.env.*` (except `.env.example`), virtual environments, caches, SQLite/live evidence, reports, credentials, keys, and runtime metadata are ignored.
- Ran a local staged-content scan against the dotenv value(s) and common GitHub token/private-key patterns without printing values: **PASS**.
- `./.venv/bin/pytest -q`: **8 passed**.
- Publication complete: authenticated GitHub identity was verified, the previously absent private repository was created, and `main` was pushed with ephemeral askpass authentication only. The repository-local noreply identity was used because no local identity was configured. No token is persisted or displayed.

## Weekly runner — 2026-09-15 UTC

- Added `retail-trends run`, an atomic, lock-protected orchestration stage with separate validator subprocess contract, per-run JSON/Markdown/log status under ignored `runtime/runs/`, and last-good preservation.
- Dry run in isolated `/tmp/retail-weekly-demo`: exit **2**, explicitly `incomplete`, with research/validation/final/status artifacts. This is correct because configured Census access has no key and no eligible live evidence was present.
- Schedule template: `schedule/retail-trends-weekly.timer` uses `OnCalendar=Mon *-*-* 12:00:00 America/New_York` and `Persistent=true`; next intended trigger is Monday 2026-09-21 12:00 EDT.
- Activation blocked without host changes: `systemctl --user` cannot connect to the user bus (`Operation not permitted`) and `crontab` denies user `opc` through PAM. No linger, privilege, timezone, cron, systemd, network, hook, or permission changes were made.
- Focused outside-sandbox check superseded the sandbox-only observation: `opc` has a running user manager and `/run/user/1000/bus`, but `loginctl` reports `Linger=no` and `crontab -l` reports no crontab. A user timer cannot be relied on after logout, and enabling linger is prohibited for this task. Scheduler activation therefore remains correctly blocked without a pre-existing persistent user manager or administrator-supported scheduler.
- Validator contract hardened: it now requires contract version, boolean decision, a SHA-256 matching the exact research input, matching run ID, and all three `accuracy`/`completeness`/`quality` enum dimensions with reason arrays. Arbitrary valid JSON fails closed.
