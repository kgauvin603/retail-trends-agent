"""Compliant collectors: public Census API; CSV imports for sources without configured supported access."""
import json, time, os, hashlib, re, csv, io, xml.etree.ElementTree as ET
from pathlib import Path
import requests
from .core import now, insert

SOURCES={
'census':{'status':'public_download','url':'https://www.census.gov/retail/marts/www/timeseries.html','metric':'advance monthly sales, millions USD','cadence':'monthly; official Census release schedule','scope':'US category context; not SKU-level'},
'amazon_bestsellers':{'status':'public_collector','url':'https://www.amazon.com/gp/bestsellers/kitchen','metric':'current category best-seller rank','cadence':'snapshot each run','scope':'US Kitchen & Dining; not growth or a global retail ranking'},
'google_shopping_discovery':{'status':'browser_import','url':'https://trends.google.com/trends/explore','metric':'provider-published rising product-query search interest','cadence':'fresh capture required; expires after 24 hours','scope':'US Shopping category, Google Shopping search; 7 days, month, 12 months'},
'helium10':{'status':'browser_import','url':'https://www.helium10.com/tools/free/amazon-trending-products/','metric':'estimated monthly units and revenue','cadence':'fresh browser capture','scope':'free tool limited; official MCP requires Diamond and OAuth'},
'pinterest':{'status':'browser_import','url':'https://trends.pinterest.com/','metric':'Pin-save spotlight topic interest','cadence':'source-defined windows','scope':'early-interest context, not SKU sales'},
'tiktok':{'status':'not_connected','url':'https://ads.tiktok.com/creative/creativeCenter/trends','metric':'hashtag and video engagement','cadence':'source-defined windows','scope':'product-ranking access not established'},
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
  return {'status':'unavailable','url':url,'raw_file':str(p),'raw_hash':h,'retrieved_at':now(),'observations_inserted':0,'reason':'Page retrieved, but no verified product rank records were extracted. This is not a working product-data connection.','semantics':'24-hour rank-change only; never multi-day sales growth'}
 except Exception as e: return {'status':'blocked','url':url,'reason':type(e).__name__,'retrieved_at':now()}
def collect_census(rawdir, con=None):
    from .advance import collect_advance
    return collect_advance(rawdir, con)
