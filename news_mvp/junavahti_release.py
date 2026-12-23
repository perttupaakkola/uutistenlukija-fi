"""Junavahti's part of the existing single-writer release and readback."""
import hashlib
import json
import re
from pathlib import Path

from . import junavahti
from .editorial import digest


PAGE = 'junavahti/index.html'
DATA = ('junavahti/junavahti.csv', 'data/junavahti-history.json')


def receipt_files(files):
    """Keep the original bundle contract. These hashes already belong to files."""
    paths = (PAGE, *DATA)
    if not isinstance(files, dict):
        raise ValueError('Invalid Junavahti release manifest')
    if not any(path in files for path in paths):
        return {}
    if not all(re.fullmatch('[0-9a-f]{64}', files.get(path) or '') for path in paths):
        raise ValueError('Incomplete Junavahti release')
    return {path: files[path] for path in paths}


def product_digest(files):
    # CSV covers each train. History includes the date, method, station and
    # route measures. Neither export contains the fetch clock or page shell.
    return digest({path: files[path] for path in DATA}) if files else None


def snapshot_digest(state, expected=None):
    result, history = junavahti.load(state)
    if not result or (expected is not None and result != expected):
        return None
    return product_digest({name: hashlib.sha256(text.encode()).hexdigest()
                           for name, text in junavahti.exports(result, history).items()})


def refresh_id(source_commit, anchor_job_id, product, current_facts=None, request=None):
    identity = {'release_kind': 'site_refresh', 'source_commit': source_commit,
                'anchor_job_id': anchor_job_id}
    if product:
        identity['junavahti_sha256'] = product
    if current_facts:
        identity['current_facts_sha256'] = current_facts
    if request:
        if not re.fullmatch('[0-9a-f]{64}', request):
            raise ValueError('Invalid refresh request identity')
        identity['refresh_request'] = request
    return digest(identity)


def published(state):
    try:
        return json.loads((Path(state) / 'junavahti/published.json').read_text())['sha256']
    except (OSError, KeyError, TypeError, ValueError):
        return None


def due(config, store, result):
    """Called under controller.lock after reconciliation and due queue work."""
    if (config.get('enabled') is not True or config.get('backend') != 'hermes'
            or config.get('authorization_mode') != 'steady_state'
            or config.get('frontpage_snapshots') is not True
            or config.get('discovery', {}).get('family') != 'news-reviewed-v2'
            or not junavahti.current(config['state_dir'], result)):
        return False
    state = config['state_dir']
    product = snapshot_digest(state, expected=result)
    if not product or product == published(state):
        return False
    # Never bootstrap a first publication or use a fixture as an anchor.
    anchor = store.db.execute(
        "SELECT j.packet FROM publications p JOIN jobs j ON j.id=p.job_id "
        "WHERE p.status='deployed' ORDER BY j.created_at DESC,j.id DESC LIMIT 1"
    ).fetchone()
    return anchor is not None and json.loads(anchor['packet']).get('fixture') is False


def verify_live(live, read, refresh=None, *, confirmed=None):
    """Reconcile the dispatched bytes, even after day.json or HEAD has moved."""
    live.pop('live_junavahti_sha256', None)
    files = receipt_files(live.get('junavahti_files', {}))
    product = product_digest(files)
    from . import current_facts
    current_facts.verify_live(live, read)
    if refresh is not None and refresh['id'] != refresh_id(
            refresh['source_commit'], refresh['anchor_job_id'], product, live.get('current_facts_sha256'),
            live.get('refresh_request')):
        raise ValueError('Junavahti deployment identity mismatch')
    # An article that carries yesterday's already-verified export need not
    # fetch the same history and CSV again on every ordinary publication.
    if not files or (refresh is None and product == confirmed):
        return
    for path, expected in files.items():
        url = junavahti.ORIGIN + (junavahti.PATH if path == PAGE else '/' + path)
        if hashlib.sha256(read(url)).hexdigest() != expected:
            raise ValueError('Live Junavahti differs from release: ' + path)
    live['live_junavahti_sha256'] = product


def confirm(state, live):
    """Only mark a verified release, whether it came with an article or alone."""
    from .site import atomic_write
    from . import current_facts
    current_facts.confirm(state, live)
    if live.get('live_junavahti_sha256'):
        marker = {'sha256': live['live_junavahti_sha256'], 'remote_commit': live['remote_commit']}
        atomic_write(Path(state) / 'junavahti/published.json', json.dumps(marker) + '\n')
