from email import policy
from email.parser import BytesParser
from retail_trends_agent.email_delivery import doctor,deliver,RECIPIENTS
def test_smtp_missing_is_sanitized(tmp_path,monkeypatch):
 from retail_trends_agent import email_delivery as e
 monkeypatch.setattr(e,'dotenv',lambda path:{})
 assert doctor(tmp_path)['configured'] is False
 out=deliver(tmp_path,'run1','incomplete','<b>x</b>','report', '{}',True)
 assert out['status']=='unconfigured' and len(RECIPIENTS)==2
def test_smtp_dry_run(tmp_path,monkeypatch):
 from retail_trends_agent import email_delivery as e
 monkeypatch.setattr(e,'config',lambda base: ({'SMTP_HOST':'h','SMTP_PORT':'587','SMTP_SENDER':'s@example.com','SMTP_USERNAME':'u','SMTP_PASSWORD':'p','DELIVERY_ENABLED':'1'},[]))
 out=e.deliver(tmp_path,'abc','approved','<b>safe</b>','markdown','{}',True)
 assert out['status']=='dry_run' and (tmp_path/'runtime/runs/abc/delivery.eml').exists()
def test_incomplete_never_opens_smtp(tmp_path,monkeypatch):
 from retail_trends_agent import email_delivery as e
 monkeypatch.setattr(e,'config',lambda base: ({'DELIVERY_ENABLED':'1'},[]))
 assert e.deliver(tmp_path,'x','incomplete','x','x','{}')['status']=='suppressed'
def test_live_test_is_labeled_and_deduplicated_without_smtp(tmp_path,monkeypatch):
 from retail_trends_agent import email_delivery as e
 monkeypatch.setattr(e,'config',lambda base:({'SMTP_HOST':'h','SMTP_PORT':'587','SMTP_SENDER':'sender@example.test','SMTP_USERNAME':'u','SMTP_PASSWORD':'p','DELIVERY_ENABLED':'true','SMTP_TLS_MODE':'starttls'},[]))
 x=e.live_test_delivery(tmp_path,'r1','2026-09-15',False,'# Report\nlimitations','{"deterministic_validation":{"ok":false}}',True)
 msg=BytesParser(policy=policy.default).parsebytes((tmp_path/'runtime/runs/r1/live-test.eml').read_bytes())
 assert x['status']=='dry_run' and 'NOT APPROVED' in msg['Subject'] and tuple(msg.get_all('to'))==('keithggauvin@gmail.com, keith.gauvin@oracle.com',)
 assert 'LIVE TEST — NOT APPROVED' in next(p.get_content() for p in msg.walk() if p.get_content_type()=='text/markdown')
 monkeypatch.setattr(e,'_smtp_send',lambda *a: {})
 sent=e.live_test_delivery(tmp_path,'r2','2026-09-15',False,'# Report','{}',False)
 assert sent['status']=='accepted' and e.live_test_delivery(tmp_path,'r2','2026-09-15',False,'# Report','{}',False)['status']=='duplicate_suppressed'
