"""Six narrow callable tools used by the weekly orchestrator.

The registry is deliberately not a general agent runtime: only collectors may touch
providers, only research/validation may call their respective model adapters, and
only send_report may call the mail transport.
"""
import hashlib, json
from dataclasses import dataclass
from pathlib import Path
from .core import research, windows
from .providers import collect_census, collect_google_historical, collect_google_rss, collect_amazon_movers
from .discovery import load_discovery, discover_names
from .marketplace import collect_best_sellers
from .context_sources import load_context
from .llm_agents import research as llm_research, validate as llm_validate, doctor as llm_doctor, strict_research
CHECKPOINT_SCHEMA_VERSION=2

@dataclass(frozen=True)
class ToolSpec:
 name:str; permissions:tuple; roles:tuple; input_keys:tuple; output_keys:tuple; handler:object
class Registry:
 def __init__(self): self._tools={}
 def register(self,spec): self._tools[spec.name]=spec
 def call(self,name,actor,**kwargs):
  spec=self._tools[name]
  if actor not in spec.roles: raise PermissionError(name+': actor not permitted')
  extra=set(kwargs)-set(spec.input_keys)
  if extra: raise ValueError(name+': unexpected input '+','.join(sorted(extra)))
  out=spec.handler(**kwargs)
  if not isinstance(out,dict) or not set(out)<=set(spec.output_keys): raise ValueError(name+': output contract violation')
  return out
 def manifest(self): return {k:{'permissions':v.permissions,'roles':v.roles,'input_keys':v.input_keys,'output_keys':v.output_keys} for k,v in self._tools.items()}
def sha(value): return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def _safe_status(source):
 return {k:{a:v.get(a) for a in ('status','reason','url','geography','required_access') if a in v} for k,v in source.items() if isinstance(v,dict)}
def collect_data(base,con,cfg,replay=False):
 if replay:return {'source_status':{'replay':{'status':'replay_no_network'}}}
 raw=Path(base)/'data'/'live'
 return {'source_status':{'census':collect_census(raw,con),'google_trends_historical':collect_google_historical(raw,con,cfg.get('products',[]),cfg.get('geography','US')),'google_trending_rss':collect_google_rss(raw),'google_shopping_discovery':load_discovery(base),'amazon_movers':collect_amazon_movers(raw),'amazon_bestsellers':collect_best_sellers(raw),**load_context(base),'tiktok':{'status':'unconfigured','url':'https://ads.tiktok.com/creative/creativeCenter/trends','reason':'No supported product-ranking adapter is configured; social trend previews need a fresh browser review.'},**{p:{'status':'unconfigured','reason':'No live licensed adapter is configured. A provider-authorized product export or API contract is required.'} for p in ('circana','niq','similarweb')}}}
def calculate_trends(con,as_of,top_n): return {'calculation':research(con,as_of,top_n)}
def candidate_inputs(calculation,cfg,source_status):
 out=[]
 names=discover_names(calculation,source_status,cfg.get('top_n',10)) if cfg.get('discovery_mode')=='source_ranked' else cfg.get('products',[])
 for name in names:
  found=[c for c in calculation.get('candidates',[]) if c.get('product')==name]
  out.append({'as_of':calculation['as_of'],'geography':cfg.get('geography','US'),'comparison_windows':{str(n):{'current':[str(a),str(b)],'prior':[str(c),str(d)]} for n,(a,b,c,d) in windows(calculation['as_of']).items()},'configured_candidates':[{'candidate_id':name,'display_name':name,'identity_type':'configured_search_query_not_sku'}],'observed_history_coverage':[{'candidate_id':name,'history_available':bool(found),'observed_sources':sorted({x.get('source') for x in found if x.get('source')}),'period_statuses':[x.get('periods',{}) for x in found]}],'provider_status':_safe_status(source_status)})
 for handoff in out:
  name=handoff['configured_candidates'][0]['candidate_id']
  handoff['discovery_evidence']=[{k:group[k] for k in ('period','url','retrieved_at','metric','scope')} | {'row':row} for group in source_status.get('google_shopping_discovery',{}).get('groups',[]) for row in group['rows'] if row['product']==name]
 return out
