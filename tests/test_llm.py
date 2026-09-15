import json
from retail_trends_agent import llm_agents as l

def payload(urls=(), bad=False):
 claims=[{'id':f'p{p}','text':'No comparable evidence; search interest is not sales.','evidence_type':'unavailable','period':str(p),'status':'unavailable','evidence_urls':list(urls),'source_dates':[],'limitations':['none']} for p in (7,30,365)]
 if bad: claims.pop()
 return {'claims':claims,'seasonality':{'status':'unavailable','text':'two annual cycles unavailable','evidence_urls':list(urls),'limitations':['history absent']},'limitations':['watchlist scope']}
def response(result, urls=('https://tool.example/a',), model='gpt-5.6-sol'):
 return {'id':'resp_safe','model':model,'status':'completed','usage':{'total_tokens':12},'output':[{'type':'web_search_call','status':'completed','action':{'sources':[{'url':u} for u in urls]}},{'type':'message','content':[{'type':'output_text','text':json.dumps(result),'annotations':[]}]}]}
class R:
 status_code=200
 def __init__(self,x): self.x=x
 def json(self): return self.x
def configured(monkeypatch): monkeypatch.setattr(l,'config',lambda b:{'key':'x','research_effort':'max','validator_effort':'high','errors':[]})
def test_ultra_rejected(tmp_path,monkeypatch):
 monkeypatch.setattr(l,'dotenv',lambda p:{'OPENAI_API_KEY':'x','LLM_RESEARCH_EFFORT':'ultra'})
 assert l.doctor(tmp_path)['errors']
def test_strict_payload_and_action_sources(tmp_path,monkeypatch):
 configured(monkeypatch); seen=[]
 def post(*a,**k): seen.append(k); return R(response(payload()))
 out=l.research(tmp_path,{},post)
 assert out['status']=='ok' and out['response_metadata']['source_urls']==['https://tool.example/a']
 p=seen[0]['json']; assert p['model']=='gpt-5.6-sol' and p['reasoning']['effort']=='max' and p['include']==['web_search_call.action.sources'] and p['tool_choice']=='required'
 assert p['text']['format']['type']=='json_schema' and p['text']['format']['strict'] is True and seen[0]['timeout']==300
def test_hidden_schema_mismatch_retains_safe_result_and_metadata(tmp_path,monkeypatch):
 configured(monkeypatch); out=l.research(tmp_path,{},lambda *a,**k:R(response(payload(bad=True))))
 assert out['status']=='failed' and out['error']=='schema_validation_failed'
 assert 'claims:require_exactly_one_each_of_7_30_365' in out['validation_errors']
 assert out['response_metadata']['response_id']=='resp_safe' and out['result']['claims'] and out['model_output_text']
def test_configured_candidates_reach_prompt_and_absence_claim_is_rejected(tmp_path,monkeypatch):
 configured(monkeypatch); seen=[]
 evidence={'as_of':'2026-09-15','configured_candidates':[{'candidate_id':'wireless earbuds'},{'candidate_id':'air fryer'},{'candidate_id':'protein powder'}],'observed_history_coverage':[{'candidate_id':'wireless earbuds','history_available':False}]}
 bad=payload(); bad['claims'][0]['text']='No candidate names were supplied.'
 def post(*a,**k): seen.append(k['json']); return R(response(bad))
 out=l.research(tmp_path,evidence,post)
 assert out['status']=='failed' and 'claims[0]:candidate_absence_contradicts_handoff' in out['validation_errors']
 prompt=seen[0]['input']; assert all(x in prompt for x in ('wireless earbuds','air fryer','protein powder')) and 'history_available' in prompt
def test_unreturned_url_rejected_with_field_error():
 x=payload(('https://fake',)); assert 'claims[0].evidence_urls:not_returned_by_web_search' in l.strict_research_errors(x,set())
def test_incomplete_response_rejected_preserving_metadata(tmp_path,monkeypatch):
 configured(monkeypatch); x=response(payload()); x['status']='incomplete'; x['incomplete_details']={'reason':'max_output_tokens'}
 out=l.research(tmp_path,{},lambda *a,**k:R(x)); assert out['error']=='response_not_completed' and out['response_metadata']['response_id']=='resp_safe'
def test_malformed_fails(tmp_path,monkeypatch):
 configured(monkeypatch); assert l.research(tmp_path,{},lambda *a,**k:R({'output':[]}))['status']=='failed'
