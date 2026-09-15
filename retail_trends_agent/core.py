import csv, hashlib, json, sqlite3
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

UTC = timezone.utc
def now(): return datetime.now(UTC).replace(microsecond=0).isoformat()
def day(s): return date.fromisoformat(str(s)[:10])
def sha(path): return hashlib.sha256(Path(path).read_bytes()).hexdigest()

SCHEMA = '''create table if not exists observations(
id integer primary key, source text, product text, geography text, metric text, unit text,
observed_at text, value real, url text, retrieved_at text, raw_file text, raw_hash text,
coverage text, synthetic integer default 0)'''
def db(path):
    con=sqlite3.connect(path); con.execute(SCHEMA); con.commit(); return con
def insert(con, rows):
    con.executemany('insert into observations(source,product,geography,metric,unit,observed_at,value,url,retrieved_at,raw_file,raw_hash,coverage,synthetic) values (?,?,?,?,?,?,?,?,?,?,?,?,?)', rows); con.commit()
def read_rows(con, source=None):
    q='select source,product,geography,metric,unit,observed_at,value,url,retrieved_at,raw_file,raw_hash,coverage,synthetic from observations'
    return [dict(zip(['source','product','geography','metric','unit','observed_at','value','url','retrieved_at','raw_file','raw_hash','coverage','synthetic'],r)) for r in con.execute(q + (' where source=?' if source else ''), (() if not source else (source,)))]
def import_csv(con, path, source=None, synthetic=False):
    required={'product','metric','unit','observed_at','value'}; rows=[]
    with open(path,newline='',encoding='utf8') as f:
      for x in csv.DictReader(f):
       if not required <= set(x): raise ValueError('CSV requires '+','.join(sorted(required)))
       rows.append((source or x.get('source','csv'),x['product'].strip(),x.get('geography','US'),x['metric'],x['unit'],x['observed_at'],float(x['value']),x.get('url',''),now(),str(Path(path).resolve()),sha(path),x.get('coverage','watchlist/import'),int(synthetic)))
    insert(con,rows); return len(rows)

def import_google_trends(con, path, product=None, geography='US', synthetic=False):
    """Parse a native Trends CSV: metadata lines followed by Week/Day,term header."""
    lines=Path(path).read_text(encoding='utf-8-sig').splitlines(); start=next((i for i,x in enumerate(lines) if x.lower().startswith(('week,','day,'))),None)
    if start is None: raise ValueError('Google Trends export needs a Week or Day header')
    reader=csv.DictReader(lines[start:]); cols=reader.fieldnames or []
    if len(cols)<2: raise ValueError('Google Trends export needs a term column')
    term=product or cols[1].replace(': (United States)','').strip(); h=sha(path); rows=[]
    for x in reader:
      raw=x[cols[1]].split()[0]
      if raw in ('<1',''): continue
      rows.append(('google_trends',term,geography,'search_interest_index','index_0_100',x[cols[0]].split(' - ')[0],float(raw),'https://trends.google.com/trends/',now(),str(Path(path).resolve()),h,'single native export; watchlist',int(synthetic)))
    insert(con,rows); return len(rows)

def import_amazon_snapshot(con,path,synthetic=False):
    """Local authorized snapshot schema: product,observed_at,rank_change_24h,url[,geography]."""
    rows=[]; h=sha(path)
    with open(path,newline='',encoding='utf8') as f:
      for x in csv.DictReader(f): rows.append(('amazon_movers',x['product'],x.get('geography','US'),'sales_rank_change_24h','rank_positions',x['observed_at'],float(x['rank_change_24h']),x['url'],now(),str(Path(path).resolve()),h,'manual authorized snapshot; watchlist',int(synthetic)))
    insert(con,rows); return len(rows)

def windows(as_of):
    end=day(as_of); return {n:(end-timedelta(days=n),end,end-timedelta(days=2*n),end-timedelta(days=n)) for n in (7,30,365)}
