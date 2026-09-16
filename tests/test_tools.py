import json
from email import policy
from email.parser import BytesParser
from retail_trends_agent import tools
from retail_trends_agent import email_delivery as mail

def valid_result():
 return {'status':'ok','result':{'claims':[{'id':str(p),'text':'history unavailable','evidence_type':'unavailable','period':str(p),'status':'unavailable','evidence_urls':[],'source_dates':[],'limitations':['missing history']} for p in (7,30,365)],'seasonality':{'status':'unavailable','text':'missing two annual cycles','evidence_urls':[],'limitations':['missing history']},'limitations':['watchlist']}}
def handoff(name): return {'as_of':'2026-09-15','configured_candidates':[{'candidate_id':name}],'comparison_windows':{},'observed_history_coverage':[],'provider_status':{}}
def test_six_tools_and_candidate_checkpoint_isolation(tmp_path,monkeypatch):
 names=set(tools.registry().manifest()); assert names=={'collect_data','research_candidate','calculate_trends','build_report','validate_report','send_report'}
 calls=[]; monkeypatch.setattr(tools,'llm_research',lambda base,h: calls.append(h['configured_candidates'][0]['candidate_id']) or valid_result())
 a=tools.research_candidate(tmp_path,handoff('a'),tmp_path/'checkpoints'); b=tools.research_candidate(tmp_path,handoff('b'),tmp_path/'checkpoints'); again=tools.research_candidate(tmp_path,handoff('a'),tmp_path/'checkpoints')
 assert calls==['a','b'] and a['checkpoint']=='miss' and b['checkpoint']=='miss' and again['checkpoint']=='hit'
 try: tools.registry().call('send_report',actor='researcher',sender=lambda:{'status':'sent'}); assert False
 except PermissionError: pass
def test_checkpoint_revalidates_structure_and_retries_only_failed_candidate(tmp_path,monkeypatch):
 calls=[]; settings={'research_model':'gpt-5.6-sol','research_effort':'max','research_max_output_tokens':32000}; monkeypatch.setattr(tools,'llm_doctor',lambda b:settings)
 def call(base,h):
  name=h['configured_candidates'][0]['candidate_id']; calls.append(name)
  return {'status':'failed'} if name=='bad' and calls.count('bad')==1 else valid_result()
 monkeypatch.setattr(tools,'llm_research',call)
 for n in ('good1','good2','bad'): tools.research_candidate(tmp_path,handoff(n),tmp_path/'cp')
 for n in ('good1','good2','bad'): tools.research_candidate(tmp_path,handoff(n),tmp_path/'cp')
 assert calls==['good1','good2','bad','bad']
 for p in (tmp_path/'cp').glob('*.json'):
  x=json.loads(p.read_text()); x['result']['result']['claims'].pop(); p.write_text(json.dumps(x))
 tools.research_candidate(tmp_path,handoff('good1'),tmp_path/'cp'); assert calls.count('good1')==2
 settings['research_max_output_tokens']=16000; tools.research_candidate(tmp_path,handoff('good2'),tmp_path/'cp'); assert calls.count('good2')==2
def test_email_output_is_exact_allowlist_and_mime_excludes_internal(tmp_path,monkeypatch):
 dto=tools.build_email_output('# Report\nAs of: 2026-09-15\nCitation: https://example.test\nLimit: missing history',False,{'accuracy':{'status':'pass','reasons':[]},'completeness':{'status':'fail','reasons':['missing history']},'quality':{'status':'pass','reasons':[]}},[{'id':'x','reasons':['missing history']}])
 assert set(dto)=={'report_markdown','validation'} and 'https://example.test' in dto['report_markdown']
 monkeypatch.setattr(mail,'config',lambda b:({'SMTP_HOST':'h','SMTP_PORT':'587','SMTP_SENDER':'s@test','SMTP_USERNAME':'u','SMTP_PASSWORD':'p','DELIVERY_ENABLED':'1','SMTP_TLS_MODE':'starttls'},[]))
 out=mail.live_test_output(tmp_path,'safe','2026-09-15',dto,True); msg=BytesParser(policy=policy.default).parsebytes((tmp_path/'runtime/runs/safe/live-test.eml').read_bytes()); blob='\n'.join(p.get_content() for p in msg.walk() if p.get_content_type() in ('text/plain','text/html')); pdf=next(p.get_payload(decode=True) for p in msg.walk() if p.get_content_type()=='application/pdf'); html_part=next(p for p in msg.walk() if p.get_content_type()=='text/html')
 assert out['status']=='dry_run' and pdf.startswith(b'%PDF') and html_part.get_content_charset()=='utf-8' and '<meta charset="utf-8">' in html_part.get_content() and all(x not in blob for x in ('TOP_SECRET','/internal/path','response_id','prompt','usage'))
 bad=json.loads(json.dumps(dto)); bad['validation']['nested']={'TOP_SECRET':'x'}
 try: tools.validate_email_output(bad); assert False
 except ValueError: pass
