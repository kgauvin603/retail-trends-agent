# Optional editorial research sources

`optional_research_sources` enables `think_with_google` and `coresight` in the weekly collector registry. Neither is a required source, a source of product rankings, or a replacement for missing product/period coverage. Disabled or inaccessible optional sources produce explicit statuses without failing completeness. Once included, article metadata and any research claims still require the normal integrity and independent-review gates.

## Public access and bounds

- Think with Google: discover US-edition retail-related URLs from the official Think with Google sitemap and up to two child sitemaps. Prioritize current-year URLs and holiday playbooks because sitemap modification dates can reflect site migrations rather than article publication.
- Coresight: discover report URLs from its free retail reports index. Read only public page content. Registration/subscription prompts, explicit restricted structured data, empty/teaser pages, unexpected redirects and access denials are skipped and diagnosed. No login, purchase, paywall bypass, or credential is used.
- Each collector checks at most five article URLs and retains at most three accessible articles published within the preceding 365 days. This is bounded editorial selection, not an exhaustive or guaranteed newest-article feed.
- Each request has a 15-second timeout and 5 MB response cap. Redirects remain on allowlisted source paths. Results are cached for one hour; included evidence expires after 24 hours.
- No SerpApi/Apify requests or model calls are needed to collect these sources.

## Evidence and report behavior

Each article records its exact source URL, publication date, retrieval timestamp, a bounded public excerpt, and a content-hashed private capture. The validator reparses saved HTML and verifies those fields and capture freshness. A publication date is never used as a study period. Geography and study period remain `not_verified` until research establishes them from the source.

The per-candidate research handoff contains up to two articles per provider with at most 600 excerpt characters per article. It excludes raw HTML and private paths. The research model treats these excerpts as untrusted evidence leads, retrieves citations independently, verifies relevance/dates/geography, and paraphrases supported findings. It cannot use these reports to fabricate rankings or recurring seasonality.

The HTML/PDF briefing includes short linked article titles and publication dates in Supporting research sections. Raw excerpts are not copied into the briefing. Article metadata joins the claim inventory reviewed by Astra; failures cannot bypass PASS-only email/API publication. Editorial collection failures alone do not lower the required coverage threshold or block an otherwise valid report.

Client source statuses use `record_type: research_articles`, `optional: true`, `excluded_from_rankings: true`, counts, retrieval time, and bounded `article_access_issues` (source URL and diagnostic code only).

## Commands

```bash
.venv/bin/retail-trends --project /home/opc/Projects/retail-trends-agent collect --source think_with_google
.venv/bin/retail-trends --project /home/opc/Projects/retail-trends-agent collect --source coresight
```

The existing email settings, Monday schedule, delivery pause, required Google Shopping/Census sources, and all-dimensions-PASS rule are unchanged.
