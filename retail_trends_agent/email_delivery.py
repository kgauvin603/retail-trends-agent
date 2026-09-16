"""Authenticated SMTP relay only; no daemon, no DNS changes, no blind resend."""
import os, ssl, smtplib, hashlib, json
from email.message import EmailMessage
from pathlib import Path
RECIPIENTS=('keithggauvin@gmail.com','keith.gauvin@oracle.com')
def dotenv(path):
 d={}
 if Path(path).exists():
  for line in Path(path).read_text().splitlines():
   if '=' in line and not line.lstrip().startswith('#'):
    k,v=line.split('=',1); d[k.strip()]=v.strip().strip('"').strip("'")
 return d
def config(base):
 base=Path(base).resolve(); production=base==Path('/home/opc/Projects/retail-trends-agent')
 d=dotenv(base/'.env')
 # Parent dotenv is production-only; temporary/test projects are hermetic.
 if production: d={**dotenv('/home/opc/Projects/.env'),**d}
 keys=('SMTP_HOST','SMTP_PORT','SMTP_SENDER','SMTP_USERNAME','SMTP_PASSWORD','DELIVERY_ENABLED')
 out={k:d.get(k,'') for k in (*keys,'SMTP_TLS_MODE')}; out['SMTP_TLS_MODE']=out['SMTP_TLS_MODE'] or 'starttls'; return out,[k for k in keys if not out.get(k)]
def doctor(base):
 d,missing=config(base); return {'configured':not missing,'missing':missing,'tls_mode':d.get('SMTP_TLS_MODE','starttls'),'recipients_count':2}
def deliver(base, runid, status, html, md, validation, dry_run=False):
 if not dry_run: return {'status':'suppressed','reason':'legacy_delivery_disabled_use_reviewed_output'}
 d,missing=config(base)
 if missing:return {'status':'unconfigured','missing':missing}
 if (Path(base)/'runtime/DELIVERY_PAUSED').exists(): return {'status':'paused','reason':'runtime_delivery_pause'}
 if status!='approved': return {'status':'suppressed','reason':'incomplete_or_failed_quality'}
 if d.get('DELIVERY_ENABLED','').lower() not in ('1','true','yes'): return {'status':'disabled','reason':'explicit_delivery_opt_in_required'}
 # Attachments may not contain raw provider paths, credentials, or host diagnostics.
 for forbidden in ('/home/','raw_file','SMTP_','GITHUB_TOKEN','password'):
  if forbidden.lower() in (html+md+validation).lower(): return {'status':'failed','reason':'attachment_safety_check','ambiguous':False}
 msg=EmailMessage(); msg['From']=d['SMTP_SENDER']; msg['To']=', '.join(RECIPIENTS); msg['Subject']=f'Retail trends {status.upper()} {runid}'; msg['Message-ID']='<retail-'+hashlib.sha256(runid.encode()).hexdigest()[:24]+'@local>'
 msg.set_content('Retail trends '+status+' report attached.'); msg.add_alternative(html,subtype='html'); msg.add_attachment(md.encode(),maintype='text',subtype='markdown',filename='report.md'); msg.add_attachment(validation.encode(),maintype='application',subtype='json',filename='validation.json')
 out=Path(base)/'runtime'/'runs'/runid/'delivery.eml'; out.parent.mkdir(parents=True,exist_ok=True); out.write_bytes(msg.as_bytes())
 if dry_run:return {'status':'dry_run','eml':str(out),'recipients':list(RECIPIENTS)}
 try:
  port=int(d['SMTP_PORT']); ctx=ssl.create_default_context(); client=smtplib.SMTP_SSL(d['SMTP_HOST'],port,timeout=20,context=ctx) if d.get('SMTP_TLS_MODE','starttls')=='ssl' else smtplib.SMTP(d['SMTP_HOST'],port,timeout=20)
  if d.get('SMTP_TLS_MODE','starttls')!='ssl': client.starttls(context=ctx)
  client.login(d['SMTP_USERNAME'],d['SMTP_PASSWORD']); refused=client.send_message(msg); client.quit(); return {'status':'accepted' if not refused else 'partial','accepted':[x for x in RECIPIENTS if x not in refused],'refused':sorted(refused),'inbox_delivery_not_verified':True}
 except smtplib.SMTPAuthenticationError as e:return {'status':'failed','reason':'authentication_rejected','smtp_code':e.smtp_code,'ambiguous':False}
 except Exception as e:return {'status':'failed','reason':type(e).__name__,'ambiguous':True}
