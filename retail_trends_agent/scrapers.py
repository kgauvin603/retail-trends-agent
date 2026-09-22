"""Bounded, cached SerpApi and Apify collectors. Secrets never enter evidence."""
import fcntl
import hashlib
import json
import os
import re
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
import requests
from .email_delivery import dotenv
from .discovery import PERIODS, fresh_capture_time, parse_capture

APIFY_ACTOR = 'santamaria-automations~amazon-bestsellers-scraper'
AMAZON_URLS = {'bestseller':'https://www.amazon.com/gp/bestsellers/kitchen',
               'movers':'https://www.amazon.com/gp/movers-and-shakers/kitchen'}
# Legacy scopes remain verifiable for historical reports; new runs request only Best Sellers.
APIFY_URLS = {'bestseller': AMAZON_URLS['bestseller']}


def credentials(base):
    base=Path(base).resolve()
    values=dotenv(base/'.env')
    if base==Path('/home/opc/Projects/retail-trends-agent'):
        values={**dotenv(base.parent/'.env'),**values}
    for name in ('SERPAPI_TOKEN','SERPAPI_API_KEY','APIFY_TOKEN','APIFY_API_TOKEN','HELIUM_EMAIL','HELIUM_PASSWORD'):
        if os.environ.get(name): values[name]=os.environ[name]
    return values


def timestamp(): return datetime.now(timezone.utc).isoformat()


def save(path,value):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_suffix('.tmp'); temp.write_text(json.dumps(value,indent=2)+'\n'); temp.replace(path)


@contextmanager
def collector_lock(base,name):
    root=Path(base)/'runtime/collectors'; root.mkdir(parents=True,exist_ok=True)
    with (root/(name+'.lock')).open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        yield root


def read_cache(path,ttl):
    try:
        value=json.loads(Path(path).read_text())
        age=(datetime.now(timezone.utc)-datetime.fromisoformat(value['checked_at'])).total_seconds()
        if 0<=age<ttl:return value
    except (OSError,ValueError,KeyError,TypeError): pass
    return None


def evidence(base,name,value):
    raw=json.dumps(value,sort_keys=True).encode(); digest=hashlib.sha256(raw).hexdigest()
    path=Path(base)/'data/live'/f'{name}-{digest}.json'; path.parent.mkdir(parents=True,exist_ok=True); path.write_bytes(raw)
    return {'raw_file':str(path),'raw_hash':digest}


def http_code(status):
    return 'authentication_failed' if status in (401,403) else 'quota_or_rate_limit' if status==429 else 'http_error'


def product_classifications(base):
    path=Path(base)/'config/query-classifications.json'
    return json.loads(path.read_text()) if path.exists() else {}


def reclassify_serpapi_cache(base, cache):
    """Apply reviewed labels to cached provider rows without refetching or changing facts."""
    result=cache.get('result',{}); group=result.get('group')
    if not group:return cache
    raw_path=Path(group['raw_file']); raw_bytes=raw_path.read_bytes(); capture=json.loads(raw_bytes)
    if hashlib.sha256(raw_bytes).hexdigest()!=group['raw_hash'] or group['rows']!=parse_capture(capture):
        raise ValueError('cached discovery evidence mismatch')
    classifications=product_classifications(base)
    if capture.get('classifications')==classifications:return cache
    capture['classifications']=classifications
    updated={**group,**evidence(base,'serpapi-shopping-'+group['period'],capture),'rows':parse_capture(capture)}
    return {**cache,'result':{**result,'group':updated}}


def serpapi_group(base,period,key,transport=requests):
    params={'engine':'google_trends','data_type':'RELATED_QUERIES','q':'','cat':'18','geo':'US',
            'gprop':'froogle','date':PERIODS[period],'hl':'en','tz':'0'}
    state={'period':period,'status':'unavailable','retryable':False}
    try:
        response=transport.get('https://serpapi.com/search.json',params={**params,'api_key':key},timeout=55)
        state['http_status']=response.status_code
        if response.status_code!=200:return {**state,'code':http_code(response.status_code)}
        data=response.json()
        if data.get('error'):return {**state,'code':'provider_error'}
        if data.get('search_metadata',{}).get('status')!='Success':return {**state,'code':'provider_not_complete'}
        returned=data.get('search_parameters',{})
        for field in ('engine','data_type','cat','geo','gprop','date','hl','tz'):
            if str(returned.get(field))!=params[field]: raise ValueError('request scope mismatch')
        if returned.get('q','')!='':raise ValueError('query scope mismatch')
        # Preserve only response evidence fields; never request URLs with API keys.
        rising=data.get('related_queries',{}).get('rising',[])
        if not isinstance(rising,list):raise ValueError('rising schema')
        rows=[{k:r.get(k) for k in ('query','value','extracted_value')} for r in rising]
        created=data['search_metadata'].get('created_at')
        retrieved=datetime.strptime(created,'%Y-%m-%d %H:%M:%S UTC').replace(tzinfo=timezone.utc).isoformat()
        fresh_capture_time(retrieved)
        url='https://trends.google.com/trends/explore?'+urlencode({'geo':'US','cat':'18','gprop':'froogle','date':PERIODS[period]})
        capture={'format':'serpapi_related_queries_v1','period':period,'url':url,'retrieved_at':retrieved,
                 'parameters':params,'search_id':data['search_metadata'].get('id'),'rising':rows,
                 'classifications':product_classifications(base)}
        parsed=parse_capture(capture)
        raw=evidence(base,'serpapi-shopping-'+period,capture)
        group={**raw,'period':period,'url':url,'retrieved_at':retrieved,'provider':'serpapi','automatic':True,
               'metric':'Google Shopping rising query search-interest change',
               'scope':'US, Shopping category, provider-returned rising queries; product filtering applied', 'rows':parsed}
        return {**state,'status':'collected' if parsed else 'empty','code':'ok' if parsed else 'no_results','group':group}
    except requests.Timeout:return {**state,'code':'timeout'}
    except requests.RequestException:return {**state,'code':'network_error'}
    except (ValueError,KeyError,TypeError,AttributeError):return {**state,'code':'schema_error'}


