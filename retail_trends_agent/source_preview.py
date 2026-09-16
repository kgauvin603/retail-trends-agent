"""Build a source-backed preview with optional independent Astra review; never email."""
import hashlib
import json
from pathlib import Path
from datetime import datetime, timezone
from .core import db
from .tools import collect_data, build_report, build_email_output, email_output_sha, validate_report
from .validation_hook import review
from .briefing import markdown
from .rendering import render_pdf, email_html
from .orchestrator import atomic, safe_for_llm


def validation_payload(report,text,dimensions):
    """Exact report plus claim evidence, without repeated raw provider tables."""
    source=report['source_status']
    compact={k:report[k] for k in ('as_of','configuration','evidence_claims','research_method','llm_research')}
    compact['source_dates']={k:{field:v[field] for field in ('retrieved_at','url','data_range') if field in v} for k,v in source.items()}
    compact['census_comparison_inputs']=report['macro_context']['census']['samples'][:5]
    compact['seasonality']=source.get('google_seasonality',{})
    compact['deterministic_verdict']=dimensions
    return {'report_markdown':text,'report':safe_for_llm(compact)}


def preview(base, review_with_llm=False, saved_run=None):
    base=Path(base); cfg=json.loads((base/'config/default.json').read_text()); today=datetime.now(timezone.utc).date().isoformat()
    run_id=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-source-preview'
    out=base/'runtime/runs'/run_id; out.mkdir(parents=True)
    con=db(base/'data/retail.sqlite')
    source=json.loads((Path(saved_run)/'research.json').read_text())['source_status'] if saved_run else collect_data(base,con,cfg)['source_status']
    report=build_report({'as_of':today,'candidates':[],'configuration':cfg,'rankings':{},
                         'limitations':['Source-specific discovery; not a global sales-growth ranking.']},source,[],run_id)['report']
    report['research_method']='Provider data and deterministic calculations; candidate LLM research not invoked in this preview.'
    result=review(report,con); report=result['report']; atomic(out/'research.json',report); atomic(out/'validation.json',result)
    text=markdown(result['report']); digest=hashlib.sha256(text.encode()).hexdigest()
    astra=validate_report(base,validation_payload(report,text,result['dimensions']),result,review_with_llm)['llm_validation']
    atomic(out/'astra.json',astra)
    dimensions={k:{'status':v['status'],'reasons':list(v['reasons'])} for k,v in result['dimensions'].items()}
    dimensions['quality']={'status':'warn','reasons':['Independent editorial review is unavailable.']}
    if astra.get('status')!='ok': dimensions['accuracy']={'status':'warn','reasons':['Saved source records and calculations were checked locally. Independent review is unavailable.']}
    if astra.get('status')=='ok':
        ranks={'pass':0,'warn':1,'fail':2}
        for key in ('accuracy','completeness','quality'):
            independent=astra['result'][key]
            dimensions[key]['status']=max([dimensions[key]['status'],independent['status']],key=ranks.get) if key!='quality' else independent['status']
            dimensions[key]['reasons']=list(dict.fromkeys(result['dimensions'][key]['reasons']+independent['reasons'])) if key!='quality' else independent['reasons']
        claims=astra['result']['claims']
        counts={s:sum(c['accuracy']==s for c in claims) for s in ('pass','warn','fail')}
        dimensions['accuracy']['reasons']=[f"Independent review of {len(claims)} source claims: {counts['pass']} passed, {counts['warn']} need corroboration, {counts['fail']} failed. Saved-record checks: {result['dimensions']['accuracy']['status']}."]
        groups=source.get('google_shopping_discovery',{}).get('groups',[])
        coverage={g['period']:min(cfg.get('top_n',10),sum(r['classification']=='product' for r in g['rows'])) for g in groups}
        dimensions['completeness']['reasons']=[f"Qualifying product queries: week {coverage.get('7',0)}, month {coverage.get('30',0)}, year {coverage.get('365',0)}; maximum {cfg.get('top_n',10)}, minimum {cfg.get('min_products_per_period',1)} per window. Access and evidence gaps are listed in the briefing."]
        dimensions['quality']['reasons']=[f"Every source row has an audit record. Independent publication review: {astra['result']['quality']['status']}."+(' Source-specific metrics remain separate; uncorroborated observations prevent full approval.' if astra['result']['quality']['status']!='pass' else '')]
    # A preview does not authorize delivery; mail transport is never called here.
    dto=build_email_output(text,False,dimensions,[])
    atomic(out/'output.json',dto); (out/'final.md').write_text(text)
    atomic(out/'final.json',{**report,'llm_validation':astra,'orchestration':{'run_id':run_id,'released':False,'validated_markdown_sha256':digest,'email_output_sha256':email_output_sha(dto)}})
    (out/'output').mkdir()
    render_pdf(dto,out/'output/retail-trends-briefing.pdf')
    (out/'output/email-preview.html').write_text(email_html(dto),encoding='utf-8')
    return {'run_dir':str(out),'source_counts':{k:len(v.get('rows',v.get('groups',v.get('points',v.get('sample_cells',[]))))) for k,v in source.items()},'validation':dimensions,'astra_status':astra.get('status'),'email_sent':False}

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser(); p.add_argument('--project',required=True); p.add_argument('--validate',action='store_true'); p.add_argument('--saved-run'); a=p.parse_args()
    print(json.dumps(preview(a.project,a.validate,a.saved_run),indent=2))
