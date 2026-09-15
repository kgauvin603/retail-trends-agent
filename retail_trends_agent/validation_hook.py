"""Standalone validator hook contract: JSON in/out, deterministic and fail-closed."""
import argparse, json, sys, hashlib
from pathlib import Path
from .core import db
from .validate import validate

def review(report, con):
    checked=validate(con, report)
    checks=checked['validation']['checks']; reasons=[]
    # Completeness is evaluated even when no numerical candidate exists.
    required={'7','30','365'}
    present={p for c in checked.get('candidates',[]) for p in c.get('periods',{})}
    if not checked.get('candidates'): reasons.append('no eligible non-synthetic evidence/candidates')
    if not required <= present: reasons.append('missing required period sections')
    if not checked.get('as_of'): reasons.append('missing as-of date')
    if not checked.get('limitations'): reasons.append('missing limitations')
    # Quality guardrails: rendering must say what the source/metric is and never market it as sales.
    forbidden=('fastest sellers','global fastest')
    rendered=json.dumps(checked).lower()
    if any(x in rendered for x in forbidden): reasons.append('unsupported global/sales claim')
    dimensions={
      'accuracy': {'status':'pass' if not any(x['status']=='fail' for x in checks) else 'fail','reasons':[r for x in checks for r in x['reasons'] if x['status']=='fail']},
      'completeness': {'status':'pass' if not reasons else 'fail','reasons':reasons},
      'quality': {'status':'pass' if not any('unsupported' in r for r in reasons) else 'fail','reasons':[r for r in reasons if 'unsupported' in r]}
    }
    ok=all(x['status']=='pass' for x in dimensions.values()) and any(checked.get('verified_rankings',{}).values())
    return {'contract_version':1,'ok':ok,'dimensions':dimensions,'report':checked}

def main():
 p=argparse.ArgumentParser(); p.add_argument('--db',required=True); p.add_argument('--report',required=True); a=p.parse_args()
 try:
  raw=Path(a.report).read_bytes(); result=review(json.loads(raw),db(a.db)); result['input_sha256']=hashlib.sha256(raw).hexdigest(); print(json.dumps(result))
 except Exception as e: print(json.dumps({'contract_version':1,'ok':False,'error':'validator exception: '+type(e).__name__})); return 2
if __name__=='__main__': main()
