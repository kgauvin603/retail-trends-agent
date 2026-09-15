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
 """Rebuild the immutable recipient DTO from saved evidence and re-review it.

 This intentionally performs no collection or Sol research.  It exists for a
 presentation-only repair where the exact reader-facing Markdown must be bound
 to a fresh Astra review before any delivery artifact is made.
 """
 from .cli import markdown
 base=Path(base); out=Path(run_dir); deterministic=json.loads((out/'validation.json').read_text()); research=json.loads((out/'research.json').read_text())
 final=deterministic.get('report',research); runid=final.get('run_id',research.get('run_id'))
 final['orchestration']={'run_id':runid,'source_status':final.get('source_status',research.get('source_status',{})),'validator':deterministic.get('dimensions',{}),'released':False}
 delivered=markdown(final); delivered_sha=hashlib.sha256(delivered.encode()).hexdigest()
 reviewed=registry().call('validate_report',actor='orchestrator',base=base,report={'report_markdown':delivered,'report':safe_for_llm(final)},deterministic=deterministic,allow_llm=research.get('llm_research',{}).get('status')=='ok')['llm_validation']
 astra=reviewed.get('result',{}); astra_ok=reviewed.get('status')=='ok' and astra.get('approved') is True and astra.get('report_digest')==reviewed.get('report_digest') and all(astra.get(x,{}).get('status')=='pass' for x in ('accuracy','completeness','quality'))
 final['llm_validation']=reviewed; final['orchestration']['validated_markdown_sha256']=delivered_sha; final['orchestration']['released']=bool(deterministic.get('ok') and astra_ok)
 dimensions,claims=delivery_summary(deterministic,reviewed,final['orchestration']['released']); dto=build_email_output(delivered,final['orchestration']['released'],dimensions,claims); final['orchestration']['email_output_sha256']=email_output_sha(dto)
 atomic(out/'final.json',final); atomic(out/'output.json',dto); (out/'final.md').write_text(dto['report_markdown']); atomic(out/'status.json',{'run_id':runid,'status':'approved' if final['orchestration']['released'] else 'incomplete','source_status':final['orchestration']['source_status'],'validator_error':deterministic.get('error'),'llm_validator_status':reviewed.get('status')})
 return {'run_dir':str(out),'status':'approved' if final['orchestration']['released'] else 'incomplete','email_output_sha256':final['orchestration']['email_output_sha256']}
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
def run(base, as_of=None, timeout=60, email_dry_run=False, replay=False):
 from .cli import markdown
 base=Path(base); runtime=base/'runtime'; runtime.mkdir(exist_ok=True); lock=runtime/'weekly.lock'; fd=open(lock,'w')
 try: fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
 except BlockingIOError: return {'status':'overlap','exit_code':3,'reason':'another run holds lock'}
 runid=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8]; out=runtime/'runs'/runid; out.mkdir(parents=True); con=db(base/'data'/'retail.sqlite')
 cfg=json.loads((base/'config/default.json').read_text()) if (base/'config/default.json').exists() else {'products':[],'geography':'US','top_n':10}
 tools=registry()
 if replay:
  prior=sorted((base/'runtime/runs').glob('*/status.json'),key=lambda x:x.stat().st_mtime)
  source=json.loads(prior[-1].read_text())['source_status'] if prior else {'replay':{'status':'unavailable','reason':'no prior source snapshot'}}
 else: source=tools.call('collect_data',actor='orchestrator',base=base,con=con,cfg=cfg,replay=False)['source_status']
 calculation=tools.call('calculate_trends',actor='orchestrator',con=con,as_of=as_of or datetime.now(timezone.utc).date().isoformat(),top_n=cfg.get('top_n',10))['calculation']
 calculation['configuration']={'top_n':cfg.get('top_n',10),'discovery_mode':cfg.get('discovery_mode','watchlist'),'geography':cfg.get('geography','US')}
 handoffs=candidate_inputs(calculation,cfg,source); maximum=min(len(handoffs),int(cfg.get('max_research_candidates',10)))
 candidate_research=[]
 for handoff in handoffs[:maximum]:
  candidate_research.append({'handoff_digest':hashlib.sha256(json.dumps(handoff,sort_keys=True).encode()).hexdigest(),**tools.call('research_candidate',actor='orchestrator',base=base,handoff=handoff,checkpoint_dir=runtime/'checkpoints')}) if not replay else candidate_research.append({'candidate_id':handoff['configured_candidates'][0]['candidate_id'],'checkpoint':'replay','result':{'status':'replay_no_network'}})
 report=tools.call('build_report',actor='orchestrator',calculation=calculation,source_status=source,candidate_research=candidate_research,run_id=runid)['report']; report['retrieved_at']=datetime.now(timezone.utc).isoformat(); atomic(out/'research.json',report)
 cmd=[sys.executable,'-m','retail_trends_agent.validation_hook','--db',str(base/'data'/'retail.sqlite'),'--report',str(out/'research.json')]
 try: proc=subprocess.run(cmd,cwd=base,capture_output=True,text=True,timeout=timeout,check=False)
 except subprocess.TimeoutExpired: result={'ok':False,'error':'validator timeout'}
 else:
  try: result=json.loads(proc.stdout)
  except json.JSONDecodeError: result={'ok':False,'error':'validator malformed output'}
  if proc.returncode or not valid_contract(result,runid,out/'research.json'): result={'ok':False,'error':'validator crash or malformed contract'}
 atomic(out/'validation.json',result); final=result.get('report',report); final['orchestration']={'run_id':runid,'source_status':source,'validator':result.get('dimensions',{}),'released':False}; atomic(out/'final.json',final)
 delivered_markdown=markdown(final)
 delivered_markdown_sha=hashlib.sha256(delivered_markdown.encode()).hexdigest()
 validated=tools.call('validate_report',actor='orchestrator',base=base,report={'report_markdown':delivered_markdown,'report':safe_for_llm(final)},deterministic=result,allow_llm=not replay and report.get('llm_research',{}).get('status')=='ok'); llm_v=validated['llm_validation']; final['llm_validation']=llm_v
 astra=llm_v.get('result',{}); astra_ok=llm_v.get('status')=='ok' and astra.get('approved') is True and astra.get('report_digest')==llm_v.get('report_digest') and all(astra.get(x,{}).get('status')=='pass' for x in ('accuracy','completeness','quality'))
 final['orchestration']['validated_markdown_sha256']=delivered_markdown_sha; final['orchestration']['released']=bool(result.get('ok') and astra_ok); atomic(out/'final.json',final)
 status='approved' if final['orchestration']['released'] else 'incomplete'; atomic(out/'status.json',{'run_id':runid,'status':status,'source_status':source,'validator_error':result.get('error'),'llm_validator_status':llm_v.get('status')});
 dimensions,claim_reasons=delivery_summary(result,llm_v,final['orchestration']['released']); dto=build_email_output(delivered_markdown,final['orchestration']['released'],dimensions,claim_reasons); output_sha=email_output_sha(dto); final['orchestration']['email_output_sha256']=output_sha; atomic(out/'output.json',dto); atomic(out/'final.json',final); (out/'final.md').write_text(dto['report_markdown'])
 delivery=tools.call('send_report',actor='orchestrator',sender=lambda:deliver_output(base,runid,status,dto,dry_run=email_dry_run,expected_sha=output_sha))['delivery']; atomic(out/'delivery.json',delivery)
 if status=='approved':
  atomic(runtime/'last-good.json',final); (runtime/'last-good.md').write_text(markdown(final))
 fd.close()
 return {'status':status,'exit_code':0 if status=='approved' else 2,'run_dir':str(out)}
