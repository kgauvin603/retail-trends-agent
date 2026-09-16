"""Integration: real build/validation/gate with controlled external model boundaries."""
import hashlib
import json
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

from retail_trends_agent import orchestrator, tools, validation_hook
from retail_trends_agent.discovery import load_discovery
from retail_trends_agent.publication import digest
from retail_trends_agent.service import get_report, get_run_status


def setup(tmp_path,monkeypatch):
    cfg={'top_n':1,'discovery_mode':'source_ranked','max_research_candidates':1,'max_validation_attempts':3}
    (tmp_path/'config').mkdir();(tmp_path/'config/default.json').write_text(json.dumps(cfg))
    (tmp_path/'data/discovery').mkdir(parents=True)
    for period,window in [('7','now+7-d'),('30','today+1-m'),('365','today+12-m')]:
        value={'period':period,'url':f'https://trends.google.com/trends/explore?geo=US&cat=18&gprop=froogle&date={window}',
               'retrieved_at':datetime.now(timezone.utc).isoformat(),'pages':['link Description: 1 coffee grinder +100%, Value: trends.google.com/trends/explore?q=coffee+grinder'],
               'classifications':{'coffee grinder':'product'}}
        (tmp_path/f'data/discovery/{period}.json').write_text(json.dumps(value))
    source={'google_shopping_discovery':load_discovery(tmp_path)}
    monkeypatch.setattr(tools,'collect_data',lambda *a,**k:{'source_status':deepcopy(source)})
    monkeypatch.setattr(validation_hook,'macro_checks',lambda report:[])
    def hook(cmd,**kwargs):
        path=Path(cmd[-1]); raw=path.read_bytes(); report=json.loads(raw)
        from retail_trends_agent.core import db
        connection=db(tmp_path/'data/retail.sqlite')
        result=validation_hook.review(report,connection); connection.close()
        result['input_sha256']=hashlib.sha256(raw).hexdigest()
        return SimpleNamespace(returncode=0,stdout=json.dumps(result))
    monkeypatch.setattr(orchestrator.subprocess,'run',hook)
    return source


def candidate(name='coffee grinder',text='Source-backed finding'):
    return {'candidate_id':name,'result':{'status':'ok','result':{'claims':[{'id':'claim','text':text,'status':'pass','evidence_urls':['https://example.test/source']}]}},'checkpoint':'miss'}


def verdict(payload,warn=False):
    report=payload['report']; ids=[c['id'] for c in report['evidence_claims']]+[c['id'] for c in report['llm_research']['result']['claims']]
    claims=[{'id':i,'accuracy':'warn' if warn and i.endswith('-claim') else 'pass','completeness':'pass','quality':'pass','reasons':['Verify the comparison.'] if warn else [],'evidence_urls':['https://example.test/source']} for i in ids]
    return {'status':'ok','report_digest':digest(payload),'result':{'approved':not warn,'report_digest':digest(payload),'claims':claims,**{d:{'status':'warn' if warn and d=='accuracy' else 'pass','reasons':[]} for d in ('accuracy','completeness','quality')}},'response_metadata':{'web_search_completed':True,'source_urls':['https://example.test/source']}}


def test_warn_is_sent_back_to_research_and_revalidated_before_release(tmp_path,monkeypatch):
    setup(tmp_path,monkeypatch); hands=[]; reviews=[]
    def research(**kwargs):
        hands.append(kwargs['handoff'])
        return candidate(text='Corrected finding' if len(hands)>1 else 'Original finding')
    def validate(base,payload):
        reviews.append(payload)
        return verdict(payload,warn=len(reviews)==1)
    monkeypatch.setattr(tools,'research_candidate',research); monkeypatch.setattr(tools,'llm_validate',validate)
    sent=[];monkeypatch.setattr(orchestrator,'deliver_output',lambda *a,**k:sent.append(1) or {'status':'dry_run'})
    result=orchestrator.run(tmp_path,email_dry_run=True)
    assert result['state']=='approved' and result['attempts']==2 and len(hands)==len(reviews)==2
    assert hands[1]['validation_feedback']['claim_id']=='coffee grinder-claim'
    assert reviews[0]['report_markdown']!=reviews[1]['report_markdown']
    assert get_report(tmp_path,result['run_id'])['state']=='approved' and sent==[1]
    assert (Path(result['run_dir'])/'attempts/01/astra.json').exists()


