"""Identity for factual service refreshes through the existing sole publisher."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re

from . import frontpage

FILE = 'data/current-facts.json'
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


def basis(header, facts):
    """What a reader would see change: warnings, ended roads and the day.

    23 Dec: due() compared the whole asset, whose warning check time and forecast
    move on every fetch, so nearly every tick redeployed the site and the next one only
    confirmed it. Check times and forecasts travel with a release, they never cause one.
    """
    warnings = header.get('warnings')
    value = {'warnings': warnings['regions'] if warnings else None, 'day': facts['day'], 'roads': facts['roads']}
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _published(state):
    try:
        value = json.loads((Path(state) / 'current-facts-published.json').read_text())
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def changed(snapshot, published, now=None):
    """True when the released facts are wrong or their warnings are about to expire."""
    now = now or datetime.now(timezone.utc)
    text = content(snapshot, now)
    if text is None or published.get('sha256') == hashlib.sha256(text.encode()).hexdigest():
        return False
    header = json.loads(frontpage.header_data(snapshot))
    if published.get('basis') != basis(header, json.loads(text)):
        return True
    if not header.get('warnings'):
        return False
    try:
        released = frontpage.date(published['warnings_fetched_at'])
    except (KeyError, TypeError, ValueError):
        return True
    # During an FMI outage the snapshot keeps its old check time: a release cannot renew it.
    return (frontpage.date(header['warnings']['fetched_at']) > released and
            (now - released).total_seconds() >= WARNINGS_RENEW_SECONDS)


def manifest_digest(files):
    value = files.get(FILE)
    if value is not None and not re.fullmatch('[a-f0-9]{64}', value):
        raise ValueError('Invalid current facts manifest')
    return value


def due(config, store):
    if (config.get('enabled') is not True or config.get('backend') != 'hermes' or
            config.get('authorization_mode') != 'steady_state' or
            config.get('frontpage_snapshots') is not True):
        return False
    if not changed(frontpage.load(config['state_dir']), _published(config['state_dir'])):
        return False
    anchor = store.db.execute("SELECT j.packet FROM publications p JOIN jobs j ON j.id=p.job_id "
                              "WHERE p.status='deployed' ORDER BY j.created_at DESC,j.id DESC LIMIT 1").fetchone()
    return anchor is not None and json.loads(anchor['packet']).get('fixture') is False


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
    live['live_current_facts_basis'] = basis(released, facts)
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
            'basis': live['live_current_facts_basis'],
            'warnings_fetched_at': live['live_warnings_fetched_at']}) + '\n')
