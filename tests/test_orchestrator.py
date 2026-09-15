import json
import subprocess
from pathlib import Path
from retail_trends_agent.core import db, import_google_trends, research
from retail_trends_agent.validation_hook import review
from retail_trends_agent import orchestrator

def test_hook_rejects_no_data(tmp_path):
 result=review({'as_of':'2025-01-15','candidates':[],'limitations':['x']},db(tmp_path/'x.db'))
 assert not result['ok'] and result['dimensions']['completeness']['status']=='fail'
def test_period_approval_and_tamper(tmp_path):
 p=tmp_path/'x.csv'; p.write_text('Day,x: (United States)\n'+'\n'.join('2025-01-%02d,%d'%(i,20 if i>7 else 10) for i in range(1,15)))
 con=db(tmp_path/'x.db'); import_google_trends(con,p); report=research(con,'2025-01-15',1); report['configuration']={'top_n':1}
 result=review(report,con); assert result['report']['validation']['checks'][0]['status']=='pass'
 report['candidates'][0]['periods']['7']['growth']=999
 assert not review(report,con)['ok']
def test_run_no_data_preserves_last_good_and_hook(tmp_path,monkeypatch):
 (tmp_path/'data').mkdir(); (tmp_path/'runtime').mkdir(); (tmp_path/'runtime'/'last-good.json').write_text('{"old":true}')
 from retail_trends_agent import tools
 monkeypatch.setattr(tools,'collect_data',lambda *a,**k:{'source_status':{'census':{'status':'unavailable','reason':'test'}}})
 out=orchestrator.run(tmp_path,'2025-01-15',1)
 assert out['status']=='incomplete' and json.loads((tmp_path/'runtime'/'last-good.json').read_text())=={'old':True}
def test_overlap(tmp_path):
 (tmp_path/'data').mkdir(); (tmp_path/'runtime').mkdir(); lock=open(tmp_path/'runtime'/'weekly.lock','w'); import fcntl; fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 assert orchestrator.run(tmp_path)['status']=='overlap'
def test_crash_timeout_and_malformed_fail_closed(tmp_path,monkeypatch):
 (tmp_path/'data').mkdir(); from retail_trends_agent import tools; monkeypatch.setattr(tools,'collect_data',lambda *a,**k:{'source_status':{'census':{'status':'unavailable'}}})
 monkeypatch.setattr(orchestrator.subprocess,'run',lambda *a,**k: (_ for _ in ()).throw(subprocess.TimeoutExpired('x',1)))
 assert orchestrator.run(tmp_path)['status']=='incomplete'
 monkeypatch.setattr(orchestrator.subprocess,'run',lambda *a,**k:type('P',(),{'stdout':'not json','returncode':0})())
 assert orchestrator.run(tmp_path)['status']=='incomplete'
def test_arbitrary_json_contract_fails(tmp_path,monkeypatch):
 (tmp_path/'data').mkdir(); from retail_trends_agent import tools; monkeypatch.setattr(tools,'collect_data',lambda *a,**k:{'source_status':{'census':{'status':'unavailable'}}})
 fake={'contract_version':1,'ok':True,'dimensions':{'accuracy':{'status':'pass','reasons':[]}},'report':{}}
 monkeypatch.setattr(orchestrator.subprocess,'run',lambda *a,**k:type('P',(),{'stdout':json.dumps(fake),'returncode':0})())
 assert orchestrator.run(tmp_path)['status']=='incomplete'
def test_dst_template():
 text=Path('schedule/retail-trends-weekly.timer').read_text()
 assert 'Mon *-*-* 12:00:00 America/New_York' in text and 'Persistent=true' in text
 cron=Path('schedule/retail-trends-weekly.crontab').read_text()
 assert 'CRON_TZ=America/New_York' in cron and '0 12 * * 1 cd /home/opc/Projects/retail-trends-agent &&' in cron and '--project /home/opc/Projects/retail-trends-agent run' in cron
def test_detached_runner_records_pid_log_and_uses_new_session(tmp_path,monkeypatch):
 seen={}
 class P: pid=4242
 def popen(cmd,**kwargs): seen.update(cmd=cmd,kwargs=kwargs); return P()
 monkeypatch.setattr(orchestrator.subprocess,'Popen',popen)
 x=orchestrator.start_detached(tmp_path,'2025-01-15')
 assert x['pid']==4242 and x['status']=='running' and seen['kwargs']['start_new_session'] is True
 saved=orchestrator.job_status(tmp_path,x['job_id'])
 assert saved['pid']==4242 and saved['log_file'].startswith('runtime/jobs/') and 'job_runner' in ' '.join(seen['cmd'])
def test_llm_handoff_has_candidates_windows_and_no_private_data():
 report={'as_of':'2026-09-15','candidates':[],'source_status':{'google':{'status':'unconfigured','raw_file':'/private/evidence','raw_hash':'secret','reason':'missing'}},'macro_context':{'census':{'raw_file':'/private/workbook','retrieved_at':'secret'}}}
 handoff=orchestrator.research_handoff(report,{'products':['wireless earbuds','air fryer','protein powder'],'geography':'US'})
 assert [x['candidate_id'] for x in handoff['configured_candidates']]==['wireless earbuds','air fryer','protein powder']
 assert handoff['comparison_windows']['7']['current']==['2026-09-08','2026-09-15']
 assert all(not x['history_available'] for x in handoff['observed_history_coverage'])
 text=json.dumps(handoff); assert '/private' not in text and 'secret' not in text and 'smtp' not in text.lower() and 'key' not in text.lower()
def test_macro_tamper_fails_closed(tmp_path):
 import openpyxl, io
 from retail_trends_agent.validation_hook import macro_checks
 p=tmp_path/'x.xlsx'; w=openpyxl.Workbook(); w.active.title='2026'; w.active['H7']=123; w.save(p)
 r={'macro_context':{'census':{'samples':[{'sheet':'2026','cell':'H7','period':'2026-06-01','value':999,'adjustment':'not_adjusted'}]}},'source_status':{'census':{'raw_file':str(p),'scope':'million USD'}}}
 assert 'macro source cell/value/period mismatch' in macro_checks(r)
