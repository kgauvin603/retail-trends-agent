"""Versioned, read-only client contract. No HTTP listener or credentials in output."""
import json
from pathlib import Path
from .publication import run_directory, release_errors


class ReportNotReady(Exception):
    def __init__(self, codes):
        self.codes=codes
        super().__init__('Report has not passed publication checks.')


def source_statuses(sources):
    output=[]
    for name,value in sorted(sources.items()):
        status=value.get('status','unconfigured')
        normalized={'collected':'ready','imported':'manual_import','partial':'degraded','pending':'pending','empty':'empty','blocked':'blocked','unavailable':'unavailable','unconfigured':'not_connected'}.get(status,'unavailable')
        rows=value.get('rows',value.get('sample_cells',value.get('points',value.get('discovery_signals',[]))))
        if 'groups' in value: rows=[r for g in value['groups'] for r in g.get('rows',[]) if r.get('classification')=='product']
        output.append({'id':name,'status':normalized,'code':value.get('code',normalized),'provider':value.get('provider'),
                       'optional':value.get('optional',False) is True,
                       'excluded_from_rankings':value.get('excluded_from_rankings',False) is True,
                       'article_access_issues':[{'url':x.get('url'),'code':x.get('code')} for x in value.get('diagnostics',[])][:5] if name in ('think_with_google','coresight') else [],
                       'unreviewed_queries':value.get('unreviewed_queries',0),
                       'returned_queries':sum(len(g.get('rows',[])) for g in value.get('groups',[])),
                       'list_counts':{k:value.get('list_counts',{}).get(k,0) for k in ('bestseller','movers') if k in value.get('list_counts',{})} if name=='apify_amazon' else None,
                       'records':len(rows),'record_type':{'think_with_google':'research_articles','coresight':'research_articles','census':'macro_series','google_seasonality':'weekly_observations','google_shopping_discovery':'product_queries','google_trending_rss':'news_queries','pinterest':'topics','helium10':'estimated_products','amazon_movers':'product_ranks','amazon_bestsellers':'product_ranks','apify_amazon':'product_ranks'}.get(name,'observations'),'http_status':value.get('http_status'),'retrieved_at':value.get('retrieved_at') or max((g.get('retrieved_at','') for g in value.get('groups',[])),default=None),
                       'automatic':value.get('automatic',name in ('census','amazon_bestsellers','amazon_movers','google_trending_rss')),
                       'retryable':value.get('retryable',False) is True})
    return output


def status_document(run_id,state,attempt,sources,issues=(),stop_reason=None):
    # Only this allowlist is intended for app/API clients; raw model text stays private.
    return {'schema_version':1,'run_id':run_id,'state':state,'attempt':attempt,'max_attempts':3,
            'report_available':state=='approved','sources':source_statuses(sources),
            'issues':[{k:x.get(k) for k in ('code','message','source','candidate_id')} for x in issues],
            'stop_reason':stop_reason}


def get_run_status(base,run_id):
    directory=run_directory(base,run_id)
    try: value=json.loads((directory/'service.json').read_text())
    except FileNotFoundError: return {'schema_version':1,'run_id':run_id,'state':'not_found','report_available':False}
    value={k:value.get(k) for k in ('schema_version','run_id','state','attempt','max_attempts','report_available','sources','issues','stop_reason')}
    if value.get('report_available'):
        try: get_report(base,run_id)
        except ReportNotReady:
            value={**value,'state':'blocked','report_available':False,'stop_reason':'release_proof_invalid'}
    return value


def get_report(base,run_id):
    directory=run_directory(base,run_id)
    try: output=json.loads((directory/'output.json').read_text())
    except (OSError, ValueError): raise ReportNotReady(['report_not_available'])
    errors=release_errors(base,run_id,output)
    if errors: raise ReportNotReady(errors)
    return {'schema_version':1,'run_id':run_id,'state':'approved','output':output}


def get_job_status(base,job_id):
    # Use the same identifier validation as run lookup; never accept a client path.
    run_directory(base,job_id)
    path=(Path(base)/'runtime/jobs'/f'{job_id}.json')
    try: private=json.loads(path.read_text())
    except FileNotFoundError: return {'schema_version':1,'job_id':job_id,'state':'not_found'}
    run_id=private.get('run_id') or private.get('result',{}).get('run_id')
    public={'schema_version':1,'job_id':job_id,'state':private.get('status','unknown'),'run_id':run_id}
    if run_id:
        public['progress']=get_run_status(base,run_id)
        public['state']=public['progress']['state']
    return public