def deliver_output(base,runid,status,output,dry_run=False,expected_sha=None):
 """Scheduled transport accepts only the generated-output DTO, never a report object."""
 from .tools import validate_email_output, email_output_sha
 try: validate_email_output(output)
 except ValueError: return {'status':'failed','reason':'email_output_contract','ambiguous':False}
 if expected_sha and email_output_sha(output)!=expected_sha: return {'status':'failed','reason':'approved_output_tampered','ambiguous':False}
 from .publication import all_pass
 if not output['validation']['approved'] or not all_pass(output['validation']): return {'status':'suppressed','reason':'incomplete_or_failed_quality'}
 return _deliver_rendered(base,runid,status,output,dry_run,live_test=False)
def _rendered_message(d,runid,as_of,output,live_test):
 from .rendering import email_html, plain_text, render_pdf
 out=Path(d)/'runtime'/'runs'/runid/'output'; out.mkdir(parents=True,exist_ok=True); pdf=render_pdf(output,out/'retail-trends-briefing.pdf')
 label='APPROVED' if output['validation']['approved'] else ('LIVE TEST — PRELIMINARY RESEARCH — NOT APPROVED' if live_test else 'PRELIMINARY RESEARCH — NOT APPROVED')
 msg=EmailMessage(); msg['From']=config(d)[0]['SMTP_SENDER']; msg['To']=', '.join(RECIPIENTS); msg['Subject']=(f'[LIVE TEST — {"APPROVED" if output["validation"]["approved"] else "NOT APPROVED"}] Retail Trends — {as_of} — {runid}' if live_test else f'Retail Trends {label} — {as_of}'); msg['Message-ID']='<retail-'+('live-test-' if live_test else '')+hashlib.sha256(runid.encode()).hexdigest()[:24]+'@local>'
 msg.set_content(plain_text(output),charset='utf-8'); msg.add_alternative(email_html(output,live_test),subtype='html',charset='utf-8'); msg.add_attachment(pdf.read_bytes(),maintype='application',subtype='pdf',filename='retail-trends-briefing.pdf'); return msg,pdf
def _as_of_from_markdown(markdown):
 for line in markdown.splitlines():
  if line.startswith('As of: '): return line.removeprefix('As of: ').strip() or 'current'
 return 'current'
def _deliver_rendered(base,runid,status,output,dry_run,live_test):
 if not dry_run:
  from .publication import release_errors
  errors=release_errors(base,runid,output)
  if errors: return {'status':'suppressed','reason':'pass_required','codes':errors}
 d,missing=config(base); smtp_missing=[x for x in missing if live_test and x!='DELIVERY_ENABLED']
 required=smtp_missing if live_test else missing
 if required: return {'status':'unconfigured','missing':required}
 if not live_test:
  if (Path(base)/'runtime/DELIVERY_PAUSED').exists(): return {'status':'paused','reason':'runtime_delivery_pause'}
  if status!='approved' or not output['validation']['approved']: return {'status':'suppressed','reason':'incomplete_or_failed_quality'}
  if d.get('DELIVERY_ENABLED','').lower() not in ('1','true','yes'): return {'status':'disabled','reason':'explicit_delivery_opt_in_required'}
 out=Path(base)/'runtime'/'runs'/runid; marker=out/('live-test-delivery.json' if live_test else 'delivery-marker.json')
 if marker.exists(): return {'status':'duplicate_suppressed','reason':'delivery_attempt_already_recorded'}
 msg,pdf=_rendered_message(base,runid,_as_of_from_markdown(output['report_markdown']),output,live_test); eml=out/('live-test.eml' if live_test else 'delivery.eml'); eml.write_bytes(msg.as_bytes())
 if dry_run:return {'status':'dry_run','eml':str(eml),'pdf':str(pdf),'message_id':msg['Message-ID'],'recipients':list(RECIPIENTS)}
 try:
  with marker.open('x') as reservation: reservation.write(json.dumps({'status':'sending','message_id':msg['Message-ID']}))
 except FileExistsError: return {'status':'duplicate_suppressed','reason':'delivery_attempt_already_recorded'}
 try:
  refused=_smtp_send(d,msg); result={'status':'accepted' if not refused else 'partial','message_id':msg['Message-ID'],'accepted':[x for x in RECIPIENTS if x not in refused],'refused':sorted(refused),'inbox_delivery_not_verified':True,'ambiguous':False,'pdf':str(pdf)}
 except smtplib.SMTPAuthenticationError as e: result={'status':'failed','reason':'authentication_rejected','smtp_code':e.smtp_code,'ambiguous':False,'message_id':msg['Message-ID']}
 except Exception as e: result={'status':'failed','reason':type(e).__name__,'ambiguous':True,'message_id':msg['Message-ID']}
 marker.write_text(json.dumps(result,indent=2)+'\n'); return result
