# Source access and ranking semantics

## Current implementation

- **Amazon Best Sellers:** The OCI collector downloads the public US Kitchen & Dining category and parses ranks, ASINs, and product titles. The validator re-parses the saved HTML and checks the source hash and freshness. This is a current popularity snapshot, not a weekly growth rate. Live test on September 15, 2026 returned 30 products.
- **Census:** The collector now follows official MARTS advance time-series downloads, including the current advance month. It keeps seasonal factors separate from sales and independently verifies source values and MoM/YoY calculations. The previous MRTS fallback lagged by one month. Census is macro context, never product ranking evidence.
- **Google Shopping discovery:** The default collector now calls SerpApi automatically for all three windows; see [scraper integrations](scraper-integrations.md) for credentials, cache bounds, classification, and provenance. The previous explicit import mode uses fresh browser captures in `data/discovery/*.json` contain the provider's rising-query results and an explicit classification for products, stores, brands, and duplicate synonyms. Captures expire after 24 hours. The collector does not pretend these are a working historical API. September 15 evidence supports ten monthly and annual product queries, but only five eligible weekly queries.
- **Five-year Google Trends:** `data/context/google_seasonality.json` contains weekly observations from one normalized five-year view. Seasonal checks require complete calendar years, reject gaps/duplicates, and compare recurring peak months. Partial years are excluded.
- **Helium 10:** The free tool returned seven Home & Kitchen products with rounded estimated monthly units and revenue. The browser was already authenticated on a free account. `data/context/helium10.json` is a fresh browser import, not automated access. The official MCP requires Diamond or higher and OAuth; a password in `.env` alone does not enable it. No upgrade was purchased or seller account connected.
- **Pinterest:** The public Trends overview exposes Pin-save spotlight topics. These are early-interest and seasonal context, not SKU sales. `data/context/pinterest.json` is a fresh browser import and expires after 24 hours.
- **TikTok:** Public Creative Center previews expose hashtags. The old Top Products URL redirected to the redesigned homepage during the September 15 check. No current product ranking or supported automatic adapter was obtained.
- **Amazon Movers & Shakers:** The collector now parses supported product-card layouts and returns typed diagnostics for empty pages, access challenges, HTTP errors, and parser failures. It no longer mistakes background robot-detection scripts for an access block. The live category page previously explicitly reported no movers. A 24-hour rank change must never populate weekly/monthly/yearly sales-growth columns. See `quality-service-contract.md` for the required-source publication gate.
- **Circana / NIQ / Similarweb:** No licensed adapters or current product exports are configured. Similarweb Retail Intelligence contains estimates and connected first-party data; do not label all of it actual POS.

- **Apify Amazon lists:** A bounded actor collects up to ten Kitchen & Dining products per requested list, with separate coverage diagnostics. Live testing returned Best Seller records but no Movers records. List positions remain separate from measured rank changes.

## Reports and validation

The report renders source-specific rankings and actual available values. It never substitutes hardcoded products, dates, Census figures, or a grid of null placeholders. Ten means a maximum of ten eligible entries, not permission to fabricate or pad a list. Store names and duplicate query synonyms are excluded explicitly. Search, rank, estimated sales, and POS remain separate metrics.

`python -m retail_trends_agent.source_preview --project /home/opc/Projects/retail-trends-agent --validate` collects current sources, runs deterministic checks and Astra review, and produces an HTML/PDF preview. It never calls SMTP and does not invoke the per-candidate Sol researcher. The existing weekly pipeline still supports sequential Sol research for up to ten discovered candidates and independent Astra validation.

The weekly delivery pause remains in force. Source imports do not create an unattended browser refresh. Do not resume delivery until the desired report scope and remaining access gaps are resolved. The source-preview output remains unapproved by design, regardless of whether individual facts verify.

## Official access documentation

- Census MARTS: https://www.census.gov/retail/marts/www/timeseries.html
- Amazon Best Sellers: https://www.amazon.com/gp/bestsellers/kitchen
- Google Trends: https://trends.google.com/trends/explore
- Helium 10 free tool: https://www.helium10.com/tools/free/amazon-trending-products/
- Helium 10 MCP: https://kb.helium10.com/hc/en-us/articles/51580564409883-Getting-Started-with-Helium-10-MCP
- Helium 10 OAuth contract: https://github.com/helium10/Helium10-MCP
- Pinterest Trends: https://trends.pinterest.com/
- TikTok Creative Center: https://ads.tiktok.com/creative/creativeCenter/trends
