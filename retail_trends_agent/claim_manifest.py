"""An explicit claim inventory for every numerical source row in the briefing."""
def manifest(report):
    source=report.get('source_status',{}); result=[]; top_n=report.get('configuration',{}).get('top_n',10)
    def add(identifier,provider,statement,url):
        result.append({'id':identifier,'source':provider,'text':statement,'evidence_urls':[url]})
    for group in source.get('google_shopping_discovery',{}).get('groups',[]):
        rows=[row for row in group['rows'] if row['classification']=='product'][:top_n]
        for row in rows:
            add(f"shopping-{group['period']}-{row['provider_rank']}",'google_shopping_discovery',
                f"US Google Shopping rising query {row['product']}: {row['display_growth']}; provider window {group['period']}; original provider rank {row['provider_rank']}; captured {group['retrieved_at']}. Search interest, not sales.",group['url'])
    value=source.get('amazon_bestsellers',{})
    for row in value.get('rows',[])[:top_n]:
        add('amazon-bsr-'+row['asin'],'amazon_bestsellers',f"{row['product']} ({row['asin']}): category sales rank {row['rank']} in {value['category']}, captured {value['retrieved_at']}. Current rank, not growth.",value['url'])
    value=source.get('helium10',{})
    for row in value.get('rows',[]):
        add('helium10-'+row['asin'],'helium10',f"{row['product']} ({row['asin']}): estimated monthly units {row['estimated_monthly_sales']}, estimated revenue {row['estimated_monthly_revenue']}; rounded estimates, not actual POS or growth.",value['url'])
    value=source.get('pinterest',{})
    for i,row in enumerate(value.get('rows',[]),1):
        add(f'pinterest-{i}','pinterest',f"{row['topic']}: Pinterest spotlight Pin-save interest +{row['mom_pct']}% MoM. Data range {value['data_range']}; not product sales.",value['url'])
    value=source.get('census',{})
    for i,row in enumerate(value.get('sample_cells',[])[:5],1):
        add(f'census-{i}','census',f"{row['category']}, {row['period']}: seasonally adjusted sales {row['value']} million USD, MoM {row.get('mom_pct')}%, YoY {row.get('yoy_pct')}%; category context, not product sales.",row.get('url',value['url']))
    value=source.get('google_seasonality',{}); summary=value.get('summary',{})
    if summary.get('recurring_peak_months'):
        add('seasonality-1','google_seasonality',f"{value['product']}: recurring peak months {summary['recurring_peak_months']} in complete years {summary['complete_years']}, based on one five-year normalized weekly series. Search seasonality, not sales prediction.",value['url'])
    return result
