"""Bounded OpenAI Responses web-research and independent validation; no fallback models."""
import hashlib, json, os, requests
from pathlib import Path
from .email_delivery import dotenv
BASE='https://api.openai.com/v1/responses'
RESEARCH_MODEL='gpt-5.6-sol'; VALIDATOR_MODEL='gpt-6-astra'
def config(base):
 base=Path(base).resolve(); d=dotenv(base/'.env')
 if base==Path('/home/opc/Projects/retail-trends-agent'): d={**dotenv('/home/opc/Projects/.env'),**d}
 effort=d.get('LLM_RESEARCH_EFFORT',''); errors=[]
 if effort=='ultra': errors.append('ultra is unsupported for gpt-5.6-sol; choose none/low/medium/high/xhigh/max')
 if effort and effort not in ('none','low','medium','high','xhigh','max'): errors.append('unsupported researcher effort')
 return {'key':d.get('OPENAI_API_KEY',''),'research_effort':effort,'validator_effort':d.get('LLM_VALIDATOR_EFFORT','high'),'errors':errors}
def doctor(base):
 c=config(base); return {'configured':bool(c['key']) and not c['errors'] and bool(c['research_effort']),'research_model':RESEARCH_MODEL,'research_effort':c['research_effort'],'validator_model':VALIDATOR_MODEL,'validator_effort':c['validator_effort'],'errors':c['errors'],'key_present':bool(c['key'])}
def _call(key,payload,transport=requests.post):
 try:
  r=transport(BASE,headers={'Authorization':'Bearer '+key,'Content-Type':'application/json'},json=payload,timeout=45)
  if r.status_code!=200:return {'ok':False,'error':'http_'+str(r.status_code)}
  x=r.json(); output=x.get('output',[]); text=''.join(y.get('text','') for o in output for y in o.get('content',[]) if y.get('type')=='output_text'); web=any(o.get('type')=='web_search_call' for o in output); urls={a.get('url') for o in output for y in o.get('content',[]) for a in y.get('annotations',[]) if isinstance(a,dict) and a.get('url')}
  if not text or not web:return {'ok':False,'error':'missing_output_or_web_search'}
  result=json.loads(text)
  return {'ok':True,'response_id':x.get('id'),'model':x.get('model'),'usage':x.get('usage',{}),'source_urls':sorted(urls),'result':result}
 except (requests.RequestException,json.JSONDecodeError): return {'ok':False,'error':'transport_or_malformed'}
def research(base, evidence, transport=requests.post):
 c=config(base)
 if not c['key'] or c['errors'] or not c['research_effort']: return {'status':'unconfigured','doctor':doctor(base)}
 prompt='Research tracked US retail candidates only. Return JSON claims with product, period (7/30/365), pass/warn/fail, metric, evidence_urls, source_dates and limitations; also seasonality and limitations. Cite public sources; distinguish search interest/rank/sales/macro and never claim global fastest sellers. Evidence digest: '+hashlib.sha256(json.dumps(evidence,sort_keys=True).encode()).hexdigest()
 p={'model':RESEARCH_MODEL,'reasoning':{'effort':c['research_effort']},'tools':[{'type':'web_search'}],'tool_choice':'auto','max_output_tokens':3000,'input':prompt}
 out=_call(c['key'],p,transport)
 if out.get('ok') and not strict_research(out['result'],set(out['source_urls'])): out={'ok':False,'error':'research_schema_or_citations'}
 return {'status':'ok' if out['ok'] else 'failed','stage':'research','payload_digest':hashlib.sha256(json.dumps(evidence,sort_keys=True).encode()).hexdigest(),**out}
def validate(base, safe_report, transport=requests.post):
 c=config(base)
 if not c['key'] or c['errors']: return {'status':'unconfigured','doctor':doctor(base)}
 digest=hashlib.sha256(json.dumps(safe_report,sort_keys=True).encode()).hexdigest()
 prompt='Independently web-verify this full safe report '+json.dumps(safe_report,sort_keys=True)+'. Return JSON approved boolean, matching report_digest, per-claim period/pass-warn-fail/reasons/evidence_urls, and accuracy/completeness/quality statuses/reasons. Fresh citations and web search required; deterministic failures cannot be overridden.'
 p={'model':VALIDATOR_MODEL,'reasoning':{'effort':'high'},'tools':[{'type':'web_search'}],'tool_choice':'auto','max_output_tokens':3000,'input':prompt}
 out=_call(c['key'],p,transport)
 if out.get('ok') and not strict_validator(out['result'],digest): out={'ok':False,'error':'validator_schema_or_digest'}
 return {'status':'ok' if out['ok'] else 'failed','stage':'validator','report_digest':digest,**out}
def strict_research(x,urls):
 if set(x)!={'claims','seasonality','limitations'} or not isinstance(x['claims'],list) or not isinstance(x['limitations'],list): return False
 periods={str(c.get('period')) for c in x['claims']}; ids=[c.get('id') for c in x['claims']]
 if periods!={'7','30','365'} or len(ids)!=len(set(ids)) or not all(ids): return False
 allowed={'id','text','evidence_type','period','status','evidence_urls','source_dates','limitations'}
 for c in x['claims']:
  if set(c)!=allowed or c['status'] not in ('pass','warn','fail','unavailable') or not isinstance(c['evidence_urls'],list) or not set(c['evidence_urls'])<=urls: return False
 return isinstance(x['seasonality'],dict) and set(x['seasonality'])=={'status','text','evidence_urls','limitations'} and x['seasonality']['status'] in ('pass','warn','fail','unavailable') and set(x['seasonality']['evidence_urls'])<=urls
def strict_validator(x,digest):
 if set(x)!={'approved','report_digest','claims','accuracy','completeness','quality'} or x['report_digest']!=digest or not isinstance(x['approved'],bool): return False
 for d in ('accuracy','completeness','quality'):
  if set(x[d])!={'status','reasons'} or x[d]['status'] not in ('pass','warn','fail') or not isinstance(x[d]['reasons'],list): return False
 ids=[c.get('id') for c in x['claims']]
 return len(ids)==len(set(ids)) and all(set(c)=={'id','accuracy','completeness','quality','reasons','evidence_urls'} and all(c[k] in ('pass','warn','fail') for k in ('accuracy','completeness','quality')) for c in x['claims'])
