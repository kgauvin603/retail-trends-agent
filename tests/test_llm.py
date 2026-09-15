from retail_trends_agent import llm_agents as l
def test_ultra_rejected(tmp_path,monkeypatch):
 monkeypatch.setattr(l,'dotenv',lambda p:{'OPENAI_API_KEY':'x','LLM_RESEARCH_EFFORT':'ultra'})
 assert l.doctor(tmp_path)['errors']
def test_exact_models_tools_and_mocked_call(tmp_path,monkeypatch):
 monkeypatch.setattr(l,'config',lambda b:{'key':'x','research_effort':'max','validator_effort':'high','errors':[]})
 seen=[]
 class R:
  status_code=200
  def json(self): return {'id':'r','model':'gpt-5.6-sol','usage':{},'output':[{'type':'web_search_call'},{'content':[{'type':'output_text','annotations':[{'url':'https://example.com'}],'text':'{"claims":[{"id":"a","text":"x","evidence_type":"search_interest","period":"7","status":"unavailable","evidence_urls":[],"source_dates":[],"limitations":[]},{"id":"b","text":"x","evidence_type":"search_interest","period":"30","status":"unavailable","evidence_urls":[],"source_dates":[],"limitations":[]},{"id":"c","text":"x","evidence_type":"search_interest","period":"365","status":"unavailable","evidence_urls":[],"source_dates":[],"limitations":[]}],"seasonality":{"status":"unavailable","text":"x","evidence_urls":[],"limitations":[]},"limitations":[]}'}]}]}
 def post(*a,**k): seen.append(k['json']); return R()
 assert l.research(tmp_path,{},post)['status']=='ok'; assert seen[0]['model']=='gpt-5.6-sol' and seen[0]['reasoning']['effort']=='max' and seen[0]['tools']==[{'type':'web_search'}]
def test_malformed_fails(tmp_path,monkeypatch):
 monkeypatch.setattr(l,'config',lambda b:{'key':'x','research_effort':'max','validator_effort':'high','errors':[]})
 class R:
  status_code=200
  def json(self): return {'output':[]}
 assert l.research(tmp_path,{},lambda *a,**k:R())['status']=='failed'
def test_fabricated_url_rejected():
 x={'claims':[{'id':'a','text':'x','evidence_type':'x','period':str(p),'status':'unavailable','evidence_urls':['https://fake'], 'source_dates':[],'limitations':[]} for p in (7,30,365)],'seasonality':{'status':'unavailable','text':'x','evidence_urls':[],'limitations':[]},'limitations':[]}
 assert not l.strict_research(x,set())
