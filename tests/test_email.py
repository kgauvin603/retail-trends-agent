from retail_trends_agent.email_delivery import doctor,deliver,RECIPIENTS
def test_smtp_missing_is_sanitized(tmp_path,monkeypatch):
 from retail_trends_agent import email_delivery as e
 monkeypatch.setattr(e,'dotenv',lambda path:{})
 assert doctor(tmp_path)['configured'] is False
 out=deliver(tmp_path,'run1','incomplete','<b>x</b>','report', '{}',True)
 assert out['status']=='unconfigured' and len(RECIPIENTS)==2
def test_smtp_dry_run(tmp_path,monkeypatch):
 from retail_trends_agent import email_delivery as e
 monkeypatch.setattr(e,'config',lambda base: ({'SMTP_HOST':'h','SMTP_PORT':'587','SMTP_SENDER':'s@example.com','SMTP_USERNAME':'u','SMTP_PASSWORD':'p'},[]))
 out=e.deliver(tmp_path,'abc','incomplete','<b>safe</b>','markdown','{}',True)
 assert out['status']=='dry_run' and (tmp_path/'runtime/runs/abc/delivery.eml').exists()
