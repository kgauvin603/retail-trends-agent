"""Independent deterministic verifier; never trusts researcher arithmetic or statuses."""
from datetime import datetime, timezone
from pathlib import Path
from .core import day, read_rows, growth, windows, sha

def validate(con, report, stale_days=35):
    rows=read_rows(con); grouped={}
    for row in rows: grouped.setdefault((row['source'],row['product'],row['geography'],row['metric'],row['unit']),[]).append(row)
    checks=[]; approved={}
    for candidate in report.get('candidates',[]):
        key=tuple(candidate.get(k) for k in ('source','product','geography','metric','unit')); series=grouped.get(key,[])
        for period, claimed in candidate.get('periods',{}).items():
            reasons=[]; n=int(period); expected=windows(report['as_of']).get(n)
            if not expected: reasons.append('unsupported comparison period'); calculated=None
            else:
                calculated, calc_status=growth(series,*expected)
                if claimed.get('window') != [str(expected[0]),str(expected[1])] or claimed.get('prior_window') != [str(expected[2]),str(expected[3])]: reasons.append('tampered or incorrect date window')
                if claimed.get('growth') != calculated: reasons.append('claimed growth does not equal recomputation from SQLite')
                if calculated is None: reasons.append(calc_status)
            for row in series:
                if not row['url']: reasons.append('missing source URL'); break
                if not row['raw_file'] or not Path(row['raw_file']).exists(): reasons.append('missing raw evidence file'); break
                if sha(row['raw_file']) != row['raw_hash']: reasons.append('raw evidence hash mismatch'); break
                if (datetime.now(timezone.utc).date()-day(row['retrieved_at'])).days > stale_days: reasons.append('stale evidence'); break
            if candidate['source']=='amazon_movers' and n > 1: reasons.append('Amazon snapshot rank change cannot establish multi-day growth')
            fatal={'tampered or incorrect date window','claimed growth does not equal recomputation from SQLite','raw evidence hash mismatch','missing raw evidence file','missing source URL','Amazon snapshot rank change cannot establish multi-day growth'}
            status='fail' if fatal.intersection(reasons) else ('pass' if not reasons else 'warn')
            checks.append({'claim':f"{candidate['product']} / {candidate['source']} / {period}d",'status':status,'reasons':sorted(set(reasons)),'evidence':candidate.get('evidence',[])})
            if status=='pass': approved.setdefault((candidate['source'],candidate['metric'],candidate['unit'],period),[]).append((calculated,candidate['product']))
    verified={}; top_n=report.get('configuration',{}).get('top_n',10)
    for key, values in approved.items(): verified['|'.join(key)]=[p for _,p in sorted(values,reverse=True)[:top_n]]
    report['validation']={'checks':checks,'approved_claim_count':sum(len(x) for x in verified.values()),'gate':'Each product/period is independently recomputed; only pass claims appear below.'}
    report['verified_rankings']=verified
    return report
