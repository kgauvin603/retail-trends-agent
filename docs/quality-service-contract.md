# Validation, repair, and client contract

## Release policy

A report can be published only when deterministic accuracy, completeness, and quality all PASS, every deterministic claim check passes, and Astra returns PASS for all three dimensions and every expected claim ID. Missing IDs, WARN, FAIL, unavailable review, fabricated citations, and changed report text reject publication. Astra citations must appear in its actual web-search results.

Email and the future API use the same `publication.release_errors` gate. The gate loads saved review evidence, verifies the exact reviewed Markdown, and checks the final output digest. A caller-supplied `approved: true` is insufficient. Legacy mail methods cannot send. The live-test email command cannot bypass review; local dry-run previews remain available. SMTP delivery reserves its deduplication marker before sending, including ambiguous failures.

## Bounded correction loop

The production workflow and saved-report re-review use at most three validation attempts (`max_validation_attempts`, hard ceiling 3). Each attempt has a separate immutable audit directory.

1. Collect sources, rebuild calculated claims, and run the deterministic hook.
2. Repair actionable source failures before spending model calls. Reload newer browser imports; retry recoverable collector failures. Do not interpolate missing histories or lower required coverage.
3. Run bounded per-candidate research, then independent review of the exact report.
4. Send rejected candidate claims back to research with their validation feedback. Refresh relevant source evidence for rejected source claims. Rebuild and revalidate the changed report.
5. Stop on PASS, the attempt limit, or no progress. Credit exhaustion, access challenges, unconfigured access, and data gaps needing external input produce a blocked job. Failed runs preserve the last approved report and never send a substitute.

The default requires Google Shopping discovery and Census. Amazon Movers & Shakers was retired at the owner’s request; it is neither collected nor a publication requirement. Amazon Best Sellers remains an active supporting source. Each requested window requires at least one supported product (`min_products_per_period: 1`) and displays up to ten (`top_n: 10`). Fewer than ten is acceptable with the actual count disclosed. Empty periods still block publication, and all evidence and quality checks remain mandatory. A source reporting zero records is not a successful connection. Optional sources have separate statuses rather than being silently treated as required or substituted for another metric.

## Google Shopping freshness

Imports and validation share a rolling 24-hour freshness check using timezone-aware UTC timestamps. A capture from the previous UTC date remains valid within that window; midnight alone does not expire evidence. Future timestamps, missing timezones, captures older than 24 hours, unrelated report dates, and provenance or value mismatches still fail. Capture timestamps remain visible in the report, and product-count requirements are unchanged.

## Historical Amazon Movers diagnostics

Movers & Shakers is no longer in the live collector registry or the Apify request. The parser and evidence checks remain available for previously saved reports. The retired collector targeted the public US Kitchen & Dining page. It ignores scripts/styles for challenge detection; a background `robotdetection` or `CBI_ROBOT_MITIGATION` token is not a challenge. Real CAPTCHA forms stop collection.

Codes distinguish `source_empty`, `empty_response`, `access_challenge`, `http_error`, `timeout`, `network_error`, `parse_error`, `unexpected_page`, `unexpected_redirect`, `invalid_rank_change`, `duplicate_products`, and `incomplete_ranking`. Raw response hashes, timestamps, status, and response size are retained privately.

Supported cards require ASIN, product name, mover rank, current sales rank, prior sales rank, and displayed percent movement. The parser checks arithmetic, duplicate identities, rank continuity, scope, and freshness. It fails closed on unfamiliar markup. A 24-hour rank change never fills weekly, monthly, or annual sales-growth fields. Parser fixtures verify the supported layouts; a live empty page cannot validate live product parsing.

## Client read model (version 1)

This is a Python service boundary and CLI contract, not a deployed public HTTP server. An authenticated API can later map these functions to endpoints; the iPhone client should consume these JSON contracts without running collectors or receiving credentials.

- `service.get_job_status(base, job_id)`: job state plus current run progress.
- `service.get_run_status(base, run_id)`: state, attempt, maximum attempts, source health, actionable issue codes, and report availability.
- `service.get_report(base, run_id)`: the reviewed report and validation output, or `ReportNotReady`. An HTTP adapter should map this refusal to HTTP 409 and never serve the private preview as fallback.

CLI equivalents:

```bash
.venv/bin/retail-trends --project /home/opc/Projects/retail-trends-agent service-job JOB_ID
.venv/bin/retail-trends --project /home/opc/Projects/retail-trends-agent service-status RUN_ID
.venv/bin/retail-trends --project /home/opc/Projects/retail-trends-agent service-report RUN_ID
```

Run states are `collecting`, `researching`, `validating`, `repairing`, `approved`, `blocked`, `failed`, or `not_found`. A blocked job includes `external_action_required`, `no_progress`, or `attempt_limit` as its stop reason. Clients should show the source/issue explanation rather than a report full of empty cells.

Source fields are `id`, `status`, `code`, `records`, `record_type`, `http_status`, `retrieved_at`, `automatic`, and `retryable`. Source states distinguish `ready`, `manual_import`, `degraded`, `empty`, `blocked`, `unavailable`, and `not_connected`. This is operational collection health, not a substitute for claim validation. Public status objects exclude model prompts, private paths, credentials, and raw source bodies.

Reports are immutable dated snapshots. Serving an approved historical report does not claim that its underlying data is current; a new weekly run needs fresh evidence and its own approval. Browser imports do not become unattended integrations because they passed one report's validation.

Authenticated scraper statuses add `provider`, `returned_queries`, `unreviewed_queries`, and `list_counts`. `pending` identifies an Apify run that can be resumed; no duplicate actor is started during polling. See [scraper integrations](scraper-integrations.md).
