#!/usr/bin/env python3
"""Rendered reader gate. Public hook: check_site(root_or_url, output, **options).

Read-only toward the checked site; evidence is written only below output. One nice
Chromium and one tab are used, including COMPARE and NIGHTLY. See READER-CHECK.md.
"""
from __future__ import annotations

import argparse
import base64
from contextlib import contextmanager, ExitStack
from datetime import datetime, timedelta, timezone
import hashlib
from html.parser import HTMLParser
import io
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from zoneinfo import ZoneInfo

try:
    from .browser_check import CDP, ONE_PAGE_AT_A_TIME, BrowserFailure, serve
except ImportError:
    from browser_check import CDP, ONE_PAGE_AT_A_TIME, BrowserFailure, serve

CHROMIUM = '/home/pertt/.hermes/tools/chromium-1254/chrome-linux64/chrome'
DESIGN = json.loads(Path(__file__).with_name('reader_design.json').read_text())
RULES = Path(__file__).with_name('reader_rules.js').read_text().replace('__READER_DESIGN__', json.dumps(DESIGN))
try:
    from .reader_policy import release_decision, nightly_summary, worse, component, identity
except ImportError:
    from reader_policy import release_decision, nightly_summary, worse, component, identity
REQUIRED = ('front', 'article', 'chart', 'alert', 'explainer', 'category', 'archive',
            'guide', 'guides', 'municipality', 'municipality-town', 'today', 'follow',
            'trains', 'search-results', 'search-empty', 'sources', 'info', '404')
INFO_PATHS=('/tietoja/','/tietosuoja/','/korjaukset/','/ai-kuvat/','/kayttoehdot/','/talous/menetelma/')
MONTHS = ['tammiku', 'helmiku', 'maalisku', 'huhtiku', 'toukoku', 'kesäku',
          'heinäku', 'eloku', 'syysku', 'lokaku', 'marrasku', 'jouluku']


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def finding_signature(finding):
    """Machine identity excludes evidence, changing content and concrete routes."""
    return digest(identity(finding))


def dates_in(text):
    """Explicit Finnish/ISO dates only; publication dates alone are not promises."""
    found = []
    for match in re.finditer(r'(?<!\d)(?:(\d{4})-(\d{2})-(\d{2})|(\d{1,2})\.\s*(\d{1,2})\.\s*(\d{4}))(?!\d)', text):
        y, m, d, fd, fm, fy = match.groups()
        try:
            found.append((match.start(), datetime(int(y or fy), int(m or fm), int(d or fd), tzinfo=timezone.utc)))
        except ValueError:
            pass
    for number, month in enumerate(MONTHS, 1):
        for match in re.finditer(r'(\d{1,2})\.\s*' + month + r'\w*\s+(\d{4})', text, re.I):
            try:
                found.append((match.start(), datetime(int(match[2]), number, int(match[1]), tzinfo=timezone.utc)))
            except ValueError:
                pass
    return [day for _, day in sorted(found)]


def timed_dates_in(text):
    """Explicit instants, including Finnish civil times in Europe/Helsinki."""
    found=[]
    for match in re.finditer(r'\d{4}-\d\d-\d\dT\d\d:\d\d(?::\d\d(?:\.\d+)?)?(?:Z|[+-]\d\d:\d\d)',text):
        try:
            found.append((match.start(),match.end(),datetime.fromisoformat(match[0].replace('Z','+00:00'))))
        except ValueError:
            pass
    patterns=[(r'(\d{1,2})\.\s*(\d{1,2})\.\s*(\d{4})',None)]
    patterns += [(r'(\d{1,2})\.\s*'+month+r'\w*\s+(\d{4})',number) for number,month in enumerate(MONTHS,1)]
    for pattern, month in patterns:
        for match in re.finditer(pattern+r'\s+(?:klo|kello)\s+(\d{1,2})[.:](\d{2})',text,re.I):
            try:
                if month is None:
                    day,number,year,hour,minute=map(int,match.groups())
                else:
                    day,year,hour,minute=map(int,match.groups());number=month
                moment=datetime(year,number,day,hour,minute,tzinfo=ZoneInfo('Europe/Helsinki'))
                found.append((match.start(),match.end(),moment))
            except ValueError:
                pass
    return sorted(found,key=lambda row:row[0])


WEEKDAYS=('maanantai','tiistai','keskiviikko','torstai','perjantai','lauantai','sunnuntai')


def wrong_current_date(text, now):
    """Check explicit current/next-day and weekday promises, not publication dates."""
    if not re.search(r'\b(seuraava|next|tänään|today|huomenna|tomorrow)\b',text,re.I):return None
    days=dates_in(text)
    if not days:
        if re.search(r'\b\d{4}-\d\d-\d\d\b|\b\d{1,2}\.\s*\d{1,2}\.\s*\d{4}\b',text):
            return 'Current promise contains an invalid calendar date'
        return None
    day=days[0].date();today=now.astimezone(ZoneInfo('Europe/Helsinki')).date()
    if re.search(r'\b(tänään|today)\b',text,re.I) and day!=today:
        return 'Today promise names a different calendar day'
    if re.search(r'\b(huomenna|tomorrow)\b',text,re.I) and day!=today+timedelta(days=1):
        return 'Tomorrow promise names a different calendar day'
    match=re.search(r'\b('+'|'.join(WEEKDAYS)+r')(?:na)?\s+(?=\d)',text,re.I)
    if match:
        named=dates_in(text[match.end():])
        if named and WEEKDAYS[named[0].weekday()]!=match[1].lower():
            return 'Promised weekday disagrees with its explicit calendar date'
    return None


def date_findings(rows, now):
    result = []
    today = now.astimezone(ZoneInfo("Europe/Helsinki")).date()
    for row in rows:
        text = row['text']
        dates = dates_in(text)
        reason = None
        wrong=wrong_current_date(text,now)
        if wrong:
            result.append({'rule':'wrong-date','message':wrong,'selector':row['selector'],
                'component':row.get('component',row['selector']),'box':row['box'],'text':text,'clock':now.isoformat()})
        next_word = re.search(r'\b(seuraava|next)\b', text, re.I)
        next_tail=text[next_word.end():] if next_word else ''
        next_dates = dates_in(next_tail)
        next_times = timed_dates_in(next_tail)
        past_next=bool(next_dates and next_dates[0].date()<today)
        if next_times and not dates_in(next_tail[:next_times[0][0]]):
            past_next=next_times[0][2]<now
        if past_next:
            reason = 'A promised next date is in the past'
        if row.get('end'):
            ends = dates_in(row['end'])
            expired = bool(ends and ends[0].date() < today)
            if 'T' in row['end']:
                try:
                    moment = datetime.fromisoformat(row['end'].replace('Z','+00:00'))
                    if moment.tzinfo is None:
                        moment = moment.replace(tzinfo=ZoneInfo('Europe/Helsinki'))
                    expired = moment <= now
                except ValueError:
                    pass
            if expired:
                reason = 'Promoted content has passed its explicit end date'
        promise = re.search(r'voimassa|suljettu|päättyy|\bends?\b', text, re.I)
        end_tail=text[promise.start():] if promise else ''
        # A later source citation is not the end of the preceding sentence's
        # event (e.g. "ends with fireworks. (Council 16.12.2026)").
        end_tail=re.split(r'(?<=[.!?])\s+(?=[A-ZÅÄÖ(])',end_tail,maxsplit=1)[0]
        until=re.search(r'\b(?:asti|saakka)\b',end_tail,re.I)
        if until:
            end_tail=end_tail[:until.end()]
        end_dates = dates_in(end_tail)
        end_times = timed_dates_in(end_tail)
        if end_dates and re.search(r'voimassa.*(?:asti|saakka)|suljettu.*(?:asti|saakka)|päättyy|\bends?\b', text, re.I):
            last=end_dates[-1] if until else end_dates[0]
            expired=last.date()<today
            time=end_times[-1] if until and end_times else end_times[0] if end_times else None
            if time and (not dates_in(end_tail[time[1]:]) if until else not dates_in(end_tail[:time[0]])):
                expired=time[2]<now
            if expired and not re.search(r'päättynyt|tilanne ohi|arkisto|oli voimassa', text, re.I):
                reason = 'Closure, warning, or offer continues after its end date'
        if reason:
            result.append({'rule': 'expired-promise', 'message': reason, 'selector': row['selector'],
                           'box': row['box'], 'component': row.get('component', row['selector']), 'text': text, 'clock': now.isoformat()})
    return result


