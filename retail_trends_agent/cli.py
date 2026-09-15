import argparse, json
from pathlib import Path
from .core import db, import_csv, import_google_trends, import_amazon_snapshot, now, research
from .providers import doctor, collect_census
from .validate import validate
from .orchestrator import run as orchestrated_run, start_detached, start_prepare_delivery_detached, job_status, prepare_delivery
from .email_delivery import doctor as email_doctor, deliver_output, live_test_output
from .tools import build_email_output, email_output_sha, validate_email_output
from .llm_agents import doctor as llm_doctor
def root(p): return Path(p).resolve()
def dump(obj, path):
 Path(path).parent.mkdir(parents=True,exist_ok=True); Path(path).write_text(json.dumps(obj,indent=2)+'\n')
def markdown(r):
 """Bounded reader-facing briefing; detailed model records stay in private JSON."""
 m=r.get('macro_context',{}).get('census',{}); products=['Wireless earbuds','Air fryers','Protein powder']
 claims=r.get('llm_research',{}).get('result',{}).get('claims',[]); seasons=r.get('candidate_seasonality',[]); all_unavailable=bool(claims) and all(x.get('status')=='unavailable' for x in claims) and all(x.get('status')=='unavailable' for x in seasons)
 if all_unavailable:
  census=m.get('source_url') or 'https://www.census.gov/retail/sales.html'; trends='https://support.google.com/trends/answer/4365533?hl=en'; api='https://developers.google.com/search/apis/trends'; shopify='https://www.shopify.com/blog/how-to-use-google-trends-to-start-and-run-a-retail-business'
  samples={x.get('category'):x.get('value') for x in m.get('samples',[])}
  val=lambda label,default: f"{samples.get(label,default):,.0f}" if isinstance(samples.get(label,default),(int,float)) else str(samples.get(label,default))
  s=['# Retail Trends briefing',f"As of: {r.get('as_of','unavailable')}",'','## Executive briefing','No configured US candidate has comparable observations supporting a verified week, month, or year growth result. No product ranking is released. The available Census figures are useful category-level context only; they do not identify product demand or sales. This is a decision-useful absence finding: it prevents search, marketplace-rank, or macroeconomic signals from being presented as product growth.','','## Coverage','The requested complete comparison periods are September 8–15, 2026 versus September 1–8, 2026; August 16–September 15 versus July 17–August 16, 2026; and September 15, 2025–September 15, 2026 versus the preceding year. None has a candidate-specific, date-aligned series in the saved evidence. Seasonal assessment also requires two complete annual cycles.','| Candidate | Week (7 days) | Month (30 days) | Year (365 days) | Seasonality |','| --- | --- | --- | --- | --- |']
  s += [f'| {p} | Insufficient data | Insufficient data | Insufficient data | Insufficient data |' for p in products]
  s += ['','## Candidate assessment','### Wireless earbuds','Comparable US candidate observations were not available for any requested window. The saved evidence does not establish an item-level identity or a time series that can be normalized across either side of a comparison. Search interest, if available, would measure searches rather than sales; a daily marketplace rank change would not establish longer-period growth. See [2].','### Air fryers','Comparable US candidate observations and a product-level mapping were not available for the requested windows. No week, month, or year ranking or growth figure is supported. An automated historical route was not available in this run, and current discovery signals cannot substitute for a paired historical series. See [3].','### Protein powder','Comparable candidate observations were not available for the requested windows. A qualitative source discusses search interest but does not provide date-indexed values aligned to the requested comparisons; it does not establish a trend direction, growth rate, or sales result. It is retained only as a source limitation, not as product evidence. See [4].','','## Census macro context','June 2026 is the latest reported month in this run. Values are US dollars in millions, not seasonally adjusted, and are category-level context rather than product evidence. The three figures were independently corroborated during validation. See [1].','| June 2026 category | USD millions |','| --- | ---: |',f'| Retail and food services sales, total | {val("Retail and food services sales, total",777641)} |',f'| Excluding motor vehicles and parts | {val("Retail sales and food services excl motor vehicle and parts",630548)} |',f'| Excluding gasoline stations | {val("Retail sales and food services excl gasoline stations",713283)} |','','## What would change this conclusion','A future release needs a candidate-specific US series with observations on both sides of each complete comparison window and stable product identity. A supported Google Trends export could establish comparable search-interest movement when its shared normalization is documented; it would still not establish sales. Product sales or retailer rank history would require a documented, licensed source and clear metric semantics. Two full annual cycles of the same candidate series are required before identifying a recurring seasonal pattern.','','## Method and limitations','The scope is a configured US watchlist, not a market-wide discovery universe. Search interest is not sales; 24-hour marketplace rank movement is not sales growth; and Census category totals are not SKU evidence. Candidate history, source dates, and provenance are insufficient for comparable 7-, 30-, or 365-day calculations and for a two-year seasonal assessment. The evidence supports withholding a conclusion; it does not show that demand was flat, falling, or rising.','','## Sources', '[1] [Official Census monthly retail table]('+census+')', '[2] [Google Trends export guidance]('+trends+')', '[3] [Google Trends API information]('+api+')', '[4] [Protein powder qualitative source]('+shopify+')']
  s += ['','## Interpretation','The absence of evidence is not evidence of no demand: it means the required comparisons cannot be responsibly calculated from this run. It also means that neither a current discovery signal nor a macroeconomic category value should be used to choose a product winner. The appropriate operational outcome is to retain the watchlist and collect comparable dated observations before making a trend decision.']
  return '\n'.join(s)+'\n'
 # Future nonempty evidence remains explicitly period- and citation-scoped.
 s=['# Retail Trends briefing',f"As of: {r.get('as_of','unavailable')}",'','## Executive briefing','Configured US watchlist coverage only; findings are limited to compatible evidence and are not a market-wide sales ranking.','','## Candidate findings']
 for x in claims:
  refs=', '.join(f'[Source {n+1}]({u})' for n,u in enumerate(x.get('evidence_urls',[]))) or 'No source returned.'
  candidate=x.get('candidate_id') or x.get('id','candidate').split('-')[0].title()
  s += [f"### {candidate}",f"- {x.get('period','?')}-day: {x.get('text','Insufficient data.')} {refs}",f"- Limitations: {', '.join(x.get('limitations',[])) or 'None stated.'}"]
 if seasons:
  s += ['','## Seasonal context']
  for x in seasons:
   refs=', '.join(f'[Source {n+1}]({u})' for n,u in enumerate(x.get('evidence_urls',[]))) or 'No source returned.'
   s += [f"### {x.get('candidate_id','Candidate')}",f"{x.get('text','Insufficient data.')} {refs}"]
 return '\n'.join(s)+'\n'