def collect_serpapi(base,cfg,transport=requests):
    key=credentials(base).get('SERPAPI_TOKEN') or credentials(base).get('SERPAPI_API_KEY')
    common={'provider':'serpapi','automatic':True,'url':'https://trends.google.com/trends/explore','groups':[],'retryable':False}
    if not key:return {**common,'status':'unconfigured','code':'missing_credentials'}
    ttl=max(60,min(86400,int(cfg.get('scraper_cache_seconds',3600))))
    results=[]
    with collector_lock(base,'serpapi') as root:
        for period in PERIODS:
            path=root/('serpapi-'+period+'.json'); cache=read_cache(path,ttl)
            if cache and cache['result'].get('group'):
                try:
                    from .discovery import verify_discovery
                    updated=reclassify_serpapi_cache(base,cache)
                    if updated!=cache:cache=updated;save(path,cache)
                    if verify_discovery([cache['result']['group']],datetime.now(timezone.utc).date().isoformat()):cache=None
                except (OSError,ValueError,KeyError,TypeError):cache=None
            if not cache:
                result=serpapi_group(base,period,key,transport); cache={'checked_at':timestamp(),'result':result};save(path,cache)
            results.append(cache['result'])
            if results[-1].get('code') in ('authentication_failed','quota_or_rate_limit'):break
    groups=[r['group'] for r in results if 'group' in r]
    ok=len(groups)==3 and all(r['status']=='collected' for r in results)
    has_rows=any(g['rows'] for g in groups)
    return {**common,'status':'collected' if ok else 'partial' if has_rows else 'empty' if len(groups)==3 else 'unavailable',
            'code':'ok' if ok else results[-1]['code'] if not groups else 'partial_coverage' if has_rows else 'no_results',
            'groups':groups,'retrieved_at':min((g['retrieved_at'] for g in groups),default=None),
            'period_statuses':[{k:v for k,v in r.items() if k!='group'} for r in results],
            'unreviewed_queries':sum(r['classification']=='unreviewed' for g in groups for r in g['rows'])}


def parse_apify(items, urls=AMAZON_URLS):
    if not isinstance(items,list):raise ValueError('dataset schema')
    rows=[]; identities=set(); ranks=set()
    for item in items:
        kind=item['listType']; url=item['categoryUrl']; rank=item['position']; asin=item['asin']
        if kind not in urls or url.rstrip('/')!=urls[kind]:raise ValueError('list scope mismatch')
        if item['marketplace']!='US' or not re.fullmatch(r'[A-Z0-9]{10}',asin):raise ValueError('identity mismatch')
        if type(rank)!=int or not 1<=rank<=100 or not isinstance(item['title'],str) or not item['title'].strip():raise ValueError('rank/title schema')
        if (kind,asin) in identities or (kind,rank) in ranks:raise ValueError('duplicate product/rank')
        fresh_capture_time(item['scrapedAt']); identities.add((kind,asin));ranks.add((kind,rank))
        rows.append({'asin':asin,'product':item['title'],'rank':rank,'list_type':kind,'url':url,
                     'retrieved_at':item['scrapedAt']})
    for kind in urls:
        positions=sorted(r['rank'] for r in rows if r['list_type']==kind)
        if positions!=list(range(1,len(positions)+1)):raise ValueError('incomplete rank sequence')
    return sorted(rows,key=lambda r:(r['list_type'],r['rank']))


def apify_result(base,run,items):
    raw={'actor':APIFY_ACTOR,'run_id':run['id'],'build_id':run.get('buildId'),
         'finished_at':run['finishedAt'],'requested_urls':APIFY_URLS,'items':items}
    rows=parse_apify(items,APIFY_URLS); stamp=run['finishedAt'];fresh_capture_time(stamp)
    counts={k:sum(r['list_type']==k for r in rows) for k in APIFY_URLS}
    return {'provider':'apify','automatic':True,'status':'collected' if all(counts.values()) else 'partial' if rows else 'empty',
            'code':'ok' if all(counts.values()) else 'partial_coverage' if rows else 'no_results',
            'url':'https://apify.com/'+APIFY_ACTOR.replace('~','/'),'run_id':run['id'],'build_id':run.get('buildId'),
            'retrieved_at':stamp,'rows':rows,'list_counts':counts,'retryable':False,
            'usage_usd':run.get('usageTotalUsd'),'scope':'US Kitchen & Dining list positions via Apify; no measured sales growth or rank-change percentages',
            **evidence(base,'apify-amazon',raw)}