class Document(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.links, self.scripts, self.tags, self.title = [], [], [], ''
        self.chart_links,self.anchors=[],[]
        self.in_title = False
        self.in_ld = False
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.tags.append((tag, a))
        if tag=='a':
            self.anchors.append(a.get('href',''))
        if tag=='img' and self.anchors and re.search(r'Tilastokuvio|Tilastografiikka',a.get('alt',''),re.I):
            self.chart_links.append(self.anchors[-1])
        if tag in ('a', 'link') and a.get('href'):
            self.links.append(a['href'])
        if tag == 'script' and a.get('type') == 'application/ld+json':
            self.scripts.append('')
            self.in_ld = True
        self.in_title = tag == 'title' or self.in_title

    def handle_endtag(self, tag):
        if tag=='a' and self.anchors:
            self.anchors.pop()
        if tag == 'title':
            self.in_title = False
        if tag == 'script':
            self.in_ld = False

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        if self.in_ld:
            self.scripts[-1] += data


def semantic_inventory(base, root, pages):
    """Use page-supplied event end dates and road citations, never engine constants."""
    def read(path):
        if root:
            return (Path(root)/path.lstrip('/')/'index.html').read_text()
        return fetch(base+path).decode('utf-8')
    def events(value):
        if isinstance(value, dict):
            types = value.get('@type', [])
            if isinstance(types, str):
                types = [types]
            if 'Event' in types and 'Cancelled' not in value.get('eventStatus',''):
                end = value.get('endDate') or value.get('startDate')
                if end:
                    yield end
            for child in value.values():
                yield from events(child)
        elif isinstance(value,list):
            for child in value:
                yield from events(child)
    ends, roads = {}, {}
    try:
        facts = json.loads(fetch(base+'/data/current-facts.json'))
    except (OSError,ValueError):
        facts = {}
    for page in pages:
        if page['type']!='guide':
            continue
        try:
            doc = Document(read(page['path']))
            dates = [d for script in doc.scripts for d in events(json.loads(script))]
            if dates:
                ends[page['path']] = max(dates)
        except (OSError,ValueError,TypeError):
            continue
    # Only the front-page article set is needed to validate current promotions.
    # This is bounded on live sites, and local builds are read without a network.
    try:
        links = sorted(set(urllib.parse.urlsplit(link).path for link in Document(read('/')).links
                           if urllib.parse.urlsplit(link).path.startswith('/uutiset/')))[:60]
        for path in links:
            html = read(path)
            ended = [facts.get('roads',{}).get(guid,{}).get('ended_at') for guid in set(re.findall(r'GUID\d+',html))]
            ended = [date for date in ended if date]
            if ended:
                roads[path] = max(ended)
    except (OSError,ValueError):
        pass
    return {'event_ends':ends,'road_ends':roads}


def fetch(url, limit=4_000_000, *, allow_404=False):
    req = urllib.request.Request(url, headers={'User-Agent': 'UutistenlukijaReaderCheck/1.0'})
    try:
        response=urllib.request.urlopen(req,timeout=12)
    except urllib.error.HTTPError as exc:
        if not (allow_404 and exc.code==404):raise
        response=exc
    with response:
        data = response.read(limit + 1)
        if len(data) > limit:
            raise ValueError('Response exceeds bounded reader input')
        return data


def discover(base, root=None):
    """Find representative articles from HTML, every table/picker guide and categories.

    Local discovery reads directory HTML; live discovery uses the site's sitemap,
    never hard-coded current story slugs. Missing required types fail closed.
    """
    if root:
        paths = sorted('/' + str(p.relative_to(root)).removesuffix('index.html')
                       for p in Path(root).rglob('index.html'))
    else:
        import xml.etree.ElementTree as ET
        tree = ET.fromstring(fetch(base + '/sitemap.xml'))
        paths = sorted(set(urllib.parse.urlsplit(e.text).path for e in tree.iter()
                           if e.tag.endswith('}loc') and e.text))
    origins={(urllib.parse.urlsplit(base).scheme,urllib.parse.urlsplit(base).netloc)}
    if not root:
        origins.update((urllib.parse.urlsplit(e.text).scheme,urllib.parse.urlsplit(e.text).netloc)
                       for e in tree.iter() if e.tag.endswith('}loc') and e.text)
    cache,extra_infos,chart_hints={},set(),[]
    def route(href):
        parsed=urllib.parse.urlsplit(urllib.parse.urljoin(base+'/',href))
        return parsed.path if parsed.scheme in ('','http','https') and (parsed.scheme,parsed.netloc) in origins else None
    def read(path):
        if path not in cache:
            if root:
                name = path.lstrip('/') + ('index.html' if path.endswith('/') else '')
                cache[path]=(Path(root) / name).read_text()
            else:
                cache[path]=fetch(base + path).decode('utf-8')
            if path.endswith(('/','.html')):
                doc=Document(cache[path])
                for tag,a in doc.tags:
                    if tag=='link' and 'canonical' in a.get('rel','').split():
                        uri=urllib.parse.urlsplit(urllib.parse.urljoin(base+'/',a.get('href','')))
                        origins.add((uri.scheme,uri.netloc))
                extra_infos.update(p for href in doc.links if (p:=route(href)) in INFO_PATHS)
                chart_hints.extend(p for href in doc.chart_links if (p:=route(href)))
        return cache[path]
    home=Document(read('/'))
    if not root:
        # Search and historic image information are deliberately noindex. The
        # sitemap alone is not the website's complete reader navigation.
        navigation=home.links+[a.get('data-first-party-action',a.get('action',''))
                               for tag,a in home.tags if tag=='form']
        paths=sorted(set(paths)|{p for href in navigation if (p:=route(href)) and p.endswith('/')})
    for path in paths:
        if path.startswith('/categories/') and path.count('/')==3:
            read(path)
    if not chart_hints:
        archives=[p for p in paths if re.match(r'^/categories/[^/]+/sivu/\d+/$',p)]
        for path in sorted(archives,key=lambda p:('/talous/' not in p,p))[:64]:
            read(path)
            if chart_hints:
                break
    seeds,alert_seeds=[],[]
    for metadata in ('/mvp-assets/latest-stories.json','/assets/search-index.json'):
        try:
            rows=json.loads(read(metadata))
            for item in rows[:5000] if isinstance(rows,list) else []:
                if not isinstance(item,dict):
                    continue
                p=route(item.get('url',item.get('path','')))
                if p and p.startswith('/uutiset/'):
                    if item.get('thumbnail',{} ) is None or re.search(r'^tie\s+\d|varoitus|maanjäristys',item.get('title',''),re.I):
                        alert_seeds.append(p)
                    else:
                        seeds.append(p)
        except (OSError,ValueError,TypeError):
            pass
    # Keep chart/explainer hints ahead of routine latest items, and verify every
    # hint from its actual article HTML. No title alone defines the chart type.
    seeds=chart_hints+[p for p in paths if p.startswith('/uutiset/selittaja-')]+alert_seeds+seeds
    paths=[p for p in paths if not p.startswith('/uutiset/')]+list(dict.fromkeys(
        [p for p in seeds if p.startswith('/uutiset/') and p.endswith('/')]+[p for p in paths if p.startswith('/uutiset/')]))
    pages = []
    def add(kind, path, html=''):
        pages.append({'type': kind, 'path': path, 'tables': '<table' in html,
                      'picker': '<select' in html})
    fixed = {'/': 'front', '/oppaat/': 'guides', '/oma-kunta/': 'municipality',
             '/tanaan/': 'today', '/seuraa/': 'follow', '/junavahti/': 'trains',
             '/lahteet/': 'sources'}
    for path, kind in fixed.items():
        if path in paths:
            add(kind, path, read(path))
    if '/oma-kunta/' in paths:
        # Hash state is exercised by the actual picker, discovered from its options.
        add('municipality-town', '/oma-kunta/?reader-town=1', read('/oma-kunta/'))
    if '/haku/' in paths:
        add('search-results', '/haku/?q=__READER_QUERY__')
        add('search-empty', '/haku/?q=zzqxreaderchecknomatch987654321')
    found = set()
    for path in paths:
        if path.startswith('/uutiset/') and not {'article', 'chart', 'alert', 'explainer'} <= found:
            html = read(path)
            if 'single-article' not in html:
                # Legacy hash aliases can retain an earlier shell. Choose a
                # canonical current article, rather than misclassifying an alias.
                continue
            hero = re.search(r'<figure class="article-hero\b.*?</figure>', html, re.S)
            if Document(html).title.lower().startswith('selittäjä') or '/selittaja-' in path:
                kind = 'explainer'
            elif hero and re.search(r'Tilastografiikka|Tilastokuvio|statfi-data-chart', hero[0], re.I):
                kind = 'chart'
            elif not hero:
                kind = 'alert'
            else:
                kind = 'article'
            if kind not in found:
                add(kind, path, html)
                found.add(kind)
        elif path.startswith('/oppaat/') and path != '/oppaat/':
            html = read(path)
            if '<table' in html or '<select' in html or re.search(r'\b(?:Seuraava|Next)\b', html):
                add('guide', path, html)
        elif path.startswith('/categories/') and path.count('/') == 3:
            add('category', path, read(path))
        elif path.startswith('/tuoreimmat/') and not any(p['type'] == 'archive' for p in pages):
            add('archive', path, read(path))
        elif path in INFO_PATHS:
            add('info', path, read(path))
    for path in sorted(extra_infos-{p['path'] for p in pages if p['type']=='info'}):
        try:
            html=read(path)
        except OSError:
            html=''
        add('info',path,html)
    add('404', '/404.html')
    if '/tuoreimmat/sivu/2/' in paths:
        add('archive','/tuoreimmat/sivu/2/',read('/tuoreimmat/sivu/2/'))
    return pages


def slot_path():
    """One browser per purpose: development work may not keep a release or the nightly run waiting."""
    name=os.environ.get('UUTIS_READER_SLOT','work')
    if not re.fullmatch('[a-z]+',name):raise ValueError('Invalid reader slot name')
    return '/tmp/uutistenlukija-reader-chromium'+('' if name=='work' else '-'+name)+'.lock'


@contextmanager
def browser_slot(path=None, seconds=None):
    """Serialize browsers within one purpose (work, release or nightly)."""
    import fcntl
    if seconds is None:
        # The test suite has several browser files; each waits for its turn instead of failing.
        seconds=float(os.environ.get('UUTIS_READER_SLOT_SECONDS','25'))
    with open(path or slot_path(),'a') as lock:
        deadline=time.monotonic()+seconds
        while True:
            try:
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic()>=deadline:
                    raise BrowserFailure('Reader Chromium slot is busy')
                time.sleep(.05)
        try:
            yield
        finally:
            fcntl.flock(lock,fcntl.LOCK_UN)


@contextmanager
def chromium(binary=CHROMIUM):
    with browser_slot(), _chromium(binary) as cdp:
        yield cdp


@contextmanager
def _chromium(binary, keep_pages=False):
    """Start exactly one niced Chromium tab; never start an external browser service.

    keep_pages leaves the instant Back on, as readers have it. Only for a browser that visits a few pages."""
    import websocket
    with tempfile.TemporaryDirectory(prefix='reader-chromium-', ignore_cleanup_errors=True) as profile:
        proc = subprocess.Popen(['nice', '-n', '15', binary, '--headless=new', '--no-sandbox',
                                 '--disable-dev-shm-usage', '--disable-gpu', '--no-first-run',
                                 '--disable-background-networking', '--disable-component-update',
                                 *([] if keep_pages else [ONE_PAGE_AT_A_TIME]),
                                 '--remote-debugging-port=0', '--remote-allow-origins=http://localhost',
                                 '--user-data-dir=' + profile, 'about:blank'],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        socket = None
        try:
            marker = Path(profile) / 'DevToolsActivePort'
            deadline = time.monotonic() + 25
            while not marker.exists():
                if proc.poll() is not None or time.monotonic() > deadline:
                    raise BrowserFailure('Chromium startup failed')
                time.sleep(.1)
            port = marker.read_text().splitlines()[0]
            target = next(t for t in json.loads(fetch('http://127.0.0.1:' + port + '/json')) if t['type'] == 'page')
            socket = websocket.create_connection(target['webSocketDebuggerUrl'], timeout=35,
                                                   origin='http://localhost', http_proxy_host=None)
            cdp = CDP(socket)
            for domain in ('Page', 'Runtime', 'Network'):
                cdp.call(domain + '.enable')
            cdp.call('Network.setCacheDisabled', {'cacheDisabled': True})
            cdp.call('Browser.grantPermissions', {'permissions': ['clipboardReadWrite', 'clipboardSanitizedWrite']})
            yield cdp
        finally:
            if socket:
                socket.close()
            proc.terminate()
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


class ReleaseDeadline(BaseException):
    """Bypass per-page recovery so a wall-clock timeout cannot resume work."""


# Target is three minutes (about 100-150 s when idle). This shared server is often busy, and a slow
# day is not a reader fault: only a check that cannot finish at all refuses.
RELEASE_SECONDS = 540


@contextmanager
def release_budget(seconds=RELEASE_SECONDS - 10):
    """Reserve ten seconds of the budget for browser/server cleanup."""
    import signal
    import threading
    if threading.current_thread() is not threading.main_thread():
        raise ValueError('Run the release reader gate in a dedicated main-thread process')
    started=time.monotonic()
    previous=signal.getsignal(signal.SIGALRM)
    timer=signal.getitimer(signal.ITIMER_REAL)
    def expired(signum,frame):
        raise ReleaseDeadline(f'Release measurement exhausted its {seconds:g}-second execution budget')
    signal.signal(signal.SIGALRM,expired)
    signal.setitimer(signal.ITIMER_REAL,min(seconds,timer[0]) if timer[0] else seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL,0)
        signal.signal(signal.SIGALRM,previous)
        if timer[0]:signal.setitimer(signal.ITIMER_REAL,max(.001,timer[0]-(time.monotonic()-started)),timer[1])


def wait(cdp, expression, seconds=8):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if cdp.evaluate(expression):
            return
        time.sleep(.05)
    raise BrowserFailure('Timed out waiting for ' + expression[:160])


def key(cdp, name, code=None, modifiers=0):
    codes = {'Enter': 13, 'Escape': 27, 'Tab': 9, 'ArrowDown': 40, 'ArrowRight': 39, 'End': 35}
    for action in ('keyDown', 'keyUp'):
        cdp.call('Input.dispatchKeyEvent', {'type': action, 'key': name, 'code': code or name,
                                          'windowsVirtualKeyCode': codes.get(name, 0), 'modifiers': modifiers,
                                          **({'text': '\r'} if name == 'Enter' and action == 'keyDown' else {})})


def pointer(cdp, selector):
    cdp._reader_target = selector
    q = json.dumps(selector)
    point = cdp.evaluate("(() => {const e=[...document.querySelectorAll(" + q + ")].find(e=>e.checkVisibility({checkOpacity:true,checkVisibilityCSS:true})&&e.getBoundingClientRect().width>0);if(!e)throw Error('Missing visible pointer target');"
                         "e.scrollIntoView({block:'center',behavior:'instant'});"
                         "for(const r of e.getClientRects()){const x=r.x+r.width/2,y=r.y+r.height/2,hit=document.elementFromPoint(x,y);"
                         "if(hit&&e.contains(hit))return {x,y,visible:true};}"
                         "throw Error('Pointer target is covered: '+e.outerHTML.slice(0,100))})()")
    if not point['visible']:
        raise BrowserFailure('Pointer target is hidden: ' + selector)
    for action in ('mouseMoved', 'mousePressed', 'mouseReleased'):
        cdp.call('Input.dispatchMouseEvent', {'type': action, 'x': point['x'], 'y': point['y'],
                                            'button': 'left' if action != 'mouseMoved' else 'none',
                                            'clickCount': 1 if action != 'mouseMoved' else 0})


BLOCKED_URLS = ['*google-analytics.com*', '*googletagmanager.com*', '*cloudflareinsights.com*']
SETTLE_SECONDS = 8
# Scripts add story rows and pictures after the load event. Count their requests until the body has arrived,
# so the wait below cannot finish before those pictures exist. The page gets its own response unchanged.
COUNT_REQUESTS = ("{window.__readerPending=0;const send=window.fetch;"
                  "window.fetch=function(...a){window.__readerPending++;const done=()=>{window.__readerPending--;};"
                  "return send.apply(this,a).then(r=>{r.clone().arrayBuffer().then(done,done);return r;},e=>{done();throw e;});};}")


def settle_page(cdp, seconds=None):
    """Bounded wait for fonts, script requests and every picture, including pictures added while waiting.

    Ends when nothing is outstanding on three looks in a row; a picture that never arrives is still reported."""
    limit = int((SETTLE_SECONDS if seconds is None else seconds)*1000)
    cdp.evaluate("(async()=>{const end=performance.now()+"+str(limit)+",pause=ms=>new Promise(r=>setTimeout(r,ms));"
                 "await Promise.race([document.fonts.ready,pause("+str(limit)+")]);"
                 "for(let quiet=0;quiet<3&&performance.now()<end;){"
                 "document.querySelectorAll('img').forEach(i=>{if(i.loading!=='eager')i.loading='eager';});"
                 "quiet=!window.__readerPending&&[...document.images].every(i=>i.complete)?quiet+1:0;await pause(40);}})()")


def navigate(cdp, url, width, theme, media='screen', now=None):
    cdp.errors.clear()
    cdp.call('Emulation.setDeviceMetricsOverride', {'width': width, 'height': 900, 'deviceScaleFactor': 1, 'mobile': False})
    cdp.call('Emulation.setEmulatedMedia', {'media': media, 'features': [{'name': 'prefers-color-scheme', 'value': theme},
                                                                      {'name': 'prefers-reduced-motion', 'value': 'reduce'}]})
    cdp._reader_visit = dict(width=width, theme=theme, media=media, now=now)
    # Install only one script at a time: avoid accumulating contradictory theme state.
    source = "try{localStorage.setItem('uutistenlukija-theme'," + json.dumps(theme) + ");" \
             "localStorage.setItem('cookie_consent_v2',JSON.stringify({v:2,analytics:false}));" \
             "localStorage.removeItem('uutistenlukija_oma_kunta');}catch(_){}" \
             "window.__readerTheme=" + json.dumps(theme) + ";window.__readerMedia=" + json.dumps(media) + ';' + COUNT_REQUESTS
    if now:
        source += "{const RealDate=Date;const fixed=" + str(int(now.timestamp() * 1000)) + ";" \
                  "window.Date=class extends RealDate{constructor(...a){super(...(a.length?a:[fixed]));}static now(){return fixed;}};}"
    previous_script = getattr(cdp, '_reader_script', None)
    if previous_script:
        cdp.call('Page.removeScriptToEvaluateOnNewDocument', {'identifier': previous_script})
    cdp._reader_script = cdp.call('Page.addScriptToEvaluateOnNewDocument', {'source': source})['identifier']
    try:
        cdp.call('Page.navigate', {'url': 'about:blank'})
        wait(cdp, "location.href==='about:blank'")
        # The page just left is garbage now; Chromium would let several pile up before collecting them.
        cdp.call('HeapProfiler.collectGarbage')
        cdp.errors.clear()
        cdp.call('Page.navigate', {'url': url})
        wait(cdp, "location.href!== 'about:blank' && document.readyState==='complete'", 20)
        settle_page(cdp)
        cdp.evaluate("document.documentElement.style.scrollBehavior='auto'")
        if '/haku/' in url:
            wait(cdp, "!document.querySelector('#search-count')?.textContent.includes('Haetaan')")
    finally:
        # Keep this case's clock through real reloads, search submits and Back.
        # The next navigate replaces it; browser shutdown removes it altogether.
        pass


def issue(rule, message, selector='main', **extra):
    return {'rule': rule, 'message': message, 'selector': selector, **extra}


def scoped_findings(cdp, selector, state, artifacts=None):
    """Measure opened UI while it is visible; retain its actual state screenshot."""
    expression = "(() => {const result="+RULES+";return result.findings.map(f=>{const inside=s=>document.querySelector(s)?.closest("+json.dumps(selector)+");const samples=f.samples.filter(s=>inside(s.selector)&&(f.rule!=='overlapping-text'||inside(s.otherSelector)));return samples.length?{...f,...samples[0],count:samples.length,samples}:null}).filter(Boolean)})()"
    findings = cdp.evaluate(expression)
    for number, finding in enumerate(findings):
        finding['state'] = state
        if artifacts is not None:
            finding['screenshot'] = screenshot(cdp,Path(artifacts),state+'-'+str(number),finding.get('box'))
    return findings


def interaction(cdp, page, width, artifacts=None, *, representative=False):
    """Use CDP pointer/key input; JS reads state but never invokes click handlers."""
    result, records = [], []
    def step(name, work, cdp=cdp):
        try:
            counts=work()
            records.append({'control': name, 'ok': True, **(counts if isinstance(counts,dict) else {})})
        except (BrowserFailure, KeyError) as exc:
            selector = getattr(cdp, '_reader_target', 'main')
            box = cdp.evaluate("(() => {const e=document.querySelector("+json.dumps(selector)+");if(!e)return null;const r=e.getBoundingClientRect();return {x:r.x+scrollX,y:r.y+scrollY,width:r.width,height:r.height}})()")
            finding = issue('control-' + name, str(exc), selector, box=box)
            if artifacts is not None:
                viewport = cdp.evaluate('({x:0,y:scrollY,width:innerWidth,height:innerHeight})')
                try:
                    finding['screenshot'] = screenshot(cdp, Path(artifacts), 'control-'+name, viewport)
                except (BrowserFailure,OSError):
                    pass
            result.append(finding)
            records.append({'control': name, 'ok': False})
    def require(expression, message, cdp=cdp):
        if not cdp.evaluate(expression):
            raise BrowserFailure(message)
    def menu():
        pointer(cdp, '#hamburger')
        require("document.querySelector('#hamburger').getAttribute('aria-expanded')==='true'", 'Menu does not open')
        result.extend(scoped_findings(cdp,'#main-nav-menu .menu-directory','menu-open',artifacts))
        key(cdp,'Tab',modifiers=8)
        require("document.querySelector('#hamburger').getAttribute('aria-expanded')==='false'||document.querySelector('#main-nav-menu').contains(document.activeElement)", 'Backward Tab escapes an open menu')
        if cdp.evaluate("document.querySelector('#hamburger').getAttribute('aria-expanded')==='false'"):
            pointer(cdp,'#hamburger')
        key(cdp, 'Tab')
        require("document.querySelector('#hamburger').getAttribute('aria-expanded')==='false'||document.querySelector('#main-nav-menu').contains(document.activeElement)", 'Forward Tab escapes an open menu')
        if cdp.evaluate("document.querySelector('#hamburger').getAttribute('aria-expanded')==='false'"):
            pointer(cdp,'#hamburger')
        key(cdp, 'Escape')
        require("document.querySelector('#hamburger').getAttribute('aria-expanded')==='false'", 'Escape does not close menu')
        key(cdp, 'Enter')
        require("document.querySelector('#hamburger').getAttribute('aria-expanded')==='true'", 'Keyboard does not open menu')
        pointer(cdp, '#menu-close')
        require("document.querySelector('#hamburger').getAttribute('aria-expanded')==='false'", 'Close button does not close menu')
        pointer(cdp,'#hamburger')
        outside=cdp.evaluate("(() => {const e=[...document.querySelectorAll('#header-search-input,#header-search-toggle')].find(e=>e.checkVisibility({checkOpacity:true,checkVisibilityCSS:true}));return e?'#'+e.id:null})()")
        if outside:
            pointer(cdp,outside)
            require("document.querySelector('#hamburger').getAttribute('aria-expanded')==='false'", 'Pointer outside the menu does not dismiss it')
            if outside=='#header-search-toggle':
                key(cdp,'Escape')
        else:
            pointer(cdp,'#menu-close')
    def skip_link():
        key(cdp, 'Tab')
        require("(() => {const a=document.activeElement,r=a.getBoundingClientRect();return a.tagName==='A'&&a.hash==='#'+document.querySelector('main').id&&r.left>=0&&r.right<=innerWidth})()", 'Keyboard skip link is not reachable and visible')
        key(cdp, 'Enter')
        require("document.activeElement===document.querySelector('main') || location.hash==='#'+document.querySelector('main').id", 'Skip link does not reach main content')
    def theme():
        before = cdp.evaluate('document.documentElement.dataset.theme')
        menu_theme = not cdp.evaluate("!!document.querySelector('#theme-toggle')?.getClientRects().length")
        if menu_theme:
            pointer(cdp, '#hamburger')
        pointer(cdp, '#theme-toggle-menu' if menu_theme else '#theme-toggle')
        require('document.documentElement.dataset.theme!==' + json.dumps(before), 'Theme pointer does not change theme')
        key(cdp, 'Enter')
        require('document.documentElement.dataset.theme===' + json.dumps(before), 'Theme keyboard does not change theme')
        if menu_theme:
            key(cdp, 'Escape')
    def consent():
        pointer(cdp, '#consent-settings')
        require("document.querySelector('#consent-dialog').open", 'Consent does not open')
        result.extend(scoped_findings(cdp,'#consent-dialog','consent-open',artifacts))
        key(cdp, 'Tab', modifiers=8)
        require("document.querySelector('#consent-dialog').contains(document.activeElement)", 'Consent loses focus')
        key(cdp, 'Enter')
        wait(cdp,"!document.querySelector('#consent-dialog').open && document.activeElement.id==='consent-settings'")
        key(cdp,'Enter')
        wait(cdp,"document.querySelector('#consent-dialog').open")
        pointer(cdp, '#consent-reject')
        # Rejection deliberately reloads to remove any previously loaded analytics.
        time.sleep(.1)
        try:
            wait(cdp, "document.readyState==='complete' && !!document.querySelector('#consent-dialog') && !document.querySelector('#consent-dialog').open && JSON.parse(localStorage.cookie_consent_v2).analytics===false")
        except BrowserFailure:
            time.sleep(.1)
            wait(cdp, "document.readyState==='complete' && !!document.querySelector('#consent-dialog') && !document.querySelector('#consent-dialog').open && JSON.parse(localStorage.cookie_consent_v2).analytics===false")
        settle_page(cdp)
    def sticky():
        before = cdp.evaluate("getComputedStyle(document.querySelector('header')).position")
        cdp.evaluate('scrollTo({top:900,behavior:"instant"})')
        if before == 'sticky':
            require("document.querySelector('header').getBoundingClientRect().bottom>0", 'Sticky header scrolls out of reach')
        cdp.evaluate('scrollTo({top:0,behavior:"instant"})')
    def search_shell():
        pointer(cdp, '#header-search-toggle')
        require("document.activeElement.id==='header-search-input'", 'Search does not focus input')
        result.extend(scoped_findings(cdp,'#header-search','search-open',artifacts))
        key(cdp, 'Escape')
        require("document.activeElement.id==='header-search-toggle'", 'Search Escape loses focus')
    if page['type'] == 'front':
        for name, work in [('skip-link', skip_link), ('menu', menu), ('theme', theme), ('consent', consent), ('sticky-header', sticky)]:
            step(name, work)
        if width == 390:
            step('search-shell', search_shell)
    if page['type'] == 'search-results':
        def search_back(cdp):
            original = cdp.evaluate('new URLSearchParams(location.search).get("q")')
            pointer(cdp, '#search-input')
            cdp.call('Input.dispatchKeyEvent', {'type': 'keyDown', 'key': 'a', 'code': 'KeyA', 'modifiers': 2, 'windowsVirtualKeyCode': 65})
            cdp.call('Input.dispatchKeyEvent', {'type': 'keyUp', 'key': 'a', 'code': 'KeyA', 'modifiers': 2, 'windowsVirtualKeyCode': 65})
            cdp.call('Input.insertText', {'text': 'zzqxreadercheckotherquery'})
            key(cdp, 'Enter')
            wait(cdp, "location.search.includes('zzqxreadercheckotherquery') && document.readyState==='complete'")
            history = cdp.call('Page.getNavigationHistory')
            previous = history['entries'][history['currentIndex']-1]['id']
            cdp.call('Page.navigateToHistoryEntry', {'entryId': previous})
            wait(cdp, 'new URLSearchParams(location.search).get("q")===' + json.dumps(original))
            wait(cdp, 'document.querySelector("#search-input")?.value===' + json.dumps(original), 3)
            require("document.querySelectorAll('#search-results a').length>0", 'Search has no results', cdp)
        # Readers' browsers keep the page they left, and a wrong word in the box shows only then. The main
        # browser keeps nothing, so this one step has its own.
        with _chromium(CHROMIUM, keep_pages=True) as reader_browser:
            reader_browser.call('Network.setBlockedURLs', {'urls': BLOCKED_URLS})
            navigate(reader_browser, cdp.evaluate('location.href'), **cdp._reader_visit)
            step('search-back', lambda: search_back(reader_browser), reader_browser)
    if page['type'] == 'municipality-town':
        def municipality():
            wait(cdp, "document.querySelector('#oma-kunta-select')?.options.length>2")
            requested=cdp.evaluate("decodeURIComponent(location.hash.slice(1))||null")
            if requested:
                wait(cdp,"document.querySelector('#oma-kunta-select').value==="+json.dumps(requested))
            pointer(cdp, '#oma-kunta-select')
            if not requested:key(cdp, 'ArrowDown')
            key(cdp, 'Enter')
            pointer(cdp, '#oma-kunta-go')
            wait(cdp, "document.querySelector('#oma-kunta-card')?.innerText.trim().length>20")
            require("document.querySelector('#oma-kunta-select').value!==''", 'Municipality remains empty')
            return {'selected_town':cdp.evaluate("document.querySelector('#oma-kunta-select').value")}
        step('municipality-picker', municipality)
    if page.get('picker') and page['type'] == 'guide':
        def guide_picker():
            selector = cdp.evaluate("(() => {const s=document.querySelector('main select');return s?'#'+s.id:null})()")
            if not selector or selector == '#':
                raise BrowserFailure('Guide picker needs an identifiable control')
            pointer(cdp, selector)
            key(cdp, 'End')
            key(cdp, 'Enter')
            target = cdp.evaluate("document.querySelector("+json.dumps(selector)+").value")
            pointer(cdp, '#guide-go')
            require('location.hash.length>1 || !!document.querySelector(":target")', 'Guide selection does not reach a row or section')
            if target:
                require("!!document.querySelector(':target')", 'Selected guide destination is missing')
        step('guide-picker', guide_picker)
    def more():
        selector = cdp.evaluate("(() => {const b=[...document.querySelectorAll('button')].find(e=>/näytä lisää/i.test(e.innerText)&&e.getClientRects().length);if(!b)return null;b.setAttribute('data-reader-more','');return '[data-reader-more]'})()")
        if selector:
            before = cdp.evaluate('document.querySelector("main").innerText.length')
            pointer(cdp, selector)
            wait(cdp, 'document.querySelector("main").innerText.length>' + str(before))
    step('show-more', more)
    if page['type'] in ('article', 'chart', 'alert', 'explainer', 'follow'):
        def copy():
            selector = cdp.evaluate("(() => {const e=document.querySelector('[data-share-url], [data-copy], [data-rss-copy-url]');"
                                     "if(!e)return null;e.setAttribute('data-reader-copy','');return '[data-reader-copy]'})()")
            if selector:
                expected=cdp.evaluate("(() => {const e=document.querySelector("+json.dumps(selector)+");return e.hasAttribute('data-share-url')?document.querySelector('link[rel=canonical]')?.href:e.getAttribute('data-rss-copy-url')||e.getAttribute('data-copy')})()")
                if not expected:
                    raise BrowserFailure('Copy control has no verifiable expected value')
                cdp.call('Page.bringToFront')
                cdp.evaluate("navigator.clipboard.writeText('reader-check-pending-copy')")
                pointer(cdp, selector)
                wait(cdp, "!!document.querySelector('#share-feedback')?.textContent.trim() || /kopioitu/i.test(document.body.innerText)", 3)
                wait(cdp,'(async()=>await navigator.clipboard.readText()==='+json.dumps(expected)+')()',3)
        step('copy', copy)
    def disclosures():
        native = cdp.evaluate("(() => {const rows=[...document.querySelectorAll('main details > summary')].map((e,i)=>{e.dataset.readerDisclosure=i;return {selector:'[data-reader-disclosure=\"'+i+'\"]',template:[e.parentElement.className,e.className,e.parentElement.open].join('|')}});"
                              "const groups=new Map();for(const row of rows){if(!groups.has(row.template))groups.set(row.template,[]);groups.get(row.template).push(row.selector)}"
                              "const selected=new Set();for(const group of groups.values()){selected.add(group[0]);selected.add(group[group.length-1])}"
                              "return {found:rows.length,selectors:"+('true' if representative else 'false')+"?[...selected]:rows.map(r=>r.selector)}})()")
        controls=native['selectors']
        for selector in controls:
            before = cdp.evaluate('document.querySelector('+json.dumps(selector)+').parentElement.open')
            pointer(cdp, selector)
            require('document.querySelector('+json.dumps(selector)+').parentElement.open!=='+json.dumps(before), 'Disclosure does not toggle')
            key(cdp, 'Enter')
            require('document.querySelector('+json.dumps(selector)+').parentElement.open==='+json.dumps(before), 'Disclosure does not restore by keyboard')
        custom = cdp.evaluate("[...document.querySelectorAll('[aria-controls]')].filter(e=>e.getClientRects().length&&"
                              "document.querySelector('main')?.contains(document.getElementById(e.getAttribute('aria-controls'))))"
                              ".map((e,i)=>{e.dataset.readerCustomDisclosure=i;return '[data-reader-custom-disclosure=\"'+i+'\"]'})")
        for selector in custom:
            q = json.dumps(selector)
            visible = "(() => {const e=document.querySelector("+q+"),t=document.getElementById(e.getAttribute('aria-controls'));return t.checkVisibility({checkOpacity:true,checkVisibilityCSS:true})})()"
            before = cdp.evaluate(visible)
            pointer(cdp, selector)
            require(visible+'!=='+json.dumps(before), 'Disclosure pointer does not change content visibility')
            key(cdp, 'Enter')
            require(visible+'==='+json.dumps(before), 'Disclosure keyboard does not restore content visibility')
        return {'native_disclosures_found':native['found'],'native_disclosures_checked':len(controls),'custom_disclosures_checked':len(custom)}
    step('disclosures', disclosures)
    # The first in-page heading jump is tested with an actual pointer.
    def jump():
        selector = cdp.evaluate("(() => {const a=[...document.querySelectorAll('main a[href^=\"#\"]')].find(a=>a.hash.length>1&&document.getElementById(decodeURIComponent(a.hash.slice(1)))&&a.checkVisibility({checkOpacity:true,checkVisibilityCSS:true})&&!a.closest('details:not([open])'));"
                                 "if(!a)return null;a.setAttribute('data-reader-jump','');return '[data-reader-jump]'})()")
        if selector:
            cdp.evaluate("document.documentElement.style.scrollBehavior='auto'")
            pointer(cdp, selector)
            time.sleep(.08)
            require("(() => {const t=document.querySelector(':target'),h=document.querySelector('header');if(!t)return false;"
                    "const r=t.getBoundingClientRect(),hr=h.getBoundingClientRect();return hr.bottom<=0||r.top>=hr.bottom-2||getComputedStyle(h).position!=='sticky'})()",
                    'Jump destination is hidden under sticky header')
    step('heading-jump', jump)
    cdp.evaluate('scrollTo({top:0,behavior:"instant"})')
    return result, records


def table_input(cdp, tables, representative=False):
    problems, checked, templates = [], 0, set()
    for table in tables:
        if not (table['horizontal'] or table['vertical']):
            continue
        selector = table['selector']
        q = json.dumps(selector)
        if representative:
            template = table.get('input_template')
            if template is None:
                # Compatibility for callers supplying older diagnostic measurements.
                template = cdp.evaluate("(() => {const e=document.querySelector("+q+"),t=e.matches('table')?e:e.querySelector('table'),s=getComputedStyle(e);return [e.className,t?.className,t?.rows[0]?.cells.length,s.overflowX,s.overflowY].join('|')})()")+str((table['horizontal'],table['vertical']))
            if template in templates:continue
            templates.add(template)
        try:
            point = cdp.evaluate("(() => {const e=document.querySelector("+q+");e.scrollIntoView({block:'center',behavior:'instant'});"
                                 "e.scrollLeft=0;e.scrollTop=0;const r=e.getBoundingClientRect();return {x:r.x+r.width/2,y:Math.max(1,Math.min(innerHeight-1,r.y+r.height/2))}})()")
            axis = 'scrollLeft' if table['horizontal'] else 'scrollTop'
            cdp.call('Input.dispatchMouseEvent', {'type': 'mouseWheel', **point,
                'deltaX': 250 if table['horizontal'] else 0, 'deltaY': 250 if table['vertical'] else 0})
            wait(cdp, 'document.querySelector('+q+').'+axis+'>0', 2)
            cdp.evaluate('document.querySelector('+q+').'+axis+'=0')
            document = cdp.call('DOM.getDocument')['root']['nodeId']
            node = cdp.call('DOM.querySelector', {'nodeId': document, 'selector': selector})['nodeId']
            cdp.call('DOM.focus', {'nodeId': node})
            key(cdp, 'ArrowRight' if table['horizontal'] else 'ArrowDown')
            wait(cdp, 'document.querySelector('+q+').'+axis+'>0', 2)
            checked += 1
        except BrowserFailure as exc:
            problems.append(issue('table-input', 'Table cannot be reached with pointer wheel and keyboard: '+str(exc), selector, box=table['box']))
        finally:
            cdp.evaluate('document.querySelector('+q+').scrollLeft=0;document.querySelector('+q+').scrollTop=0')
    cdp.evaluate('scrollTo({top:0,behavior:"instant"})')
    return problems, checked


def screenshot(cdp, output, name, box=None, scale=1):
    """Crop around the failing content, including content below the first viewport."""
    dims = cdp.evaluate('({width:innerWidth,height:document.documentElement.scrollHeight})')
    b = box or {'x': 0, 'y': 0, 'width': dims['width'], 'height': 900}
    clip = {'x': max(0, b['x']-8), 'y': max(0, b['y']-8),
            'width': max(1, min(dims['width'], b['width']+16)),
            'height': max(80, min(900, b['height']+16)), 'scale': scale}
    clip['width'] = min(clip['width'], max(1, dims['width']-clip['x']))
    path = output / (name + '.png')
    path.parent.mkdir(parents=True, exist_ok=True)
    data = cdp.call('Page.captureScreenshot', {'format': 'png', 'captureBeyondViewport': True, 'clip': clip})['data']
    path.write_bytes(base64.b64decode(data))
    return str(path)


def case_variants(page, widths=(1366,390), themes=('light','dark'), profile='full'):
    variants=[(w,t,'screen') for w in (*widths,*((320,) if page.get('tables') and 320 not in widths else ())) for t in themes]
    if page.get('tables') and page['type']=='guide':variants += [(1366,t,'print') for t in themes]
    if profile=='release':variants=[v for v in variants if v in ((390,'light','screen'),(390,'dark','screen'),(1366,'light','screen'),(320,'light','screen'))]
    return variants


def inspect(cdp, base, pages, output, now, *, widths=(1366, 390), themes=('light', 'dark'), interactions=True, snapshots=False, semantics=None, profile='full', evidence=True, baseline=None, deadline=None):
    output.mkdir(parents=True, exist_ok=True)
    cases, failures, sources, source_contexts = [], [], set(), {}
    try:
        facts = json.loads(fetch(base + '/data/current-facts.json'))
    except (OSError, ValueError):
        facts = {}
    query = None
    for page in pages:
        # Derive a guaranteed present query from the site's own search index.
        if page['type'] == 'search-results' and query is None:
            try:
                index = json.loads(fetch(base + '/assets/search-index.json'))
                from collections import Counter
                words = Counter(word for item in index[:5000] for word in set(re.findall(r'[a-zåäö]{4,}',item['title'].lower())))
                query = min(words,key=lambda word:(-words[word],word)) if words else 'uutinen'
            except (OSError, ValueError, IndexError, KeyError):
                query = 'uutinen'
        path = page['path'].replace('__READER_QUERY__', urllib.parse.quote(query or 'uutinen'))
        route_error=None
        try:
            fetch(base+path)
        except urllib.error.HTTPError as exc:
            if not (page['type']=='404' and exc.code==404):
                route_error=issue('route-unavailable','Expected page returns HTTP '+str(exc.code),status_code=exc.code)
        except (OSError,ValueError) as exc:
            route_error=issue('route-unavailable','Expected page could not be read: '+str(exc))
        variants=case_variants(page,widths,themes,profile)
        for width, theme, media in variants:
            if deadline and time.monotonic()>deadline:raise BrowserFailure('Release exceeded its time budget')
            label = f"{page['type']}/{digest(page['path'])[:10]}/{width}/{theme}/{media}"
            case = {'id': label, 'page': path, 'type': page['type'], 'width': width, 'theme': theme, 'media': media,'requested_page':page['path']}
            try:
                navigate(cdp, base + path, width, theme, media, now)
                cdp.evaluate('window.__readerFacts='+json.dumps(facts))
                cdp.evaluate('window.__readerSemantics='+json.dumps(semantics or {}))
                if page['type'] == 'municipality-town':
                    # Fill the requested town state before measuring it.
                    extra, actions = interaction(cdp, page, width, output / label if evidence else None,representative=profile=='release')
                else:
                    extra, actions = [], []
                if profile=='release' and interactions and media=='screen' and page['type']!='municipality-town':
                    extra, actions = interaction(cdp,page,width,output/label if evidence else None,representative=True)
                    cdp.evaluate('window.__readerFacts='+json.dumps(facts))
                    cdp.evaluate('window.__readerSemantics='+json.dumps(semantics or {}))
                if actions:
                    settle_page(cdp)  # Controls can add rows with pictures.
                measured = cdp.evaluate(RULES)
                problems = measured['findings'] + date_findings(measured['dates'], now) + extra
                if route_error:
                    problems.append(dict(route_error))
                if page['type']!='404' and cdp.evaluate("!!document.querySelector('main > .missing')"):
                    problems.append(issue('route-unavailable','Expected page renders the site missing-page template'))
                if interactions and media == 'screen' and profile!='release':
                    after, actions = interaction(cdp, page, width, output / label if evidence else None,representative=profile=='release')
                    problems += after
                    settle_page(cdp)
                    post = cdp.evaluate(RULES)
                    # Re-evaluate content after pickers and controls; deduplicate exact rows.
                    problems += post['findings']
                    problems += date_findings(post['dates'], now)
                    table_problems, checked = table_input(cdp, post['tables'])
                    problems += table_problems
                    case['tables_input_checked'] = checked
                if interactions and profile=='release' and media=='screen':
                    table_problems, checked=table_input(cdp,measured['tables'],representative=True)
                    problems+=table_problems
                    case['tables_input_checked']=checked
                if cdp.errors:
                    problems.append(issue('script-error', 'Browser reported script errors', errors=cdp.errors[:12]))
                for link in measured['links']:
                    sources.add(link['url'])
                    source_contexts.setdefault(link['url'],{**case,'selector':link['selector'],'box':link['box']})
                case.update(title=measured['title'], actions=actions,
                            unmeasured_contrast=measured['unmeasuredContrast'], findings=len(problems))
                if snapshots:
                    case['screenshots'] = capture_regions(cdp, output, label, measured['regions'])
            except (BrowserFailure, OSError, ValueError, KeyError) as exc:
                problems = [issue('page-failed', str(exc))]
                case['findings'] = 1
            # Exact repeats before/after interaction need one artifact. Retain
            # genuinely different post-interaction samples of the same rule.
            problems = list({digest(p): p for p in problems}.values())
            case['findings'] = len(problems)
            def relative_urls(value):
                if isinstance(value, str):
                    return value.replace(base, '')
                if isinstance(value, list):
                    return [relative_urls(v) for v in value]
                if isinstance(value, dict):
                    return {k: relative_urls(v) for k,v in value.items()}
                return value
            problems = relative_urls(problems)
            for number, finding in enumerate(problems):
                finding.update({k: case[k] for k in ('page', 'type', 'width', 'theme', 'media')})
                # Concrete selectors/text remain evidence; identity is the component key.
                if not finding.get('component'):
                    try:
                        finding['component']=cdp.evaluate('window.__readerComponent?.(document.querySelector('+json.dumps(finding.get('selector','main'))+'))') or component(finding)
                    except BrowserFailure:
                        finding['component']=component(finding)
                finding['signature'] = finding_signature(finding)
                try:
                    if evidence and not finding.get('screenshot') and (baseline is None or worse(finding,baseline)):
                        finding['screenshot'] = screenshot(cdp, output, label + f'/fault-{number:03}', finding.get('box'))
                except (BrowserFailure, OSError) as exc:
                    finding['screenshot_error'] = str(exc)
                failures.append(finding)
            cases.append(case)
            (output / 'progress.json').write_text(json.dumps({'cases': len(cases), 'page': path, 'variant': label, 'findings': len(failures)}))
            case_path = output / 'cases' / (label + '.json')
            case_path.parent.mkdir(parents=True, exist_ok=True)
            case_path.write_text(json.dumps({'case':case,'findings':problems},ensure_ascii=False))
    return cases, failures, sorted(sources), source_contexts


def capture_regions(cdp, output, label, regions):
    """Cover full header/main/footer in bounded tiles, quarter-resolution PNGs."""
    shots = []
    for region in regions:
        if not region['box']:
            continue
        b = region['box']
        for tile, y in enumerate(range(0, max(1, int(b['height'])), 6000)):
            clip = {'x': max(0, b['x']), 'y': max(0, b['y'] + y), 'width': max(1, b['width']),
                    'height': max(1, min(6000, b['height'] - y)), 'scale': .25}
            name = label + '/' + region['selector'] + '-' + str(tile)
            path = output / (name + '.png')
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(base64.b64decode(cdp.call('Page.captureScreenshot', {
                'format': 'png', 'captureBeyondViewport': True, 'clip': clip})['data']))
            shots.append({'id': name, 'region': region['selector'], 'tile': tile, 'path': str(path), 'clip': clip})
    return shots


def pixel_difference(old, new):
    from PIL import Image, ImageChops
    with Image.open(old) as a, Image.open(new) as b:
        if a.size != b.size:
            return {'fraction': 1.0, 'dimensions_changed': True, 'old_size': a.size, 'new_size': b.size}
        diff = ImageChops.difference(a.convert('RGB'), b.convert('RGB'))
        # Ignore only PNG channel noise below two levels. Every other changed pixel counts.
        mask = diff.convert('L').point(lambda v: 255 if v > 1 else 0)
        changed = mask.histogram()[255]
        return {'fraction': changed / (a.width*a.height), 'changed_pixels': changed, 'pixels': a.width*a.height}


def compare_cases(old, new, declaration):
    changes, failures = [], []
    allowed = declaration.get('page_types', [])
    if not isinstance(allowed,list) or any(not isinstance(kind,str) or kind not in (*REQUIRED,'all') for kind in allowed):
        raise ValueError('Declaration page_types must be a list of known page types or all')
    if not isinstance(declaration.get('screenshots',[]),list) or any(not isinstance(s,str) for s in declaration.get('screenshots',[])):
        raise ValueError('Declaration screenshots must be a list of screenshot identifiers')
    listed = set(declaration.get('screenshots', []))
    old_cases, new_cases = {c['id']: c for c in old}, {c['id']: c for c in new}
    for identity in sorted(old_cases.keys() | new_cases.keys()):
        before, after = old_cases.get(identity), new_cases.get(identity)
        page = after or before
        a = {s['id']: s for s in (before or {}).get('screenshots', [])}
        b = {s['id']: s for s in (after or {}).get('screenshots', [])}
        if not a and not b:
            failures.append(issue('comparison-unavailable', 'No screenshots available for ' + identity))
        for shot_id in sorted(a.keys() | b.keys()):
            delta = pixel_difference(a[shot_id]['path'], b[shot_id]['path']) if shot_id in a and shot_id in b else {'fraction': 1.0, 'region_added_or_removed': True}
            if delta['fraction']:
                change = {'id': shot_id, 'page': page['page'], 'type': page['type'], 'region': (b.get(shot_id) or a[shot_id])['region'],
                          'before': a.get(shot_id, {}).get('path'), 'after': b.get(shot_id, {}).get('path'), **delta}
                changes.append(change)
                if page['type'] not in allowed and 'all' not in allowed:
                    failures.append(issue('undeclared-change', 'Changed page type was not declared', **change))
                elif 'all' in allowed and shot_id not in listed:
                    failures.append(issue('unlisted-design-screenshot', 'Design declaration must list changed screenshot ' + shot_id, **change))
    return changes, failures


def source_sample(urls, limit):
    """Bounded GETs/redirects and host budget. No credentials or site mutations."""
    rows, hosts = [], set()
    import ipaddress
    import socket
    def public(url):
        parsed=urllib.parse.urlsplit(url)
        if parsed.scheme not in ('http','https') or not parsed.hostname or parsed.username:
            return False
        addresses=socket.getaddrinfo(parsed.hostname,parsed.port or 443)
        return bool(addresses) and all(ipaddress.ip_address(a[4][0]).is_global for a in addresses)
    for url in sorted(urls):
        parsed = urllib.parse.urlsplit(url)
        if parsed.scheme not in ('http', 'https') or parsed.hostname in hosts or parsed.username:
            continue
        # Do not let page content turn the nightly sample into a local-network probe.
        try:
            if not public(url):
                continue
        except OSError as exc:
            hosts.add(parsed.hostname)
            rows.append({'url': url, 'ok': False, 'reason': 'Source DNS lookup failed: '+str(exc)})
            if len(rows) >= limit or len(hosts) >= limit:
                break
            continue
        hosts.add(parsed.hostname)
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'UutistenlukijaReaderCheck/1.0'})
            class BoundedRedirect(urllib.request.HTTPRedirectHandler):
                count=0
                def redirect_request(self, req, fp, code, msg, headers, newurl):
                    self.count+=1
                    host=urllib.parse.urlsplit(newurl).hostname
                    if self.count>3 or not public(newurl) or host not in hosts and len(hosts)>=limit:
                        raise ValueError('Source redirect exceeds public-address/host/redirect budget')
                    hosts.add(host)
                    return super().redirect_request(req,fp,code,msg,headers,newurl)
            with urllib.request.build_opener(BoundedRedirect).open(req, timeout=8) as response:
                response.read(1024)
                rows.append({'url': url, 'final_url':response.url, 'ok': 200 <= response.status < 300, 'status': response.status})
        except urllib.error.HTTPError as exc:
            rows.append({'url': url, 'ok': False, 'status': exc.code})
        except (OSError,ValueError) as exc:
            rows.append({'url': url, 'ok': False, 'reason': str(exc)})
        if len(rows) >= limit or len(hosts)>=limit:
            break
    return rows


