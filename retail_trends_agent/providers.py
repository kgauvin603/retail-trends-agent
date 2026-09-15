"""Compliant collectors: public Census API; CSV imports for sources without configured supported access."""
import json, time, os, hashlib, re, csv, io, xml.etree.ElementTree as ET
from pathlib import Path
import requests
from .core import now, insert

SOURCES={
'census':{'status':'available','url':'https://api.census.gov/data/timeseries/eits/mrtsadv.html','metric':'monthly sales, millions USD','cadence':'monthly; advance estimates about 9 working days after month-end','scope':'US category context; not SKU-level'},
'google_trends':{'status':'import_only','url':'https://trends.google.com/trends/','metric':'indexed search interest (0-100 within an export)','cadence':'user-export dependent','scope':'CSV import required: do not automate undocumented endpoints or bypass access controls'},
'amazon_movers':{'status':'import_only','url':'https://www.amazon.com/gp/movers-and-shakers','metric':'24-hour sales-rank change','cadence':'daily page snapshot','scope':'CSV import only unless authorized supported access; a single day cannot establish longer trends'},
'circana':{'status':'configured_csv_only','url':'https://www.circana.com/','metric':'licensed POS/import-defined','cadence':'license-defined','scope':'requires existing credential or CSV, never purchased'},
'niq':{'status':'configured_csv_only','url':'https://nielseniq.com/','metric':'licensed POS/import-defined','cadence':'license-defined','scope':'requires existing credential or CSV, never purchased'},
'similarweb':{'status':'configured_csv_only','url':'https://developers.similarweb.com/','metric':'digital traffic/intelligence, not actual POS','cadence':'plan/API-defined','scope':'requires existing credential or CSV'} }
def doctor(): return SOURCES
def _raw(rawdir,name,content):
 p=Path(rawdir)/f'{name}-{now().replace(":","")}.bin'; p.parent.mkdir(parents=True,exist_ok=True); p.write_bytes(content); return p,hashlib.sha256(content).hexdigest()
def collect_google_rss(rawdir):
 """Public Trending Now RSS: discovery only, never sales or historical trend proof."""
 url='https://trends.google.com/trending/rss?geo=US'
 try:
  r=requests.get(url,timeout=15,headers={'User-Agent':'retail-trends-agent/0.1 contact: research'}); r.raise_for_status(); root=ET.fromstring(r.content); p,h=_raw(rawdir,'google-trending-rss',r.content)
  terms=[]
  for item in root.findall('.//item'):
   title=(item.findtext('title') or '').strip()
   if title: terms.append({'term':title,'classification':'fresh search/news discovery signal; not retail sales or comparable ranking','url':item.findtext('link') or url})
  return {'status':'collected','url':url,'raw_file':str(p),'raw_hash':h,'retrieved_at':now(),'discovery_signals':terms[:50],'excluded_from_rankings':True}
 except Exception as e: return {'status':'blocked','url':url,'reason':type(e).__name__,'retrieved_at':now()}
def collect_google_historical(rawdir, con, products, geography='US'):
 """Official Trends API alpha only; no undocumented UI endpoint is automated."""
 key=os.getenv('GOOGLE_TRENDS_API_KEY') or os.getenv('GOOGLE_TRENDS_ACCESS_TOKEN')
 if not key:
  return {'status':'unconfigured','url':'https://developers.google.com/search/apis/trends','reason':'official Trends API is alpha; no GOOGLE_TRENDS_API_KEY or GOOGLE_TRENDS_ACCESS_TOKEN configured','required_access':'approved Google Trends API alpha credential and documented endpoint access','tracked_candidates':products,'geography':geography}
 return {'status':'blocked','url':'https://developers.google.com/search/apis/trends','reason':'configured alpha credential detected but no published stable endpoint contract is hardcoded; supply documented approved endpoint configuration','tracked_candidates':products,'geography':geography}
def collect_amazon_movers(rawdir):
 url='https://www.amazon.com/gp/movers-and-shakers'
 try:
  r=requests.get(url,timeout=15,headers={'User-Agent':'retail-trends-agent/0.1 research contact'}); r.raise_for_status()
  if 'robot' in r.text.lower() or 'captcha' in r.text.lower(): return {'status':'blocked','url':url,'reason':'access-control response; no bypass attempted','retrieved_at':now()}
  p,h=_raw(rawdir,'amazon-movers',r.content)
  return {'status':'collected_snapshot','url':url,'raw_file':str(p),'raw_hash':h,'retrieved_at':now(),'observations_inserted':0,'semantics':'24-hour rank-change page snapshot; parser intentionally does not infer sales or multi-day growth'}
 except Exception as e: return {'status':'blocked','url':url,'reason':type(e).__name__,'retrieved_at':now()}