def collect_apify(base,cfg,transport=requests):
    common={'provider':'apify','automatic':True,'url':'https://apify.com/'+APIFY_ACTOR.replace('~','/'),'rows':[],'retryable':False}
    if not cfg.get('apify_enabled',False):return {**common,'status':'unconfigured','code':'disabled'}
    key=credentials(base).get('APIFY_TOKEN') or credentials(base).get('APIFY_API_TOKEN')
    if not key:return {**common,'status':'unconfigured','code':'missing_credentials'}
    headers={'Authorization':'Bearer '+key};api='https://api.apify.com/v2'
    ttl=max(60,min(86400,int(cfg.get('scraper_cache_seconds',3600))))
    with collector_lock(base,'apify') as root:
        cache=read_cache(root/'apify-bestsellers-result.json',ttl)
        if cache:
            value=cache['result']
            if not value.get('raw_file') or not verify_apify(value):return value
        # Do not overlap a pending/ambiguous run started under the retired scope.
        if read_cache(root/'apify-job.json',86400):
            return {**common,'status':'unavailable','code':'previous_scope_run_pending'}
        job_path=root/'apify-bestsellers-job.json'; job=read_cache(job_path,86400)
        # An ambiguous POST must not launch a duplicate billable run.
        if job and not job.get('run_id'):return {**common,'status':'unavailable','code':'start_outcome_unknown'}
        try:
            if not job:
                job={'checked_at':timestamp()};save(job_path,job)
                payload={'startUrls':[{'url':u} for u in APIFY_URLS.values()],
                         'maxResultsPerCategory':10,'maxResults':10,'concurrency':1}
                response=transport.post(api+'/acts/'+APIFY_ACTOR+'/runs',headers=headers,
                    params={'timeout':120,'memory':1024,'maxTotalChargeUsd':0.05,'waitForFinish':1},json=payload,timeout=25)
                if response.status_code not in (200,201):
                    result={**common,'status':'unavailable','code':http_code(response.status_code),'http_status':response.status_code}
                    save(root/'apify-bestsellers-result.json',{'checked_at':timestamp(),'result':result});job_path.unlink();return result
                run=response.json()['data'];job['run_id']=run['id'];save(job_path,job)
            for _ in range(3):
                response=transport.get(api+'/actor-runs/'+job['run_id'],headers=headers,params={'waitForFinish':20},timeout=25)
                if response.status_code!=200:return {**common,'status':'unavailable','code':http_code(response.status_code),'run_id':job['run_id']}
                run=response.json()['data']
                if run['status'] in ('SUCCEEDED','FAILED','TIMED-OUT','ABORTED'):break
            else:return {**common,'status':'pending','code':'run_in_progress','run_id':job['run_id'],'retryable':True}
            if run['status']!='SUCCEEDED':
                result={**common,'status':'unavailable','code':'actor_'+run['status'].lower().replace('-','_'),'run_id':run['id']}
            else:
                response=transport.get(api+'/datasets/'+run['defaultDatasetId']+'/items',headers=headers,params={'format':'json','limit':10},timeout=25)
                if response.status_code!=200:return {**common,'status':'unavailable','code':http_code(response.status_code),'run_id':run['id']}
                result=apify_result(base,run,response.json())
            save(root/'apify-bestsellers-result.json',{'checked_at':timestamp(),'result':result});job_path.unlink();return result
        except requests.Timeout:return {**common,'status':'unavailable','code':'timeout','run_id':job.get('run_id')}
        except requests.RequestException:return {**common,'status':'unavailable','code':'network_error','run_id':job.get('run_id')}
        except (ValueError,KeyError,TypeError,AttributeError):return {**common,'status':'unavailable','code':'schema_error','run_id':job.get('run_id')}


def verify_apify(value):
    if not value.get('rows'):return []
    try:
        raw=Path(value['raw_file']).read_bytes();stored=json.loads(raw)
        if hashlib.sha256(raw).hexdigest()!=value['raw_hash']:raise ValueError('hash mismatch')
        urls=stored['requested_urls']
        if stored['actor']!=APIFY_ACTOR or urls not in (APIFY_URLS,AMAZON_URLS):raise ValueError('actor/scope mismatch')
        if value['run_id']!=stored['run_id'] or value['retrieved_at']!=stored['finished_at']:raise ValueError('provenance mismatch')
        fresh_capture_time(value['retrieved_at'])
        if parse_apify(stored['items'],urls)!=value['rows']:raise ValueError('row mismatch')
        if value['list_counts']!={k:sum(r['list_type']==k for r in value['rows']) for k in urls}:raise ValueError('count mismatch')
        return []
    except (OSError,ValueError,KeyError,TypeError,AttributeError):return ['Apify evidence integrity or freshness check failed.']
