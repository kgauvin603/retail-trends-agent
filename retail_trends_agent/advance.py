"""Public Census MARTS downloads: advance estimates, not the lagging MRTS file."""
import hashlib
import re
from datetime import date
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

import requests

from .core import insert, now

INDEX = 'https://www.census.gov/retail/marts/www/timeseries.html'


class Links(HTMLParser):
    def __init__(self):
        super().__init__(); self.links = []; self.href = None; self.label = []

    def handle_starttag(self, tag, attrs):
        if tag == 'a': self.href = dict(attrs).get('href'); self.label = []

    def handle_data(self, data):
        if self.href: self.label.append(data)

    def handle_endtag(self, tag):
        if tag == 'a' and self.href:
            self.links.append((self.href, ''.join(self.label).strip()))
            self.href = None


def parse_series(text):
    """Parse only SALES above SEASONAL FACTORS; retain exact source line/month."""
    result = []
    for line_no, line in enumerate(text.splitlines(), 1):
        if 'SEASONAL FACTORS' in line.upper(): break
        cells = line.split()
        if not cells or not re.fullmatch(r'(19|20)\d{2}', cells[0]): continue
        if len(cells) > 13: raise ValueError('unexpected month columns')
        for month, value in enumerate(cells[1:], 1):
            if value in ('NA', 'N/A', '(NA)', '(S)', '*'): continue
            if not re.fullmatch(r'\d+', value): raise ValueError('unexpected sales value')
            result.append({'period': date(int(cells[0]), month, 1).isoformat(),
                           'value': float(value), 'line': line_no, 'month_column': month})
    if not result: raise ValueError('no sales observations')
    return result


def collect_advance(rawdir, con=None):
    from .providers import _raw
    fetched = now(); samples = []; errors = []; count = 0
    try:
        response = requests.get(INDEX, timeout=20); response.raise_for_status()
        parser = Links(); parser.feed(response.text)
        links = [(urljoin(INDEX, u), label) for u, label in parser.links
                 if re.search(r'/adv[^/]+\.txt$', urljoin(INDEX, u), re.I)
                 and urlparse(urljoin(INDEX, u)).hostname == 'www.census.gov']
        if not links: raise ValueError('advance download links missing')
    except Exception as exc:
        return {'status': 'unavailable', 'url': INDEX, 'reason': type(exc).__name__, 'retrieved_at': fetched}
    for url, label in dict(links).items():
        try:
            response = requests.get(url, timeout=15); response.raise_for_status()
            values = parse_series(response.text)
            path, digest = _raw(rawdir, 'census-advance-' + url.rsplit('/', 1)[-1], response.content)
            by_date = {v['period']: v['value'] for v in values}; latest = max(by_date)
            year, month = map(int, latest[:7].split('-'))
            previous = date(year - (month == 1), 12 if month == 1 else month - 1, 1).isoformat()
            prior_year = date(year - 1, month, 1).isoformat()
            sample = dict(next(v for v in values if v['period'] == latest), category=label,
                          adjustment='seasonally_adjusted', url=url, raw_file=str(path), raw_hash=digest,
                          previous_period=previous, previous_value=by_date.get(previous),
                          prior_year_period=prior_year, prior_year_value=by_date.get(prior_year))
            for key, period in [('mom_pct', previous), ('yoy_pct', prior_year)]:
                sample[key] = (by_date[latest] / by_date[period] - 1) * 100 if by_date.get(period) else None
            samples.append(sample)
            if con:
                insert(con, [('census', 'category:' + label, 'US', 'advance_monthly_sales_seasonally_adjusted',
                              'million_usd', v['period'], v['value'], url, fetched, str(path), digest,
                              'Census MARTS advance series; macro category context only', 0) for v in values])
            count += len(values)
        except Exception as exc:
            errors.append({'category': label, 'reason': type(exc).__name__})
    return {'status': 'collected' if samples and not errors else 'partial' if samples else 'unavailable',
            'url': INDEX, 'official_page': 'https://www.census.gov/retail/sales.html',
            'retrieved_at': fetched, 'series': 'MARTS advance', 'latest_period': max((x['period'] for x in samples), default=None),
            'sample_cells': samples, 'observations_inserted': count, 'errors': errors,
            'scope': 'US category context; millions USD; seasonally adjusted, not inflation adjusted; not product sales'}


def verify_samples(samples):
    from pathlib import Path
    errors = []
    for s in samples:
        try:
            raw = Path(s['raw_file']).read_bytes()
            if hashlib.sha256(raw).hexdigest() != s['raw_hash']: raise ValueError('hash mismatch')
            values = parse_series(raw.decode('utf-8-sig')); by_date = {v['period']: v for v in values}
            point = by_date[s['period']]
            if s['period'] != max(by_date): raise ValueError('latest period mismatch')
            if any(s[k] != point[k] for k in ('value', 'line', 'month_column')): raise ValueError('source value mismatch')
            for key, period_key, value_key in [('mom_pct', 'previous_period', 'previous_value'), ('yoy_pct', 'prior_year_period', 'prior_year_value')]:
                prior = by_date.get(s[period_key], {}).get('value')
                expected = (point['value'] / prior - 1) * 100 if prior else None
                if s.get(value_key) != prior or s.get(key) != expected: raise ValueError('comparison mismatch')
        except Exception as exc: errors.append('Census advance evidence invalid: ' + str(exc))
    return errors
