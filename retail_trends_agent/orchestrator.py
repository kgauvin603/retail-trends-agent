"""Locked weekly orchestration. A report is released only after separate hook approval."""
import fcntl, json, os, subprocess, sys, uuid, hashlib
import html
from datetime import datetime, timezone
from pathlib import Path
from .core import db, windows
from .email_delivery import deliver_output
from .tools import registry, candidate_inputs, build_email_output, email_output_sha, delivery_summary

def atomic(path,obj):
 path=Path(path); path.parent.mkdir(parents=True,exist_ok=True); tmp=path.with_suffix(path.suffix+'.tmp'); tmp.write_text(json.dumps(obj,indent=2)+'\n'); os.replace(tmp,path)
def utcnow(): return datetime.now(timezone.utc).isoformat()
def start_detached(base, as_of=None, validator_timeout=60, email_dry_run=True, replay=False):
 """Launch a future slow run outside a short interactive shell; never embeds secrets."""
 base=Path(base).resolve(); jobs=base/'runtime'/'jobs'; jobs.mkdir(parents=True,exist_ok=True)
 jobid=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8]
 job=jobs/(jobid+'.json'); log=jobs/(jobid+'.log')
 cmd=[sys.executable,'-m','retail_trends_agent.job_runner','--project',str(base),'--job',str(job),'--validator-timeout',str(validator_timeout)]
 if as_of: cmd.extend(['--as-of',as_of])
 if email_dry_run: cmd.append('--email-dry-run')
 if replay: cmd.append('--replay')
 atomic(job,{'job_id':jobid,'status':'starting','created_at':utcnow(),'pid':None,'log_file':str(log.relative_to(base)),'email_dry_run':email_dry_run,'replay':replay})
 with log.open('a') as stream:
  proc=subprocess.Popen(cmd,cwd=base,stdout=stream,stderr=subprocess.STDOUT,start_new_session=True,close_fds=True)
 atomic(job,{'job_id':jobid,'status':'running','created_at':utcnow(),'pid':proc.pid,'log_file':str(log.relative_to(base)),'email_dry_run':email_dry_run,'replay':replay})
 return {'job_id':jobid,'pid':proc.pid,'status':'running','log_file':str(log.relative_to(base))}
def start_prepare_delivery_detached(base,run_dir):
 base=Path(base).resolve(); jobs=base/'runtime'/'jobs'; jobs.mkdir(parents=True,exist_ok=True); jobid=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8]; job=jobs/(jobid+'.json'); log=jobs/(jobid+'.log')
 atomic(job,{'job_id':jobid,'status':'starting','created_at':utcnow(),'pid':None,'log_file':str(log.relative_to(base)),'kind':'prepare_delivery'})
 with log.open('a') as stream: proc=subprocess.Popen([sys.executable,'-m','retail_trends_agent.job_runner','--project',str(base),'--job',str(job),'--prepare-delivery-run-dir',str(Path(run_dir).resolve())],cwd=base,stdout=stream,stderr=subprocess.STDOUT,start_new_session=True,close_fds=True)
 atomic(job,{'job_id':jobid,'status':'running','created_at':utcnow(),'pid':proc.pid,'log_file':str(log.relative_to(base)),'kind':'prepare_delivery'}); return {'job_id':jobid,'pid':proc.pid,'status':'running','log_file':str(log.relative_to(base))}
def job_status(base,jobid):
 base=Path(base).resolve(); p=base/'runtime'/'jobs'/(jobid+'.json')
 if not p.exists(): return {'status':'not_found','job_id':jobid}
 x=json.loads(p.read_text()); pid=x.get('pid')
 if x.get('status')=='running' and isinstance(pid,int):
  try: os.kill(pid,0)
  except ProcessLookupError: x['process_alive']=False
  except PermissionError: x['process_alive']='unknown'
  else: x['process_alive']=True
 return x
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
 if isinstance(value,dict):
  cleaned={k:safe_for_llm(v) for k,v in value.items() if k not in ('raw_file','raw_hash','run_dir','retrieved_at')}
  if 'retrieved_at' in value:
   try: cleaned['retrieved_at']=datetime.fromisoformat(value['retrieved_at']).isoformat()
   except (ValueError,TypeError): pass
  return cleaned
 if isinstance(value,list): return [safe_for_llm(x) for x in value]
 return value
