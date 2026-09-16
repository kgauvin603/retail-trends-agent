# SerpApi and Apify collectors

## Configuration and credentials

Production reads `/home/opc/Projects/.env`, then a project `.env` if present, then supported process environment overrides. Tests and nonproduction projects read only their own `.env` and process environment. Values are never included in collector output, errors, evidence, client status, or Git.

Supported names:

- `SERPAPI_TOKEN` (or `SERPAPI_API_KEY`)
- `APIFY_TOKEN` (or `APIFY_API_TOKEN`)
- `HELIUM_EMAIL`, `HELIUM_PASSWORD` identify interactive Helium credentials; they do not authorize or enable its MCP integration.

`config/default.json` selects `google_shopping_provider: "serpapi"`, enables `apify_enabled`, and sets `scraper_cache_seconds: 3600`. Set the Google provider to `browser_import` to explicitly use the previous manual workflow. A SerpApi error never silently substitutes a browser capture.

## Google Shopping through SerpApi

Three sequential `google_trends` / `RELATED_QUERIES` requests collect US Shopping-category Google Shopping rising queries for `now 7-d`, `today 1-m`, and `today 12-m`, with an empty query. Category-wide empty-query collection was live-tested even though SerpApi's general documentation labels `q` required. A future response rejecting that scope is an explicit provider failure; the collector must not quietly replace it with a seeded query.

The adapter checks returned request filters, source creation time, percentage values, duplicate terms, and response schema. `Breakout` stays a qualitative label. It preserves the provider response timestamp even when SerpApi serves a cached result. Only allowlisted evidence fields are saved; metadata links containing credentials are discarded.

`config/query-classifications.json` carries the reviewed product/store/brand/synonym decisions from the earlier browser captures. Unknown terms remain `unreviewed`, appear in the source diagnostic count, and cannot fill a product ranking until reviewed. Classification decisions do not supply or alter numerical observations. Import and validator still use the shared 24-hour evidence window. Collection success does not imply complete evidence; each required window needs at least one supported product, capped at ten in the report.

Each period has a cache. Authentication or quota errors stop remaining calls; errors are cached too to avoid repeated spending inside correction loops. A per-provider file lock prevents concurrent duplicate collection. Requests have finite timeouts and do not automatically retry within a call. There are at most three SerpApi search requests per cache refresh.

## Amazon lists through Apify

Actor: `santamaria-automations/amazon-bestsellers-scraper`.

The input contains only the US Kitchen & Dining Best Sellers URL. Runs request at most ten rows total, one category at a time, 1 GB memory, a 120-second actor timeout, and a **$0.05 maximum total charge**. No other provider credentials are sent to this community actor.

The collector starts an asynchronous run and persists its run ID, then polls a bounded number of times. Later calls resume a pending run. A transport failure with an unknown start outcome stops new submissions for the persisted 24-hour job window; an operator can inspect the Apify console before clearing that marker. Completed results are cached for one hour. Successful actor status alone does not mean data exists: individual list counts distinguish full, partial, and empty results.

The validator checks saved-response hashes, actor identity, run identity, UTC timestamps, marketplace, exact list URLs, ASINs, duplicate identities/ranks, and contiguous ranking positions. Apify observations have their own report section and claim inventory. List position is not a measured rank-change percentage or sales-growth rate. Movers & Shakers is retired and is not a required source. Best Seller data remains list-position evidence, never measured growth. Scope-specific caches prevent old Movers coverage diagnostics from entering new runs; legacy evidence remains verifiable. A pending or ambiguous legacy actor run blocks a new launch to avoid overlapping charges.

## Helium test result

The supplied credentials were located and one direct sign-in attempt from OCI reached Helium's reCAPTCHA requirement. No incorrect-password result was observed, but this does not prove the password is valid. Interactive authentication is required. The previously verified browser session provides the free tool; automated MCP access remains locked behind the account's plan entitlement and OAuth.

## Commands

```bash
.venv/bin/retail-trends collect --source serpapi
.venv/bin/retail-trends collect --source apify
```

These collect evidence only and never send email. They also participate in the standard weekly `collect_data` tool. The same deterministic and independent PASS requirements govern publication. Client statuses include the provider, unreviewed-query count, and per-list coverage without private raw paths or tokens.

## Provider documentation

- https://serpapi.com/google-trends-api
- https://serpapi.com/google-trends-related-queries
- https://docs.apify.com/api/v2/actors-runs-post
- https://apify.com/santamaria-automations/amazon-bestsellers-scraper
