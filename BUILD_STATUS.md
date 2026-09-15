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
- Publication retry authorized: the refreshed dotenv token was parsed locally and used only as an HTTPS Authorization header. Authenticated identity was verified, the target repository was confirmed absent before creation, and publication is proceeding with ephemeral authentication only. No token is persisted or displayed.
