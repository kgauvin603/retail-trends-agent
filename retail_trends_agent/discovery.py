"""Provider-published rising queries, kept separate from calculated sales histories."""
import hashlib
import json
import re
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlparse, parse_qs

PERIODS = {'7': 'now 7-d', '30': 'today 1-m', '365': 'today 12-m'}


def fresh_capture_time(value):
    """Use one rolling 24-hour freshness rule for import and validation."""
    if not isinstance(value,str): raise ValueError('capture timestamp must be text')
    # Python 3.9 on OCI needs the explicit offset for ISO 8601's UTC Z suffix.
    captured = datetime.fromisoformat(value[:-1]+'+00:00' if value.endswith('Z') else value)
    if captured.tzinfo is None or captured.utcoffset() is None:
        raise ValueError('capture timestamp must include a timezone')
    captured = captured.astimezone(timezone.utc)
    age = (datetime.now(timezone.utc) - captured).total_seconds()
    if age < 0: raise ValueError('capture timestamp is in the future')
    if age > 86400: raise ValueError('snapshot expired; refresh browser capture')
    return captured


def parse_capture(capture):
    url = urlparse(capture['url']); query = parse_qs(url.query)
    if url.hostname != 'trends.google.com' or query.get('geo') != ['US'] or query.get('gprop') != ['froogle']:
        raise ValueError('capture must be US Google Shopping searches')
    period = capture['period']
    if query.get('date', ['today 12-m']) != [PERIODS[period]]: raise ValueError('period/filter mismatch')
    if query.get('cat') != ['18']: raise ValueError('Shopping category required')
    if capture.get('format') == 'serpapi_related_queries_v1':
        expected={'engine':'google_trends','data_type':'RELATED_QUERIES','q':'','cat':'18','geo':'US',
                  'gprop':'froogle','date':PERIODS[period],'hl':'en','tz':'0'}
        if capture['parameters']!=expected: raise ValueError('SerpApi scope mismatch')
        rows=[]; seen=set()
        for rank,item in enumerate(capture['rising'],1):
            term=item['query']; display=item['value']; numeric=item.get('extracted_value')
            if not isinstance(term,str) or not term.strip() or term.casefold() in seen: raise ValueError('invalid/duplicate query')
            seen.add(term.casefold())
            if display=='Breakout': growth=None
            elif isinstance(display,str) and re.fullmatch(r'\+[\d,]+%',display):
                growth=int(display[1:-1].replace(',',''))
                if type(numeric) not in (int,float) or numeric!=growth: raise ValueError('growth mismatch')
            else: raise ValueError('unexpected rising-query value')
            rows.append({'provider_rank':rank,'product':term,'growth_pct':growth,'display_growth':display,
                         'classification':capture.get('classifications',{}).get(term,'unreviewed')})
        return rows
    found = []
    for page in capture['pages']:
        for rank, term, value in re.findall(r'link Description: (\d+) (.+?) (\+[\d,]+%|Breakout), Value:', page):
            found.append({'provider_rank': int(rank), 'product': term,
                          'growth_pct': None if value == 'Breakout' else int(value[1:-1].replace(',', '')),
                          'display_growth': value, 'classification': capture.get('classifications', {}).get(term, 'unreviewed')})
    if not found: raise ValueError('no source query rows')
    ranks = [r['provider_rank'] for r in found]
    if len(set(ranks)) != len(ranks): raise ValueError('duplicate ranks')
    return sorted(found, key=lambda x: x['provider_rank'])


def load_discovery(base):
    """Fresh browser snapshots are an explicit import, never an unattended API claim."""
    groups = []; errors = []
    for path in sorted((Path(base) / 'data' / 'discovery').glob('*.json')):
        try:
            raw = path.read_bytes(); capture = json.loads(raw)
            fresh_capture_time(capture['retrieved_at'])
            rows = parse_capture(capture)
            groups.append({'period': capture['period'], 'url': capture['url'], 'retrieved_at': capture['retrieved_at'],
                           'raw_file': str(path), 'raw_hash': hashlib.sha256(raw).hexdigest(),
                           'metric': 'Google Shopping rising query search-interest change',
                           'scope': 'US, Shopping category, provider-returned rising queries; product filtering applied',
                           'rows': rows, 'automatic': False})
        except Exception as exc: errors.append(path.name + ': ' + str(exc))
    latest = {}
    for group in groups:
        if group['period'] not in latest or latest[group['period']]['retrieved_at'] < group['retrieved_at']:
            latest[group['period']] = group
    return {'status': 'imported' if latest else 'unavailable' if errors else 'unconfigured',
            'code': 'ok' if latest else 'stale_capture' if any('expired' in e for e in errors) else 'invalid_capture' if errors else 'not_configured', 'url': 'https://trends.google.com/trends/explore',
            'groups': list(latest.values()), 'errors': errors,
            'reason': 'Browser snapshot import; automatic weekly refresh requires an approved data connection.'}


def verify_discovery(groups, as_of):
    errors = []
    for group in groups:
        try:
            raw = Path(group['raw_file']).read_bytes(); capture = json.loads(raw)
            if hashlib.sha256(raw).hexdigest() != group['raw_hash']: raise ValueError('raw hash mismatch')
            if group['rows'] != parse_capture(capture): raise ValueError('query/rank/value mismatch')
            if any(group[k] != capture[k] for k in ('period', 'url', 'retrieved_at')): raise ValueError('provenance mismatch')
            captured = fresh_capture_time(capture['retrieved_at'])
            # A still-fresh capture may precede the report's UTC date by one day.
            # Do not relabel evidence as belonging to an unrelated report date.
            if not 0 <= (date.fromisoformat(as_of) - captured.date()).days <= 1:
                raise ValueError('capture outside report date window')
        except Exception as exc: errors.append('Discovery verification: ' + str(exc))
    return errors


def discover_names(calculation, source_status, top_n=10):
    names = []
    for group in source_status.get('google_shopping_discovery', {}).get('groups', []):
        for row in group['rows']:
            if row['classification'] == 'product' and row['product'] not in names: names.append(row['product'])
    for candidate in calculation.get('candidates', []):
        if any(p.get('status') == 'ok' for p in candidate.get('periods', {}).values()) and candidate['product'] not in names:
            names.append(candidate['product'])
    for row in source_status.get('amazon_bestsellers',{}).get('rows',[]):
        if row['product'] not in names: names.append(row['product'])
    return names[:top_n]