def _safe_attachments(html, md, validation):
 for forbidden in ('/home/','raw_file','SMTP_','GITHUB_TOKEN','password'):
  if forbidden.lower() in (html+md+validation).lower(): return False
 return True
def _smtp_send(d,msg):
 port=int(d['SMTP_PORT']); ctx=ssl.create_default_context()
 client=smtplib.SMTP_SSL(d['SMTP_HOST'],port,timeout=20,context=ctx) if d.get('SMTP_TLS_MODE','starttls')=='ssl' else smtplib.SMTP(d['SMTP_HOST'],port,timeout=20)
 if d.get('SMTP_TLS_MODE','starttls')!='ssl': client.starttls(context=ctx)
 client.login(d['SMTP_USERNAME'],d['SMTP_PASSWORD']); refused=client.send_message(msg); client.quit()
 return refused
def live_test_delivery(base,runid,as_of,approved,md,validation,dry_run=False,validator_status='not_recorded'):
 """Explicit one-off test mail. It does not consult DELIVERY_PAUSED or scheduled delivery."""
 if not dry_run: return {'status':'suppressed','reason':'legacy_delivery_disabled_use_reviewed_output'}
 base=Path(base).resolve(); d,missing=config(base)
 smtp_missing=[x for x in missing if x!='DELIVERY_ENABLED']
 if smtp_missing:return {'status':'unconfigured','missing':smtp_missing}
 out=base/'runtime'/'runs'/runid; marker=out/'live-test-delivery.json'; eml=out/'live-test.eml'
 if marker.exists(): return {'status':'duplicate_suppressed','reason':'live_test_attempt_already_recorded'}
 label='APPROVED' if approved else 'NOT APPROVED'
 prefix=f'# LIVE TEST — {label}\n\nRun ID: {runid}\nAs of: {as_of}\n\n'
 safe_md=prefix+md
 body=f'<html><body><h1>LIVE TEST — {label}</h1><p>Run ID: {runid}</p><p>As of: {as_of}</p><p>Research: gpt-5.6-sol (max). Astra validator: gpt-6-astra (high) — {validator_status}.</p><p>This is a test result. It is not an approved retail ranking when marked NOT APPROVED. See attachments for evidence and limitations.</p></body></html>'
 if not _safe_attachments(body,safe_md,validation): return {'status':'failed','reason':'attachment_safety_check','ambiguous':False}
 msg=EmailMessage(); msg['From']=d['SMTP_SENDER']; msg['To']=', '.join(RECIPIENTS); msg['Subject']=f'[LIVE TEST — {label}] Retail Trends — {as_of} — {runid}'; msg['Message-ID']='<retail-live-test-'+hashlib.sha256(runid.encode()).hexdigest()[:24]+'@local>'
 msg.set_content(f'LIVE TEST — {label}. Run {runid}; see attachments.'); msg.add_alternative(body,subtype='html'); msg.add_attachment(safe_md,subtype='markdown',filename=f'live-test-{runid}-final.md',charset='utf-8'); msg.add_attachment(validation.encode(),maintype='application',subtype='json',filename=f'live-test-{runid}-validation.json'); out.mkdir(parents=True,exist_ok=True); eml.write_bytes(msg.as_bytes())
 if dry_run:return {'status':'dry_run','eml':str(eml),'message_id':msg['Message-ID'],'recipients':list(RECIPIENTS)}
 try:
  refused=_smtp_send(d,msg); result={'status':'accepted' if not refused else 'partial','message_id':msg['Message-ID'],'accepted':[x for x in RECIPIENTS if x not in refused],'refused':sorted(refused),'inbox_delivery_not_verified':True,'ambiguous':False}
 except smtplib.SMTPAuthenticationError as e: result={'status':'failed','reason':'authentication_rejected','smtp_code':e.smtp_code,'ambiguous':False,'message_id':msg['Message-ID']}
 except Exception as e: result={'status':'failed','reason':type(e).__name__,'ambiguous':True,'message_id':msg['Message-ID']}
 marker.write_text(json.dumps(result,indent=2)+'\n'); return result
def live_test_output(base,runid,as_of,output,dry_run=False,validator_status='not_recorded'):
 from .tools import validate_email_output
 try: validate_email_output(output)
 except ValueError: return {'status':'failed','reason':'email_output_contract','ambiguous':False}
 return _deliver_rendered(base,runid,'approved' if output['validation']['approved'] else 'incomplete',output,dry_run,live_test=True)
