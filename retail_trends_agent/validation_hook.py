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
    if not checked.get('as_of'): reasons.append('missing as-of date')
    if not checked.get('limitations'): reasons.append('missing limitations')
    # Quality guardrails: rendering must say what the source/metric is and never market it as sales.
    forbidden=('fastest sellers','global fastest')
    rendered=json.dumps(checked).lower()
    if any(x in rendered for x in forbidden): reasons.append('unsupported global/sales claim')
    dimensions={
      'accuracy': {'status':'pass' if not any(x['status']=='fail' for x in checks) and not macro_checks(checked) else 'fail','reasons':[r for x in checks for r in x['reasons'] if x['status']=='fail']+macro_checks(checked)},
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
