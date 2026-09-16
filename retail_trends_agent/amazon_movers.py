"""Conservative public Movers & Shakers parser and typed collection diagnostics."""
import hashlib
import re
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
import requests
from .core import now

URL = 'https://www.amazon.com/gp/movers-and-shakers/kitchen'
CATEGORY = 'Kitchen & Dining'


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hidden = 0; self.text = []; self.challenge = False
        self.card = None; self.depth = 0; self.cards = []; self.card_tag = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ('script', 'style'): self.hidden += 1
        if tag == 'form' and '/errors/validateCaptcha' in attrs.get('action', ''): self.challenge = True
        if tag == 'input' and attrs.get('id', '').lower() == 'captchacharacters': self.challenge = True
        if self.hidden: return
        root = (tag == 'div' and attrs.get('id', '').startswith('p13n-asin-index-')) or (tag == 'li' and 'zg-item-immersion' in attrs.get('class', '').split())
        if self.card is None and root:
            self.card = {'text': []}; self.card_tag = tag; self.depth = 1
        elif self.card is not None and tag == self.card_tag: self.depth += 1
        if self.card is None: return
        asin = attrs.get('data-asin', '')
        link = re.search(r'/(?:dp|gp/product)/([A-Z0-9]{10})(?:[/?]|$)', attrs.get('href', ''))
        if re.fullmatch(r'[A-Z0-9]{10}', asin): self.card['asin'] = asin
        elif link: self.card.setdefault('asin', link.group(1))
        if tag == 'img' and attrs.get('alt'): self.card.setdefault('product', attrs['alt'].strip())

    def handle_data(self, data):
        if self.hidden: return
        if data.strip(): self.text.append(data.strip())
        if self.card is not None: self.card['text'].append(data.strip())

    def handle_endtag(self, tag):
        if tag in ('script', 'style'):
            self.hidden = max(0, self.hidden - 1); return
        if self.hidden: return
        if self.card is not None and tag == self.card_tag:
            self.depth -= 1
            if self.depth == 0: self.cards.append(self.card); self.card = None


def access_challenge(html):
    page = Page(); page.feed(html)
    return page.challenge or bool(re.search(r'\brobot check\b|enter the characters you see below|type the characters you see in this image', ' '.join(page.text), re.I))


def parse_movers(html):
    page = Page(); page.feed(html)
    text = ' '.join(page.text)
    if access_challenge(html): return 'access_challenge', []
    if not page.cards:
        if re.search(r'no movers and shakers available in this category', text, re.I): return 'source_empty', []
        return ('empty_response' if 'Movers & Shakers' in text else 'unexpected_page'), []
    rows = []
    for card in page.cards:
        body = ' '.join(card['text'])
        rank = re.search(r'#\s*(\d+)', body)
        change = re.search(r'([\d,]+(?:\.\d+)?)\s*%', body)
        movement = re.search(r'Sales rank\s*:\s*([\d,]+)\s*\(\s*was\s*([\d,]+)\s*\)', body, re.I)
        if not all((card.get('asin'), card.get('product'), rank, change, movement)): return 'parse_error', []
        current, previous = (int(x.replace(',', '')) for x in movement.groups())
        displayed = float(change.group(1).replace(',', ''))
        if current <= 0 or previous <= current or abs((previous/current-1)*100-displayed) > 1: return 'invalid_rank_change', []
        rows.append({'asin':card['asin'], 'product':card['product'], 'mover_rank':int(rank.group(1)),
                     'current_sales_rank':current, 'previous_sales_rank':previous, 'rank_increase_pct':displayed})
    if len({x['asin'] for x in rows}) != len(rows) or len({x['mover_rank'] for x in rows}) != len(rows): return 'duplicate_products', []
    rows.sort(key=lambda x:x['mover_rank'])
    if [x['mover_rank'] for x in rows] != list(range(1, len(rows)+1)): return 'incomplete_ranking', []
    return 'ok', rows


MESSAGES = {
 'ok':'Product ranks and 24-hour movement parsed and checked.',
 'access_challenge':'Amazon returned an access challenge; collection stopped.',
 'source_empty':'Amazon explicitly reports no movers in this category.',
 'empty_response':'Amazon returned a page shell without product records.',
 'unexpected_page':'Response is not a recognized Movers & Shakers page.',
 'parse_error':'Product cards were present but required rank fields could not be parsed.',
 'invalid_rank_change':'Displayed movement does not agree with current and previous ranks.',
 'duplicate_products':'Duplicate product or rank records were rejected.',
 'incomplete_ranking':'The returned ranking is incomplete.',
 'timeout':'The source request timed out.', 'network_error':'The source request failed.',
 'http_error':'Amazon returned an unsuccessful HTTP response.',
 'unexpected_redirect':'Amazon redirected outside the requested source.',
}


def collect_movers(rawdir, transport=None):
    from .providers import _raw
    result = {'url':URL, 'retrieved_at':now(), 'category':CATEGORY, 'geography':'US',
              'metric':'sales_rank_change', 'window_hours':24, 'automatic':True, 'rows':[],
              'scope':'US Kitchen & Dining; 24-hour rank movement, not sales growth', 'retryable':False}
    try:
        response = (transport or requests.get)(URL, timeout=20, headers={'User-Agent':'retail-trends-agent/0.1'})
        result['http_status'] = response.status_code
        path, digest = _raw(rawdir, 'amazon-movers-kitchen', response.content)
        result.update(raw_file=str(path), raw_hash=digest, response_bytes=len(response.content))
        if response.status_code != 200:
            code = 'http_error'; result['retryable'] = response.status_code in (500,502,503,504)
        elif response.url.split('?')[0].rstrip('/') != URL: code = 'unexpected_redirect'
        else: code, result['rows'] = parse_movers(response.text)
    except requests.Timeout: code = 'timeout'; result['retryable'] = True
    except requests.RequestException: code = 'network_error'; result['retryable'] = True
    result.update(status='collected' if code=='ok' else 'blocked' if code=='access_challenge' else 'empty' if code=='source_empty' else 'unavailable',
                  code=code, reason=MESSAGES[code], records=len(result['rows']))
    return result


def verify_movers(value):
    if value.get('status') != 'collected': return [] if not value.get('rows') else ['Uncollected Amazon mover rows are not evidence.']
    try:
        raw = Path(value['raw_file']).read_bytes()
        if hashlib.sha256(raw).hexdigest()!=value['raw_hash']: raise ValueError('hash mismatch')
        code, rows = parse_movers(raw.decode('utf-8'))
        if code!='ok' or not rows or rows!=value['rows']: raise ValueError('product/rank mismatch')
        if value['url']!=URL or value['category']!=CATEGORY or value['geography']!='US' or value['window_hours']!=24: raise ValueError('scope mismatch')
        age = (datetime.now(timezone.utc)-datetime.fromisoformat(value['retrieved_at'])).total_seconds()
        if not 0<=age<=86400: raise ValueError('stale evidence')
    except (KeyError, ValueError, OSError) as exc: return ['Amazon Movers & Shakers: '+str(exc)]
    return []
