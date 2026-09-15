from retail_trends_agent import llm_agents as l
def test_ultra_rejected(tmp_path,monkeypatch):
 monkeypatch.setattr(l,'dotenv',lambda p:{'OPENAI_API_KEY':'x','LLM_RESEARCH_EFFORT':'ultra'})
 assert l.doctor(tmp_path)['errors']
def test_exact_models_tools_and_mocked_call(tmp_path,monkeypatch):
 monkeypatch.setattr(l,'config',lambda b:{'key':'x','research_effort':'max','validator_effort':'high','errors':[]})
 seen=[]
 class R:
  status_code=200
  def json(self): return {'id':'r','model':'gpt-5.6-sol','usage':{},'output':[{'type':'web_search_call'},{'content':[{'type':'output_text','text':'{"claims":[],"limitations":[]}'}]}]}
 def post(*a,**k): seen.append(k['json']); return R()
 assert l.research(tmp_path,{},post)['status']=='ok'; assert seen[0]['model']=='gpt-5.6-sol' and seen[0]['reasoning']['effort']=='max' and seen[0]['tools']==[{'type':'web_search'}]
def test_malformed_fails(tmp_path,monkeypatch):
 monkeypatch.setattr(l,'config',lambda b:{'key':'x','research_effort':'max','validator_effort':'high','errors':[]})
 class R:
  status_code=200
  def json(self): return {'output':[]}
 assert l.research(tmp_path,{},lambda *a,**k:R())['status']=='failed'
