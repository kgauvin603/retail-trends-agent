"""Optional public editorial context. Never product-ranking or sales evidence."""
import hashlib
import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone, date
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit
import requests
from .scrapers import collector_lock, read_cache, save, evidence, timestamp
from .discovery import fresh_capture_time

SOURCES = {
    'think_with_google': {'label':'Think with Google','url':'https://business.google.com/us/think/consumer-insights/',
                          'index':'https://business.google.com/sitemaps/twg/sitemap.xml'},
    'coresight': {'label':'Coresight Research','url':'https://coresight.com/free-retail-industry-reports/',
                 'index':'https://coresight.com/free-retail-industry-reports/'},
}
MAX_ARTICLES = 3
MAX_ATTEMPTS = 5
MAX_AGE_DAYS = 365
RELEVANT = re.compile(r'retail|shop|consumer|holiday|grocery|beauty|apparel|fashion|season|gift|wellness',re.I)
GATE = re.compile(r'(?:log\s?in|sign\s?in|register|subscribe).{0,45}(?:read|access|view|continue)|(?:premium|paid) (?:members|subscribers) only|unlock (?:the|this|full) report',re.I)
VOID = {'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'}


def clean(text): return re.sub(r'\s+',' ',text).strip()


def allowed(name,url,article=False):
    try:
        p=urlsplit(url); port=p.port
    except (ValueError,TypeError):return False
    if p.scheme!='https' or p.username or p.password or port not in (None,443) or p.query or p.fragment:return False
    if name=='think_with_google':
        return p.hostname=='business.google.com' and bool(re.fullmatch(r'/us/think/[a-z-]+/[a-z0-9-]+/?',p.path) if article else p.path.startswith(('/us/think/','/sitemaps/twg/')))
    return name=='coresight' and p.hostname=='coresight.com' and bool(re.fullmatch(r'/research/[a-z0-9-]+/?',p.path) if article else p.path.startswith(('/research/','/free-retail-industry-reports/')))


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack=[]; self.meta={}; self.canonical=None; self.links=[]; self.paragraphs=[]; self.paragraph=None; self.body=[]; self.ld=[]; self.script=[]; self.h1=[]
    def handle_starttag(self,tag,attrs):
        a=dict(attrs); inherited=self.stack[-1][1:] if self.stack else (False,False)
        scope=inherited[0] or tag in ('main','article') or 'entry-content' in a.get('class','').split()
        hidden=inherited[1] or tag in ('script','style','nav','footer','header','noscript') or 'hidden' in a or a.get('aria-hidden')=='true' or bool(re.search(r'display\s*:\s*none',a.get('style','')))
        if tag=='link' and a.get('rel')=='canonical':self.canonical=a.get('href')
        if tag=='meta':self.meta[a.get('property',a.get('name',''))]=a.get('content','')
        if tag=='a' and a.get('href'):self.links.append(a['href'])
        if tag=='script' and a.get('type')=='application/ld+json':self.script=[]
        elif tag=='script':self.script=None
        if tag=='p' and scope and not hidden:self.paragraph=[]
        if tag not in VOID:self.stack.append((tag,scope,hidden))
    def handle_endtag(self,tag):
        if tag=='p' and self.paragraph is not None:
            value=clean(' '.join(self.paragraph))
            if len(value)>=50:self.paragraphs.append(value)
            self.paragraph=None
        if tag=='script' and self.script is not None:
            try:self.ld.append(json.loads(''.join(self.script)))
            except ValueError:pass
            self.script=None
        for i in range(len(self.stack)-1,-1,-1):
            if self.stack[i][0]==tag:self.stack=self.stack[:i];break
    def handle_data(self,text):
        if self.stack and self.stack[-1][0]=='script' and self.script is not None:self.script.append(text)
        if not self.stack or self.stack[-1][2]:return
        if self.stack[-1][1]:self.body.append(text)
        if self.paragraph is not None:self.paragraph.append(text)
        if any(x[0]=='h1' for x in self.stack):self.h1.append(text)


def objects(value):
    if isinstance(value,dict):
        yield value
        for v in value.values():yield from objects(v)
    elif isinstance(value,list):
        for v in value:yield from objects(v)


def parse_article(name,url,html,as_of):
    if not allowed(name,url,True):raise ValueError('unexpected_url')
    p=Page();p.feed(html)
    if p.canonical:
        canonical=urljoin(url,p.canonical)
        if not allowed(name,canonical,True):raise ValueError('unexpected_canonical_url')
        url=canonical
    if GATE.search(clean(' '.join(p.body))):raise ValueError('registration_or_subscription_required')
    article=next((o for o in objects(p.ld) if o.get('@type') in ('Article','NewsArticle','BlogPosting')), {})
    if any(o.get('isAccessibleForFree') in (False,'false') for o in objects(p.ld)):raise ValueError('registration_or_subscription_required')
    published=p.meta.get('article:published_time') or article.get('datePublished','')
    try:published=date.fromisoformat(published[:10]);age=(date.fromisoformat(as_of[:10])-published).days
    except (ValueError,TypeError):raise ValueError('publication_date_missing')
    if age<0 or age>MAX_AGE_DAYS:raise ValueError('publication_outside_window')
    title=clean(' '.join(p.h1)) or p.meta.get('og:title') or article.get('headline','')
    paragraphs=[x for x in p.paragraphs if not re.search(r'cookies|privacy policy|all rights reserved|contactus@|subscribe to',x,re.I)]
    body=clean(' '.join(dict.fromkeys(paragraphs)))
    if not title or len(body)<150:raise ValueError('public_article_text_unavailable')
    return {'id':hashlib.sha256(url.encode()).hexdigest()[:16], 'title':title[:240], 'url':url,
            'published_at':published.isoformat(),'excerpt':body[:900], 'access':'public_excerpt',
            'geography':'not_verified','study_period':'not_verified','metric':'editorial_context',
            'scope':'Publicly accessible editorial context; publication date is not the study period. Not product sales or a weekly ranking.'}