def growth(series, start, end, prior_start, prior_end):
    by_day={}
    for x in series:
      d=day(x['observed_at'])
      if d in by_day and by_day[d]['value'] != x['value']: return None,'duplicate conflicting observation'
      by_day[d]=x
    series=list(by_day.values())
    current=[x['value'] for x in series if start <= day(x['observed_at']) < end]
    prior=[x['value'] for x in series if prior_start <= day(x['observed_at']) < prior_end]
    # Complete daily periods only: one observation for every day in each window.
    if len({day(x['observed_at']) for x in series if start<=day(x['observed_at'])<end}) != (end-start).days: return None,'incomplete current period'
    if len({day(x['observed_at']) for x in series if prior_start<=day(x['observed_at'])<prior_end}) != (prior_end-prior_start).days: return None,'incomplete comparison period'
    a,b=sum(current)/len(current),sum(prior)/len(prior)
    if b == 0: return None,'zero baseline'
    return (a-b)/b,'ok'
def seasonal(series, as_of):
    end=day(as_of); start=end-timedelta(days=730)
    by_day={}
    for x in series:
      d=day(x['observed_at'])
      if d in by_day and by_day[d]['value'] != x['value']: return None,'duplicate conflicting observation'
      by_day[d]=x
    series=list(by_day.values()); days={day(x['observed_at']) for x in series if start<=day(x['observed_at'])<end}
    if len(days)<700: return None,'insufficient history: need two full annual cycles'
    # Recurrence requires the same calendar month to be elevated in *both* complete years.
    vals=[x['value'] for x in series if start<=day(x['observed_at'])<end]; overall=sum(vals)/len(vals)
    target=end.month; yearly=[]
    for yr in (end.year-1,end.year-2):
      sample=[x['value'] for x in series if day(x['observed_at']).year==yr and day(x['observed_at']).month==target]
      if len(sample)<28: return None,'insufficient same-month observations for recurrence'
      yearly.append(sum(sample)/len(sample)/overall-1)
    if min(yearly)>0.10: return sum(yearly)/2,'recurring seasonal uplift: same calendar month >10% above two-year baseline'
    return sum(yearly)/2,'no evidenced recurring seasonal uplift'
def research(con, as_of, top_n):
    groups=defaultdict(list)
    for r in read_rows(con):
      # Census is explicitly macro context, never a candidate/product ranking input.
      if r['source'] != 'census': groups[(r['source'],r['product'],r['geography'],r['metric'],r['unit'])].append(r)
    candidates=[]
    for key,series in groups.items():
      # Google normalized series must be imported from one calibrated batch; never combine separately normalized pulls.
      coverage={x['coverage'] for x in series}
      if key[0]=='google_trends' and len(coverage)>1: continue
      d={'source':key[0],'product':key[1],'geography':key[2],'metric':key[3],'unit':key[4],'coverage':sorted(coverage),'evidence':[x['url'] for x in series if x['url']], 'periods':{}}
      for n,(a,b,c,e) in windows(as_of).items():
       v,status=growth(series,a,b,c,e); d['periods'][str(n)]={'growth':v,'status':status,'window':[str(a),str(b)],'prior_window':[str(c),str(e)]}
      d['seasonality']={'value':seasonal(series,as_of)[0],'status':seasonal(series,as_of)[1]}
      candidates.append(d)
    # Only rank compatible source/metric/unit groups. No global cross-source claim.
    ranked=defaultdict(list)
    for x in candidates:
      for p in ('7','30','365'):
       if x['periods'][p]['growth'] is not None: ranked[f"{x['source']}|{x['metric']}|{x['unit']}|{p}"].append(x)
    rankings={k:[x['product'] for x in sorted(v,key=lambda q:q['periods'][k.rsplit('|',1)[1]]['growth'],reverse=True)[:top_n]] for k,v in ranked.items()}
    return {'as_of':str(day(as_of)),'candidates':candidates,'rankings':rankings,'limitations':['Rankings are within compatible source/metric/unit groups only, never a global fastest-sellers list.','Google Trends is indexed search interest, not sales. Amazon rank movement is not sales growth. Census is category-level, not SKU evidence.','Discovery is seed/watchlist unless a provider explicitly supplies a documented universe.']}