def test_output_budget_default_is_32000(tmp_path,monkeypatch):
 from retail_trends_agent import llm_agents
 monkeypatch.setattr(llm_agents,'dotenv',lambda p:{'OPENAI_API_KEY':'x','LLM_RESEARCH_EFFORT':'max'})
 d=llm_agents.doctor(tmp_path); assert d['research_max_output_tokens']==32000 and d['validator_max_output_tokens']==32000
def test_three_candidate_pipeline_builds_clean_handoff_and_mime(tmp_path,monkeypatch):
 cfg={'products':['wireless earbuds','air fryer','protein powder'],'geography':'US','top_n':3}; calc={'as_of':'2026-09-15','candidates':[],'rankings':{},'limitations':['missing history']}; source={'google':{'status':'unconfigured','raw_file':'/internal/path','prompt':'TOP_SECRET'}}
 hands=tools.candidate_inputs(calc,cfg,source); assert [h['configured_candidates'][0]['candidate_id'] for h in hands]==cfg['products'] and all('/internal' not in json.dumps(h) and 'TOP_SECRET' not in json.dumps(h) for h in hands)
 monkeypatch.setattr(tools,'llm_research',lambda *a,**k:valid_result())
 results=[tools.research_candidate(tmp_path,h,tmp_path/'c') for h in hands]; report=tools.build_report(calc,source,results,'run')['report']
 det={'ok':False,'dimensions':{'accuracy':{'status':'pass','reasons':[]},'completeness':{'status':'fail','reasons':['missing history']},'quality':{'status':'pass','reasons':[]}}}; checked=tools.validate_report(tmp_path,report,det,False); assert checked['llm_validation']['reason']=='deterministic_failed'
 dto=tools.build_email_output('# Report\nCitation: https://example.test\nLimit: missing history',False,det['dimensions'],[]); monkeypatch.setattr(mail,'config',lambda b:({'SMTP_HOST':'h','SMTP_PORT':'587','SMTP_SENDER':'s@test','SMTP_USERNAME':'u','SMTP_PASSWORD':'p','DELIVERY_ENABLED':'1','SMTP_TLS_MODE':'starttls'},[])); sent=[]; monkeypatch.setattr(mail,'_smtp_send',lambda *a:sent.append(1) or {})
 assert mail.deliver_output(tmp_path,'x','approved',dto,False,tools.email_output_sha(dto))['status']=='suppressed' and not sent
 approved=json.loads(json.dumps(dto)); approved['validation']['approved']=True; assert mail.deliver_output(tmp_path,'y','approved',approved,False,'wrong')['reason']=='approved_output_tampered' and not sent
def test_clean_seasonality_renderer_preserves_findings_without_json_dump():
 calc={'as_of':'2026-09-15','candidates':[],'rankings':{},'limitations':['x']}; result=valid_result(); result['result']['seasonality']={'status':'pass','text':'December uplift repeats','evidence_urls':['https://season.example'],'limitations':[]}
 report=tools.build_report(calc,{},[{'candidate_id':'air fryer','result':result}],'r')['report']
 from retail_trends_agent.cli import markdown
 text=markdown(report); assert 'December uplift repeats' in text and 'https://season.example' in text and 'Candidate seasonality results:' not in text and '"candidate_id"' not in text
def test_validator_receives_exact_delivered_markdown_and_registry_roles(tmp_path,monkeypatch):
 captured=[]
 monkeypatch.setattr(tools,'llm_validate',lambda base,payload: captured.append(payload) or {'status':'ok','report_digest':'x','result':{}})
 report={'report_markdown':'# Delivered\nCitation: https://example.test','report':{'internal':'private'}}; det={'ok':True}
 out=tools.registry().call('validate_report',actor='orchestrator',base=tmp_path,report=report,deterministic=det,allow_llm=True)
 assert out['llm_validation']['status']=='ok' and captured==[report]
 try: tools.registry().call('collect_data',actor='researcher',base=tmp_path,con=None,cfg={},replay=True); assert False
 except PermissionError: pass