def collect_census(rawdir, con=None):
    # Census examples now require a free API key; never scrape the release page as a substitute.
    key=os.getenv('CENSUS_API_KEY')
    if not key:
      # Official MRTS page exposes an Excel time-series download. Discover and report it rather
      # than scrape a presentation page; stdlib cannot safely parse legacy XLS, so user download/import remains explicit.
      fallback='https://www.census.gov/econ/currentdata/?program=MRTS'
      try:
       page=requests.get(fallback,timeout=15,headers={'User-Agent':'retail-trends-agent/0.1'}); page.raise_for_status()
       links=re.findall(r'https?[^"\']+?\.xls[x]?',page.text,re.I)
       xls='https://www.census.gov/retail/mrts/www/mrtssales92-present.xls'
       data=requests.get(xls,timeout=30,headers={'User-Agent':'retail-trends-agent/0.1 contact: research'}); data.raise_for_status(); p,h=_raw(rawdir,'census-mrts-sales',data.content)
       if data.content[:2]==b'PK':
        import openpyxl
        book=openpyxl.load_workbook(io.BytesIO(data.content),read_only=True,data_only=True)
        sheets=list(book.worksheets)
       else: raise ValueError('unsupported Census workbook format')
       from openpyxl.utils import get_column_letter
       rows=[]; refs=[]
       for sheet in sheets:
        matrix=list(sheet.iter_rows(values_only=True)); headers=matrix[4] if len(matrix)>4 else []
        periods={i:__import__('datetime').datetime.strptime(re.sub(r'\(p\)','',str(v)).replace('.','').strip(),'%b %Y').date().isoformat() for i,v in enumerate(headers) if isinstance(v,str) and re.match(r'^[A-Z][a-z]+\.? \d{4}',v)}
        mode=None
        for rix,row in enumerate(matrix):
         label=str(row[1]).strip() if len(row)>1 and row[1] else ''
         if label in ('NOT ADJUSTED','SEASONALLY ADJUSTED'): mode=label.lower().replace(' ','_'); continue
         if not mode or not label or label.startswith('('): continue
         code=str(row[0]).strip() if row and row[0] not in (None,'') else 'aggregate'
         for cix,period in periods.items():
          if cix<len(row) and isinstance(row[cix],(int,float)):
           rows.append(('census','category:'+code+' '+label,'US','monthly_retail_sales_'+mode,'million_usd',period,float(row[cix]),xls,now(),str(p),h,'Official Census MRTS macro category context; not SKU/product',0)); refs.append({'sheet':sheet.title,'cell':get_column_letter(cix+1)+str(rix+1),'period':period,'value':float(row[cix]),'category':label,'adjustment':mode})
       if con and rows: insert(con,rows)
       latest=max(x['period'] for x in refs); samples=[x for x in refs if x['period']==latest][:3]
       return {'status':'collected','official_page':fallback,'url':xls,'raw_file':str(p),'raw_hash':h,'retrieved_at':now(),'observations_inserted':len(rows),'latest_period':latest,'sample_cells':samples,'scope':'macro category context only; units millions USD; adjusted and not-adjusted separated'}
      except Exception as e: return {'status':'unavailable','reason':'CENSUS fallback failed: '+type(e).__name__,'official_page':fallback,'retrieved_at':now()}
    url='https://api.census.gov/data/timeseries/eits/mrtsadv?get=data_type_code,time_slot_id,seasonally_adj,category_code,cell_value,error_data&for=us:*&time=from+2024-01&key='+key
    err=None
    for i in range(3):
      try:
       r=requests.get(url,timeout=15,headers={'User-Agent':'retail-trends-agent/0.1 (research)' }); r.raise_for_status()
       if 'text/html' in r.headers.get('content-type','') or not r.content.lstrip().startswith(b'['): raise requests.RequestException('provider did not return JSON data')
       p=Path(rawdir)/f'census-{now().replace(":","")}.json'; p.write_bytes(r.content)
       safe_url=url.split('&key=')[0]+'&key=[redacted]'
       payload=r.json(); header=payload[0]; values=[dict(zip(header,x)) for x in payload[1:]]; inserted=0
       if con:
        rows=[]; h=hashlib.sha256(r.content).hexdigest()
        for x in values:
         try: value=float(x['cell_value'])
         except (KeyError,ValueError): continue
         # Category-code observations are explicitly category context, not product/SKU claims.
         rows.append(('census','category:'+x.get('category_code','unknown'),'US','monthly_retail_sales_'+x.get('data_type_code','unknown'),'million_usd',x.get('time',x.get('time_slot_date'))+'-01',value,safe_url,now(),str(p),h,'Census category context; not SKU/product',0))
        insert(con,rows); inserted=len(rows)
       return {'status':'collected','raw_file':str(p),'raw_hash':hashlib.sha256(r.content).hexdigest(),'url':safe_url,'retrieved_at':now(),'bytes':len(r.content),'observations_inserted':inserted}
      except requests.RequestException as e: err=str(e); time.sleep(.5*(i+1))
    return {'status':'unavailable','reason':err,'url':url,'retrieved_at':now()}
