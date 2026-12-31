"""Current FMI CAP snapshot for service cards, independent of editorial selection."""
from datetime import datetime, timezone
from functools import lru_cache
import gzip
import sys
import xml.etree.ElementTree as ET
from urllib.request import Request, urlopen

from .editorial import timestamp
from .kunnallisvero import REGIONS, load_data

URL = 'https://alerts.fmi.fi/cap/feed/atom_fi-FI.xml'
SOURCE = 'https://www.ilmatieteenlaitos.fi/varoitukset'
CAP = '{urn:oasis:names:tc:emergency:cap:1.2}'
ATOM = '{http://www.w3.org/2005/Atom}'
# ISO 3166-2 codes differ from Statistics Finland's region codes.
ISO = {'18': 1, '19': 2, '17': 4, '06': 5, '11': 6, '16': 7,
       '09': 8, '02': 9, '04': 10, '15': 11, '13': 12, '08': 13,
       '03': 14, '12': 15, '07': 16, '14': 17, '05': 18, '10': 19, '01': 21}


# The feed carries every area's outline. 742 of FMI's 2,769 issues of 2026 were over 2 MB,
# the largest 8.5 MB: a tight limit removes the warnings exactly when there are many.
MAX_FEED = 40_000_000


def fetch(url=URL):
    request = Request(url, headers={'User-Agent': 'Uutistenlukija/1.0', 'Accept-Encoding': 'gzip'})
    with urlopen(request, timeout=8) as response:
        raw = response.read(MAX_FEED + 1)
        if response.headers.get('Content-Encoding', '').lower() == 'gzip':
            raw = gzip.decompress(raw)
    if len(raw) > MAX_FEED:
        raise ValueError('Oversized CAP feed')
    return raw


@lru_cache(maxsize=1)
def _places():
    """Region of each municipality number, and of each region and municipality name."""
    rows = load_data()
    return ({f"{row['kuntanumero']:03d}": row['maakuntanumero'] for row in rows},
            {**{row['kunta']: row['maakuntanumero'] for row in rows},
             **{name: code for code, name in REGIONS.items()}})


def area_regions(area):
    """Region codes of one warning area. FMI names whole regions or single municipalities."""
    numbers, names = _places()
    codes = set()
    for geocode in area.findall(CAP + 'geocode'):
        kind, value = geocode.findtext(CAP + 'valueName'), geocode.findtext(CAP + 'value') or ''
        if kind == 'ISO 3166-2' and value.startswith('FI-'):
            codes.add(ISO.get(value[3:]))
        elif kind == 'FI-kuntanumero':
            codes.add(numbers.get(value))
    codes.add(names.get(area.findtext(CAP + 'areaDesc')))
    return codes - {None}


def parse(raw, now=None):
    now = now or datetime.now(timezone.utc)
    root = ET.fromstring(raw)
    if (root.tag != ATOM + 'feed' or root.findtext(ATOM + 'id') != URL or
            len(root.findall(ATOM + 'entry')) > 100):
        raise ValueError('Unexpected FMI feed')
    updated = timestamp(root.findtext(ATOM + 'updated'))
    if updated > now:
        raise ValueError('Future FMI feed')
    alerts, superseded, unread = [], set(), []
    entries = root.findall(ATOM + 'entry')

    def identify(entry):
        alert = entry.find('.//' + CAP + 'alert')
        if alert is None:
            raise ValueError('CAP data missing')
        if alert.findtext(CAP + 'status') != 'Actual' or alert.findtext(CAP + 'scope') != 'Public':
            return
        kind = alert.findtext(CAP + 'msgType')
        if kind not in ('Alert', 'Update', 'Cancel'):
            return
        if timestamp(alert.findtext(CAP + 'sent')) > now:
            raise ValueError('Future CAP alert')
        references = [reference.split(',') for reference in (alert.findtext(CAP + 'references') or '').split()]
        if any(len(parts) != 3 for parts in references):
            raise ValueError('Invalid CAP reference')
        ident = alert.findtext(CAP + 'identifier')
        if not ident:
            raise ValueError('CAP identity missing')
        superseded.update(parts[1] for parts in references)
        alerts.append((ident, kind, alert))

    regions = {str(code): [] for code in REGIONS}

    def place(ident, alert):
        infos = [i for i in alert.findall(CAP + 'info') if i.findtext(CAP + 'language') == 'fi-FI']
        if len(infos) != 1:
            raise ValueError('Finnish CAP information missing')
        info = infos[0]
        onset, expires = (timestamp(info.findtext(CAP + key)) for key in ('onset', 'expires'))
        if expires <= onset:
            raise ValueError('Invalid CAP validity')
        if expires <= now:
            return
        title = info.findtext(CAP + 'headline')
        if not title or len(title) > 1000 or info.findtext(CAP + 'web') != SOURCE:
            raise ValueError('Invalid CAP warning')
        # Marine warnings (seaWind, seaThunderstorm, seaWaterHeight...; Saimaa too) have no region.
        marine = (info.findtext(CAP + 'eventCode/' + CAP + 'value') or '').startswith('sea')
        areas = [(area.findtext(CAP + 'areaDesc'), area_regions(area)) for area in info.findall(CAP + 'area')]
        if not marine:
            unread.extend([name or title for name, found in areas if not found] or ([] if areas else [title]))
        item = {'id': ident, 'title': title, 'path': SOURCE,
                'valid_from': onset.isoformat(), 'valid_until': expires.isoformat()}
        for code in sorted(set().union(*(found for _, found in areas))):
            regions[str(code)].append(item)

    # A warning that cannot be read counts like one in an unknown place: it never hides the others.
    broken = []

    def each(call, *args):
        try:
            call(*args)
        except (ValueError, TypeError, AttributeError) as error:
            broken.append(error)
            unread.append('unreadable warning (%s)' % (str(error) or type(error).__name__))

    for entry in entries:
        each(identify, entry)
    for ident, kind, alert in alerts:
        if kind != 'Cancel' and ident not in superseded:
            each(place, ident, alert)
    if broken and len(broken) == len(entries):
        raise ValueError(str(broken[0]) or type(broken[0]).__name__) from broken[0]
    if unread:
        # A place we cannot put on the map may lie in any region without a warning of its own:
        # those say "not available" (None), never "no warnings". The known warnings stay.
        print('FMI warning area not recognised: ' + ', '.join(sorted(set(unread)))[:200], file=sys.stderr)
        regions = {code: rows or None for code, rows in regions.items()}
    return {'fetched_at': now.isoformat(), 'updated_at': updated.isoformat(), 'regions': regions}


def public(item):
    """Strict public allowlist; malformed cached data cannot prove no warnings."""
    fetched = timestamp(item['fetched_at']).isoformat()
    updated = timestamp(item['updated_at']).isoformat()
    regions = {}
    for code in REGIONS:
        rows = item['regions'][str(code)]
        if rows is None:  # unknown, see parse(): the pages say "not available"
            regions[str(code)] = None
            continue
        if not isinstance(rows, list) or len(rows) > 100:
            raise ValueError('Invalid regional warnings')
        regions[str(code)] = []
        for row in rows:
            start, end = timestamp(row['valid_from']), timestamp(row['valid_until'])
            if row['path'] != SOURCE or not isinstance(row['title'], str) or end <= start:
                raise ValueError('Invalid warning')
            regions[str(code)].append({key: row[key] for key in ('id', 'title', 'path', 'valid_from', 'valid_until')})
    return {'fetched_at': fetched, 'updated_at': updated, 'regions': regions}