def research_candidate(base,handoff,checkpoint_dir):
 """One candidate only; only schema-valid completed results are checkpointed."""
 candidate=handoff['configured_candidates'][0]['candidate_id']; d=llm_doctor(base); fingerprint=sha({'checkpoint_schema':CHECKPOINT_SCHEMA_VERSION,'candidate':candidate,'as_of':handoff['as_of'],'handoff':handoff,'model':d['research_model'],'effort':d['research_effort'],'max_output_tokens':d['research_max_output_tokens']}); p=Path(checkpoint_dir)/(fingerprint+'.json')
 if p.exists():
  cached=json.loads(p.read_text()); result=cached.get('result',{})
  urls=set(result.get('response_metadata',{}).get('source_urls',[])); names=[candidate]
  if cached.get('checkpoint_schema')==CHECKPOINT_SCHEMA_VERSION and cached.get('fingerprint')==fingerprint and result.get('status')=='ok' and strict_research(result.get('result',{}),urls,names): return {'candidate_id':candidate,'checkpoint':'hit','result':result}
 result=llm_research(base,handoff)
 if result.get('status')=='ok':
  p.parent.mkdir(parents=True,exist_ok=True); p.write_text(json.dumps({'checkpoint_schema':CHECKPOINT_SCHEMA_VERSION,'fingerprint':fingerprint,'result':result},indent=2)+'\n')
 return {'candidate_id':candidate,'checkpoint':'miss','result':result}
def build_report(calculation,source_status,candidate_research,run_id):
 report={**calculation,'run_id':run_id,'source_status':source_status,'candidate_research':candidate_research}
 claims=[]; seasons=[]
 for item in candidate_research:
  result=item.get('result',{}).get('result',{})
  for claim in result.get('claims',[]): claims.append({**claim,'candidate_id':item.get('candidate_id','candidate'),'id':item.get('candidate_id','candidate')+'-'+claim.get('id','claim')})
  if result.get('seasonality'):
   season=result['seasonality']; seasons.append({'candidate_id':item.get('candidate_id'),'status':season.get('status'),'text':season.get('text',''),'evidence_urls':season.get('evidence_urls',[]),'limitations':season.get('limitations',[])})
 report['llm_research']={'status':'ok' if candidate_research and all(x.get('result',{}).get('status')=='ok' for x in candidate_research) else 'failed','result':{'claims':claims,'seasonality':{'status':'unavailable','text':'See per-candidate seasonality findings below.','evidence_urls':[],'limitations':[]}}}; report['candidate_seasonality']=seasons
 report['macro_context']={'census':{'status':source_status.get('census',{}).get('status'),'latest_period':source_status.get('census',{}).get('latest_period'),'samples':source_status.get('census',{}).get('sample_cells',[]),'source_url':source_status.get('census',{}).get('url'),'label':'US monthly category macro context; not product ranking evidence'}}
 from .claim_manifest import manifest
 report['evidence_claims']=manifest(report)
 return {'report':report}
def validate_report(base,report,deterministic,allow_llm=True):
 llm={'status':'skipped','reason':'deterministic_failed'}
 # Astra is an independent review of the exact recipient-facing report.  It may
 # explain a deterministic rejection, but its approval can never override one.
 if allow_llm: llm=llm_validate(base,report)
 return {'deterministic':deterministic,'llm_validation':llm}
def build_email_output(markdown,approved,dimensions,claim_reasons):
 """Strict generated-output DTO. No agent state, raw evidence, or transport metadata."""
 dto={'report_markdown':markdown,'validation':{'approved':bool(approved),'accuracy':dimensions.get('accuracy',{}),'completeness':dimensions.get('completeness',{}),'quality':dimensions.get('quality',{}),'claim_reasons':claim_reasons}}
 validate_email_output(dto); return dto