def test_exhausted_credit_stops_remaining_requests_and_never_sends(tmp_path,monkeypatch):
    setup(tmp_path,monkeypatch); requests=[]
    def research(**kwargs):
        requests.append(1)
        return {'candidate_id':'coffee grinder','result':{'status':'failed','provider_error_code':'credit_balance_exhausted'}}
    monkeypatch.setattr(tools,'research_candidate',research)
    monkeypatch.setattr(tools,'llm_validate',lambda *a:(_ for _ in ()).throw(AssertionError('must not call validator')))
    monkeypatch.setattr(orchestrator,'deliver_output',lambda *a,**k:(_ for _ in ()).throw(AssertionError('must not send')))
    result=orchestrator.run(tmp_path)
    status=get_run_status(tmp_path,result['run_id'])
    assert result['state']=='blocked' and result['attempts']==1 and requests==[1]
    assert status['issues'][0]['code']=='credit_balance_exhausted' and not status['report_available']


def test_missing_weekly_coverage_stops_without_spending_model_calls(tmp_path,monkeypatch):
    source=setup(tmp_path,monkeypatch)
    source['google_shopping_discovery']['groups']=[g for g in source['google_shopping_discovery']['groups'] if g['period']!='7']
    monkeypatch.setattr(tools,'research_candidate',lambda **k:(_ for _ in ()).throw(AssertionError('must not research missing source scope')))
    result=orchestrator.run(tmp_path,email_dry_run=True)
    assert result['state']=='blocked' and result['stop_reason']=='no_progress' and result['attempts']==1
    assert not get_run_status(tmp_path,result['run_id'])['report_available']


def test_recoverable_collector_failure_is_refreshed_and_revalidated(tmp_path,monkeypatch):
    source=setup(tmp_path,monkeypatch)
    config_path=tmp_path/'config/default.json'; cfg=json.loads(config_path.read_text()); cfg['required_sources']=['amazon_movers']; config_path.write_text(json.dumps(cfg))
    from retail_trends_agent.amazon_movers import collect_movers, URL
    html='<div id="p13n-asin-index-0"><div data-asin="B012345678"><span>#1</span><img alt="Coffee grinder"><span>200%</span>Sales rank: 10 (was 30)</div></div>'
    response=SimpleNamespace(status_code=200,url=URL,text=html,content=html.encode())
    good=collect_movers(tmp_path/'data/live',lambda *a,**k:response)
    source['amazon_movers']={'status':'unavailable','code':'http_error','http_status':503,'retryable':True}
    collections=[]
    def collect(*a,**kwargs):
        selected=kwargs.get('only_sources'); collections.append(selected)
        return {'source_status':{'amazon_movers':good} if selected else deepcopy(source)}
    monkeypatch.setattr(tools,'collect_data',collect)
    monkeypatch.setattr(tools,'research_candidate',lambda **kwargs:candidate())
    monkeypatch.setattr(tools,'llm_validate',lambda base,payload:verdict(payload))
    monkeypatch.setattr(orchestrator,'deliver_output',lambda *a,**k:{'status':'dry_run'})
    result=orchestrator.run(tmp_path,email_dry_run=True)
    assert result['state']=='approved' and result['attempts']==2
    assert collections==[None,['amazon_movers']]
    assert get_report(tmp_path,result['run_id'])['state']=='approved'