class FetchError(Exception): pass


def fetch(name,url,transport):
    for _ in range(4):
        if not allowed(name,url):raise FetchError('unexpected_url')
        with transport.get(url,timeout=15,allow_redirects=False,stream=True,headers={'User-Agent':'RetailTrendsResearch/0.1'}) as response:
            if response.status_code in (301,302,303,307,308):
                url=urljoin(url,response.headers.get('Location',''));continue
            if response.status_code in (401,403):raise FetchError('access_denied')
            if response.status_code==429:raise FetchError('rate_limited')
            if response.status_code!=200:raise FetchError('http_error')
            chunks=[];size=0
            for chunk in response.iter_content(65536):
                size+=len(chunk)
                if size>5_000_000:raise FetchError('response_too_large')
                chunks.append(chunk)
            return url,b''.join(chunks).decode('utf-8',errors='replace')
    raise FetchError('redirect_limit')


def discover(name,transport):
    url,html=fetch(name,SOURCES[name]['index'],transport)
    if name=='coresight':
        p=Page();p.feed(html)
        return list(dict.fromkeys(urljoin(url,u) for u in p.links if allowed(name,urljoin(url,u),True)))[:MAX_ATTEMPTS]
    root=ET.fromstring(html);ns={'s':'http://www.sitemaps.org/schemas/sitemap/0.9'}
    pages=[x.text for x in root.findall('s:sitemap/s:loc',ns)][:2] if root.tag.endswith('sitemapindex') else []
    documents=[html] if not pages else [fetch(name,u,transport)[1] for u in pages]
    candidates=[]
    for document in documents:
        for item in ET.fromstring(document).findall('s:url',ns):
            u=item.findtext('s:loc','',ns)
            if allowed(name,u,True) and RELEVANT.search(urlsplit(u).path.rstrip('/').split('/')[-1]):candidates.append((item.findtext('s:lastmod','',ns),u))
    # Sitemap lastmod is often the site migration date, not article publication.
    year=str(datetime.now(timezone.utc).year)
    def priority(item):
        modified,u=item
        return (year in u, 'holiday' in u and 'playbook' in u, modified, u)
    return list(dict.fromkeys(u for _,u in sorted(candidates,key=priority,reverse=True)))[:MAX_ATTEMPTS]


def collect_editorial(base,name,cfg,transport=requests):
    spec=SOURCES[name]
    common={'provider':name,'url':spec['url'],'automatic':True,'optional':True,'rows':[],
            'record_type':'research_articles','retryable':False,'excluded_from_rankings':True}
    if name not in cfg.get('optional_research_sources',[]):return {**common,'status':'unconfigured','code':'disabled'}
    with collector_lock(base,'editorial-'+name) as root:
        path=root/('editorial-'+name+'.json');cache=read_cache(path,3600)
        if cache and not verify_editorial({name:cache['result']}):return cache['result']
        rows=[];diagnostics=[];stamp=timestamp()
        try:
            links=discover(name,transport)
            for url in links:
                try:
                    final,html=fetch(name,url,transport)
                    row=parse_article(name,final,html,stamp)
                    if any(r['url']==row['url'] or (r['title'],r['published_at'])==(row['title'],row['published_at']) for r in rows):continue
                    capture={'source':name,'url':final,'retrieved_at':stamp,'html':html}
                    rows.append({**row,'retrieved_at':stamp,**evidence(base,'editorial-'+name,capture)})
                    if len(rows)>=MAX_ARTICLES:break
                except (FetchError,ValueError) as exc:diagnostics.append({'url':url,'code':str(exc)})
                except requests.RequestException:diagnostics.append({'url':url,'code':'network_error'})
            code='ok' if rows and not diagnostics else 'partial_access' if rows else 'no_accessible_recent_articles'
        except (FetchError,ET.ParseError) as exc:code=str(exc) if isinstance(exc,FetchError) else 'index_parse_error'
        except requests.RequestException:code='network_error'
        result={**common,'status':'partial' if rows and diagnostics else 'collected' if rows else 'unavailable',
                'code':code,'rows':rows,'retrieved_at':stamp,'diagnostics':diagnostics}
        save(path,{'checked_at':stamp,'result':result})
        return result


def verify_editorial(sources):
    errors=[]
    for name in SOURCES:
        value=sources.get(name,{})
        for row in value.get('rows',[]):
            try:
                raw=Path(row['raw_file']).read_bytes();capture=json.loads(raw)
                if hashlib.sha256(raw).hexdigest()!=row['raw_hash'] or capture['source']!=name:raise ValueError('evidence_hash_or_source')
                fresh_capture_time(capture['retrieved_at'])
                expected=parse_article(name,capture['url'],capture['html'],capture['retrieved_at'])
                if any(row.get(k)!=v for k,v in expected.items()) or row['retrieved_at']!=capture['retrieved_at']:raise ValueError('article_changed')
            except (OSError,ValueError,KeyError,TypeError):errors.append(name+': article evidence integrity or freshness check failed')
    return errors


def research_context(sources):
    # Bounded handoff: no raw HTML, private paths, prompts, or whole reports.
    return [{**{k:row[k] for k in ('title','url','published_at','geography','study_period','scope')},
             'provider':name,'excerpt':row['excerpt'][:600]}
            for name in SOURCES for row in sources.get(name,{}).get('rows',[])[:2]]


def article_label(title):
    return " ".join(clean(title).replace("[","(").replace("]",")").replace("<","").replace(">","").split()[:24])
