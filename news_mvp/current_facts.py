"""Identity for factual service refreshes through the existing sole publisher."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re

from . import frontpage

FILE = 'data/current-facts.json'
# The times FMI ends a title with: ", ke 18.00 - to 0.00" or ", ke 10.00 - 15.00".
TITLE_TIMES = re.compile(r', [a-zäö]{2} \d{1,2}\.\d{2} - (?:[a-zäö]{2} )?\d{1,2}\.\d{2}$')
# Pages stop showing warnings two hours after they were fetched (activeWarningsFor in
# oma-kunta.js, tanaan.js and frontpage.js). Renew the check time before that, allowing for
# a long story tick, but never merely because one more tick has checked the feed.
WARNINGS_RENEW_SECONDS = 75 * 60


def content(snapshot, now=None):
    if not isinstance(snapshot, dict) or not any(key in snapshot for key in ('warnings', 'traffic')):
        return None
    now = now or datetime.now(timezone.utc)
    # Bind the actual public header asset and the stable road observations which
    # generated notices. Check clocks stay private and cannot churn every article.
    roads = {key: {k: row[k] for k in ('ended_at', 'checked_at', 'basis', 'source', 'sha256')}
             for key, row in snapshot.get('traffic', {}).items()
             if row.get('ended_at') and all(k in row for k in ('checked_at', 'basis', 'source', 'sha256'))}
    return json.dumps({'header_sha256': hashlib.sha256(frontpage.header_data(snapshot).encode()).hexdigest(),
                       'day': now.astimezone(frontpage.FI).date().isoformat(), 'roads': roads},
                      sort_keys=True, ensure_ascii=False, separators=(',', ':')) + '\n'


def snapshot_digest(state):
    value = content(frontpage.load(state))
    return hashlib.sha256(value.encode()).hexdigest() if value else None


def shown(header, facts):
    """What a reader would see change: warnings, ended roads and the day.

    23 Dec: due() compared the whole asset, whose warning check time and forecast
    move on every fetch, so nearly every tick redeployed the site and the next one only
    confirmed it. Check times and forecasts travel with a release, they never cause one.
    Nor do warning ids and their order: FMI re-issues unchanged warnings under new ids
    in a new order several times a day (3 of the 5 "changes" of 22-23 Dec).
    """
    warnings = header.get('warnings')
    return {'warnings': warnings and {code: rows and sorted([row[key] for key in ('valid_until', 'valid_from', 'title')] for row in rows)
                                      for code, rows in warnings['regions'].items()},
            'day': facts['day'],
            'roads': hashlib.sha256(json.dumps(facts['roads'], sort_keys=True).encode()).hexdigest()}


def _in_force(warnings, now):
    """Pages hide a warning themselves when it expires; that needs no release.

    Nor does a new start for a warning already in force: FMI moves it to the issue time at
    every re-issue, in the title too ("ke 18.00 - to 0.00" became "ke 17.54 - to 0.00" and then
    "ke 20.16 - to 0.00" on 23 Dec). Area, level, end and a start still ahead all count.
    """
    def row_in_force(until, start, title):
        return [until, start, title] if frontpage.date(start) > now else [until, '', TITLE_TIMES.sub('', title)]
    return warnings and {code: rows and sorted(row_in_force(*row) for row in rows if frontpage.date(row[0]) > now)
                         for code, rows in warnings.items()}


def _published(state):
    try:
        value = json.loads((Path(state) / 'current-facts-published.json').read_text())
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def changed(snapshot, published, now=None):
    """Why the released facts are wrong or their warnings about to expire; '' when they are not."""
    now = now or datetime.now(timezone.utc)
    text = content(snapshot, now)
    if text is None or published.get('sha256') == hashlib.sha256(text.encode()).hexdigest():
        return ''
    header = json.loads(frontpage.header_data(snapshot))
    new, old = shown(header, json.loads(text)), published.get('shown')
    if not isinstance(old, dict):
        return 'unknown release'
    if _in_force(new['warnings'], now) != _in_force(old.get('warnings'), now):
        return 'warnings'
    for key in ('roads', 'day'):
        if new[key] != old.get(key):
            return key
    if not header.get('warnings'):
        return ''
    try:
        released = frontpage.date(published['warnings_fetched_at'])
    except (KeyError, TypeError, ValueError):
        return 'unknown release'
    # During an FMI outage the snapshot keeps its old check time: a release cannot renew it.
    if (frontpage.date(header['warnings']['fetched_at']) > released and
            (now - released).total_seconds() >= WARNINGS_RENEW_SECONDS):
        return 'check time'
    return ''


def manifest_digest(files):
    value = files.get(FILE)
    if value is not None and not re.fullmatch('[a-f0-9]{64}', value):
        raise ValueError('Invalid current facts manifest')
    return value


def due(config, store):
    if (config.get('enabled') is not True or config.get('backend') != 'hermes' or
            config.get('authorization_mode') != 'steady_state' or
            config.get('frontpage_snapshots') is not True):
        return ''
    reason = changed(frontpage.load(config['state_dir']), _published(config['state_dir']))
    if not reason:
        return ''
    anchor = store.db.execute("SELECT j.packet FROM publications p JOIN jobs j ON j.id=p.job_id "
                              "WHERE p.status='deployed' ORDER BY j.created_at DESC,j.id DESC LIMIT 1").fetchone()
    return reason if anchor is not None and json.loads(anchor['packet']).get('fixture') is False else ''


def verify_live(live, read):
    value = live.get('current_facts_sha256')
    if value is None:
        return
    if not re.fullmatch('[a-f0-9]{64}', value):
        raise ValueError('Invalid live current facts digest')
    raw = read('https://uutistenlukija.fi/' + FILE)
    if hashlib.sha256(raw).hexdigest() != value:
        raise ValueError('Live current facts differ from release')
    facts = json.loads(raw)
    header = read('https://uutistenlukija.fi/mvp-assets/' + frontpage.HEADER_FILE)
    if hashlib.sha256(header).hexdigest() != facts['header_sha256']:
        raise ValueError('Live warning/header asset differs from release')
    live['live_current_facts_sha256'] = value
    released = json.loads(header)
    live['live_current_facts_shown'] = shown(released, facts)
    live['live_warnings_fetched_at'] = (released.get('warnings') or {}).get('fetched_at')
    return facts


def article_packet(packet, html, facts, now=None):
    """Project only a manifest-bound road notice when checking an old anchor.

    The receipt still authenticates the unchanged original packet/draft. This
    permits the existing status mechanism on a text-only anchor too, without
    accepting arbitrary prose or changing its reviewed text/metadata contract.
    Call only after verifying the manifest bytes against receipt/deployment.
    """
    if not facts or not packet.get('story_key', '').startswith('fintraffic-traffic:'):
        return packet
    from . import road_status, site
    published = []
    for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S):
        item = json.loads(block)
        if isinstance(item, dict) and item.get('@type') == 'NewsArticle':
            published.append(item['datePublished'])
    if len(published) != 1:
        raise ValueError('Missing road publication metadata')
    notice = road_status.notice(packet, {'traffic': facts['roads']}, published[0],
                                now or datetime.now(timezone.utc))
    old = packet.get('article_status')
    if notice and (not old or frontpage.date(old['at']) < frontpage.date(notice['at'])):
        if html.count(site.article_status_html(notice)) != 1:
            raise ValueError('Road status differs from current facts manifest')
        return dict(packet, article_status=notice)
    return packet


def confirm(state, live):
    if live.get('live_current_facts_sha256'):
        from .site import atomic_write
        atomic_write(Path(state) / 'current-facts-published.json', json.dumps({
            'sha256': live['live_current_facts_sha256'], 'remote_commit': live['remote_commit'],
            'shown': live['live_current_facts_shown'],
            'warnings_fetched_at': live['live_warnings_fetched_at']}) + '\n')
