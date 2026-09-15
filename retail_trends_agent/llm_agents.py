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
  x=r.json(); text=''.join(y.get('text','') for o in x.get('output',[]) for y in o.get('content',[]) if y.get('type')=='output_text')
  if not text:return {'ok':False,'error':'missing_output_text'}
  result=json.loads(text)
  return {'ok':True,'response_id':x.get('id'),'model':x.get('model'),'usage':x.get('usage',{}),'result':result}
 except (requests.RequestException,json.JSONDecodeError): return {'ok':False,'error':'transport_or_malformed'}
def research(base, evidence, transport=requests.post):
 c=config(base)
 if not c['key'] or c['errors'] or not c['research_effort']: return {'status':'unconfigured','doctor':doctor(base)}
 prompt='Research tracked US retail candidates only. Complete 7/30/365-day comparisons and 2-year seasonal evidence only when cited public sources support them. Distinguish search interest, rank movement, sales, and macro context. Never claim global fastest sellers. Return strict JSON {claims:[{product,period,status,metric,evidence_urls,limitations}],limitations:[string]}. Evidence digest: '+hashlib.sha256(json.dumps(evidence,sort_keys=True).encode()).hexdigest()
 p={'model':RESEARCH_MODEL,'reasoning':{'effort':c['research_effort']},'tools':[{'type':'web_search'}],'tool_choice':'auto','max_output_tokens':3000,'input':prompt}
 out=_call(c['key'],p,transport); return {'status':'ok' if out['ok'] else 'failed','stage':'research','payload_digest':hashlib.sha256(json.dumps(evidence,sort_keys=True).encode()).hexdigest(),**out}
def validate(base, report_digest, transport=requests.post):
 c=config(base)
 if not c['key'] or c['errors']: return {'status':'unconfigured','doctor':doctor(base)}
 prompt='Independently web-verify this retail report digest '+report_digest+'. Return strict JSON {claims:[{id,status,reasons,evidence_urls}],accuracy:{status,reasons},completeness:{status,reasons},quality:{status,reasons}}. Fresh citations required; deterministic failures cannot be overridden.'
 p={'model':VALIDATOR_MODEL,'reasoning':{'effort':'high'},'tools':[{'type':'web_search'}],'tool_choice':'auto','max_output_tokens':3000,'input':prompt}
 out=_call(c['key'],p,transport); return {'status':'ok' if out['ok'] else 'failed','stage':'validator','report_digest':report_digest,**out}
