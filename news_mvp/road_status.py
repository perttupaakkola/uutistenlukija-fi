"""Bounded Fintraffic follow-up; immutable story packets remain the provenance."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path
import re
import sqlite3
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from zoneinfo import ZoneInfo

from .editorial import timestamp

PREFIX = 'https://tie.digitraffic.fi/api/traffic-message/v1/messages/'
LIMIT = 8


def public_url(url):
    match = re.fullmatch(re.escape(PREFIX) + r'([A-Za-z0-9_-]+)', url)
    return ('https://liikennetilanne.fintraffic.fi/tie/hairiot_ja_tiedotteet/?disorderId=' + match[1]
            if match else url)


def fetch(url):
    request = Request(url, headers={'User-Agent': 'Uutistenlukija/1.0',
                                   'Digitraffic-User': 'Uutistenlukija/1.0',
                                   'Accept': 'application/json', 'Accept-Encoding': 'gzip'})
    with urlopen(request, timeout=8) as response:
        raw = response.read(2_000_001)
        compressed = response.headers.get('Content-Encoding') == 'gzip'
    if len(raw) > 2_000_000:
        raise ValueError('Oversized traffic status')
    if compressed:
        # Bound decompression as well as the transfer.
        import io
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
            raw = stream.read(2_000_001)
        if len(raw) > 2_000_000:
            raise ValueError('Oversized traffic status')
    return raw


def parse(raw, situation, now, previous=None):
    data = json.loads(raw)
    timestamp(data['dataUpdatedTime'])
    if data.get('type') != 'FeatureCollection' or len(data['features']) > 500:
        raise ValueError('Invalid traffic snapshot')
    props = [f['properties'] for f in data['features']
             if f['properties'].get('situationId') == situation]
    previous = previous or {}
    row = {'checked_at': now.isoformat(), 'source': PREFIX + situation,
           'sha256': hashlib.sha256(raw).hexdigest()}
    if not props:
        # Disappearance alone cannot prove that a road reopened. Require a
        # previously observed source end time; an HTTP error never reaches here.
        end = previous.get('end')
        if end and timestamp(end) <= now:
            return dict(row, ended_at=end, basis='absent-after-end', end=end)
        return dict(previous, **row)
    # The per-situation endpoint returns its version history. Only the newest
    # version can say whether the incident is over; old closure versions remain.
    if any(type(p.get('version')) is not int for p in props):
        raise ValueError('Traffic version missing')
    newest = max(p['version'] for p in props)
    latest = [p for p in props if p['version'] == newest]
    if len(latest) != 1:
        raise ValueError('Ambiguous traffic status')
    props = latest[0]
    version = timestamp(props['versionTime'])
    if version > now:
        raise ValueError('Future traffic status')
    announcements = [a for a in props['announcements'] if a['language'].upper() == 'FI']
    if len(announcements) != 1:
        raise ValueError('Finnish traffic status missing')
    end = announcements[0].get('timeAndDuration', {}).get('endTime')
    if end:
        row['end'] = timestamp(end).isoformat()
    kind = props['trafficAnnouncementType']
    if kind in ('ENDED', 'RETRACTED'):
        row.update(ended_at=version.isoformat(), basis=kind)
    return row


def refresh(state_dir, previous=None, now=None, reader=fetch):
    """At most eight requests, four at once. Failed lookups rotate to the back."""
    now = now or datetime.now(timezone.utc)
    previous = previous if isinstance(previous, dict) else {}
    path = Path(state_dir) / 'jobs.sqlite'
    if not path.is_file():
        return previous
    with sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True) as db:
        rows = db.execute("SELECT j.story_key,j.packet FROM jobs j JOIN publications p ON p.job_id=j.id "
                          "WHERE p.status='deployed' AND j.story_key LIKE 'fintraffic-traffic:%' "
                          "ORDER BY j.created_at DESC,j.id DESC").fetchall()
    situations = [r[0].split(':', 1)[1] for r in rows]
    result = {key: value for key, value in previous.items() if key in situations}
    for key, raw_packet in rows:
        situation = key.split(':', 1)[1]
        if result.get(situation, {}).get('end'):
            continue
        packet = json.loads(raw_packet)
        for source in packet.get('sources', []):
            if source.get('url') != PREFIX + situation:
                continue
            match = re.search(r'Ilmoitettu päättymisaika: (\d{1,2})\.(\d{1,2})\.(\d{4}) klo (\d{1,2})\.(\d{2})', source.get('text', ''))
            if match:
                day, month, year, hour, minute = map(int, match.groups())
                end = datetime(year, month, day, hour, minute, tzinfo=ZoneInfo('Europe/Helsinki'))
                result[situation] = dict(result.get(situation, {}), end=end.isoformat())
    pending = sorted((s for s in situations if not previous.get(s, {}).get('ended_at')),
                     key=lambda s: previous.get(s, {}).get('checked_at', ''))[:LIMIT]

    def update(situation):
        old = result.get(situation, {})
        try:
            return situation, parse(reader(PREFIX + situation), situation, now, old)
        except HTTPError as error:
            if error.code in (404, 410) and old.get('end') and timestamp(old['end']) <= now:
                return situation, dict(old, checked_at=now.isoformat(), ended_at=old['end'],
                                       basis='absent-after-end', source=PREFIX + situation,
                                       sha256=hashlib.sha256(error.read(2_000_000)).hexdigest())
            return situation, dict(old, checked_at=now.isoformat())
        except Exception:
            return situation, dict(old, checked_at=now.isoformat())

    with ThreadPoolExecutor(max_workers=4) as executor:
        result.update(executor.map(update, pending))
    return result


def notice(packet, snapshot, published, now):
    key = packet.get('story_key', '')
    if not key.startswith('fintraffic-traffic:'):
        return None
    situation = key.split(':', 1)[1]
    row = (snapshot or {}).get('traffic', {}).get(situation, {})
    try:
        ended = timestamp(row['ended_at'])
        observed = timestamp(row['checked_at'])
        if (row['source'] != PREFIX + situation or not ended <= observed <= now or
                not timestamp(published) <= observed or
                row['basis'] not in ('ENDED', 'RETRACTED', 'absent-after-end') or
                not re.fullmatch('[a-f0-9]{64}', row['sha256'])):
            return None
    except (KeyError, TypeError, ValueError):
        return None
    from zoneinfo import ZoneInfo
    local = ended.astimezone(ZoneInfo('Europe/Helsinki'))
    label = ('Tilanne ohi' if row['basis'] == 'ENDED' else
             'Tiedote peruttu' if row['basis'] == 'RETRACTED' else 'Liikennetiedote päättynyt')
    return {'kind': 'updated', 'at': observed.isoformat(),
            'note': f'{label} {local.day}.{local.month}.{local.year} klo {local:%H.%M}, Fintraffic.'}
