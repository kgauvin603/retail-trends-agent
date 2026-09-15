import argparse, json
from pathlib import Path
from .core import db, import_csv, import_google_trends, import_amazon_snapshot, now, research
from .providers import doctor, collect_census
from .validate import validate
from .orchestrator import run as orchestrated_run, start_detached, job_status
from .email_delivery import doctor as email_doctor, deliver_output, live_test_output
from .tools import build_email_output, email_output_sha
from .llm_agents import doctor as llm_doctor
def root(p): return Path(p).resolve()
def dump(obj, path):
 Path(path).parent.mkdir(parents=True,exist_ok=True); Path(path).write_text(json.dumps(obj,indent=2)+'\n')
def markdown(r):
 s=['# Retail-trends research report',f"As of: {r['as_of']}",'','## Executive overview','- This is a configured US watchlist briefing, not a market-wide product-discovery or sales ranking.','- Release requires both deterministic evidence checks and independent model approval of this exact report.','','## Coverage overview']
 candidates=r.get('candidates',[])
 for period in (7,30,365):
  available=sum(1 for c in candidates if c.get('periods',{}).get(str(period),{}).get('status')=='ok')
  s.append(f'- {period}-day comparable-period evidence: {available} observed candidate signal(s); unavailable coverage remains explicitly labeled below.')
 s+=['','## Verified rankings']
 for k,v in r.get('verified_rankings',{}).items(): s+=['',f'### {k}',', '.join(v) or 'None']
 s+=['','## Candidate evidence (not all verified)']
 for c in candidates: s+=['',f"- {c['product']} — {c['source']} ({c['metric']}): "+'; '.join(f"{x}d {v['growth'] if v['growth'] is not None else v['status']}" for x,v in c['periods'].items())]
 s+=['','## Limits']+['- '+x for x in r['limitations']]+['','## Validation']
 m=r.get('macro_context',{}).get('census',{})
 if m: s+=['','## Census macro context (not product ranking evidence)',f"Latest period: {m.get('latest_period','unavailable')}; units: USD millions; coverage: monthly macro categories only.",f"Source: {m.get('source_url','unavailable')}; retrieved: {m.get('retrieved_at','unavailable')}"]+[f"- {x['category']} — {x['value']} USD millions ({x['adjustment']}; {x['period']}; {x['sheet']}!{x['cell']})" for x in m.get('samples',[])]+['- Preliminary/suppressed markers are retained from the official workbook; this is not September sales unless the period says September.']
 lr=r.get('llm_research',{}).get('result',{})
 if lr: s+=['','## Web-research narrative (model-synthesized; deterministic checks still govern release)']+[f"- {str(x.get('period'))}d: {str(x.get('text','')).replace('<','&lt;').replace('>','&gt;')} — {', '.join(x.get('evidence_urls',[])) or 'unavailable'}; limits: {', '.join(x.get('limitations',[]))}" for x in lr.get('claims',[])]+['','## Per-candidate seasonality']+[f"- {x.get('candidate_id','candidate')}: {x.get('status','unavailable')} — {str(x.get('text','unavailable')).replace('<','&lt;').replace('>','&gt;')}; citations: {', '.join(x.get('evidence_urls',[])) or 'unavailable'}; limits: {', '.join(x.get('limitations',[]))}" for x in r.get('candidate_seasonality',[])]
 lv=r.get('llm_validation',{})
 if lv: s+=['','## Independent model validation']+[f"- Status: {lv.get('status','unavailable')}. This review cannot override failed deterministic evidence checks."]
 s += [f"- {x['status'].upper()} — {x['claim']}: {', '.join(x['reasons']) or 'approved'}" for x in r.get('validation',{}).get('checks',[])]
 return '\n'.join(s)+'\n'