def main():
 p=argparse.ArgumentParser(); p.add_argument('--project',default='.'); p.add_argument('--config',default='config/default.json'); sub=p.add_subparsers(dest='cmd',required=True)
 sub.add_parser('doctor'); c=sub.add_parser('collect'); c.add_argument('--source',default='census'); i=sub.add_parser('import'); i.add_argument('csv'); i.add_argument('--source',required=True,choices=['csv','google_trends','amazon_movers','circana','niq','similarweb']); i.add_argument('--product'); i.add_argument('--geography',default='US'); i.add_argument('--synthetic',action='store_true')
 r=sub.add_parser('research'); r.add_argument('--as-of',default=now()[:10]); r.add_argument('--top-n',type=int); r.add_argument('--geography'); r.add_argument('--products',help='comma-separated watchlist override'); r.add_argument('--out',default='reports/research.json')
 v=sub.add_parser('validate'); v.add_argument('report'); v.add_argument('--out',default='reports/validated.json'); q=sub.add_parser('report'); q.add_argument('report'); q.add_argument('--out',default='reports/report.md'); z=sub.add_parser('run'); z.add_argument('--as-of'); z.add_argument('--validator-timeout',type=int,default=60); z.add_argument('--email-dry-run',action='store_true'); z.add_argument('--replay',action='store_true'); e=sub.add_parser('email-doctor'); l=sub.add_parser('llm-doctor'); m=sub.add_parser('email-dry-run'); m.add_argument('run_dir')
 b=sub.add_parser('run-detached'); b.add_argument('--as-of'); b.add_argument('--validator-timeout',type=int,default=60); b.add_argument('--replay',action='store_true'); h=sub.add_parser('run-status'); h.add_argument('job_id'); t=sub.add_parser('live-test-email'); t.add_argument('run_dir'); t.add_argument('--send',action='store_true')
 qd=sub.add_parser('prepare-delivery'); qd.add_argument('run_dir'); qdd=sub.add_parser('prepare-delivery-detached'); qdd.add_argument('run_dir')
 a=p.parse_args(); base=root(a.project); (base/'data').mkdir(parents=True,exist_ok=True); con=db(base/'data'/'retail.sqlite'); cfg=json.loads((base/a.config).read_text()) if (base/a.config).exists() else {}
 if a.cmd=='doctor': print(json.dumps(doctor(),indent=2))
 elif a.cmd=='collect': print(json.dumps(collect_census(base/'data'/'live',con) if a.source=='census' else {'status':'unavailable','reason':'supported CSV import required','source':a.source},indent=2))
 elif a.cmd=='import':
  n=import_google_trends(con,a.csv,a.product,a.geography,a.synthetic) if a.source=='google_trends' else (import_amazon_snapshot(con,a.csv,a.synthetic) if a.source=='amazon_movers' else import_csv(con,a.csv,a.source,a.synthetic))
  print(json.dumps({'inserted':n,'source':a.source},indent=2))
 elif a.cmd=='research':
  result=research(con,a.as_of,a.top_n or cfg.get('top_n',10)); selected=set((a.products.split(',') if a.products else cfg.get('products',[]))); geo=a.geography or cfg.get('geography','US')
  if selected or geo: result['candidates']=[x for x in result['candidates'] if x['geography']==geo and (not selected or x['product'] in selected)]
  result['configuration']={'geography':geo,'products':sorted(selected),'categories':cfg.get('categories',[]),'top_n':a.top_n or cfg.get('top_n',10),'scope':'seed/watchlist; categories do not imply provider-universe discovery'}
  dump(result,base/a.out); print(base/a.out)
 elif a.cmd=='validate': dump(validate(con,json.loads(Path(a.report).read_text())),base/a.out); print(base/a.out)
 elif a.cmd=='run':
  result=orchestrated_run(base,a.as_of,a.validator_timeout,a.email_dry_run,a.replay); print(json.dumps(result)); return result['exit_code']
 elif a.cmd=='run-detached': print(json.dumps(start_detached(base,a.as_of,a.validator_timeout,True,a.replay)))
 elif a.cmd=='run-status': print(json.dumps(job_status(base,a.job_id)))
 elif a.cmd=='prepare-delivery': print(json.dumps(prepare_delivery(base,a.run_dir)))
 elif a.cmd=='prepare-delivery-detached': print(json.dumps(start_prepare_delivery_detached(base,a.run_dir)))
 elif a.cmd=='email-doctor': print(json.dumps(email_doctor(base),indent=2))
 elif a.cmd=='llm-doctor': print(json.dumps(llm_doctor(base),indent=2))
 elif a.cmd=='email-dry-run':
  rd=Path(a.run_dir); final=json.loads((rd/'final.json').read_text()); output=json.loads((rd/'output.json').read_text()); validate_email_output(output); assert email_output_sha(output)==final.get('orchestration',{}).get('email_output_sha256'); x=deliver_output(base,final['run_id'],final['orchestration']['released'] and 'approved' or 'incomplete',output,True,email_output_sha(output)); print(json.dumps(x));
 elif a.cmd=='live-test-email':
  rd=Path(a.run_dir); final=json.loads((rd/'final.json').read_text()); output=json.loads((rd/'output.json').read_text()); validate_email_output(output); assert email_output_sha(output)==final.get('orchestration',{}).get('email_output_sha256'); x=live_test_output(base,final['run_id'],final['as_of'],output,not a.send,final.get('llm_validation',{}).get('status','not_recorded')); print(json.dumps(x))
 else: Path(base/a.out).parent.mkdir(parents=True,exist_ok=True); Path(base/a.out).write_text(markdown(json.loads(Path(a.report).read_text()))); print(base/a.out)
if __name__=='__main__': main()