def test_optional_editorial_context_reaches_research_and_independent_review(tmp_path,monkeypatch):
    from retail_trends_agent.editorial_sources import parse_article
    from retail_trends_agent.scrapers import evidence
    sources=setup(tmp_path,monkeypatch)
    stamp=datetime.now(timezone.utc).isoformat();url='https://coresight.com/research/consumer-shopping/'
    html=f'<meta property="article:published_time" content="{stamp}"><main><h1>Consumer shopping research</h1><p>Consumer shopping decisions vary across categories and seasons. This public report provides retail context and should be interpreted within its stated study period and geography before making comparisons.</p></main>'
    capture={'source':'coresight','url':url,'retrieved_at':stamp,'html':html}
    row={**parse_article('coresight',url,html,stamp),'retrieved_at':stamp,**evidence(tmp_path,'editorial-coresight',capture)}
    sources['coresight']={'status':'collected','optional':True,'rows':[row],'url':url,'retrieved_at':stamp}
    hands=[];reviews=[]
    def research(**kwargs):hands.append(kwargs['handoff']);return candidate()
    def validate(base,payload):reviews.append(payload);return verdict(payload)
    monkeypatch.setattr(tools,'research_candidate',research)
    monkeypatch.setattr(tools,'llm_validate',validate)
    monkeypatch.setattr(orchestrator,'deliver_output',lambda *a,**k:{'status':'dry_run'})
    result=orchestrator.run(tmp_path,email_dry_run=True)
    assert result['state']=='approved'
    assert hands[0]['supporting_research_articles'][0]['url']==url
    assert 'raw_file' not in json.dumps(hands[0]['supporting_research_articles'])
    assert any(c['source']=='coresight' for c in reviews[0]['report']['evidence_claims'])
    assert 'Supporting research' in get_report(tmp_path,result['run_id'])['output']['report_markdown']


def test_short_lists_pass_full_review_and_email_gate(tmp_path,monkeypatch):
    setup(tmp_path,monkeypatch)
    path=tmp_path/'config/default.json';cfg=json.loads(path.read_text())
    cfg.update(top_n=10,min_products_per_period=1);path.write_text(json.dumps(cfg))
    reviews=[];sent=[]
    monkeypatch.setattr(tools,'research_candidate',lambda **kwargs:candidate())
    def validate(base,payload):
        reviews.append(payload)
        assert payload['report']['configuration']['min_products_per_period']==1
        assert payload['report']['configuration']['top_n']==10
        return verdict(payload)
    monkeypatch.setattr(tools,'llm_validate',validate)
    monkeypatch.setattr(orchestrator,'deliver_output',lambda *a,**k:sent.append(1) or {'status':'dry_run'})
    result=orchestrator.run(tmp_path,email_dry_run=True)
    assert result['state']=='approved' and result['attempts']==1 and sent==[1]
    text=get_report(tmp_path,result['run_id'])['output']['report_markdown']
    assert text.count('Top 1 product searches')==3
    assert text.count('Only 1 eligible product queries')==3


def test_short_lists_still_require_independent_pass(tmp_path,monkeypatch):
    setup(tmp_path,monkeypatch)
    path=tmp_path/'config/default.json';cfg=json.loads(path.read_text())
    cfg.update(top_n=10,min_products_per_period=1);path.write_text(json.dumps(cfg))
    monkeypatch.setattr(tools,'research_candidate',lambda **kwargs:candidate())
    monkeypatch.setattr(tools,'llm_validate',lambda base,payload:verdict(payload,warn=True))
    monkeypatch.setattr(orchestrator,'deliver_output',lambda *a,**k:(_ for _ in ()).throw(AssertionError('must not send')))
    result=orchestrator.run(tmp_path,email_dry_run=True)
    assert result['state']!='approved' and result['attempts']==3
    assert not get_run_status(tmp_path,result['run_id'])['report_available']


def test_empty_product_period_still_blocks_with_relaxed_coverage(tmp_path,monkeypatch):
    source=setup(tmp_path,monkeypatch)
    path=tmp_path/'config/default.json';cfg=json.loads(path.read_text())
    cfg.update(top_n=10,min_products_per_period=1);path.write_text(json.dumps(cfg))
    for group in source['google_shopping_discovery']['groups']:
        if group['period']=='7': group['rows']=[]
    monkeypatch.setattr(tools,'research_candidate',lambda **k:(_ for _ in ()).throw(AssertionError('must not research empty period')))
    result=orchestrator.run(tmp_path,email_dry_run=True)
    assert result['state']=='blocked'
    assert not get_run_status(tmp_path,result['run_id'])['report_available']
