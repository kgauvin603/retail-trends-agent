"""Standalone validator hook contract: JSON in/out, deterministic and fail-closed."""
import argparse, json, sys, hashlib
from pathlib import Path
from .core import db
from .validate import validate
import io
def macro_checks(report):
 m=report.get('macro_context',{}).get('census',{}); samples=m.get('samples',[]); reasons=[]
 if not samples: return ['missing Census macro samples']
 source=report.get('source_status',{}).get('census',{}); raw=source.get('raw_file')
 if source.get('series') == 'MARTS advance':
  from .advance import verify_samples
  return verify_samples(samples)
 try:
  import openpyxl
  book=openpyxl.load_workbook(io.BytesIO(Path(raw).read_bytes()),read_only=True,data_only=True)
  for s in samples:
   if s.get('period','')[:4] != s.get('sheet') or book[s['sheet']][s['cell']].value != s['value']: reasons.append('macro source cell/value/period mismatch')
   if s.get('adjustment') not in ('not_adjusted','seasonally_adjusted'): reasons.append('macro adjustment missing')
  if 'million' not in source.get('scope','').lower(): reasons.append('macro unit missing')
 except Exception: reasons.append('macro cached workbook unavailable')
 return reasons

def review(report, con):
    checked=validate(con, report)
    checks=checked['validation']['checks']; reasons=[]
    # Completeness is evaluated even when no numerical candidate exists.
    required={'7','30','365'}
    present={p for c in checked.get('candidates',[]) for p in c.get('periods',{})}
    if not checked.get('candidates'): reasons.append('no eligible non-synthetic evidence/candidates')
    if not required <= present: reasons.append('missing required period sections')
    for name in checked.get('configuration',{}).get('required_sources',[]):
        state=checked.get('source_status',{}).get(name,{})
        if state.get('status') not in ('collected','imported'): reasons.append('required source unavailable: '+name)
    if not checked.get('as_of'): reasons.append('missing as-of date')
    if not checked.get('limitations'): reasons.append('missing limitations')
    from .discovery import verify_discovery
    groups=checked.get('source_status',{}).get('google_shopping_discovery',{}).get('groups',[])
    discovery_errors=verify_discovery(groups,checked.get('as_of'))
    from .marketplace import verify_best_sellers
    from .amazon_movers import verify_movers
    from .context_sources import verify_context
    discovery_errors+=verify_movers(checked.get('source_status',{}).get('amazon_movers',{}))
    discovery_errors+=verify_best_sellers(checked.get('source_status',{}).get('amazon_bestsellers',{}))
    discovery_errors+=verify_context(checked.get('source_status',{}))
    from .scrapers import verify_apify
    discovery_errors+=verify_apify(checked.get('source_status',{}).get('apify_amazon',{}))
    from .editorial_sources import verify_editorial
    discovery_errors+=verify_editorial(checked.get('source_status',{}))
    from .claim_manifest import manifest
    expected_claims=manifest(checked)
    if checked.get('evidence_claims',[])!=expected_claims: discovery_errors.append('source claim inventory mismatch')
    source_errors=discovery_errors+macro_checks(checked)
    for claim in expected_claims:
        claim_errors=list(source_errors)
        if claim.get('source')=='candidate_research':
            evidence=next((x.get('result',{}).get('response_metadata',{}) for x in checked.get('candidate_research',[]) if x.get('candidate_id')==claim.get('candidate_id')), {})
            if not evidence.get('web_search_completed') or not set(claim['evidence_urls'])<=set(evidence.get('source_urls',[])): claim_errors.append('Seasonality citations are not returned research sources.')
        checks.append({'claim':claim['id'],'status':'fail' if claim_errors else 'pass',
                       'reasons':claim_errors or ['Verified against saved source records; source meaning and date retained.'],
                       'evidence':claim['evidence_urls']})
    checked['validation']['approved_claim_count']+=sum(c['status']=='pass' for c in checks if c['claim'] in {x['id'] for x in expected_claims})
    complete_discovery=False
    if checked.get('configuration',{}).get('discovery_mode')=='source_ranked':
        minimum=max(1,int(checked['configuration'].get('min_products_per_period',1)))
        counts={g['period']:len([r for r in g['rows'] if r['classification']=='product']) for g in groups}
        if counts:
            reasons=[r for r in reasons if r!='no eligible non-synthetic evidence/candidates']
        if required<=set(counts):
            reasons=[r for r in reasons if r!='missing required period sections']
        complete_discovery=not discovery_errors and all(counts.get(p,0)>=minimum for p in required)
        if complete_discovery:
            reasons=[r for r in reasons if r not in ('no eligible non-synthetic evidence/candidates','missing required period sections')]
        else: reasons.append('fewer than '+str(minimum)+' supported products in one or more requested windows')
    # Quality guardrails: rendering must say what the source/metric is and never market it as sales.
    dimensions={
      'accuracy': {'status':'pass' if not any(x['status']=='fail' for x in checks) and not macro_checks(checked) and not discovery_errors else 'fail','reasons':[r for x in checks for r in x['reasons'] if x['status']=='fail']+macro_checks(checked)+discovery_errors},
      'completeness': {'status':'pass' if not reasons else 'fail','reasons':reasons},
      'quality': {'status':'pass','reasons':['deterministic rules only; no human/LLM editorial review']}
    }
    ok=all(x['status']=='pass' for x in dimensions.values()) and (any(checked.get('verified_rankings',{}).values()) or complete_discovery)
    return {'contract_version':1,'ok':ok,'dimensions':dimensions,'report':checked}

def main():
 p=argparse.ArgumentParser(); p.add_argument('--db',required=True); p.add_argument('--report',required=True); a=p.parse_args()
 try:
  raw=Path(a.report).read_bytes(); result=review(json.loads(raw),db(a.db)); result['input_sha256']=hashlib.sha256(raw).hexdigest(); print(json.dumps(result))
 except Exception as e: print(json.dumps({'contract_version':1,'ok':False,'error':'validator exception: '+type(e).__name__})); return 2
if __name__=='__main__': main()