def delivery_summary(deterministic,llm_validation,released):
 """Clean, conservative union of deterministic and independent Astra verdicts."""
 base=deterministic.get('dimensions',{}) if isinstance(deterministic,dict) else {}
 model=(llm_validation or {}).get('result',{}) if isinstance(llm_validation,dict) else {}
 model_ok=isinstance(model,dict) and (llm_validation or {}).get('status')=='ok'
 rank={'pass':0,'warn':1,'fail':2}; dimensions={}
 for name in ('accuracy','completeness','quality'):
  local=base.get(name,{'status':'fail','reasons':['deterministic validator contract unavailable']})
  remote=model.get(name,{'status':'fail','reasons':['independent Astra review unavailable']}) if model_ok else {'status':'fail','reasons':['independent Astra review unavailable']}
  status=max((local.get('status','fail'),remote.get('status','fail')),key=lambda x:rank.get(x,2))
  remote_text=' '.join(remote.get('reasons',[])).lower(); report=deterministic.get('report',{}) if isinstance(deterministic,dict) else {}; macro=report.get('macro_context',{}).get('census',{}); period=macro.get('latest_period'); candidates=report.get('candidates',[])
  missing=not candidates or all(not c.get('periods') or any(x.get('status')!='ok' for x in c.get('periods',{}).values()) for c in candidates)
  if name=='accuracy':
   reasons=[f"{period} Census macro figures were independently corroborated; candidate source and date provenance remains incomplete." if period and ('corroborat' in remote_text or 'census' in remote_text and 'support' in remote_text) else 'Independent accuracy review is not sufficient to corroborate all reported evidence; source and date provenance is shown in the briefing.']
  elif name=='completeness': reasons=['Comparable candidate history is missing for one or more requested periods; no ranking is approved.' if missing else 'Comparable candidate coverage was reviewed for the periods shown in the briefing.']
  else: reasons=['The briefing distinguishes search interest, rank movement, and macro context; source/date provenance needs improvement.' if status!='pass' else 'The briefing uses metric-appropriate labels and citations.']
  if not model_ok: reasons=['Independent Astra review unavailable.']
  dimensions[name]={'status':status,'reasons':reasons}
 claims=[]
 for x in deterministic.get('report',{}).get('validation',{}).get('checks',[]) if isinstance(deterministic,dict) else []: claims.append({'id':x.get('claim','deterministic'),'reasons':list(x.get('reasons',[]))})
 for x in model.get('claims',[]) if model_ok and isinstance(model.get('claims',[]),list) else []: claims.append({'id':x.get('id','astra_claim'),'reasons':['Independent Astra: '+r for r in x.get('reasons',[])]})
 return dimensions,claims
def email_output_sha(dto):
 validate_email_output(dto); return sha(dto)
def validate_email_output(dto):
 if set(dto)!={'report_markdown','validation'} or not isinstance(dto['report_markdown'],str): raise ValueError('email output keys')
 v=dto['validation']
 if set(v)!={'approved','accuracy','completeness','quality','claim_reasons'} or not isinstance(v['approved'],bool): raise ValueError('email validation keys')
 for d in ('accuracy','completeness','quality'):
  x=v[d]
  if not isinstance(x,dict) or set(x)!={'status','reasons'} or x['status'] not in ('pass','warn','fail') or not isinstance(x['reasons'],list) or not all(isinstance(y,str) for y in x['reasons']): raise ValueError('email dimension')
 if not isinstance(v['claim_reasons'],list) or not all(isinstance(x,dict) and set(x)=={'id','reasons'} and isinstance(x['id'],str) and isinstance(x['reasons'],list) and all(isinstance(y,str) for y in x['reasons']) for x in v['claim_reasons']): raise ValueError('email claim reasons')
 return True
def registry():
 r=Registry()
 r.register(ToolSpec('collect_data',('provider_network','sqlite_evidence_write'),('orchestrator',),('base','con','cfg','replay'),('source_status',),collect_data))
 r.register(ToolSpec('research_candidate',('responses_web_search','checkpoint_write'),('orchestrator',),('base','handoff','checkpoint_dir'),('candidate_id','checkpoint','result'),research_candidate))
 r.register(ToolSpec('calculate_trends',('sqlite_read',),('orchestrator',),('con','as_of','top_n'),('calculation',),calculate_trends))
 r.register(ToolSpec('build_report',(),('orchestrator',),('calculation','source_status','candidate_research','run_id'),('report',),build_report))
 r.register(ToolSpec('validate_report',('responses_web_search','deterministic_validation'),('orchestrator',),('base','report','deterministic','allow_llm'),('deterministic','llm_validation'),validate_report))
 # send_report is orchestrator-owned because it alone receives a mail transport envelope.
 r.register(ToolSpec('send_report',('smtp_transport',),('orchestrator',),('sender',),('delivery',),lambda sender:{'delivery':sender()}))
 return r
