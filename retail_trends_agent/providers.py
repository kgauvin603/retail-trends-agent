"""Compliant collectors: public Census API; CSV imports for sources without configured supported access."""
import json, time, os, hashlib, re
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
       return {'status':'manual_download_required','reason':'CENSUS_API_KEY absent; official tabular download discovered but XLS/XLSX requires explicit download/conversion to documented CSV','official_page':fallback,'download_links':links[:5],'retrieved_at':now()}
      except requests.RequestException as e: return {'status':'unavailable','reason':'CENSUS_API_KEY absent; official tabular fallback page unavailable: '+str(e),'official_page':fallback,'retrieved_at':now()}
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
