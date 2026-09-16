"""Fresh, explicitly labeled browser imports for supplementary context."""
import hashlib
import json
from datetime import datetime, timezone, date
from pathlib import Path
from collections import defaultdict

ALLOWED={'helium10':'https://www.helium10.com/tools/free/amazon-trending-products/',
         'pinterest':'https://trends.pinterest.com/',
         'google_seasonality':'https://trends.google.com/trends/explore'}


def seasonal_summary(points, as_of):
    by_year=defaultdict(list)
    if len({p[0] for p in points})!=len(points): raise ValueError('duplicate weekly date')
    dates=sorted(date.fromisoformat(p[0]) for p in points)
    if any((b-a).days != 7 for a,b in zip(dates,dates[1:])): raise ValueError('weekly series has gaps')
    for observed,value in points:
        if not isinstance(value,(int,float)) or not 0<=value<=100: raise ValueError('invalid Trends index')
        by_year[observed[:4]].append((observed,value))
    complete={year:rows for year,rows in by_year.items() if len(rows)>=52 and year<as_of[:4]
              and min(rows)[0][5:7]=='01' and max(rows)[0][5:7]=='12'}
    peaks={year:[day for day,value in rows if value==max(v for _,v in rows)] for year,rows in complete.items()}
    months={year:sorted({day[5:7] for day in days}) for year,days in peaks.items()}
    common=set.intersection(*(set(m) for m in months.values())) if len(months)>=2 else set()
    return {'complete_years':sorted(complete),'peak_weeks':peaks,'recurring_peak_months':sorted(common)}


def load_context(base):
    result={}
    for name,prefix in ALLOWED.items():
        path=Path(base)/'data/context'/f'{name}.json'
        if not path.exists():
            result[name]={'status':'unconfigured','code':'not_configured','url':prefix,'reason':'No fresh supported source export or browser capture.'}; continue
        try:
            raw=path.read_bytes(); value=json.loads(raw)
            if value.get('url','').split('?')[0]!=prefix: raise ValueError('unexpected source URL')
            age=(datetime.now(timezone.utc)-datetime.fromisoformat(value['retrieved_at'])).total_seconds()
            if not 0<=age<=86400: raise ValueError('capture expired; refresh required')
            result[name]={**value,'status':'imported','code':'ok','raw_file':str(path),'raw_hash':hashlib.sha256(raw).hexdigest(),
                          'reason':'Fresh browser import; automatic refresh is not configured.'}
            if name=='google_seasonality': result[name]['summary']=seasonal_summary(value['points'],value['retrieved_at'][:10])
        except Exception as exc: result[name]={'status':'unavailable','code':'stale_capture' if 'expired' in str(exc) else 'invalid_capture','url':prefix,'reason':str(exc)}
    return result


def verify_context(source_status):
    errors=[]
    for name in ALLOWED:
        value=source_status.get(name,{})
        if value.get('status')!='imported': continue
        try:
            raw=Path(value['raw_file']).read_bytes(); original=json.loads(raw)
            if hashlib.sha256(raw).hexdigest()!=value['raw_hash']: raise ValueError('source hash mismatch')
            age=(datetime.now(timezone.utc)-datetime.fromisoformat(original['retrieved_at'])).total_seconds()
            if not 0<=age<=86400: raise ValueError('stale context evidence')
            if any(value.get(k)!=v for k,v in original.items()): raise ValueError('source field mismatch')
            if name=='google_seasonality' and value['summary']!=seasonal_summary(original['points'],original['retrieved_at'][:10]): raise ValueError('seasonal recomputation mismatch')
        except Exception as exc: errors.append(name+': '+str(exc))
    return errors
