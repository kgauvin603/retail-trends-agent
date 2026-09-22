import copy
import json
from datetime import datetime, timezone
from pathlib import Path
import pytest
import requests
from retail_trends_agent import scrapers
from retail_trends_agent.discovery import parse_capture, verify_discovery

class Response:
    def __init__(self,value,status=200): self.value=value; self.status_code=status
    def json(self): return self.value

class Serp:
    def __init__(self,code=200): self.calls=[];self.code=code
    def get(self,url,params,timeout):
        self.calls.append((url,params))
        assert params['api_key']=='private-serp-secret'
        return Response({'search_metadata':{'status':'Success','id':'search1','created_at':datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC'),'json_endpoint':'https://bad.test/?api_key=private-serp-secret'},
                         'search_parameters':{k:v for k,v in params.items() if k!='api_key'},
                         'related_queries':{'rising':[{'query':'air fryer','value':'+200%','extracted_value':200},
                                                      {'query':'new mystery','value':'Breakout','extracted_value':9000}]}},self.code)

def configure(base):
    (base/'.env').write_text('SERPAPI_TOKEN=private-serp-secret\nAPIFY_TOKEN=private-apify-secret\n')
    (base/'config').mkdir(); (base/'config/query-classifications.json').write_text(json.dumps({'air fryer':'product'}))

def test_serpapi_three_windows_cache_redaction_and_validation(tmp_path):
    configure(tmp_path); provider=Serp()
    source=scrapers.collect_serpapi(tmp_path,{},provider)
    assert source['status']=='collected' and len(source['groups'])==3
    assert source['unreviewed_queries']==3
    assert not verify_discovery(source['groups'],datetime.now(timezone.utc).date().isoformat())
    assert all(g['rows'][1]['classification']=='unreviewed' and g['rows'][1]['growth_pct'] is None for g in source['groups'])
    assert scrapers.collect_serpapi(tmp_path,{},provider)==source and len(provider.calls)==3
    for p in (tmp_path/'data/live').glob('*'):
        assert 'private-serp-secret' not in p.read_text() and 'bad.test' not in p.read_text()
    changed=copy.deepcopy(source['groups']);changed[0]['rows'][0]['growth_pct']=300
    assert verify_discovery(changed,datetime.now(timezone.utc).date().isoformat())


def test_serpapi_cache_applies_new_reviewed_classifications_without_refetch(tmp_path):
    configure(tmp_path); provider=Serp()
    first=scrapers.collect_serpapi(tmp_path,{},provider)
    path=tmp_path/'config/query-classifications.json'
    path.write_text(json.dumps({'air fryer':'product','new mystery':'product'}))
    second=scrapers.collect_serpapi(tmp_path,{},provider)
    assert len(provider.calls)==3 and second['unreviewed_queries']==0
    assert all(g['rows'][1]['classification']=='product' for g in second['groups'])
    assert all(a['raw_hash']!=b['raw_hash'] for a,b in zip(first['groups'],second['groups']))
    assert not verify_discovery(second['groups'],datetime.now(timezone.utc).date().isoformat())


def test_serp_quota_stops_remaining_windows_and_is_cached(tmp_path):
    configure(tmp_path); provider=Serp(429)
    result=scrapers.collect_serpapi(tmp_path,{},provider)
    assert result['code']=='quota_or_rate_limit' and len(provider.calls)==1
    scrapers.collect_serpapi(tmp_path,{},provider)
    assert len(provider.calls)==1

def test_serp_rejects_scope_and_value_changes(tmp_path):
    configure(tmp_path); source=scrapers.collect_serpapi(tmp_path,{},Serp())
    capture=json.loads(Path(source['groups'][0]['raw_file']).read_text())
    capture['parameters']['q']='air fryer'
    with pytest.raises(ValueError):parse_capture(capture)
    capture['parameters']['q']='';capture['rising'][0]['extracted_value']=9
    with pytest.raises(ValueError):parse_capture(capture)

def amazon_item(kind='bestseller'):
    return {'listType':kind,'categoryUrl':scrapers.AMAZON_URLS[kind],'marketplace':'US','asin':'B012345678',
            'title':'Example bottle','position':1,'scrapedAt':datetime.now(timezone.utc).isoformat().replace('+00:00','Z')}

class Apify:
    def __init__(self):self.posts=0;self.gets=0
    def post(self,url,headers,params,json,timeout):
        self.posts+=1
        assert headers['Authorization']=='Bearer private-apify-secret'
        assert params['maxTotalChargeUsd']==0.05 and params['timeout']==120 and json['maxResults']==10
        assert json['startUrls']==[{'url':scrapers.AMAZON_URLS['bestseller']}]
        return Response({'data':{'id':'run1'}},201)
    def get(self,url,headers,params,timeout):
        self.gets+=1
        if '/actor-runs/' in url:return Response({'data':{'id':'run1','status':'SUCCEEDED','defaultDatasetId':'dataset1','buildId':'build1','finishedAt':datetime.now(timezone.utc).isoformat(),'usageTotalUsd':0.011}})
        return Response([amazon_item()])

def test_apify_bestsellers_coverage_and_cache_no_repeated_spend(tmp_path):
    configure(tmp_path); provider=Apify()
    source=scrapers.collect_apify(tmp_path,{'apify_enabled':True},provider)
    assert source['status']=='collected' and source['list_counts']=={'bestseller':1}
    assert not scrapers.verify_apify(source)
    assert scrapers.collect_apify(tmp_path,{'apify_enabled':True},provider)==source
    assert provider.posts==1
    assert 'private-apify-secret' not in Path(source['raw_file']).read_text()
    altered=copy.deepcopy(source);altered['rows'][0]['rank']=8
    assert scrapers.verify_apify(altered)

def test_apify_timeout_never_blindly_resubmits_billable_post(tmp_path):
    configure(tmp_path)
    class Timeout(Apify):
        def post(self,*args,**kwargs):self.posts+=1;raise requests.Timeout('private-apify-secret')
    provider=Timeout()
    first=scrapers.collect_apify(tmp_path,{'apify_enabled':True},provider)
    second=scrapers.collect_apify(tmp_path,{'apify_enabled':True},provider)
    assert first['code']=='timeout' and second['code']=='start_outcome_unknown'
    assert provider.posts==1 and 'private-apify-secret' not in json.dumps(first)

def test_apify_schema_rejects_duplicates_wrong_market_and_missing_ranks():
    item=amazon_item()
    with pytest.raises(ValueError):scrapers.parse_apify([item,item])
    with pytest.raises(ValueError):scrapers.parse_apify([{**item,'marketplace':'CA'}])
    with pytest.raises(ValueError):scrapers.parse_apify([{**item,'position':3}])

def test_missing_keys_never_calls_providers(tmp_path):
    assert scrapers.collect_serpapi(tmp_path,{})['code']=='missing_credentials'
    assert scrapers.collect_apify(tmp_path,{'apify_enabled':True})['code']=='missing_credentials'

def test_apify_claim_inventory_and_safe_status(tmp_path):
    from retail_trends_agent.claim_manifest import manifest
    from retail_trends_agent.service import source_statuses
    from retail_trends_agent.briefing import markdown
    configure(tmp_path); value=scrapers.collect_apify(tmp_path,{'apify_enabled':True},Apify())
    report={'source_status':{'apify_amazon':value},'configuration':{'top_n':10}}
    claims=manifest(report)
    assert len(claims)==1 and claims[0]['source']=='apify_amazon'
    assert 'Amazon list observations via Apify' in markdown(report)
    assert 'Movers rows' not in markdown(report)
    status=source_statuses(report['source_status'])[0]
    assert status['provider']=='apify' and status['record_type']=='product_ranks'
    assert 'raw_file' not in json.dumps(status) and 'movers' not in status['list_counts']

def test_serp_empty_results_are_not_ready(tmp_path):
    configure(tmp_path)
    class Empty(Serp):
        def get(self,*args,**kwargs):
            response=super().get(*args,**kwargs);response.value['related_queries']['rising']=[];return response
    value=scrapers.collect_serpapi(tmp_path,{},Empty())
    assert value['status']=='empty' and value['code']=='no_results'


def test_pending_apify_run_is_resumed_instead_of_restarted(tmp_path):
    configure(tmp_path)
    class Pending(Apify):
        def get(self,*args,**kwargs):return Response({'data':{'id':'run1','status':'RUNNING'}})
    provider=Pending(); first=scrapers.collect_apify(tmp_path,{'apify_enabled':True},provider)
    second=scrapers.collect_apify(tmp_path,{'apify_enabled':True},provider)
    assert first['code']==second['code']=='run_in_progress' and provider.posts==1


def test_tools_route_only_requested_scraper(tmp_path,monkeypatch):
    from retail_trends_agent.tools import collect_data
    calls=[]
    monkeypatch.setattr(scrapers,'collect_serpapi',lambda base,cfg:calls.append('serpapi') or {'status':'collected'})
    monkeypatch.setattr(scrapers,'collect_apify',lambda base,cfg:calls.append('apify') or {'status':'partial'})
    result=collect_data(tmp_path,None,{'google_shopping_provider':'serpapi'},only_sources=['google_shopping_discovery'])
    assert calls==['serpapi'] and list(result['source_status'])==['google_shopping_discovery']


def test_default_collection_omits_retired_movers(tmp_path,monkeypatch):
    from retail_trends_agent import tools, providers, editorial_sources
    cfg=json.loads((Path(__file__).parents[1]/'config/default.json').read_text())
    assert cfg['required_sources']==['google_shopping_discovery','census']
    calls=[]
    def collector(name):
        return lambda *a,**k: calls.append(name) or {'status':'collected'}
    for name in ('collect_census','collect_google_historical','collect_google_rss','collect_best_sellers'):
        monkeypatch.setattr(tools,name,collector(name))
    monkeypatch.setattr(scrapers,'collect_serpapi',collector('serpapi'))
    monkeypatch.setattr(scrapers,'collect_apify',collector('apify'))
    monkeypatch.setattr(tools,'load_context',lambda *a:{})
    monkeypatch.setattr(editorial_sources,'collect_editorial',collector('editorial'))
    monkeypatch.setattr(providers,'collect_amazon_movers',lambda *a:pytest.fail('retired source was requested'))
    result=tools.collect_data(tmp_path,None,cfg)['source_status']
    assert 'amazon_movers' not in result and 'amazon_movers' not in providers.doctor()
    assert 'amazon_bestsellers' in result and len(calls)==8
    with pytest.raises(ValueError):tools.collect_data(tmp_path,None,cfg,only_sources=['amazon_movers'])


def test_apify_rejects_movers_in_new_runs_but_verifies_historical_scope(tmp_path):
    run={'id':'old-run','finishedAt':datetime.now(timezone.utc).isoformat()}
    with pytest.raises(ValueError):scrapers.apify_result(tmp_path,run,[amazon_item('movers')])
    source=scrapers.apify_result(tmp_path,run,[amazon_item()])
    raw=json.loads(Path(source['raw_file']).read_text())
    raw['requested_urls']=scrapers.AMAZON_URLS
    source.update(scrapers.evidence(tmp_path,'legacy-apify',raw))
    source['list_counts']['movers']=0
    assert not scrapers.verify_apify(source)


def test_apify_old_scope_cache_does_not_leak_movers_status(tmp_path):
    configure(tmp_path)
    scrapers.save(tmp_path/'runtime/collectors/apify-result.json',{'checked_at':scrapers.timestamp(),'result':{'status':'partial','list_counts':{'bestseller':10,'movers':0}}})
    source=scrapers.collect_apify(tmp_path,{'apify_enabled':True},Apify())
    assert source['status']=='collected' and 'movers' not in source['list_counts']


def test_apify_pending_old_scope_does_not_start_another_billable_job(tmp_path):
    configure(tmp_path);provider=Apify()
    scrapers.save(tmp_path/'runtime/collectors/apify-job.json',{'checked_at':scrapers.timestamp(),'run_id':'old-pending-run'})
    source=scrapers.collect_apify(tmp_path,{'apify_enabled':True},provider)
    assert source['code']=='previous_scope_run_pending' and provider.posts==0
