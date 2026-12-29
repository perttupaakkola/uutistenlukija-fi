"""Two pinned Finnish public sources, private preparation only; no media inference."""
from .primary_data import binding_and_text, FILES, capture_primary, Links, TABLE
_AUTO_PRIMARY = object()
import hashlib
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

from .diagnostics import safe_error
from .editorial import ROOT, digest, timestamp, validate_packet, web_url
from .intake import fetch

POLICY = Path(__file__).resolve().parents[1] / 'sources/finnish-official.json'

# Candidate depth retained per provider so a stale or failing lead item does not consume the
# provider's whole tick. The one-admission-per-tick cap is enforced by the caller, not here.
DEPTH_PER_PROVIDER = 3

# An extracted body longer than this is an aggregator/hub page, not one news article.
# Real articles measured 1,635-5,045 chars; the one hub page seen was 38,371. Kept below
# editorial.text()'s 20,000 excerpt cap so this check reports the real reason first.
MAX_ARTICLE_CHARS = 12000
# Providers whose article extraction and rights capture live in official_additional.py.
# Kept in one place so adding a source cannot leave a half-wired branch behind.
POLICE_PROVIDERS = ('poliisi-helsinki', 'poliisi-ita-uusimaa', 'poliisi-lansi-uusimaa',
                    'poliisi-sisa-suomi', 'poliisi-lounais-suomi', 'poliisi-oulu',
                    'poliisi-ita-suomi', 'poliisi-hame', 'poliisi-kaakkois-suomi',
                    'poliisi-lappi', 'poliisi-pohjanmaa')
POLICE_FEEDS_PER_TICK = 3
ADDITIONAL_PROVIDERS = ('kuntaliitto', 'ecb', 'ec-press', 'kuopio', 'vantaa', 'espoo',
                        'valtioneuvosto', 'oulu', 'sttinfo', 'epressi') + POLICE_PROVIDERS
# Same-host HTML news listings used when a provider's RSS feed itself breaks.
# 13 Dec 2026: www.espoo.fi/fi/rss/news began 301-redirecting to admin.espoo.fi, which
# redirects to itself, so Espoo discovery failed every tick although its news pages and
# rights page still served normally. Listing links carry no dates; collection re-verifies
# freshness (48 h) and current rights for every candidate, exactly as for the feed.
HTML_INDEX_FALLBACK = {'espoo': 'https://www.espoo.fi/fi/uutiset'}

# Providers discovered from an RSS index (rather than an HTML link list).
RSS_PROVIDERS = ('helsinki', 'ecb', 'ec-press', 'kuopio', 'vantaa', 'espoo',
                 'valtioneuvosto', 'oulu', 'sttinfo', 'epressi') + POLICE_PROVIDERS

# Publication order for round-robin discovery. Every provider in the policy must appear
# here, or it is silently never discovered.
PROVIDER_ORDER = ('nasa-modis', 'helsinki', 'stat', 'kuntaliitto', 'ecb', 'ec-press',
                  'kuopio', 'vantaa', 'espoo', 'valtioneuvosto', 'oulu',
                  'sttinfo', 'epressi') + POLICE_PROVIDERS

VOID = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'param', 'source', 'track', 'wbr'}