def check_site(target, output, *, mode='check', old=None, declaration=None,
               chromium_path=CHROMIUM, now=None, pages=None, widths=(1366, 390), themes=('light', 'dark'), interactions=True, source_limit=8, cache=None, previous=None):
    """Hook for rehearse.py: returns JSON-safe report with `ok`; never publishes.

    Caller must refuse release when report['ok'] is false. Artifacts under output
    must be retained with the rehearsal receipt. No engine modules are imported.
    """
    started = time.monotonic()
    now = now or datetime.now(timezone.utc)
    if mode == 'nightly':
        now += timedelta(days=1)
    output = Path(output).resolve()
    for checked in (target, old):
        if checked is not None and not str(checked).startswith(('http://','https://')):
            checked_root = Path(checked).resolve()
            if output == checked_root or checked_root in output.parents:
                raise ValueError('Evidence output must be outside the checked builds')
    protected = (Path('/home/pertt/.local/share/uutistenlukija'), Path('/home/pertt/work/uutistenlukija'))
    if any(output == p or p in output.parents for p in protected):
        raise ValueError('Evidence output must not be production state or checkout')
    output.mkdir(parents=True, exist_ok=True)
    report = {'ok': False, 'mode': mode, 'target': str(target), 'clock': now.isoformat(), 'findings': [], 'cases': [], 'pages': []}
    try:
        with ExitStack() as stack:
            if mode=='release':stack.enter_context(release_budget())
            def origin(value):
                if str(value).startswith(('http://', 'https://')):
                    return str(value).rstrip('/'), None
                root = Path(value).resolve()
                if not (root / 'index.html').is_file():
                    raise ValueError('Built site folder needs index.html')
                return stack.enter_context(serve(root)), root
            base, root = origin(target)
            chosen = pages or discover(base, root)
            discovered_pages=list(chosen)
            before_base = None
            if mode in ('compare','release'):
                if mode=='release' and old is None:
                    raise ValueError('RELEASE requires the current live build or live URL')
                if mode=='compare' and (old is None or declaration is None):
                    raise ValueError('COMPARE requires old build and a declaration file')
                if mode=='compare':
                    declaration_data=json.loads(Path(declaration).read_text())
                    compare_cases([],[],declaration_data)  # Validate before starting Chromium.
                    report['declaration']=declaration_data
                before_base, before_root = origin(old)
                before_pages = pages or discover(before_base, before_root)
                union = {(p['type'], p['path']): p for p in chosen}
                for page in before_pages:
                    union.setdefault((page['type'], page['path']), page)
                if mode=='compare':chosen = list(union.values())
                elif not pages:
                    try:
                        from .reader_release import representatives
                    except ImportError:
                        from reader_release import representatives
                    def read_from(base,root):
                        data={}
                        def read(file):
                            if file not in data:data[file]=(root/file).read_bytes() if root else fetch(base+'/'+file,allow_404=file=='404.html')
                            return data[file]
                        return read
                    chosen,report['skipped']=representatives(chosen,read_from(base,root),before_pages,read_from(before_base,before_root))
                    missing_live=sorted(set(REQUIRED)-{p['type'] for p in before_pages})
                    for kind in missing_live:report['findings'].append(issue('baseline-unavailable','Live build lacks representative '+kind,type=kind))
            if not pages:
                missing = sorted(set(REQUIRED) - {p['type'] for p in chosen})
                for kind in missing:
                    report['findings'].append(issue('missing-page-type', 'No representative for ' + kind, type=kind))
            report['pages'] = chosen
            semantics = semantic_inventory(base, root, discovered_pages)
            report['semantic_inventory'] = semantics
            browser = stack.enter_context(chromium(chromium_path))
            if mode=='release':
                # A release checks immutable bundles on separate origins. Reuse
                # their fonts/images/assets across viewport variants; diagnostic
                # fixtures and in-place mutation measurements keep cache disabled.
                browser.call('Network.setCacheDisabled',{'cacheDisabled':False})
                report['browser_http_cache']='immutable-release-bundles'
            # Block analytics and unrelated services while retaining same-origin application data.
            browser.call('Network.setBlockedURLs', {'urls': BLOCKED_URLS})
            baseline=[]
            if mode=='release':
                try:
                    from . import reader_release as planning
                except ImportError:
                    import reader_release as planning
                report['clock_policy']='Both sides use this exact browser/content clock; no clock rounding.'
                # Match route when possible, but never manufacture a missing old story
                # when a new story uses the same article shell.
                live_by_route={p['path']:p for p in before_pages}
                live_by_type={p['type']:p for p in reversed(before_pages)}
                baseline_pages=list({(p['type'],p['path']):p for candidate in chosen
                    for p in [live_by_route.get(candidate['path'],live_by_type.get(candidate['type'],candidate))]}.values())
                baseline_key=None;cached=None
                if cache and before_root:
                    cache_root=Path(cache).resolve()
                    if any(cache_root==p or p in cache_root.parents for p in protected):raise ValueError('Cache must be outside production')
                    if any(r and (cache_root==r or r in cache_root.parents) for r in (root,before_root)):raise ValueError('Cache must be outside checked builds')
                    inputs=digest({'tree':planning.tree_hash(before_root),'rules':RULES,
                        'policy':Path(__file__).with_name('reader_policy.py').read_text(),
                        'harness':Path(__file__).read_text(),'planning':Path(planning.__file__).read_text(),
                        'browser':Path(__file__).with_name('browser_check.py').read_text(),'clock':now.isoformat(),
                        'chromium':[str(chromium_path),Path(chromium_path).stat().st_size,Path(chromium_path).stat().st_mtime_ns],
                        'discovery':before_pages,'widths':widths,'themes':themes,'interactions':interactions})
                    baseline_key=inputs;cached=planning.load_cache(cache,baseline_key)
                missing_pages,reused_cases,reused_findings=planning.reuse_measurements(
                    baseline_pages,cached,lambda p:case_variants(p,widths,themes,'release'))
                report['live_cache_hit']=bool(reused_cases)
                report['live_cache_complete']=not missing_pages
                report['baseline_cache_reused_cases']=len(reused_cases)
                old_cases,baseline=list(reused_cases),list(reused_findings)
                if missing_pages:
                    measured_cases,measured_findings,_,_=inspect(browser,before_base,missing_pages,output/'baseline',now,
                        widths=widths,themes=themes,interactions=interactions,semantics=semantic_inventory(before_base,before_root,before_pages),
                        profile='release',evidence=False,deadline=started+RELEASE_SECONDS)
                    old_cases+=measured_cases;baseline+=measured_findings
                    if any(f['rule'] in ('page-failed','route-unavailable') for f in measured_findings):
                        report['findings'].append(issue('baseline-unavailable','Current live build could not be measured completely'))
                    elif baseline_key:
                        pool=planning.merge_measurements(cached,measured_cases,measured_findings)
                        planning.save_cache(cache,baseline_key,pool)
                report['baseline_cases']=old_cases
                report['baseline_findings']=baseline
                report['baseline_target']=str(old)
            cases, failures, sources, source_contexts = inspect(browser, base, chosen, output / 'candidate', now, widths=widths, themes=themes,
                                                interactions=interactions, snapshots=mode == 'compare', semantics=semantics,
                                                profile='release' if mode=='release' else 'full',baseline=baseline if mode=='release' else None,deadline=started+RELEASE_SECONDS if mode=='release' else None)
            report['cases'] = cases
            if mode=='release':
                failures,report['remaining_findings']=release_decision(failures,baseline)
            if mode!='compare':report['findings'] += failures
            if mode == 'compare':
                old_cases, old_failures, _, _ = inspect(browser, before_base, chosen, output / 'baseline', now, widths=widths, themes=themes,
                                                     interactions=interactions, snapshots=True, semantics=semantic_inventory(before_base,before_root,chosen))
                report['baseline_findings'] = old_failures
                regressions,report['remaining_findings']=release_decision(failures,old_failures)
                report['findings']+=regressions
                if any(f['rule'] in ('page-failed','route-unavailable','script-error') for f in old_failures):
                    report['findings'].append(issue('baseline-unavailable','Comparison baseline could not be measured completely'))
                report['changes'], differences = compare_cases(old_cases, cases, declaration_data)
                report['findings'] += differences
            if mode == 'nightly':
                report['source_sample'] = source_sample(sources, max(1, min(source_limit, 12)))
                for number, sample in enumerate(report['source_sample']):
                    if sample['ok']:
                        continue
                    context=source_contexts.get(sample['url'],{})
                    finding=issue('source-unavailable','Sampled source is unavailable',**sample,**context)
                    if context:
                        try:
                            navigate(browser,base+context['page'],context['width'],context['theme'],context['media'],now)
                            if context['type']=='municipality-town':
                                interaction(browser,{'type':'municipality-town'},context['width'])
                            finding['screenshot']=screenshot(browser,output,'sources/failure-'+str(number),context['box'])
                        except (BrowserFailure,OSError) as exc:
                            finding['screenshot_error']=str(exc)
                    report['findings'].append(finding)
    except (Exception, ReleaseDeadline) as exc:
        report['findings'].append(issue('release-timeout' if isinstance(exc,ReleaseDeadline) else 'checker-failed', str(exc)))
    for finding in report['findings']:
        finding.setdefault('signature', digest(finding))
    report['elapsed_seconds'] = round(time.monotonic()-started, 3)
    report['budget_seconds'] = RELEASE_SECONDS if mode=='release' else 900 if mode=='nightly' else None
    report['refused'] = len(report['findings'])
    report['ok'] = report['refused'] == 0
    if mode=='release':
        report['within_three_minutes']=report['elapsed_seconds']<=180
        if report['elapsed_seconds']>RELEASE_SECONDS:
            report['findings'].append(issue('release-timeout','Release measurement exceeded its time budget'))
            report['refused']+=1;report['ok']=False
    if mode=='nightly':
        prior=[]
        if previous:
            try:
                prior_doc=json.loads(Path(previous).read_text())
                prior=prior_doc['findings']
                if prior_doc.get('mode')!='nightly':raise ValueError('Previous report must be nightly')
            except (OSError,ValueError,KeyError) as exc:
                report['findings'].append(issue('checker-failed','Cannot read previous nightly: '+str(exc)))
        report['components'],report['alerts']=nightly_summary(report['findings'],prior)
        report['complete']=not any(f['rule'] in ('checker-failed','page-failed','missing-page-type') for f in report['findings'])
        report['refused']=0
        report['ok']=True  # A nightly receipt is always nonblocking. Alerts are separate.
        report['nonblocking']=True
        report['within_fifteen_minutes']=report['elapsed_seconds']<=900
    report['status'] = 'READER NIGHTLY REPORT' if mode=='nightly' else 'READER CHECK OK' if report['ok'] else 'REFUSED'
    (output / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    return report


def check_release(root, output, *, old=None, now=None, cache=None):
    """Differential rehearsal hook; supply current live build/URL and content clock.

    No page/viewport/control bypass is exposed. Known faults become remaining
    findings, severe ones marked already_live; new or increased severe harm always refuses. The separate COMPARE command still enforces visual declarations.
    """
    return check_site(root, output, mode='release', old=old, now=now, cache=cache)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('target', help='built folder or live base URL')
    parser.add_argument('--output', required=True)
    parser.add_argument('--mode', choices=['check', 'release', 'compare', 'nightly'], default='release', type=str.lower)
    parser.add_argument('--old')
    parser.add_argument('--declaration')
    parser.add_argument('--cache',help='Scratch live-measurement cache (exact build hash and content clock)')
    parser.add_argument('--previous',help='Previous nightly report.json for alert comparison')
    parser.add_argument('--chromium', default=CHROMIUM)
    parser.add_argument('--now', help='ISO clock for reproducible evidence; NIGHTLY adds one day')
    parser.add_argument('--json', action='store_true', help='emit only machine JSON on stdout')
    args = parser.parse_args()
    try:
        report = check_site(args.target, args.output, mode=args.mode, old=args.old, declaration=args.declaration,
                            chromium_path=args.chromium,cache=args.cache,previous=args.previous,
                            now=datetime.fromisoformat(args.now) if args.now else None)
    except Exception as exc:
        refused = {'ok':False,'status':'REFUSED','findings':[issue('checker-failed',str(exc))]}
        print(json.dumps(refused) if args.json else 'REFUSED: '+str(exc))
        return 1
    if args.json:
        print(json.dumps(report, ensure_ascii=False))
    else:
        print(report['status'])
        print(f"{len(report['cases'])} rendered cases, {report['refused']} refusals, {report['elapsed_seconds']} seconds")
        for row in report['findings']:
            if not row.get('allowed'):
                print(f"{row.get('page', '-')} {row.get('width', '-')} {row.get('theme', '-')} {row.get('media', '-')} {row['rule']}: {row['message']} {row.get('screenshot', row.get('after', ''))}")
        print('JSON: ' + str(Path(args.output).resolve() / 'report.json'))
        if report['mode']=='release' and not report['within_three_minutes']:
            print('Release check took longer than its three-minute target.')
        if report['mode']=='nightly':
            print(str(len(report['alerts']))+' alerts; report is nonblocking; complete='+str(report['complete']))
    return 0 if report['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