def main():
 p=argparse.ArgumentParser(); p.add_argument('--project',default='.'); p.add_argument('--config',default='config/default.json'); sub=p.add_subparsers(dest='cmd',required=True)
 sub.add_parser('doctor'); c=sub.add_parser('collect'); c.add_argument('--source',default='census'); i=sub.add_parser('import'); i.add_argument('csv'); i.add_argument('--source',required=True,choices=['csv','google_trends','amazon_movers','circana','niq','similarweb']); i.add_argument('--product'); i.add_argument('--geography',default='US'); i.add_argument('--synthetic',action='store_true')
 r=sub.add_parser('research'); r.add_argument('--as-of',default=now()[:10]); r.add_argument('--top-n',type=int); r.add_argument('--geography'); r.add_argument('--products',help='comma-separated watchlist override'); r.add_argument('--out',default='reports/research.json')
 v=sub.add_parser('validate'); v.add_argument('report'); v.add_argument('--out',default='reports/validated.json'); q=sub.add_parser('report'); q.add_argument('report'); q.add_argument('--out',default='reports/report.md'); z=sub.add_parser('run'); z.add_argument('--as-of'); z.add_argument('--validator-timeout',type=int,default=60); z.add_argument('--email-dry-run',action='store_true'); z.add_argument('--replay',action='store_true'); e=sub.add_parser('email-doctor'); l=sub.add_parser('llm-doctor'); m=sub.add_parser('email-dry-run'); m.add_argument('run_dir')
 b=sub.add_parser('run-detached'); b.add_argument('--as-of'); b.add_argument('--validator-timeout',type=int,default=60); b.add_argument('--replay',action='store_true'); h=sub.add_parser('run-status'); h.add_argument('job_id'); t=sub.add_parser('live-test-email'); t.add_argument('run_dir'); t.add_argument('--send',action='store_true')
 a=p.parse_args(); base=root(a.project); (base/'data').mkdir(parents=True,exist_ok=True); con=db(base/'data'/'retail.sqlite'); cfg=json.loads((base/a.config).read_text()) if (base/a.config).exists() else {}
 if a.cmd=='doctor': print(json.dumps(doctor(),indent=2))
 elif a.cmd=='collect': print(json.dumps(collect_census(base/'data'/'live',con) if a.source=='census' else {'status':'unavailable','reason':'supported CSV import required','source':a.source},indent=2))
 elif a.cmd=='import':
  n=import_google_trends(con,a.csv,a.product,a.geography,a.synthetic) if a.source=='google_trends' else (import_amazon_snapshot(con,a.csv,a.synthetic) if a.source=='amazon_movers' else import_csv(con,a.csv,a.source,a.synthetic))
  print(json.dumps({'inserted':n,'source':a.source},indent=2))
 elif a.cmd=='research':
  result=research(con,a.as_of,a.top_n or cfg.get('top_n',10)); selected=set((a.products.split(',') if a.products else cfg.get('products',[]))); geo=a.geography or cfg.get('geography','US')
  if selected or geo: result['candidates']=[x for x in result['candidates'] if x['geography']==geo and (not selected or x['product'] in selected)]
  result['configuration']={'geography':geo,'products':sorted(selected),'categories':cfg.get('categories',[]),'top_n':a.top_n or cfg.get('top_n',10),'scope':'seed/watchlist; categories do not imply provider-universe discovery'}
  dump(result,base/a.out); print(base/a.out)
 elif a.cmd=='validate': dump(validate(con,json.loads(Path(a.report).read_text())),base/a.out); print(base/a.out)
 elif a.cmd=='run':
  result=orchestrated_run(base,a.as_of,a.validator_timeout,a.email_dry_run,a.replay); print(json.dumps(result)); return result['exit_code']
 elif a.cmd=='run-detached': print(json.dumps(start_detached(base,a.as_of,a.validator_timeout,True,a.replay)))
 elif a.cmd=='run-status': print(json.dumps(job_status(base,a.job_id)))
 elif a.cmd=='email-doctor': print(json.dumps(email_doctor(base),indent=2))
 elif a.cmd=='llm-doctor': print(json.dumps(llm_doctor(base),indent=2))
 elif a.cmd=='email-dry-run':
  rd=Path(a.run_dir); final=json.loads((rd/'final.json').read_text()); result=json.loads((rd/'validation.json').read_text()); dimensions={d:result.get('dimensions',{}).get(d,{'status':'fail','reasons':['validator contract unavailable']}) for d in ('accuracy','completeness','quality')}; claims=[{'id':x.get('claim','deterministic'),'reasons':x.get('reasons',[])} for x in result.get('report',{}).get('validation',{}).get('checks',[])]; output=build_email_output(markdown(final),bool(final.get('orchestration',{}).get('released')),dimensions,claims); x=deliver_output(base,final['run_id'],final['orchestration']['released'] and 'approved' or 'incomplete',output,True,email_output_sha(output)); print(json.dumps(x));
 elif a.cmd=='live-test-email':
  rd=Path(a.run_dir); final=json.loads((rd/'final.json').read_text()); deterministic=json.loads((rd/'validation.json').read_text()); dimensions={d:deterministic.get('dimensions',{}).get(d,{'status':'fail','reasons':['validator contract unavailable']}) for d in ('accuracy','completeness','quality')}; claims=[{'id':x.get('claim','deterministic'),'reasons':x.get('reasons',[])} for x in deterministic.get('report',{}).get('validation',{}).get('checks',[])]; output=build_email_output(markdown(final),bool(final.get('orchestration',{}).get('released')),dimensions,claims); x=live_test_output(base,final['run_id'],final['as_of'],output,not a.send,final.get('llm_validation',{}).get('status','not_recorded')); print(json.dumps(x))
 else: Path(base/a.out).parent.mkdir(parents=True,exist_ok=True); Path(base/a.out).write_text(markdown(json.loads(Path(a.report).read_text()))); print(base/a.out)
if __name__=='__main__': main()
