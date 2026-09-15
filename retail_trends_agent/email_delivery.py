"""Authenticated SMTP relay only; no daemon, no DNS changes, no blind resend."""
import os, ssl, smtplib, hashlib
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
