"""Locked weekly orchestration. A report is released only after separate hook approval."""
import fcntl, json, os, subprocess, sys, uuid, hashlib
import html
from datetime import datetime, timezone
from pathlib import Path
from .core import db, research
from .providers import doctor, collect_census, collect_google_rss, collect_google_historical, collect_amazon_movers
from .email_delivery import deliver
from .llm_agents import research as llm_research, validate as llm_validate

def atomic(path,obj):
 path=Path(path); path.parent.mkdir(parents=True,exist_ok=True); tmp=path.with_suffix(path.suffix+'.tmp'); tmp.write_text(json.dumps(obj,indent=2)+'\n'); os.replace(tmp,path)
def valid_contract(result, runid, report_path):
 if not isinstance(result,dict) or result.get('contract_version')!=1 or not isinstance(result.get('ok'),bool): return False
 if result.get('input_sha256') != hashlib.sha256(Path(report_path).read_bytes()).hexdigest(): return False
 report=result.get('report'); dims=result.get('dimensions')
 if not isinstance(report,dict) or report.get('run_id')!=runid or not isinstance(dims,dict): return False
 for name in ('accuracy','completeness','quality'):
  part=dims.get(name)
  if not isinstance(part,dict) or part.get('status') not in ('pass','warn','fail') or not isinstance(part.get('reasons'),list) or not all(isinstance(x,str) for x in part['reasons']): return False
 return True
def safe_for_llm(value):
 if isinstance(value,dict): return {k:safe_for_llm(v) for k,v in value.items() if k not in ('raw_file','raw_hash','run_dir','retrieved_at')}
 if isinstance(value,list): return [safe_for_llm(x) for x in value]
 return value
def run(base, as_of=None, timeout=60, email_dry_run=False, replay=False):
 from .cli import markdown
 base=Path(base); runtime=base/'runtime'; runtime.mkdir(exist_ok=True); lock=runtime/'weekly.lock'; fd=open(lock,'w')
 try: fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
 except BlockingIOError: return {'status':'overlap','exit_code':3,'reason':'another run holds lock'}
 runid=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8]; out=runtime/'runs'/runid; out.mkdir(parents=True); con=db(base/'data'/'retail.sqlite')
 cfg=json.loads((base/'config/default.json').read_text()) if (base/'config/default.json').exists() else {'products':[],'geography':'US'}
 if replay:
  prior=sorted((base/'runtime/runs').glob('*/status.json'),key=lambda x:x.stat().st_mtime)[-1]; source=json.loads(prior.read_text())['source_status']
 else: source={'census':collect_census(base/'data'/'live',con),'google_trends_historical':collect_google_historical(base/'data'/'live',con,cfg['products'],cfg.get('geography','US')),'google_trending_rss':collect_google_rss(base/'data'/'live'),'amazon_movers':collect_amazon_movers(base/'data'/'live'), 'circana':{'status':'unconfigured'},'niq':{'status':'unconfigured'},'similarweb':{'status':'unconfigured'}}
 report=research(con,as_of or datetime.now(timezone.utc).date().isoformat(),10); report['source_status']=source; report['run_id']=runid; report['retrieved_at']=datetime.now(timezone.utc).isoformat(); report['macro_context']={'census':{'status':source['census'].get('status'),'observations':source['census'].get('observations_inserted',0),'latest_period':source['census'].get('latest_period'),'samples':source['census'].get('sample_cells',[]),'source_url':source['census'].get('url'),'retrieved_at':source['census'].get('retrieved_at'),'label':'US monthly category macro context; not product ranking evidence'}}; atomic(out/'research.json',report)
 llm_r={'status':'replay_no_network'} if replay else llm_research(base,safe_for_llm({'as_of':report['as_of'],'source_status':source,'macro_context':report['macro_context']})); report['llm_research']=llm_r; atomic(out/'research.json',report)
 cmd=[sys.executable,'-m','retail_trends_agent.validation_hook','--db',str(base/'data'/'retail.sqlite'),'--report',str(out/'research.json')]
 try: proc=subprocess.run(cmd,cwd=base,capture_output=True,text=True,timeout=timeout,check=False)
 except subprocess.TimeoutExpired: result={'ok':False,'error':'validator timeout'}
 else:
  try: result=json.loads(proc.stdout)
  except json.JSONDecodeError: result={'ok':False,'error':'validator malformed output'}
  if proc.returncode or not valid_contract(result,runid,out/'research.json'): result={'ok':False,'error':'validator crash or malformed contract'}
 atomic(out/'validation.json',result); final=result.get('report',report); final['orchestration']={'run_id':runid,'source_status':source,'validator':result.get('dimensions',{}),'released':False}; atomic(out/'final.json',final)
 llm_v={'status':'replay_no_network'} if replay else (llm_validate(base,safe_for_llm(final)) if llm_r.get('status')=='ok' else {'status':'skipped','reason':'research_failed'}); final['llm_validation']=llm_v
 astra=llm_v.get('result',{}); astra_ok=llm_v.get('status')=='ok' and astra.get('approved') is True and astra.get('report_digest')==llm_v.get('report_digest') and all(astra.get(x,{}).get('status')=='pass' for x in ('accuracy','completeness','quality'))
 final['orchestration']['released']=bool(result.get('ok') and astra_ok); atomic(out/'final.json',final); (out/'final.md').write_text(markdown(final))
 status='approved' if final['orchestration']['released'] else 'incomplete'; atomic(out/'status.json',{'run_id':runid,'status':status,'source_status':source,'validator_error':result.get('error'),'llm_validator_status':llm_v.get('status')});
 body='<html><body><h1>Retail trends '+html.escape(status.upper())+'</h1><p>Run '+html.escape(runid)+'</p><p>Metrics and limitations are in the attached report; this is not a sales/global-fastest claim.</p></body></html>'
 safe_validation={'contract_version':result.get('contract_version'),'ok':result.get('ok'),'dimensions':result.get('dimensions',{}),'status':status}
 delivery=deliver(base,runid,status,body,markdown(final),json.dumps(safe_validation,indent=2),dry_run=email_dry_run); atomic(out/'delivery.json',delivery)
 if status=='approved':
  atomic(runtime/'last-good.json',final); (runtime/'last-good.md').write_text(markdown(final))
 fd.close()
 return {'status':status,'exit_code':0 if status=='approved' else 2,'run_dir':str(out)}
