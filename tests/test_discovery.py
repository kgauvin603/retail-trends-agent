import copy
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path

from retail_trends_agent.advance import parse_series
from retail_trends_agent.briefing import markdown
from retail_trends_agent.discovery import load_discovery, parse_capture, verify_discovery
from retail_trends_agent.tools import candidate_inputs


def capture(count=12):
    rows = [f'link Description: {i} product {i} +{1000-i}%, Value: trends.google.com/trends/explore?q=product+{i}' for i in range(1, count+1)]
    return {'period':'30','url':'https://trends.google.com/trends/explore?geo=US&cat=18&gprop=froogle&date=today+1-m',
            'retrieved_at':datetime.now(timezone.utc).isoformat(), 'pages':['\n'.join(rows)],
            'classifications':{f'product {i}':'product' for i in range(1,count+1)}}


def test_advance_parser_never_imports_seasonal_factors_as_sales():
    points=parse_series('YEAR JAN FEB\n2025 100 200\n2026 300\nSEASONAL FACTORS\n2026 0.9 1.1')
    assert len(points)==3 and points[-1]['period']=='2026-01-01' and points[-1]['value']==300


def test_capture_rejects_wrong_market_window_and_duplicates():
    import pytest
    value=capture()
    assert len(parse_capture(value))==12
    for url in (value['url'].replace('US','CA'),value['url'].replace('1-m','12-m'),value['url'].replace('froogle','news')):
        with pytest.raises(ValueError): parse_capture({**value,'url':url})
    with pytest.raises(ValueError): parse_capture({**value,'pages':value['pages']*2})


def test_discovery_tampering_expiration_and_ten_candidate_selection(tmp_path):
    directory=tmp_path/'data/discovery'; directory.mkdir(parents=True)
    value=capture(); path=directory/'30.json'; path.write_text(json.dumps(value))
    source=load_discovery(tmp_path); group=source['groups'][0]
    today=datetime.now(timezone.utc).date().isoformat()
    assert not verify_discovery([group],today)
    changed=copy.deepcopy(group); changed['rows'][0]['growth_pct']=9999
    assert verify_discovery([changed],today)
    handoffs=candidate_inputs({'as_of':today,'candidates':[]},{'discovery_mode':'source_ranked','top_n':10}, {'google_shopping_discovery':source})
    assert len(handoffs)==10 and handoffs[0]['discovery_evidence']
    value['retrieved_at']=(datetime.now(timezone.utc)-timedelta(days=2)).isoformat(); path.write_text(json.dumps(value))
    assert not load_discovery(tmp_path)['groups']


def test_report_has_top_ten_without_empty_matrix_or_hardcoded_values(tmp_path):
    directory=tmp_path/'data/discovery'; directory.mkdir(parents=True)
    value=capture(); value['classifications']['product 1']='retailer'
    (directory/'30.json').write_text(json.dumps(value))
    r={'as_of':'2027-01-10','source_status':{'google_shopping_discovery':load_discovery(tmp_path)}}
    text=markdown(r)
    assert 'Top 10 product searches' in text and '| 1 | product 2 |' in text and '| 10 | product 11 |' in text
    assert '777,641' not in text and 'June 2026' not in text and 'Insufficient data |' not in text
    assert '2027-01-10' in text and 'USD millions' not in text


def test_amazon_parser_and_revalidation_detect_tampering(tmp_path):
    import hashlib
    from retail_trends_agent.marketplace import parse_best_sellers, verify_best_sellers, URL
    html='<div id="p13n-asin-index-0"><div data-asin="B012345678"><span class="zg-bdg-text">#1</span><img alt="Example bottle"><div>Not a second product</div></div></div>'
    rows=parse_best_sellers(html); assert rows==[{'asin':'B012345678','rank':1,'product':'Example bottle'}]
    path=tmp_path/'amazon.html'; path.write_text(html)
    source={'status':'collected','rows':rows,'raw_file':str(path),'raw_hash':hashlib.sha256(path.read_bytes()).hexdigest(),'url':URL,'category':'Kitchen & Dining','geography':'US','retrieved_at':datetime.now(timezone.utc).isoformat()}
    assert not verify_best_sellers(source)
    source['rows'][0]['rank']=2
    assert verify_best_sellers(source)


def test_seasonality_requires_complete_years_and_rejects_gaps():
    from retail_trends_agent.context_sources import seasonal_summary
    from datetime import date
    import pytest
    start=date(2022,1,2)
    points=[[(start+timedelta(weeks=i)).isoformat(),100 if (start+timedelta(weeks=i)).month==10 else 1] for i in range(157)]
    summary=seasonal_summary(points,'2025-01-01')
    assert summary['recurring_peak_months']==['10'] and len(summary['complete_years'])==3
    with pytest.raises(ValueError): seasonal_summary(points[:15]+points[16:],'2025-01-01')


