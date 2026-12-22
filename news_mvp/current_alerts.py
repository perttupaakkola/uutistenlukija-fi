"""Current FMI CAP snapshot for service cards, independent of editorial selection."""
from datetime import datetime, timezone
import xml.etree.ElementTree as ET
from urllib.request import Request, urlopen

from .editorial import timestamp
from .kunnallisvero import REGIONS

URL = 'https://alerts.fmi.fi/cap/feed/atom_fi-FI.xml'
SOURCE = 'https://www.ilmatieteenlaitos.fi/varoitukset'
CAP = '{urn:oasis:names:tc:emergency:cap:1.2}'
ATOM = '{http://www.w3.org/2005/Atom}'
# ISO 3166-2 codes differ from Statistics Finland's region codes.
ISO = {'18': 1, '19': 2, '17': 4, '06': 5, '11': 6, '16': 7,
       '09': 8, '02': 9, '04': 10, '15': 11, '13': 12, '08': 13,
       '03': 14, '12': 15, '07': 16, '14': 17, '05': 18, '10': 19, '01': 21}


def fetch(url=URL):
    with urlopen(Request(url, headers={'User-Agent': 'Uutistenlukija/1.0'}), timeout=8) as response:
        raw = response.read(2_000_001)
    if len(raw) > 2_000_000:
        raise ValueError('Oversized CAP feed')
    return raw


def parse(raw, now=None):
    now = now or datetime.now(timezone.utc)
    root = ET.fromstring(raw)
    if (root.tag != ATOM + 'feed' or root.findtext(ATOM + 'id') != URL or
            len(root.findall(ATOM + 'entry')) > 100):
        raise ValueError('Unexpected FMI feed')
    updated = timestamp(root.findtext(ATOM + 'updated'))
    if updated > now:
        raise ValueError('Future FMI feed')
    alerts = []
    superseded = set()
    for entry in root.findall(ATOM + 'entry'):
        alert = entry.find('.//' + CAP + 'alert')
        if alert is None:
            raise ValueError('CAP data missing')
        if alert.findtext(CAP + 'status') != 'Actual' or alert.findtext(CAP + 'scope') != 'Public':
            continue
        kind = alert.findtext(CAP + 'msgType')
        if kind not in ('Alert', 'Update', 'Cancel'):
            continue
        sent = timestamp(alert.findtext(CAP + 'sent'))
        if sent > now:
            raise ValueError('Future CAP alert')
        for reference in (alert.findtext(CAP + 'references') or '').split():
            parts = reference.split(',')
            if len(parts) != 3:
                raise ValueError('Invalid CAP reference')
            superseded.add(parts[1])
        ident = alert.findtext(CAP + 'identifier')
        if not ident:
            raise ValueError('CAP identity missing')
        alerts.append((ident, kind, alert))
    regions = {str(code): [] for code in REGIONS}
    for ident, kind, alert in alerts:
        if kind == 'Cancel' or ident in superseded:
            continue
        infos = [i for i in alert.findall(CAP + 'info') if i.findtext(CAP + 'language') == 'fi-FI']
        if len(infos) != 1:
            raise ValueError('Finnish CAP information missing')
        info = infos[0]
        onset, expires = (timestamp(info.findtext(CAP + key)) for key in ('onset', 'expires'))
        if expires <= onset:
            raise ValueError('Invalid CAP validity')
        if expires <= now:
            continue
        title = info.findtext(CAP + 'headline')
        if not title or len(title) > 1000 or info.findtext(CAP + 'web') != SOURCE:
            raise ValueError('Invalid CAP warning')
        codes = set()
        for area in info.findall(CAP + 'area'):
            for geocode in area.findall(CAP + 'geocode'):
                if geocode.findtext(CAP + 'valueName') == 'ISO 3166-2':
                    value = geocode.findtext(CAP + 'value') or ''
                    if value.startswith('FI-') and value[3:] in ISO:
                        codes.add(ISO[value[3:]])
            name = area.findtext(CAP + 'areaDesc')
            codes.update(code for code, region in REGIONS.items() if name == region)
        # Marine warnings have no administrative region. Unmapped land warnings
        # must fail closed instead of certifying an empty region.
        if not codes and info.findtext(CAP + 'eventCode/' + CAP + 'value') not in ('seaWind', 'seaWaveHeight', 'seaIcing', 'seaWaterLevel'):
            raise ValueError('Unmapped CAP warning area')
        item = {'id': ident, 'title': title, 'path': SOURCE,
                'valid_from': onset.isoformat(), 'valid_until': expires.isoformat()}
        for code in sorted(codes):
            regions[str(code)].append(item)
    return {'fetched_at': now.isoformat(), 'updated_at': updated.isoformat(), 'regions': regions}


def public(item):
    """Strict public allowlist; malformed cached data cannot prove no warnings."""
    fetched = timestamp(item['fetched_at']).isoformat()
    updated = timestamp(item['updated_at']).isoformat()
    regions = {}
    for code in REGIONS:
        rows = item['regions'][str(code)]
        if not isinstance(rows, list) or len(rows) > 100:
            raise ValueError('Invalid regional warnings')
        regions[str(code)] = []
        for row in rows:
            start, end = timestamp(row['valid_from']), timestamp(row['valid_until'])
            if row['path'] != SOURCE or not isinstance(row['title'], str) or end <= start:
                raise ValueError('Invalid warning')
            regions[str(code)].append({key: row[key] for key in ('id', 'title', 'path', 'valid_from', 'valid_until')})
    return {'fetched_at': fetched, 'updated_at': updated, 'regions': regions}