def prepare_delivery(base,run_dir):
 """Use the same bounded gate for saved reports; this path never sends mail."""
 from .workflow import execute
 from .publication import run_directory
 base=Path(base).resolve(); out=Path(run_dir).resolve()
 if out!=run_directory(base,out.name): raise ValueError('run is outside the project')
 report=json.loads((out/'research.json').read_text())
 cfg=json.loads((base/'config/default.json').read_text()) if (base/'config/default.json').exists() else report.get('configuration',{})
 with (base/'runtime/weekly.lock').open('w') as lock:
  try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  except BlockingIOError: return {'status':'overlap','exit_code':3}
  # A new run ID preserves the earlier audit history and invalidates no past report.
  runid=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8]
  output=base/'runtime/runs'/runid; output.mkdir(parents=True)
  return execute(base,output,db(base/'data/retail.sqlite'),cfg,report['source_status'],datetime.now(timezone.utc).date().isoformat(),seed_research=report.get('candidate_research',[]))
def research_handoff(report, cfg):
 """Safe, explicit candidate and coverage contract for web research."""
 names=list(cfg.get('products',[])); observed=report.get('candidates',[])
 coverage=[]
 for name in names:
  matches=[x for x in observed if x.get('product')==name]
  coverage.append({'candidate_id':name,'display_name':name,'identity_type':'configured_search_query_not_sku','history_available':bool(matches),'observed_sources':sorted({x.get('source') for x in matches if x.get('source')}),'period_statuses':[{k:v.get('status') for k,v in x.get('periods',{}).items()} for x in matches]})
 source={}
 for key,val in report.get('source_status',{}).items():
  if isinstance(val,dict): source[key]={k:val.get(k) for k in ('status','reason','url','geography','required_access') if k in val}
 return {'as_of':report['as_of'],'geography':cfg.get('geography','US'),'comparison_windows':{str(n):{'current':[str(a),str(b)],'prior':[str(c),str(e)]} for n,(a,b,c,e) in windows(report['as_of']).items()},'configured_candidates':[{'candidate_id':x,'display_name':x,'identity_type':'configured_search_query_not_sku'} for x in names],'observed_history_coverage':coverage,'provider_status':source,'macro_context':safe_for_llm(report.get('macro_context',{}))}
def run(base, as_of=None, timeout=60, email_dry_run=False, replay=False, job_path=None):
 from .workflow import execute
 base=Path(base).resolve(); runtime=base/'runtime'; runtime.mkdir(parents=True,exist_ok=True); (base/'data').mkdir(exist_ok=True)
 with (runtime/'weekly.lock').open('w') as lock:
  try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  except BlockingIOError: return {'status':'overlap','exit_code':3,'reason':'another run holds lock'}
  runid=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8]
  out=runtime/'runs'/runid; out.mkdir(parents=True); con=db(base/'data/retail.sqlite')
  if job_path:
   job=Path(job_path); prior=json.loads(job.read_text()); atomic(job,{**prior,'run_id':runid})
  cfg=json.loads((base/'config/default.json').read_text()) if (base/'config/default.json').exists() else {'products':[],'geography':'US','top_n':10}
  atomic(out/'service.json',{'schema_version':1,'run_id':runid,'state':'collecting','report_available':False,'attempt':0,'sources':[],'issues':[]})
  try:
   if replay:
    prior=sorted((runtime/'runs').glob('*/status.json'),key=lambda x:x.stat().st_mtime)
    source=json.loads(prior[-1].read_text()).get('source_status',{}) if prior else {}
   else: source=registry().call('collect_data',actor='orchestrator',base=base,con=con,cfg=cfg)['source_status']
   result=execute(base,out,con,cfg,source,as_of or datetime.now(timezone.utc).date().isoformat(),timeout,replay)
   output=json.loads((out/'output.json').read_text())
   if result['state']=='approved':
    delivery=registry().call('send_report',actor='orchestrator',sender=lambda:deliver_output(base,runid,'approved',output,dry_run=email_dry_run,expected_sha=email_output_sha(output)))['delivery']
    atomic(runtime/'last-good.json',json.loads((out/'final.json').read_text())); (runtime/'last-good.md').write_text(output['report_markdown'])
   else: delivery={'status':'suppressed','reason':'pass_required'}
   atomic(out/'delivery.json',delivery)
   return result
  except Exception:
   atomic(out/'service.json',{'schema_version':1,'run_id':runid,'state':'failed','report_available':False,'attempt':0,'sources':[],'issues':[{'code':'workflow_error','message':'The job failed before release.'}]})
   raise
  finally: con.close()