def test_manifest_matches_published_rows_and_detects_incomplete_review(tmp_path):
    from retail_trends_agent.claim_manifest import manifest
    from retail_trends_agent.llm_agents import strict_validator_errors, expected_validation_ids
    directory=tmp_path/'data/discovery'; directory.mkdir(parents=True)
    value=capture(); value['classifications']['product 1']='retailer'
    (directory/'30.json').write_text(json.dumps(value))
    report={'source_status':{'google_shopping_discovery':load_discovery(tmp_path)}}
    report['evidence_claims']=manifest(report)
    ids=expected_validation_ids({'report':report})
    assert len(ids)==10 and ids[0]=='shopping-30-2' and ids[-1]=='shopping-30-11'
    verdict={'approved':True,'report_digest':'digest','claims':[],**{d:{'status':'pass','reasons':[]} for d in ('accuracy','completeness','quality')}}
    assert 'claims:inventory_coverage_mismatch' in strict_validator_errors(verdict,'digest',ids)
    verdict['claims']=[{'id':i,'accuracy':'pass','completeness':'pass','quality':'pass','reasons':[],'evidence_urls':[]} for i in ids]
    assert not strict_validator_errors(verdict,'digest',ids)
    verdict['claims'][0]['accuracy']='warn'
    assert 'approved:nonpassing_verdict' in strict_validator_errors(verdict,'digest',ids)


def test_source_manifest_tampering_fails_validation(tmp_path,monkeypatch):
    from retail_trends_agent import validation_hook
    from retail_trends_agent.core import db
    from retail_trends_agent.claim_manifest import manifest
    directory=tmp_path/'data/discovery'; directory.mkdir(parents=True)
    (directory/'30.json').write_text(json.dumps(capture()))
    report={'as_of':datetime.now(timezone.utc).date().isoformat(),'candidates':[],'rankings':{},'limitations':['source ranked'],
            'source_status':{'google_shopping_discovery':load_discovery(tmp_path)}}
    report['evidence_claims']=manifest(report)
    monkeypatch.setattr(validation_hook,'macro_checks',lambda r:[])
    assert validation_hook.review(copy.deepcopy(report),db(tmp_path/'test.db'))['dimensions']['accuracy']['status']=='pass'
    report['evidence_claims'][0]['text']='unsupported replacement figure'
    assert validation_hook.review(report,db(tmp_path/'test.db'))['dimensions']['accuracy']['status']=='fail'


def test_validation_handoff_retains_only_valid_source_timestamp():
    from retail_trends_agent.orchestrator import safe_for_llm
    value={'retrieved_at':'2026-09-15T21:00:00+00:00','raw_file':'/private/source','raw_hash':'secret'}
    assert safe_for_llm(value)=={'retrieved_at':'2026-09-15T21:00:00+00:00'}
    assert safe_for_llm({'retrieved_at':'secret'})=={}


def test_claim_inventory_covers_rendered_calculated_and_seasonal_findings():
    from retail_trends_agent.claim_manifest import manifest
    report={'rankings':{'google_trends|search_interest|index|7':['example']},
            'candidates':[{'product':'example','source':'google_trends','metric':'search_interest','unit':'index','periods':{'7':{'growth':0.2}},'evidence':['https://example.test']}],
            'candidate_seasonality':[{'candidate_id':'example','status':'pass','text':'October peaks recur.','evidence_urls':['https://example.test']} ]}
    claims=manifest(report)
    assert len(claims)==2 and claims[0]['id'].startswith('calculated-')
    assert claims[1]['id']=='candidate-seasonality-example'


def test_fresh_capture_survives_utc_midnight_and_timezone_conversion(tmp_path, monkeypatch):
    from retail_trends_agent import discovery
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None): return datetime(2026, 9, 16, 0, 10, tzinfo=timezone.utc)
    monkeypatch.setattr(discovery, 'datetime', Clock)
    directory=tmp_path/'data/discovery'; directory.mkdir(parents=True)
    value=capture()
    # Same instant as Sept 15 23:50 UTC; the source's local date is Sept 16.
    value['retrieved_at']='2026-09-16T01:50:00+02:00'
    (directory/'30.json').write_text(json.dumps(value))
    groups=load_discovery(tmp_path)['groups']
    assert groups and not verify_discovery(groups,'2026-09-16')
    assert verify_discovery(groups,'2026-09-14')
    assert verify_discovery(groups,'2026-09-17')
    altered=copy.deepcopy(groups); altered[0]['rows'][0]['growth_pct']=9999
    assert verify_discovery(altered,'2026-09-16')


def test_import_and_validation_share_exact_freshness_boundary(tmp_path, monkeypatch):
    import hashlib
    from retail_trends_agent import discovery
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None): return datetime(2026, 9, 16, 0, 10, tzinfo=timezone.utc)
    monkeypatch.setattr(discovery, 'datetime', Clock)
    directory=tmp_path/'data/discovery'; directory.mkdir(parents=True)
    path=directory/'30.json'
    for stamp, accepted in [('2026-09-15T00:10:00+00:00',True),
                            ('2026-09-15T00:09:59+00:00',False),
                            ('2026-09-16T00:10:01+00:00',False),
                            ('2026-09-16T00:00:00',False)]:
        value=capture(); value['retrieved_at']=stamp; path.write_text(json.dumps(value))
        group={k:value[k] for k in ('period','url','retrieved_at')}
        group.update(raw_file=str(path),raw_hash=hashlib.sha256(path.read_bytes()).hexdigest(),rows=parse_capture(value))
        assert bool(load_discovery(tmp_path)['groups']) is accepted
        assert (not verify_discovery([group],'2026-09-16')) is accepted