class Page(HTMLParser):
    """Extract visible text from selected source blocks; never script or navigation text."""
    def __init__(self, select):
        super().__init__()
        self.select, self.stack, self.parts = select, [], []
        self.meta, self.links, self.times = {}, [], []

    def handle_starttag(self, tag, attrs):
        a = {k: ('' if v is None else v) for k, v in attrs}
        if tag == 'meta':
            self.meta[a.get('property', a.get('name'))] = a.get('content', '')
        if tag == 'a' and a.get('href'):
            self.links.append(a)
        if tag == 'time' and a.get('datetime'):
            self.times.append(a['datetime'])
        inherited = self.stack[-1][1] if self.stack else False
        blocked = tag in ('script', 'style', 'nav', 'svg') or bool(self.stack and self.stack[-1][2])
        if tag not in VOID:
            self.stack.append((tag, inherited or self.select(tag, a), blocked))
        if tag in ('p', 'li', 'h1', 'h2', 'h3', 'br'):
            self.parts.append('\n')

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        for i in range(len(self.stack)-1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break
        if tag in ('p', 'li', 'h1', 'h2', 'h3', 'div', 'section'):
            self.parts.append('\n')

    def handle_data(self, data):
        if self.stack and self.stack[-1][1] and not self.stack[-1][2]:
            self.parts.append(data)

    def text(self):
        return '\n'.join(' '.join(line.split()) for line in ''.join(self.parts).splitlines() if line.strip())


def parse(raw, select):
    page = Page(select)
    page.feed(raw.decode('utf-8'))
    return page


def policy():
    data = json.loads(POLICY.read_text())
    if data['mode'] != 'official-text-v1' or data['max_source_age_hours'] != 48:
        raise ValueError('Unreviewed official-source policy')
    return data


def pdf_text(raw):
    """Extract text from a licence PDF. Strict: failure must never look like success."""
    from io import BytesIO
    from pdfminer.high_level import extract_text
    try:
        text = extract_text(BytesIO(raw))
    except Exception as error:
        raise ValueError('Municipal reuse document is not readable as text') from error
    normalised = ' '.join(text.split())
    if len(normalised) < 200:
        raise ValueError('Municipal reuse document yielded no substantive text')
    return normalised


def rights_text(raw, provider):
    if provider == 'kuopio':
        # Kuopio publishes its reuse licence only as a PDF. Pin the exact document by file
        # hash (stronger than rendered text: the document is immutable) and require the
        # commercial-reuse grant to be present in its extractable text, so a swapped or
        # silently revised licence fails closed.
        import hashlib
        document = policy()['providers']['kuopio'].get('rights_document_sha256')
        if hashlib.sha256(raw).hexdigest() != document:
            raise ValueError('Municipal reuse document changed; independent review required')
        text = pdf_text(raw)
        for required in ('käyttöehdot', 'kaupallisesti'):
            if required not in text:
                raise ValueError('Municipal reuse document no longer grants the reviewed rights')
        return text
    if provider in ADDITIONAL_PROVIDERS:
        from .official_additional import rights_text as additional_rights
        return additional_rights(raw, provider)
    if provider == 'helsinki':
        page = parse(raw, lambda tag, a: 'notes' in a.get('class', '').split())
        licenses = [a['href'] for a in page.links if a.get('rel') == 'dc:rights']
        if set(licenses) != {'https://creativecommons.org/licenses/by/4.0/', 'https://creativecommons.org/licenses/by/4.0/deed.fi'}:
            raise ValueError('Missing exact dataset reuse licence')
        return page.text() + '\n' + licenses[0]
    page = parse(raw, lambda tag, a: tag == 'main')
    licenses = sorted({a['href'] for a in page.links if 'creativecommons.org/' in a['href']})
    if licenses != ['https://creativecommons.org/licenses/by/4.0/deed.fi']:
        raise ValueError('Missing exact Statistics Finland reuse licence')
    return page.text() + '\n' + licenses[0]


# poliisi.fi sits behind a Cloudflare rate limit keyed on our IP. Discovery used to fire three
# police feeds ~0.03 s apart (plus rights + article fetches when collecting a police story),
# and the third request of a batch was answered "429 Too Many Requests" on most ticks
# (Länsi-Uusimaa / Oulu, Nov 2026). Space same-host requests and retry a 429 exactly once
# after a pause; a second 429 propagates so the tick moves on instead of looping.
# 10 Nov 2026: spacing alone did not stop it. The Oulu feed keeps getting
# "429 cf-mitigated: challenge" at random (measured 429 429 200 429... at 6 s spacing
# on a quiet IP), so a single retry 20 s later also failed on 6 of ~40 due ticks.
# Retry a bounded number of times with growing pauses; the last 429 still propagates.
HOST_SPACING_SECONDS = {'poliisi.fi': 2.5, 'ec.europa.eu': 1.5}
RATE_LIMIT_RETRY_SECONDS = 20
RATE_LIMIT_PAUSES = (15, 30)  # pauses before attempt 2 and 3; then give up for this tick
TRANSIENT_RETRY_HOSTS = frozenset({'stat.fi'})
TRANSIENT_HTTP_CODES = frozenset({502, 503, 504})
TRANSIENT_RETRY_PAUSES = (3, 6)  # pauses before attempt 2 and 3; then give up for this tick
_last_host_fetch = {}


def _is_timeout_error(error):
    import socket
    from urllib.error import URLError
    if isinstance(error, (TimeoutError, socket.timeout)):
        return True
    return isinstance(error, URLError) and isinstance(error.reason, (TimeoutError, socket.timeout))


def _spaced_fetch(url, hosts):
    import time
    from urllib.error import HTTPError, URLError
    from urllib.parse import urlsplit
    host = urlsplit(url).hostname or ''
    gap = HOST_SPACING_SECONDS.get(host)
    rate_attempts = len(RATE_LIMIT_PAUSES) + 1 if gap else 1
    transient_attempts = len(TRANSIENT_RETRY_PAUSES) + 1 if host in TRANSIENT_RETRY_HOSTS else 1
    attempts = max(rate_attempts, transient_attempts)
    for attempt in range(1, attempts + 1):
        if gap:
            wait = _last_host_fetch.get(host, 0) + gap - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            _last_host_fetch[host] = time.monotonic()
        try:
            return fetch(url, hosts)
        except HTTPError as error:
            if error.code == 429 and gap and attempt < rate_attempts:
                try:
                    pause = int(error.headers.get('Retry-After') or RATE_LIMIT_PAUSES[attempt - 1])
                except (TypeError, ValueError, AttributeError):
                    pause = RATE_LIMIT_RETRY_SECONDS
                time.sleep(min(max(pause, 1), 60))
                continue
            if (host in TRANSIENT_RETRY_HOSTS and error.code in TRANSIENT_HTTP_CODES
                    and attempt < transient_attempts):
                time.sleep(min(max(TRANSIENT_RETRY_PAUSES[attempt - 1], 0), 60))
                continue
            raise
        except (TimeoutError, URLError) as error:
            if (host in TRANSIENT_RETRY_HOSTS and _is_timeout_error(error)
                    and attempt < transient_attempts):
                time.sleep(min(max(TRANSIENT_RETRY_PAUSES[attempt - 1], 0), 60))
                continue
            raise


POLICE_COPY_HOURS = 12


def police_feed(provider, spec, state_dir, now):
    """A police feed, or our last copy of it when Cloudflare refuses us.

    25 Dec 2026: the challenge is random, so some refusals outlive every retry. One of them took the Oulu
    feed out of the very round that filled the day's free slot. The copy only says which pages exist; the
    page itself is still fetched, dated and checked before anything is used.
    """
    from urllib.error import HTTPError
    copy = Path(state_dir) / 'police-feeds' / (provider + '.xml') if state_dir else None
    _note_police_asked(provider, state_dir, now)
    try:
        raw = response(spec['index'], spec['hosts'])
    except HTTPError as error:
        age = now.timestamp() - copy.stat().st_mtime if copy and copy.exists() else -1
        if error.code != 429 or not 0 <= age <= POLICE_COPY_HOURS * 3600:
            raise
        print(f'Police feed refused (429), our copy from {age / 60:.0f} min ago was read: {provider}',
              file=sys.stderr, flush=True)
        return copy.read_bytes()
    if copy:
        try:
            if ET.fromstring(raw).findall('./channel/item'):
                copy.parent.mkdir(parents=True, exist_ok=True)
                temporary = copy.with_suffix('.tmp')
                temporary.write_bytes(raw)
                os.utime(temporary, (now.timestamp(),) * 2)
                os.replace(temporary, copy)
        except ET.ParseError:
            pass  # discover() reports a broken feed; the last good copy stays
    return raw


def response(url, hosts, allow_pdf=False, allow_json=False):
    raw, mime, final = _spaced_fetch(url, hosts)
    allowed = ('text/html', 'application/rss+xml', 'application/xml', 'text/xml')
    if allow_pdf:
        # Only the rights fetch may take a PDF (Kuopio publishes its licence that way), and
        # only by exact document hash. Article fetches never reach this path.
        allowed += ('application/pdf',)
    if allow_json:
        allowed += ('application/json',)
    if final != url or mime not in allowed:
        raise ValueError('Unexpected official source response')
    return raw


def _police_asked(state_dir):
    try:
        data = json.loads((Path(state_dir) / 'police-asked.json').read_text(encoding='utf-8'))
        return {p: float(data[p]) for p in POLICE_PROVIDERS if p in data}
    except (OSError, ValueError, TypeError):
        return {}


def _note_police_asked(provider, state_dir, now):
    if not state_dir:
        return
    path = Path(state_dir) / 'police-asked.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps({**_police_asked(state_dir), provider: now.timestamp()}, sort_keys=True), encoding='utf-8')
    os.replace(temporary, path)


def active_police_providers(now, state_dir=None, count=POLICE_FEEDS_PER_TICK):
    """The police feeds that have waited longest; the clock only decides between equals.

    27 Dec 2026: rounds come about every 15.7 minutes and some only finish a page refresh, so with the bare
    clock the group holding Lounais-Suomi lost its turn twice in a row and a fatal crash stayed unread.
    """
    # The last batch is filled up from the second one: every round reads the same number, and no
    # feed is asked twice in a row.
    ring = POLICE_PROVIDERS + POLICE_PROVIDERS[POLICE_FEEDS_PER_TICK:2 * POLICE_FEEDS_PER_TICK]
    batches = [ring[i:i + POLICE_FEEDS_PER_TICK]
               for i in range(0, len(POLICE_PROVIDERS), POLICE_FEEDS_PER_TICK)]
    from .wire_memory import turn
    group = batches[turn(now, len(batches))]
    asked = _police_asked(state_dir) if state_dir else {}
    return set(sorted(POLICE_PROVIDERS, key=lambda p: (asked.get(p, 0), p not in group))[:count])


def html_index_candidates(raw, spec, provider, excluded):
    """Article links from a provider's own HTML news listing (feed-outage fallback)."""
    page = parse(raw, lambda tag, attrs: tag == 'main')
    rows = []
    for link in page.links[:500]:
        url = urljoin(spec['index'], link['href'])
        if url not in excluded and re.fullmatch(spec['article_pattern'], url):
            rows.append({'family': 'finnish-official', 'provider': provider, 'url': url})
    return list({r['url']: r for r in rows}.values())[:50]


def kuntaliitto_candidates(raw, spec, now, excluded):
    """Use teaser dates when Kuntaliitto supplies them; undated links fail closed later."""
    blocks = re.findall(r'<article\b[^>]*\blisting-item\b.*?</article>',
                        raw.decode('utf-8'), re.I | re.S)
    rows = []
    for block in blocks[:50]:
        page = parse(block.encode('utf-8'), lambda tag, attrs: True)
        links = [urljoin(spec['index'], link['href']) for link in page.links
                 if re.fullmatch(spec['article_pattern'], urljoin(spec['index'], link['href']))]
        dates = re.findall(r'\b\d{1,2}\.\d{1,2}\.\d{4}\b', page.text())
        if dates:
            if len(set(dates)) != 1:
                continue
            day = datetime.strptime(dates[0], '%d.%m.%Y')
            published = day.replace(tzinfo=ZoneInfo(spec['timezone'])).astimezone(timezone.utc)
            age = (now - published).total_seconds()
            if not 0 <= age <= 48 * 3600:
                continue
        for url in links:
            if url not in excluded:
                rows.append({'family': 'finnish-official', 'provider': 'kuntaliitto',
                             'url': url})
    if blocks:
        return rows
    # If the publisher removes teaser dates/containers, retain the previous bounded link
    # discovery and let collection failure memory prevent a hot retry loop.
    page = parse(raw, lambda tag, attrs: tag == 'main')
    for link in page.links[:500]:
        url = urljoin(spec['index'], link['href'])
        if url not in excluded and re.fullmatch(spec['article_pattern'], url):
            rows.append({'family': 'finnish-official', 'provider': 'kuntaliitto',
                         'url': url})
    return rows[:50]


def ec_press_api_url(url):
    match = re.fullmatch(
        r'https://ec\.europa\.eu/commission/presscorner/detail/fi/([a-z]+)_(\d{2})_(\d+)',
        url)
    if not match:
        raise ValueError('Unapproved Commission Press Corner article URL')
    reference = f'{match.group(1).upper()}/{match.group(2)}/{match.group(3)}'
    return ('https://ec.europa.eu/commission/presscorner/api/documents?reference=' +
            reference.replace('/', '%2F') + '&language=fi')


def rss_candidates(raw, spec, provider, now, excluded):
    """Fresh, allowed and unused links of an institution's own feed."""
    try:
        items = ET.fromstring(raw).findall('./channel/item')
    except ET.ParseError as error:
        raise ValueError('Invalid official RSS') from error
    rows = []
    for item in items[:50]:
        url = item.findtext('link', '')
        try:
            date = parsedate_to_datetime(item.findtext('pubDate', ''))
            if date.tzinfo is None:
                raise ValueError('Missing RSS timezone')
            age = (now-date).total_seconds()
        except (ValueError, TypeError):
            continue
        if url not in excluded and 0 <= age <= 48*3600 and re.fullmatch(spec['article_pattern'], url):
            # Feed titles can reject or prioritise a fetch. They never enter
            # the article packet, which is reconstructed from captured bytes.
            row = {'family': 'finnish-official', 'provider': provider, 'url': url}
            if item.findtext('title'):
                row['_headline'] = item.findtext('title')[:400]
            rows.append(row)
    return rows


POLICE_WAITING_HOURS = 6  # quiet rounds refresh two of the eleven copies every half hour or so


def police_waiting(provider, state_dir, now, excluded):
    """Serious events in our recent copy of a police feed whose turn it is not. Costs no request.

    Eleven feeds take turns of three, so the round that fills the day's free slot asks only three. A
    killing reported in a fourth district would otherwise lose to a lane closure.
    """
    from .consequence import police_event
    copy = Path(state_dir) / 'police-feeds' / (provider + '.xml') if state_dir else None
    try:
        if not 0 <= now.timestamp() - copy.stat().st_mtime <= POLICE_WAITING_HOURS * 3600:
            return []
        rows = rss_candidates(copy.read_bytes(), policy()['providers'][provider], provider, now, excluded)
    except (AttributeError, OSError, ValueError):
        return []
    return [row for row in rows if police_event(row.get('_headline', ''))][:DEPTH_PER_PROVIDER]


def discover(config, now=None, excluded=(), errors=None, provider_only=None):
    """Round-robin bounded discovery; collection still verifies dates and current rights."""
    settings = config['discovery']
    limit = settings.get('max_candidates', 5)
    if type(limit) is not int or not 1 <= limit <= 5:
        raise ValueError('Discovery limit must be 1–5')
    now = now or datetime.now(timezone.utc)
    active_police = (set(POLICE_PROVIDERS) if provider_only in POLICE_PROVIDERS
                     else active_police_providers(now, config.get('state_dir')))
    pools = []
    for provider, spec in policy()['providers'].items():
        if provider_only is not None and provider != provider_only:continue
        if provider in POLICE_PROVIDERS and provider not in active_police:continue
        try:
            index = spec['index']
            if provider == 'epressi':
                from .official_additional import epressi_feed_index
                index = epressi_feed_index(spec, now)
            raw = (police_feed(provider, spec, config.get('state_dir'), now)
                   if provider in POLICE_PROVIDERS else response(index, spec['hosts']))
        except (ValueError,OSError) as error:
            fallback = HTML_INDEX_FALLBACK.get(provider)
            if fallback is None:
                if errors is None:raise
                errors.append({'provider':provider,'stage':'discovery','error':safe_error(error)})
                continue
            try:
                listing = response(fallback, spec['hosts'])
            except (ValueError,OSError) as fallback_error:
                if errors is None:raise
                errors.append({'provider':provider,'stage':'discovery','error':safe_error(error)})
                errors.append({'provider':provider,'stage':'discovery-fallback','error':safe_error(fallback_error)})
                continue
            pools.append(html_index_candidates(listing, spec, provider, excluded)[:DEPTH_PER_PROVIDER])
            continue
        rows = []
        if provider in ('sttinfo', 'epressi'):
            # Press wires are aggregators: unlike an institutional feed, their indexes do not
            # authoritatively identify the publisher. Inspect exactly one rotating release
            # page per tick, so each wire performs at most two fetches (feed + page).
            from .official_additional import epressi_candidates, sttinfo_candidates
            try:
                candidates = sttinfo_candidates if provider == 'sttinfo' else epressi_candidates
                rows = candidates(raw, spec, now, excluded, response, config.get('state_dir'))
            except (ValueError, OSError) as error:
                if errors is None:
                    raise
                entry = {'provider': provider, 'stage': 'filtering'}
                if getattr(error, 'url', None):
                    entry['url'] = error.url
                entry['error'] = safe_error(error.__cause__ or error)
                errors.append(entry)
                rows = []
        elif provider in RSS_PROVIDERS:
            rows = rss_candidates(raw, spec, provider, now, excluded)
            if provider not in POLICE_PROVIDERS:
                # Only the first three are opened, and slots can be a day apart: a breach, an incident, a
                # danger or a dated change must not wait behind three newer notices. The rest keep feed order.
                from .consequence import preview
                rows.sort(key=lambda row: -max(preview(row), 3))
            if provider in POLICE_PROVIDERS:
                # Only the first three are opened: a killing must not wait behind three newer advisories.
                from .consequence import police_event
                rank = {'grave': 0, 'event': 1, 'found': 1}
                rows.sort(key=lambda row: rank.get(police_event(row.get('_headline', '')), 2))
        elif provider == 'kuntaliitto':
            rows = kuntaliitto_candidates(raw, spec, now, excluded)
        else:
            page = parse(raw, lambda tag, a: tag == 'main')
            for a in [a for a in (page.links[:500] if provider == 'kuntaliitto' else page.links) if re.fullmatch(spec['article_pattern'],urljoin(spec['index'],a['href']))][:50]:
                url = urljoin(spec['index'], a['href'])
                if url not in excluded and re.fullmatch(spec['article_pattern'], url):
                    rows.append({'family': 'finnish-official', 'provider': provider, 'url': url})
        # Keep candidate depth per provider (bounded), not just the first index entry, so a
        # stale lead item does not consume the provider's whole tick.
        pools.append(list({r['url']: r for r in rows}.values())[:DEPTH_PER_PROVIDER])
    result = []
    # Pool depth matters more than breadth here. The tick consumes one admission and skips
    # candidates that turn out stale or fail collection, so returning exactly `limit` items
    # (one per provider, always index 0) means a single stale index entry wastes that
    # provider for the whole tick. Measured 2026-09-16: Helsinki had 9 fresh candidates but
    # only one was ever tried, and kuntaliitto's index position 0 was a six-day-old item,
    # so every tick reported "Source is stale or future-dated" and went idle. Emit several
    # candidates per provider so the caller keeps falling back; the caller still enforces
    # the one-admission cap, and collection re-verifies freshness and rights for whichever
    # candidate it finally uses.
    depth = limit
    for i in range(depth):
        for rows in pools:
            if i < len(rows):
                result.append(rows[i])
    return result


_STAT_CUBE_BOUNDARY = re.compile(
    r'<section\b[^>]*\bid=["\'](?:cubes|calendar)["\']|CubeAttribute|id=["\']publishDateTitle-'
)


def _stat_published_time(raw, page):
    # Publication page's native machine timestamp, never the index fetch time.
    times = {value for value in page.times if 'T' in value}
    if len(times) == 1:
        published = next(iter(times))
    elif len(times) > 1:
        # StatFin release pages also render linked database table update dates
        # ("Päivitetty:") inside CubeAttribute cards. Restrict extraction to the
        # release header before those cards and fail closed unless exactly one
        # unambiguous ISO timestamp remains.
        html = raw.decode('utf-8')
        boundary = _STAT_CUBE_BOUNDARY.search(html)
        if boundary is None:
            raise ValueError('Missing or ambiguous publication timestamp')
        header = parse(html[:boundary.start()].encode('utf-8'), lambda tag, a: False)
        header_times = {value for value in header.times if 'T' in value}
        if len(header_times) != 1:
            raise ValueError('Missing or ambiguous publication timestamp')
        published = next(iter(header_times))
    else:
        raise ValueError('Missing or ambiguous publication timestamp')
    try:
        meta_day = datetime.strptime(page.meta.get('tk.published', '').strip(), '%d.%m.%Y').date()
    except ValueError as error:
        raise ValueError('Publication date disagreement') from error
    parsed = timestamp(published)
    if meta_day not in (parsed.date(), parsed.astimezone(ZoneInfo('Europe/Helsinki')).date()):
        raise ValueError('Publication date disagreement')
    return published


def source_fields(raw, provider, url=None, now=None):
    if provider in ADDITIONAL_PROVIDERS:
        from .official_additional import source_fields as additional_fields
        return additional_fields(raw, provider, url, now=now)
    if provider == 'helsinki':
        page = parse(raw, lambda tag, a: 'component--paragraph-text' in a.get('class', '').split() or 'component--lead-in' in a.get('class', '').split())
        published = page.meta.get('article:published_time')
    else:
        page = parse(raw, lambda tag, a: any(c.startswith(('julkaisu_ingressText__', 'julkaisu_publicationContent__')) for c in a.get('class', '').split()))
        published = _stat_published_time(raw, page)
    title = page.meta.get('og:title', '').split(' | ')[0].strip()
    if not title or not published or len(page.text()) < 200:
        raise ValueError('Missing substantive source text, title or date')
    # A hub/landing page is not a news item: it aggregates many updates for one topic and
    # extracts to tens of thousands of characters (measured: 38,371 vs 1,635-5,045 for real
    # articles). Publishing one would present a project index as a single story, and the
    # excerpt validator rejects it anyway. Refuse it here with a diagnosable reason rather
    # than as a misleading "Invalid source excerpt".
    if len(page.text()) > MAX_ARTICLE_CHARS:
        raise ValueError('Source is an aggregator/hub page, not a single article')
    if re.search(r'all rights reserved|kaikki oikeudet pidätetään|tekijänoikeu|copyright|©', page.text(), re.I):
        raise ValueError('Article-specific rights statement requires manual review')
    return {'id': 'A', 'title': title, 'published_at': published, 'text': page.text()}


def collect(recipe, state_dir, now=None, search=None, *, primary_data=_AUTO_PRIMARY):
    """Collect one source into a packet.

    `search` is an optional callable (query, limit) -> [{'url','title'}] used to find related
    coverage. Omitted (the default), collection behaves exactly as before: one source.
    """
    now = now or datetime.now(timezone.utc)
    providers = policy()['providers']
    provider = recipe.get('provider')
    if provider not in providers:
        raise ValueError('Unknown official source')
    spec = providers[provider]
    if provider in ADDITIONAL_PROVIDERS and (not isinstance(recipe.get('url'), str) or not re.fullmatch(spec['article_pattern'], recipe['url'])):
        raise ValueError('Unapproved exact article URL token')
    url = web_url(recipe['url'])
    if not re.fullmatch(spec['article_pattern'], url):
        raise ValueError('Not an allowlisted article URL')
    if provider in ('sttinfo', 'epressi'):
        # Keep both wires to their hard two-fetch tick budgets (feed + one rotating release).
        # STT Info captures its reviewed grant; ePressi captures the explicit owner-decision
        # basis (not a platform grant). Their hashes and the whole policy digest are enforced
        # below and again by release/readback verification.
        rights = spec['rights_text'].encode('utf-8')
    else:
        rights = response(spec['rights_url'], spec['hosts'], allow_pdf=provider == 'kuopio')
    permission = rights_text(rights, provider)
    if hashlib.sha256(permission.encode()).hexdigest() != spec['rights_text_sha256']:
        raise ValueError('Source reuse terms changed; independent review required')
    if provider == 'ec-press':
        raw = response(ec_press_api_url(url), spec['hosts'], allow_json=True)
    elif provider in ('sttinfo', 'epressi') and isinstance(recipe.get('_source_raw'), bytes):
        # Discovery already spent the provider's one rotating page fetch. Reuse those exact
        # bytes for collection rather than downloading a moving aggregator page twice.
        raw = recipe['_source_raw']
    else:
        raw = response(url, spec['hosts'])
    fields = source_fields(raw, provider, url, now=now)
    source_publisher = fields.pop('publisher', spec['publisher'])
    source = {**fields, 'url': url, 'publisher': source_publisher, 'reuse': reuse(spec)}
    primary_binding = None
    if primary_data is _AUTO_PRIMARY:
        links = Links(); links.feed(raw.decode('utf-8'))
        primary_data = capture_primary(source, raw, rights, now) if provider == 'stat' and TABLE in links.links else None
        if primary_data is not None:
            captured_at = datetime.fromisoformat(primary_data['receipt']['retrieved_at'].replace('Z', '+00:00'))
            now = max(now, captured_at)
    if primary_data is not None:
        if provider != 'stat': raise ValueError('Wrong primary-data provider')
        primary_binding, source['text'] = binding_and_text(primary_data, source, raw, rights, now)
    sources = [source]
    packet = {'story_key': 'url:'+url, 'fixture': False,
              'publication_basis': {'policy': 'official-text-v1', 'policy_sha256': digest(policy()),
                  'provider': provider, 'source_sha256': hashlib.sha256(raw).hexdigest(), 'source_fields_sha256': digest(source),
                  'related_sources': 0},
              'sources': sources, 'image': None,
              # Explains the ABSENCE of a source image at collection time. The controller may
              # later attach a generated illustration, which replaces this note (see
              # controller.py) - a note claiming "no image" must never survive alongside an
              # image, which is exactly what the independent reviewer caught and rejected.
              'image_note': ('Ei lähdekuvaa: lähteen omaa kuvaa ei käytetä, koska tekstin '
                             'käyttöehdot eivät kata kuvia. Kuvitus saatetaan liittää myöhemmin '
                             'tekoälyllä tuotettuna.'),
              'supporting_documents': [{'id': 'RIGHTS', 'purpose': (
                  'owner-approved press-wire publication basis; not a platform grant, news or image evidence'
                  if provider == 'epressi' else 'text reuse permission; not news or image evidence'),
                  'url': spec['rights_url'], 'retrieved_at': now.isoformat(), 'text': permission,
                  'sha256': hashlib.sha256(rights).hexdigest()}]}
    if primary_binding is not None:
        packet['publication_basis']['primary_data'] = primary_binding
    # In the scheduled pool an optional web query is only useful for a
    # qualifying primary. Feed metadata cannot qualify one. Other collector
    # callers keep their original, independently injected search contract.
    if search is not None and '_excluded_events' in recipe:
        from .consequence import assess
        if not assess(packet, now, recipe['_excluded_events']).eligible:
            search = None
    if search is not None:
        from .related import find_related
        from .source_policy import decision_digest
        try:
            found = find_related(source['title'], url, search, exclude_titles={source['title']})
        except Exception:
            found = []
        if found:
            sources.extend(found[:7])
            packet['publication_basis'].update(related_sources=len(sources) - 1,
                                               secondary_sha256=digest(sources[1:]),
                                               source_policy_sha256=decision_digest())
    validate_packet(packet, now, 48)
    directory = Path(state_dir)/'intake'/digest(packet)
    directory.mkdir(parents=True, exist_ok=True)
    receipt = {'fixture': False, 'retrieved_at': now.isoformat(), 'provider': provider,
               'source_url': url, 'source_sha256': hashlib.sha256(raw).hexdigest(),
               'rights_url': spec['rights_url'], 'rights_sha256': hashlib.sha256(rights).hexdigest(),
               'rights_text_sha256': spec['rights_text_sha256'], 'packet_sha256': digest(packet),
               'image_status': 'explicit-text-only', 'publication_basis': packet['publication_basis']}
    for name, value in [('source.html', raw), ('rights.html', rights), ('packet.json', json.dumps(packet, ensure_ascii=False, indent=2).encode()), ('receipt.json', json.dumps(receipt, indent=2).encode())]:
        (directory/name).write_bytes(value)
    if primary_data is not None:
        for key, name in FILES.items():
            value = primary_data[key]
            (directory/name).write_bytes(value if key != 'receipt' else json.dumps(value, ensure_ascii=False).encode())
    return packet, receipt


def reuse(spec):
    # The licence is never invented. A provider that does not declare one is a defect, since a
    # defaulted "CC BY 4.0" can contradict the publisher's actual terms - the reviewer caught
    # exactly that on Valtioneuvosto, whose terms require a separate agreement for commercial
    # use. Requiring the field fails closed instead of publishing a false licence claim.
    license_text = spec.get('license')
    if not license_text:
        raise ValueError('Provider must declare its exact reuse licence')
    result = {'license': license_text, 'url': spec['rights_url'],
              'changes': 'Itsenäinen suomenkielinen uutisteksti; lähteen tietoja on tiivistetty.'}
    for field in ('license_url', 'notice'):
        if field in spec: result[field] = spec[field]
    return result