def test_astra_still_reviews_truthful_incomplete_report(tmp_path,monkeypatch):
 captured=[]
 monkeypatch.setattr(tools,'llm_validate',lambda base,payload: captured.append(payload) or {'status':'ok','report_digest':'d','result':{'approved':False}})
 payload={'report_markdown':'# Preliminary\nAs of: 2026-09-15','report':{'claims':[]}}
 out=tools.validate_report(tmp_path,payload,{'ok':False},True)
 assert out['llm_validation']['status']=='ok' and captured==[payload]
def test_recipient_rendering_preserves_safe_links_tables_and_block_order(tmp_path):
 from retail_trends_agent.rendering import email_html, render_pdf
 dto=tools.build_email_output('# Briefing\nAs of: 2026-09-15\n\n## Coverage\n- **Seven days**: unavailable; https://example.test/source\n\nA paragraph after the list.\n\n| Period | Status |\n| --- | --- |\n| 7d | unavailable |\n\n### Seasonal context\n- *No recurring pattern*',False,{'accuracy':{'status':'pass','reasons':[]},'completeness':{'status':'fail','reasons':['missing history']},'quality':{'status':'pass','reasons':[]}},[])
 html=email_html(dto)
 assert '<a href="https://example.test/source"' in html and '<ul ' in html and '<table ' in html and html.index('A paragraph after') < html.index('Seasonal context')
 pdf=render_pdf(dto,tmp_path/'brief.pdf'); assert pdf.read_bytes().startswith(b'%PDF')
def test_markdown_link_label_is_clickable():
 from retail_trends_agent.rendering import email_html
 dto=tools.build_email_output('# R\n[Official source](https://example.test/census)',False,{'accuracy':{'status':'pass','reasons':[]},'completeness':{'status':'fail','reasons':['history']},'quality':{'status':'pass','reasons':[]}},[])
 assert '>Official source</a>' in email_html(dto) and '[Official source]' not in email_html(dto)
def test_unavailable_briefing_excludes_internal_handoff_fields_and_orphans():
 from retail_trends_agent.cli import markdown
 from retail_trends_agent.rendering import email_html, render_pdf
 import fitz, tempfile
 report={'as_of':'2026-09-15','llm_research':{'result':{'claims':[{'status':'unavailable','id':'wireless-earbuds-us-7','text':'history_available=false observed_sources period_statuses','limitations':[]}]}},'macro_context':{'census':{'latest_period':'2026-06-01','source_url':'https://example.test/census','samples':[]}}}
 text=markdown(report)
 dto=tools.build_email_output(text,False,{'accuracy':{'status':'warn','reasons':['provenance incomplete']},'completeness':{'status':'fail','reasons':['history missing']},'quality':{'status':'warn','reasons':['labels retained']}},[]); html=email_html(dto); pdf=render_pdf(dto,tempfile.NamedTemporaryFile(suffix='.pdf',delete=False).name); extracted=''.join(page.get_text() for page in fitz.open(pdf)); bad=('history_available','observed_sources','period_statuses','handoff','credential','approved_claim_count','web_search_completed'); lines=text.splitlines()
 assert all(x not in text and x not in html and x not in extracted for x in bad) and '### Wireless earbuds' not in text and 'No eligible product list could be established' in text and all(lines[i+1] for i,x in enumerate(lines[:-1]) if x.startswith('### '))
def test_delivery_summary_is_conditional_not_a_june_or_missing_history_template():
 det={'report':{'candidates':[{'periods':{'7':{'status':'ok'},'30':{'status':'ok'},'365':{'status':'ok'}}}], 'macro_context':{'census':{'latest_period':'2027-02-01'}}},'dimensions':{'accuracy':{'status':'pass','reasons':[]},'completeness':{'status':'pass','reasons':[]},'quality':{'status':'pass','reasons':[]}}}
 rejected={'status':'ok','result':{'accuracy':{'status':'fail','reasons':['macro value is wrong']},'completeness':{'status':'pass','reasons':[]},'quality':{'status':'pass','reasons':[]},'claims':[]}}
 dims,_=tools.delivery_summary(det,rejected,False)
 assert 'June 2026' not in dims['accuracy']['reasons'][0] and 'corroborated' not in dims['accuracy']['reasons'][0] and 'missing' not in dims['completeness']['reasons'][0]
