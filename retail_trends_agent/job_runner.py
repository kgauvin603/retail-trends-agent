"""Detached, observable wrapper for a long orchestrated run."""
import argparse, json, os
from pathlib import Path
from .orchestrator import atomic, run, utcnow, prepare_delivery
def main():
 p=argparse.ArgumentParser(); p.add_argument('--project',required=True); p.add_argument('--job',required=True); p.add_argument('--as-of'); p.add_argument('--validator-timeout',type=int,default=60); p.add_argument('--email-dry-run',action='store_true'); p.add_argument('--replay',action='store_true'); p.add_argument('--prepare-delivery-run-dir'); a=p.parse_args()
 job=Path(a.job); prior=json.loads(job.read_text()); atomic(job,{**prior,'status':'running','pid':os.getpid(),'started_at':utcnow()})
 try:
  result=prepare_delivery(Path(a.project),a.prepare_delivery_run_dir) if a.prepare_delivery_run_dir else run(Path(a.project),a.as_of,a.validator_timeout,a.email_dry_run,a.replay,job_path=job)
  atomic(job,{**json.loads(job.read_text()),'status':result.get('state','completed'),'finished_at':utcnow(),'result':result}); print(json.dumps(result)); return result.get('exit_code',1)
 except Exception as exc:
  atomic(job,{**json.loads(job.read_text()),'status':'failed','finished_at':utcnow(),'error_type':type(exc).__name__}); return 1
if __name__=='__main__': raise SystemExit(main())
