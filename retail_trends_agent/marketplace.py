"""Amazon best-seller ranks, explicitly distinct from Movers & Shakers growth."""
from html.parser import HTMLParser
import re
import requests
from .core import now

URL='https://www.amazon.com/gp/bestsellers/kitchen'


class ProductCards(HTMLParser):
    def __init__(self):
        super().__init__(); self.rows=[]; self.card=None; self.depth=0; self.rank_text=False

    def handle_starttag(self, tag, attrs):
        attrs=dict(attrs)
        if tag=='div':
            if self.card is None and attrs.get('id','').startswith('p13n-asin-index-'):
                self.card={}; self.depth=1
            elif self.card is not None: self.depth+=1
        if self.card is None: return
        if re.fullmatch(r'[A-Z0-9]{10}',attrs.get('data-asin','')): self.card['asin']=attrs['data-asin']
        if tag=='img' and attrs.get('alt') and 'product' not in self.card: self.card['product']=attrs['alt']
        if tag=='span' and 'zg-bdg-text' in attrs.get('class','').split(): self.rank_text=True

    def handle_data(self, text):
        if self.card is not None and self.rank_text and re.fullmatch(r'#\d+',text.strip()): self.card['rank']=int(text.strip()[1:])

    def handle_endtag(self, tag):
        if tag=='span': self.rank_text=False
        if self.card is not None and tag=='div':
            self.depth-=1
            if self.depth==0:
                if all(k in self.card for k in ('asin','product','rank')): self.rows.append(self.card)
                self.card=None


def parse_best_sellers(html):
    parser=ProductCards(); parser.feed(html)
    rows=sorted(parser.rows,key=lambda row:row['rank'])
    if not rows: raise ValueError('no product rank records')
    if len({r['rank'] for r in rows})!=len(rows): raise ValueError('duplicate rank records')
    return rows


def collect_best_sellers(rawdir):
    from .providers import _raw
    try:
        response=requests.get(URL,timeout=20,headers={'User-Agent':'retail-trends-agent/0.1'}); response.raise_for_status()
        from .amazon_movers import access_challenge
        if access_challenge(response.text):
            return {'status':'blocked','url':URL,'reason':'Access challenge; collection stopped.'}
        rows=parse_best_sellers(response.text)
        path,digest=_raw(rawdir,'amazon-best-sellers-kitchen',response.content)
        return {'status':'collected','url':URL,'retrieved_at':now(),'raw_file':str(path),'raw_hash':digest,
                'rows':rows,'category':'Kitchen & Dining','geography':'US',
                'scope':'Current Amazon category best-seller rank; not 24-hour movers or weekly sales growth'}
    except Exception as exc: return {'status':'unavailable','url':URL,'reason':type(exc).__name__+': no verified product ranks collected'}


def verify_best_sellers(value):
    if value.get('status')!='collected': return []
    from pathlib import Path
    import hashlib
    from datetime import datetime, timezone
    try:
        raw=Path(value['raw_file']).read_bytes()
        if hashlib.sha256(raw).hexdigest()!=value['raw_hash']: raise ValueError('hash mismatch')
        if parse_best_sellers(raw.decode('utf-8'))!=value['rows']: raise ValueError('rank/product mismatch')
        if value['url']!=URL or value['category']!='Kitchen & Dining' or value['geography']!='US': raise ValueError('scope mismatch')
        age=(datetime.now(timezone.utc)-datetime.fromisoformat(value['retrieved_at'])).total_seconds()
        if not 0<=age<=86400: raise ValueError('stale ranks')
    except Exception as exc: return ['Amazon Best Sellers: '+str(exc)]
    return []
