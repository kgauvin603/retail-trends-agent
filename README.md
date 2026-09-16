# Retail-trends research agent

An evidence-first, two-stage Python CLI: `research` creates candidates from timestamped stored observations; the independent deterministic `validate` stage recomputes support checks and gates verified rankings. It does **not** claim a universal fastest-selling-product list.

## Quick start

```bash
cd /home/opc/Projects/retail-trends-agent
python3 -m venv .venv
.venv/bin/pip install -e . pytest==8.3.5
.venv/bin/retail-trends doctor
.venv/bin/retail-trends collect --source census
.venv/bin/pytest -q
```

Use only lawful, supported exports. CSV columns are `product,metric,unit,observed_at,value`; optional columns are `source,geography,url,coverage`. Import a licensed provider or a Google Trends/Amazon export with `retail-trends import FILE --source google_trends`. Synthetic fixtures must have `--synthetic` and are never live evidence.

Native Google Trends imports accept the metadata lines plus `Day,term` or `Week,term` CSV header. For a verifiable 7/30-day result, export a daily US window of at least 60 days, import it, then research and validate; a 90-day daily export cannot establish 365-day growth. Weekly exports are retained, but are not complete daily evidence. Google history still requires a supported import or API connection. Amazon Best Sellers and Census advance data have live public collectors. Fresh Google Shopping browser captures supply source-ranked product discovery. See [source access and limits](docs/source-access.md) for Helium 10, Pinterest, TikTok, and the exact meaning of each source. Use `examples/google_trends_widget.csv`, `examples/amazon_snapshot.csv`, and `examples/paid_provider_generic.csv` for optional CSV imports.

`config/default.json` supplies the US default geography, source-ranked discovery mode, and top-N; override the watchlist with `research --products "product A,product B"`, geography with `--geography`, or point to another JSON file with global `--config`. Categories are scope metadata unless a provider has an explicitly documented discovery universe.

```bash
.venv/bin/retail-trends import my_calibrated_google_export.csv --source google_trends
.venv/bin/retail-trends research --as-of 2026-09-15 --top-n 10
.venv/bin/retail-trends validate reports/research.json
.venv/bin/retail-trends report reports/validated.json
```

The database is `data/retail.sqlite`; raw provider responses live in `data/live` with a SHA-256 recorded for imports. The Census collector follows the official public MARTS advance time-series downloads and needs no API key. UTC retrieval timestamps, bounded request timeouts, and raw hashes support reproducibility. SQLite snapshots allow historical comparisons only after enough daily observations exist.

## Semantics and safety

Google Trends is a normalized indexed search-interest export, not sales; separately normalized exports are incomparable and must not be used for cross-export ranking. Amazon Movers & Shakers is a 24-hour rank movement, not sales growth and cannot prove 7/30/365-day trends from one snapshot. Census Advance Monthly Retail Trade is public US category-level sales context, not SKU evidence; it is generally released about nine working days after month end. The CLI discovers official MARTS advance downloads; it does not substitute the later full MRTS workbook. Similarweb Retail Intelligence includes market estimates and connected first-party data; it is not universally actual POS. Circana, NIQ and Similarweb require existing configured credentials or imports—this project buys nothing and contains no secrets.

Only complete adjacent periods are computed (7 vs prior 7, 30 vs prior 30, 365 vs prior 365); zero baselines and missing daily history are explicitly unavailable. Seasonality requires at least 700 daily observations across two annual cycles and confirms the same calendar-month uplift in both years. Rankings are restricted to compatible source/metric/unit groups. The validator independently recomputes every claim, checks source identity, raw-file SHA-256, URLs, age and date windows, independently reorders top-N, and gates each product/period separately; failed evidence cannot enter `verified_rankings`. Independent Astra review checks accuracy, completeness, and quality after deterministic verification; it cannot override deterministic failures. Every rendered source row has an explicit claim ID, and missing claim verdicts reject approval. Browser-source numbers can pass saved-record checks while remaining independently uncorroborated.

