import copy
import json
import hashlib
import pytest
from retail_trends_agent.publication import approval_errors, release_errors, digest
from retail_trends_agent.tools import build_email_output, email_output_sha
from retail_trends_agent.service import get_report, get_run_status, ReportNotReady, source_statuses
from retail_trends_agent.quality_cycle import bounded_cycle


def proof(tmp_path):
    dims={d:{'status':'pass','reasons':[]} for d in ('accuracy','completeness','quality')}
    payload={'report_markdown':'# Verified report','report':{'evidence_claims':[{'id':'a'}]}}
    det={'ok':True,'dimensions':copy.deepcopy(dims),'report':{'validation':{'checks':[{'status':'pass'}]}}}
    astra={'status':'ok','report_digest':digest(payload),'result':{'approved':True,'report_digest':digest(payload),'claims':[{'id':'a','accuracy':'pass','completeness':'pass','quality':'pass','reasons':[],'evidence_urls':['https://example.test/a']}],**copy.deepcopy(dims)},'response_metadata':{'web_search_completed':True,'source_urls':['https://example.test/a']}}
    output=build_email_output(payload['report_markdown'],True,dims,[])
    final={'run_id':'test-run','reviewed_report':payload['report'],'orchestration':{'run_id':'test-run','released':True,'validated_markdown_sha256':hashlib.sha256(payload['report_markdown'].encode()).hexdigest(),'email_output_sha256':email_output_sha(output)}}
    directory=tmp_path/'runtime/runs/test-run';directory.mkdir(parents=True)
    for name,value in [('final.json',final),('validation.json',det),('astra.json',astra),('review-payload.json',payload),('output.json',output),('service.json',{'state':'approved','report_available':True})]: (directory/name).write_text(json.dumps(value))
    return det,astra,payload,output,directory


@pytest.mark.parametrize('dimension',['accuracy','completeness','quality'])
def test_every_warn_blocks_publication(tmp_path,dimension):
    det,astra,payload,output,directory=proof(tmp_path)
    assert not approval_errors(det,astra,payload)
    astra['result'][dimension]['status']='warn'
    assert approval_errors(det,astra,payload)
    output['validation'][dimension]['status']='warn'
    assert release_errors(tmp_path,'test-run',output)


def test_claim_omission_citations_and_mutation_block_release(tmp_path):
    det,astra,payload,output,directory=proof(tmp_path)
    assert get_report(tmp_path,'test-run')['state']=='approved'
    astra['result']['claims'][0]['accuracy']='warn'
    assert approval_errors(det,astra,payload)
    astra['result']['claims']=[]
    assert approval_errors(det,astra,payload)
    output['report_markdown']='mutated after review'
    (directory/'output.json').write_text(json.dumps(output))
    with pytest.raises(ReportNotReady): get_report(tmp_path,'test-run')
    assert get_run_status(tmp_path,'test-run')['report_available'] is False
    with pytest.raises(ValueError): get_report(tmp_path,'../test-run')


def test_source_status_excludes_private_fields():
    values=source_statuses({'amazon_movers':{'status':'empty','code':'source_empty','rows':[],'raw_file':'/secret','password':'secret','reason':'secret'},'pinterest':{'status':'imported','rows':[{}]}})
    assert values[0]['status']=='empty' and values[1]['automatic'] is False
    assert 'secret' not in json.dumps(values)


def test_cycle_repairs_then_passes_and_limits_failed_retries():
    events=[]; repairs=[]
    def evaluate(n,feedback): return {'approved':n==2,'issues':[] if n==2 else [{'code':'bad_claim'}],'actions':[{'kind':'repair'}]}
    result=bounded_cycle(evaluate,lambda a,r:repairs.append(a) or True,record=events.append)
    assert result['state']=='approved' and len(result['attempts'])==2 and len(repairs)==1
    result=bounded_cycle(lambda n,f:{'approved':False,'issues':[{'code':'bad_claim'}],'actions':[{'kind':'repair'}]},lambda a,r:True,max_attempts=100)
    assert result['stop_reason']=='attempt_limit' and len(result['attempts'])==3
    result=bounded_cycle(lambda n,f:{'approved':False,'issues':[{'code':'missing_data'}],'actions':[{'kind':'refresh'}]},lambda a,r:False)
    assert result['stop_reason']=='no_progress' and len(result['attempts'])==1
    result=bounded_cycle(lambda n,f:{'approved':False,'issues':[{'code':'credit_balance_exhausted'}],'actions':[]},lambda a,r:pytest.fail('must not retry credit failure'))
    assert result['stop_reason']=='external_action_required'


def test_live_email_requires_saved_all_pass_proof_and_is_deduplicated(tmp_path,monkeypatch):
    from retail_trends_agent import email_delivery as mail
    det,astra,payload,output,directory=proof(tmp_path)
    monkeypatch.setattr(mail,'config',lambda b:({'SMTP_HOST':'h','SMTP_PORT':'587','SMTP_SENDER':'s@test','SMTP_USERNAME':'u','SMTP_PASSWORD':'p','DELIVERY_ENABLED':'1','SMTP_TLS_MODE':'starttls'},[]))
    sent=[]; monkeypatch.setattr(mail,'_smtp_send',lambda *a:sent.append(1) or {})
    bad=copy.deepcopy(output); bad['validation']['quality']['status']='warn'
    assert mail.live_test_output(tmp_path,'test-run','2026-09-16',bad)['status']=='suppressed' and not sent
    assert mail.live_test_output(tmp_path,'test-run','2026-09-16',output)['status']=='accepted'
    assert mail.live_test_output(tmp_path,'test-run','2026-09-16',output)['status']=='duplicate_suppressed' and len(sent)==1
    assert mail.live_test_output(tmp_path,'unreviewed-run','2026-09-16',output)['status']=='suppressed'


def test_job_status_exposes_progress_without_private_metadata(tmp_path):
    from retail_trends_agent.service import get_job_status
    _,_,_,_,directory=proof(tmp_path)
    jobs=tmp_path/'runtime/jobs'; jobs.mkdir()
    (jobs/'test-job.json').write_text(json.dumps({'status':'running','run_id':'test-run','pid':123,'log_file':'/private/log','token':'secret'}))
    status=get_job_status(tmp_path,'test-job')
    assert status['state']=='approved' and status['progress']['report_available']
    assert '/private' not in json.dumps(status) and 'secret' not in json.dumps(status) and 'pid' not in status
