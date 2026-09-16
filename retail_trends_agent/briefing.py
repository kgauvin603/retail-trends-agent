"""Evidence-driven report; no hardcoded dates, products, or replacement numbers."""
from datetime import date


def clean(value):
    return str(value).replace('|', '/').replace('\n', ' ')


def markdown(report):
    as_of = report.get('as_of', 'unavailable')
    groups = report.get('source_status', {}).get('google_shopping_discovery', {}).get('groups', [])
    limit = report.get('configuration', {}).get('top_n', 10)
    sections = []
    for period, label in [('30', 'Past month'), ('7', 'Past week'), ('365', 'Past 12 months')]:
        group = next((g for g in groups if g['period'] == period), None)
        rows = [r for r in group['rows'] if r['classification'] == 'product'][:limit] if group else []
        if not rows: continue
        title = f'Top {len(rows)} product searches — {label.lower()}'
        sections += ['', '## ' + title,
                     f"Google Shopping searches, United States, Shopping category. Provider-reported rising-query change versus the preceding period. Captured {group['retrieved_at'][:16].replace('T', ' ')} UTC.",
                     '| # | Product query | Search-interest increase |', '| ---: | --- | ---: |']
        for number, row in enumerate(rows, 1):
            sections.append(f"| {number} | {clean(row['product'])} | {row['display_growth']} |")
        sections += [f"[Google Trends source]({group['url']}). Product queries were selected in Google's published order; store names, broad brand-only queries, and duplicate synonyms were excluded."]
        if len(rows) < limit:
            sections.append(f'Only {len(rows)} eligible product queries were returned for this window; the list is not padded to {limit}.')
    s = ['# Retail Trends briefing', f'As of: {as_of}', '', '## Executive briefing']
    if sections:
        s += ['Live Google Shopping results identify rising interest in the product queries below. These are demand signals, not measured unit sales or a ranking of the entire retail market. Queries can describe product types, brands plus products, or unreleased items; a query does not establish availability.']
    else:
        s += ['A top-10 product list could not be established from current source evidence. See source coverage below for the specific connection gaps.']
    s += sections
    source=report.get('source_status',{})
    amazon=source.get('amazon_bestsellers',{})
    if amazon.get('rows'):
        s += ['', '## Top 10 Amazon Best Sellers — Kitchen & Dining',
              'Current category sales-rank snapshot. This identifies popular products on Amazon; it does not measure how quickly sales increased over the week.',
              '| Rank | Product |', '| ---: | --- |']
        for row in amazon['rows'][:limit]:
            title=clean(row['product']); title=title if len(title)<=100 else title[:97]+'...'
            s.append(f"| {row['rank']} | [{title}](https://www.amazon.com/dp/{row['asin']}) |")
        s += [f"[Amazon source]({amazon['url']}). Captured {amazon['retrieved_at'][:16].replace('T',' ')} UTC."]
    movers=source.get('amazon_movers',{})
    if movers.get('status')=='collected' and movers.get('rows'):
        s += ['', '## Amazon Movers & Shakers - Kitchen & Dining',
              'Biggest gainers in category sales rank over 24 hours. This is rank movement, not unit-sales growth.',
              '| # | Product | Rank now | Rank before | Rank improvement |', '| --- | --- | --- | --- | --- |']
        for row in movers['rows'][:limit]:
            s.append(f"| {row['mover_rank']} | [{clean(row['product'])}](https://www.amazon.com/dp/{row['asin']}) | {row['current_sales_rank']:,} | {row['previous_sales_rank']:,} | +{row['rank_increase_pct']:g}% |")
        s += [f"[Amazon Movers & Shakers source]({movers['url']}). Captured {movers['retrieved_at']} UTC."]
    apify=source.get('apify_amazon',{})
    if apify.get('rows'):
        s += ['', '## Amazon list observations via Apify',
              'US Kitchen & Dining. These are current list positions; the scraper does not provide measured sales growth or the size of a 24-hour rank change.',
              '| List | Position | Product |', '| --- | ---: | --- |']
        for row in apify['rows'][:limit]:
            s.append(f"| {clean(row['list_type'])} | {row['rank']} | [{clean(row['product'])}](https://www.amazon.com/dp/{row['asin']}) |")
        s += [f"[Apify collector]({apify['url']}). Captured {apify['retrieved_at']}."]
    helium=source.get('helium10',{})
    if helium.get('rows'):
        s += ['', '## Helium 10 — sales estimates',
              'Home & Kitchen, Amazon US. Provider estimates for monthly units and revenue, rounded as displayed. The tool did not disclose exact observation dates or a historical growth comparison; these are not audited POS figures.',
              '| Product | Est. monthly units | Est. monthly revenue |', '| --- | ---: | ---: |']
        for row in helium['rows']:
            s.append(f"| [{clean(row['product'])}](https://www.amazon.com/dp/{row['asin']}) | {row['estimated_monthly_sales']} | {row['estimated_monthly_revenue']} |")
        s += [f"[Helium 10 source]({helium['url']}). K = thousand; M = million. Estimates may include product-family aggregation and have not been reconciled to variant-level sales."]
    from .editorial_sources import SOURCES as EDITORIAL_SOURCES, article_label
    for name,spec in EDITORIAL_SOURCES.items():
        articles=source.get(name,{}).get('rows',[])
        if articles:
            s += ['', '## Supporting research — '+spec['label'], 'Public editorial context. Publication dates do not establish study periods or current product demand.']
            for row in articles:
                s.append(f"- [{article_label(row['title'])}]({row['url']}) — published {row['published_at']}.")
    # Preserve verified calculated series when available; never show a matrix of null values.
    for key, names in report.get('verified_rankings', {}).items():
        if not names: continue
        provider, metric, unit, period = key.split('|')
        s += ['', f'## Verified {period}-day {clean(metric)} ranking', f'Source: {provider}. Unit: {unit}.']
        for number, name in enumerate(names[:limit], 1):
            candidate = next(c for c in report['candidates'] if c['product'] == name and c['source'] == provider and c['metric'] == metric)
            growth = candidate['periods'][period]['growth']
            s += [f'{number}. {clean(name)}: {growth:+.1%}']
    claims = report.get('llm_research', {}).get('result', {}).get('claims', [])
    usable = [x for x in claims if x.get('status') in ('pass', 'warn') and x.get('evidence_urls')]
    if usable:
        s += ['', '## Research context']
        for x in usable:
            refs = ' '.join(f'[Source]({u})' for u in x['evidence_urls'])
            s += [f"- {clean(x.get('candidate_id', 'Product'))}: {x['text']} {refs}"]
    s += ['', '## Seasonal context']
    seasonal=source.get('google_seasonality',{})
    summary=seasonal.get('summary',{})
    if summary.get('recurring_peak_months'):
        import calendar
        months=', '.join(calendar.month_name[int(m)] for m in summary['recurring_peak_months'])
        years=', '.join(summary['complete_years'])
        s += [f"**{seasonal['product'].title()}: recurring {months} search peak.** In the five-year US Web Search view, annual peak weeks fall in {months} in every complete calendar year available ({years}). The current partial year is excluded. This supports a recurring seasonal search pattern, not a forecast of sales or proof of long-term growth.",f"[Five-year Google Trends view]({seasonal['url']}). Weekly index values share one 0–100 normalization."]
    seasons = [x for x in report.get('candidate_seasonality', []) if x.get('status') in ('pass', 'warn') and x.get('evidence_urls')]
    if seasons:
        for x in seasons: s += [x['text'] + ' ' + ' '.join(f'[Source]({u})' for u in x['evidence_urls'])]
    elif not summary.get('recurring_peak_months'):
        s += ['Recurring seasonal patterns have not been verified from two annual cycles. A current search spike can reflect events, promotion, publicity, or seasonality; this report does not assign a cause without evidence.']
    pinterest=source.get('pinterest',{})
    if pinterest.get('rows'):
        s += ['', '### Pinterest early-interest signals',f"US spotlight topics based on Pin saves; source data range {pinterest['data_range']}. The percentages below are Pinterest's month-over-month figures, not product sales."]
        s += [f"- {clean(row['topic'])}: +{row['mom_pct']:,}% MoM." for row in pinterest['rows']]
        s += [f"[Pinterest Trends source]({pinterest['url']}). These topics provide creative and seasonal context; they do not independently establish demand for a specific SKU."]
    macro = report.get('macro_context', {}).get('census', {})
    samples = macro.get('samples', [])
    if samples:
        s += ['', '## Census advance retail sales', 'US category context; seasonally adjusted sales in USD millions, not adjusted for inflation. Month-over-month and year-over-year changes are calculated from the saved official series; estimates are subject to revision. These totals do not identify individual product winners.',
              '| Category | Month | USD millions | MoM | YoY |', '| --- | --- | ---: | ---: | ---: |']
        for sample in samples[:5]:
            pct = lambda key: f"{sample[key]:+.1f}%" if isinstance(sample.get(key), (int, float)) else 'Unavailable'
            s.append(f"| {clean(sample['category'])} | {sample['period'][:7]} | {sample['value']:,.0f} | {pct('mom_pct')} | {pct('yoy_pct')} |")
        s += [f"[Census advance time series]({macro.get('source_url', 'https://www.census.gov/retail/sales.html')})."]
    s += ['', '## Source coverage', '| Source | This run |', '| --- | --- |']
    labels = {'think_with_google':'Think with Google (optional research)', 'coresight':'Coresight Research (optional research)', 'amazon_movers': 'Amazon Movers & Shakers (24 hours)', 'census': 'Census advance retail sales (monthly)',
              'amazon_bestsellers':'Amazon Best Sellers', 'apify_amazon':'Apify Amazon lists', 'helium10':'Helium 10', 'pinterest':'Pinterest Trends', 'tiktok':'TikTok Creative Center',
              'google_shopping_discovery': 'Google Shopping rising queries', 'google_trends_historical': 'Google Trends historical API',
              'circana': 'Circana licensed POS', 'niq': 'NIQ licensed POS', 'similarweb': 'Similarweb retail estimates'}
    for key, label in labels.items():
        if key=='amazon_movers' and key not in source: continue
        state = report.get('source_status', {}).get(key, {})
        status=state.get('status','not connected')
        if key in EDITORIAL_SOURCES:
            description=f"Optional public research: {len(state.get('rows',[]))} articles; {state.get('code','unavailable')}. Excluded from product rankings."
        elif key=='google_shopping_discovery' and state.get('provider')=='serpapi':
            description=f"Automatic SerpApi collection: {state.get('code','unavailable')}. New queries require product classification before ranking."
        elif key=='apify_amazon':
            description=f"Apify collector: {state.get('code','not_connected')}. Best Seller rows: {state.get('list_counts',{}).get('bestseller',0)}."
            if 'movers' in state.get('list_counts',{}): description+=f" Historical Movers rows: {state['list_counts']['movers']}."
        elif status=='imported': description='Fresh browser capture; automatic refresh is not connected.'
        elif key=='census' and status in ('collected','partial'): description='Official advance estimates available; category context only.'
        elif key=='amazon_bestsellers' and status=='collected': description='Current Kitchen & Dining ranks available; not a growth measure.'
        elif key=='amazon_movers':
            from .amazon_movers import MESSAGES
            description=MESSAGES.get(state.get('code'),'No verified 24-hour mover records obtained in this run.')
        elif key=='google_trends_historical': description='Historical API access is not connected; browser observations are shown separately.'
        elif key=='tiktok': description='No product-ranking data obtained; public hashtag previews were not used as product evidence.'
        elif key in ('circana','niq','similarweb'): description='No licensed product dataset connected.'
        else: description='No fresh usable observations available.'
        s.append(f"| {label} | {description} |")
    s += ['', '## Scope and limitations',
          '- Search-interest changes, Amazon rank changes, and sales growth are separate metrics and are not combined into a single score.',
          '- Google rising-query percentages are provider-published comparisons, not recomputed daily-series growth. Breakout is a threshold label, not an exact percentage.',
          '- Browser captures require a fresh import and expire after 24 hours. They do not establish an unattended weekly data connection.',
          '- Circana/NIQ need licensed product data. Similarweb Retail Intelligence provides market estimates and connected first-party data; it must not be described universally as actual POS.']
    return '\n'.join(s) + '\n'