Official references: [Census API](https://api.census.gov/data/timeseries/eits/mrtsadv.html), [Census current release schedule](https://www.census.gov/retail/release_schedule.html), [Google Trends](https://trends.google.com/trends/), [Amazon Movers & Shakers](https://www.amazon.com/gp/movers-and-shakers), [Similarweb developer docs](https://developers.similarweb.com/).

## Live sources and delivery

Each run attempts Census MARTS advance downloads, Amazon Best Sellers (direct and via Apify), and Google Shopping discovery via SerpApi, and loads fresh Helium 10/Pinterest/seasonality imports. Movers & Shakers is retired from collection and required-source checks. Google Shopping discovery and Census remain required; each requested period requires at least one supported product and displays up to ten (`min_products_per_period: 1`, `top_n: 10`). Shorter lists disclose the actual count. PASS in every validation dimension remains mandatory. Google Trending Now RSS is retained only as news discovery; it does not populate retail rankings. RSS/news spikes and Amazon 24-hour rank movement are never sales or comparable-period ranking evidence. Google’s official Trends API is alpha access only; unconfigured credentials remain unconfigured. Census category context is stored separately and is not a product ranking.

`retail-trends email-doctor` reports only SMTP configured/missing field names. `retail-trends email-dry-run RUNTIME_RUN_DIR` writes a safe `.eml` without sending. Sending occurs after validation only when an existing authenticated relay has `SMTP_HOST`, `SMTP_PORT`, `SMTP_SENDER`, `SMTP_USERNAME`, and `SMTP_PASSWORD`; STARTTLS/SSL verifies certificates. The two authorized recipients are fixed in runtime code. Normal and explicit test delivery construct a responsive HTML/plain-text message and attach only a styled, selectable-text PDF briefing; SMTP acceptance is not claimed to be inbox delivery.

Delivery is additionally fail-closed: set `DELIVERY_ENABLED=1` only in the production local dotenv, remove `runtime/DELIVERY_PAUSED` only after review, and require an approved useful report. Incomplete, synthetic, stale/failed-quality, replay, and dry-run workflows do not create SMTP transports or send attachments. Test projects never inherit the parent dotenv and test sockets are blocked.

## Weekly orchestration

### Six-tool execution contract

`run`/cron dispatches only these registered tools: `collect_data` (provider network and evidence write), `research_candidate` (one configured candidate; Sol web search), `calculate_trends` (SQLite-only comparable-period math), `build_report` (generated findings/citations), `validate_report` (deterministic hook plus independent Astra review of the report), and `send_report` (the sole SMTP-capable stage). Research and validation have no SMTP, arbitrary filesystem, subprocess, or shell capability; the dispatcher rejects unexpected tool inputs and each tool has an explicit input/output key contract.

Each candidate checkpoint is ignored runtime data keyed by candidate, `as_of`, safe handoff hash, model, effort, output budget, and checkpoint schema version. Only structurally valid completed research is reusable; failed candidates are not cached and do not discard other candidate checkpoints. `max_research_candidates` bounds Responses research requests per run (default 10); each candidate gets one request and the correction loop may retry recoverable failures or rejected candidate claims within its hard limit of three validation attempts. Credit exhaustion and unconfigured access stop immediately. Hosted web search may make its own internal searches and is not separately capped by this application. Responses budgets are separately configurable with `LLM_RESEARCH_MAX_OUTPUT_TOKENS` and `LLM_VALIDATOR_MAX_OUTPUT_TOKENS`, both defaulting to 32000 (including reasoning).

Email receives a strict generated-output DTO only: `report_markdown` plus a clean validation object containing approval, the three dimensions, and claim reasons. Transport envelopes retain recipients/run/dedup identifiers separately. Raw evidence paths/hashes, prompts, transcripts, response IDs/usage, configuration, and agent state are never placed in scheduled or one-off email attachments. The emailed Markdown is frozen before Astra review and its private DTO digest is checked again at delivery, so a post-approval output mutation fails closed.

`retail-trends run` locks against overlap, collects only configured/accessible sources, writes atomic per-run files under ignored `runtime/runs/`, then invokes `retail_trends_agent.validation_hook` as a separate JSON subprocess with a 60-second bounded timeout. The hook checks deterministic accuracy (math, windows, hashes, provenance and semantics), completeness (periods, seasonality, dates, coverage and limitations), and rule-based presentation quality. It fails closed on a crash, timeout, malformed contract, no data, or failed mandatory check. A period may pass independently; incomplete 30/365 history never invalidates a supported 7-day result. `runtime/last-good.*` changes only for approved runs.

The active host scheduler is a single existing-user Cronie entry, evaluated Mondays at **12:00 America/New_York** and DST-aware through `CRON_TZ`. Its command explicitly changes to `/home/opc/Projects/retail-trends-agent` and supplies `--project /home/opc/Projects/retail-trends-agent`, so cron’s home-directory working directory cannot redirect output or storage. Cron skips missed runs; it does not provide systemd Persistent catch-up. Inspect it with `crontab -l`, inspect the daemon with `systemctl status crond`, run now with `.venv/bin/retail-trends run`, and disable it by removing only the two lines in `schedule/retail-trends-weekly.crontab` from `crontab -e`. Its output is ignored at `runtime/cron.log`.

`schedule/retail-trends-weekly.crontab` is the installed template. The user-systemd templates are retained only as an alternative for hosts with an already persistent user manager; do not enable both mechanisms:

```bash
mkdir -p ~/.config/systemd/user
cp schedule/retail-trends-weekly.{service,timer} ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now retail-trends-weekly.timer
systemctl --user list-timers retail-trends-weekly.timer
```

Inspect/run/disable the optional systemd alternative: `systemctl --user status retail-trends-weekly.timer`, `systemctl --user start retail-trends-weekly.service`, and `systemctl --user disable --now retail-trends-weekly.timer`. The service references this project’s `.venv` and working directory; it stores no GitHub token and opens no ports.

## Source-backed preview

```bash
.venv/bin/python -m retail_trends_agent.source_preview --project /home/opc/Projects/retail-trends-agent --validate
```

The preview collects sources, validates saved records, and requests Astra review without invoking candidate Sol research or SMTP. Use `--saved-run runtime/runs/RUN_ID` to review still-fresh saved evidence without recollecting. The preview stays unapproved by design. A failed API request is recorded without fabricating a verdict; `credit_balance_exhausted` requires available provider credit before another independent review. Browser captures expire after 24 hours and do not establish automatic refresh.

## PASS-only publication and app readiness

The production workflow now uses a bounded correction-and-revalidation loop. WARN and FAIL both prevent email and API publication, including live-test email. Saved approval must cover the exact report and every claim; no client can approve a report by setting a boolean. Read the [quality and client contract](docs/quality-service-contract.md) for repair limits, Amazon diagnostics, versioned source/job statuses, and CLI read-model commands. The service boundary is ready for an authenticated HTTP adapter; no public API listener or iPhone app is deployed by this change.

## Automated scraper connections

SerpApi now collects Google Shopping rising queries for the week, month, and year. Apify provides a bounded Amazon list collector. See [configuration, limits, validation, and commands](docs/scraper-integrations.md). Both run through the existing collection tool and PASS-only publication gate.

### Optional supporting research

Think with Google and accessible Coresight reports provide automatically refreshed, dated editorial context. They are optional and excluded from product rankings. Restricted or outdated pages are skipped with explicit source diagnostics. See [editorial sources](docs/editorial-sources.md) for collection limits and validation.
