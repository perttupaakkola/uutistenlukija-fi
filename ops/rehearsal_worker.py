#!/usr/bin/env python3
"""Offline replay harness. Imported publisher functions operate ONLY on scratch state."""
from contextlib import ExitStack
import hashlib
import io
import urllib.error
import json
import os
from pathlib import Path
import resource
import re
import sys
import time
from unittest.mock import patch
from urllib.parse import urlsplit


class Blocked(PermissionError, RuntimeError):
    pass


def content_html(markup):
    """Ignore only validated responsive transforms when choosing content views.

    The contract validates every transform against the same reviewed source.
    Normal rendition backfill can advance during a fact-only render; that does
    not make an unchanged story a changed guide. Src, alt, classes, style, text
    and every non-image element stay exact in this comparison.
    """
    return re.sub(r'<img\b[^>]*>',
                  lambda match: re.sub(r'\s(?:srcset|sizes)="[^"]*"', '', match[0]),
                  markup, flags=re.I)


def browser_article_path(store, row, article_path):
    """Keep the store's durable route metadata outside its byte-bound dict."""
    return article_path(store.get(row['id']))


def install_guards(scratch, budget):
    scratch = Path(scratch).resolve()
    resource.setrlimit(resource.RLIMIT_FSIZE, (budget, budget))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    written = 0
    blocked = []
    def inside(path):
        if isinstance(path, int):
            return True
        return Path(os.fsdecode(path)).resolve().is_relative_to(scratch)
    def audit(event, args):
        nonlocal written
        if event in ('socket.connect', 'socket.getaddrinfo', 'socket.sendto',
                     'subprocess.Popen', 'os.system', 'os.posix_spawn', 'os.exec', 'os.fork'):
            blocked.append(event)
            raise Blocked('blocked external operation: ' + event)
        if event == 'open':
            path, mode, flags = args
            if (isinstance(mode, str) and any(c in mode for c in 'wax+')) or (
                    flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)):
                if not inside(path):
                    raise Blocked('blocked write outside scratch: ' + str(path))
                written += 1
                if written % 200 == 0:
                    size = sum(p.stat().st_size for p in scratch.rglob('*')
                               if p.is_file() and not p.is_symlink())
                    if size > budget:
                        raise Blocked('scratch disk budget exceeded')
        mutations = {'os.remove': (0,), 'os.rmdir': (0,), 'os.mkdir': (0,),
                     'os.rename': (0, 1), 'os.link': (0, 1), 'os.symlink': (1,),
                     'os.chmod': (0,), 'os.truncate': (0,), 'os.utime': (0,)}
        for index in mutations.get(event, ()):
            if not inside(args[index]):
                raise Blocked('blocked mutation outside scratch: ' + event)
    sys.addaudithook(audit)
    globals()['_GUARD_INSTALLED'] = True
    return blocked


def failure(result, where):
    """A returned error is as fatal as a thrown exception; never bless a blocked tick."""
    if not isinstance(result, dict):
        raise ValueError(where + ': missing structured result')
    status = result.get('status', '')
    bad = ('error', 'blocked', 'failed', 'invalid', 'model_unavailable',
           'image_pending', 'stopped', 'busy', 'review_input_changed')
    if result.get('error') or any(word in status for word in bad):
        raise ValueError(where + ': ' + json.dumps(result, ensure_ascii=False))
    if isinstance(result.get('result'), dict):
        failure(result['result'], where)


def historical_batch(store, state):
    """Use the retained REAL records, restoring the interrupted reconciliation checkpoint."""
    row = store.db.execute("SELECT * FROM image_backfill_batches WHERE created_at LIKE '2026-12-23%' "
                           "ORDER BY created_at DESC LIMIT 1").fetchone()
    if row is None:
        raise ValueError('historical chart: retained 23 Dec batch is missing')
    records = json.loads(row['records'])
    if len(records) != 3 or not row['remote_commit'] or not row['run_id']:
        raise ValueError('historical chart: expected the completed three-chart batch')
    with store.db:
        # Reconstruct the historical checkpoint, not today's unrelated refresh
        # running many hours after this batch. This affects scratch rows only.
        store.db.execute("UPDATE site_refreshes SET status='failed',error='Outside historical replay checkpoint' "
                         "WHERE status NOT IN ('deployed','failed')")
        store.db.execute("UPDATE image_backfill_batches SET status='deployed' WHERE status='active' AND batch_id!=?",
                         (row['batch_id'],))
        store.db.execute("UPDATE image_backfill_batches SET status='active' WHERE batch_id=?", (row['batch_id'],))
        for record in records:
            job_id = record['job_id']
            store.db.execute("UPDATE jobs SET packet=?,draft=?,review=?,status='rendered' WHERE id=?",
                             (json.dumps(record['packet']), json.dumps(record['draft']),
                              json.dumps(record['review']), job_id))
            store.db.execute("UPDATE publications SET packet_sha=?,draft_sha=?,image_sha=?,remote_commit=?,"
                             "run_id=?,status=? WHERE job_id=?",
                             (record['packet_sha256'], record['draft_sha256'], record['image_sha256'],
                              row['remote_commit'], row['run_id'],
                              'dispatched' if job_id == row['anchor_job_id'] else 'backfill_prepared', job_id))
    return row['batch_id']


class OfflineResponse(io.BytesIO):
    """Same surface as http.client.HTTPResponse for the publisher's readers."""
    status = code = 200

    def getcode(self):
        return self.status

    def geturl(self):
        return self.url


class OfflineTransport:
    """Replay external boundaries while retaining real bundle and live-readback validators."""
    def __init__(self, state, commit):
        self.state, self.commit = Path(state), commit
        self.pending = {}
        self.ref = None
        self.calls = []
        self.read_root = self.state / 'recorded-live-site'
        self.observed = set()
        self.blocked = []

    def refuse(self, reason):
        self.blocked.append(reason)
        raise Blocked(reason)

    def cmd(self, *args):
        self.calls.append(args[:3])
        if args == ('git', 'rev-parse', 'HEAD'):
            return self.commit
        if args[:2] == ('git', 'status'):
            return ''  # Archive has no git metadata; identity was verified by the driver.
        if args[:3] in (('gh', 'workflow', 'enable'), ('gh', 'workflow', 'run')):
            return ''
        self.refuse('unrecorded external command: ' + ' '.join(args[:3]))

    def make_commit(self, site, receipt, **kwargs):
        from cutover.check_release import check
        check(site, receipt)
        remote = hashlib.sha1(json.dumps(receipt, sort_keys=True).encode()).hexdigest()
        self.pending[remote] = receipt
        return remote

    def api(self, path, data=None, method=None):
        self.calls.append(('api', path, method))
        if path in ('git/ref/heads/main', 'git/refs/heads/main'):
            if data:
                self.ref = data['sha']
            return {'object': {'sha': self.ref}}
        self.refuse('unrecorded API boundary: ' + path)

    def runs(self, commit):
        from news_mvp.release_contract import deployment_record
        if commit in self.pending:
            if commit not in self.observed:
                self.observed.add(commit)
                return []  # Exercise the real dispatch checkpoint before readback.
            self.read_root = self.state / 'live-site'
            receipt = self.pending[commit]
            run_id = int(commit[:10], 16)
            deployment = {'id': 'offline-' + commit, 'url': 'https://offline.invalid',
                          'environment': 'production', 'latest_stage': {'status': 'success'},
                          'deployment_trigger': {'metadata': {'commit_hash': commit}}}
            record = deployment_record(receipt, deployment, commit)
            kind = 'site-refresh-deployments' if receipt.get('release_kind') == 'site_refresh' else 'deployments'
            path = self.state / kind / str(run_id) / 'live-deployment.json'
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(record))
        else:
            self.read_root = self.state / 'recorded-live-site'
            # Existing in-flight releases require their captured artifact. We do
            # not manufacture success for unknown dispatches or failed workflows.
            found = []
            for kind in ('deployments', 'site-refresh-deployments'):
                for path in (self.state / kind).glob('*/live-deployment.json'):
                    record = json.loads(path.read_text())
                    if record.get('remote_commit') == commit:
                        found.append(path)
            if not found:
                self.refuse('in-flight deployment has no recorded artifact: ' + commit)
            run_id = int(sorted(found)[-1].parent.name)
        self.ref = commit
        return [{'databaseId': run_id, 'headSha': commit, 'status': 'completed', 'conclusion': 'success'}]

    def read(self, request, **kwargs):
        url = request if isinstance(request, str) else request.full_url
        parsed = urlsplit(url)
        if parsed.netloc != 'uutistenlukija.fi':
            self.refuse('network read blocked: ' + parsed.netloc)
        path = self.read_root / parsed.path.lstrip('/')
        if parsed.path.endswith('/'):
            path = path / 'index.html'
        if '..' in Path(parsed.path).parts:
            self.refuse('invalid readback path')
        if not path.is_file():
            raise urllib.error.HTTPError(url, 404, 'Not Found', {}, io.BytesIO(b''))
        response = OfflineResponse(path.read_bytes())
        response.url = url
        return response


def run(candidate, config_path, commit, scratch, budget, historical=False, content_only=False, delta=False):
    sys.path.insert(0, str(candidate))
    blocked_operations = install_guards(scratch, budget)
    from news_mvp import authorization, controller, live, publish, frontpage, junavahti
    from news_mvp.editorial import HermesModel
    from news_mvp.store import database
    from news_mvp.site import render_site, article_path
    from news_mvp.release_contract import media
    from cutover.check_release import check
    config = controller.load_config(config_path)
    state = Path(config['state_dir'])
    transport = OfflineTransport(state, commit)
    report = {'ok': False, 'coverage': [], 'phase': 'authorize'}
    validated_bundle = None
    def validate_bundle(site, receipt):
        nonlocal validated_bundle
        phase = report['phase']
        report['phase'] = 'contract'
        started = time.monotonic()
        result = check(site, receipt)
        report['contract_seconds'] = round(report.get('contract_seconds',0) + time.monotonic()-started,3)
        report['contract_checks'] = report.get('contract_checks', 0) + 1
        validated_bundle = (Path(site).resolve(), json.loads(json.dumps(receipt)))
        report['phase'] = phase
        return result
    try:
        if historical:
            # Scenario-specific approval, never reusable as ship evidence. The
            # changed policy is approved; the fault is the old batch being re-gated.
            approved = authorization.proposed_policy_v2()
            approved.update(enabled=True, approved_by='Hermes', review_ref='historical-replay-only')
            (state / 'steady-state-policy.json').write_text(json.dumps(approved))
        authorization.authorize(config)
        def blocked_model(*a, **k):
            blocked_operations.append('model call')
            raise Blocked('model call blocked; no matching recorded result')
        with ExitStack() as stack:
            for target, replacement in (
                    ('news_mvp.publish.check', validate_bundle),
                    ('news_mvp.publish.cmd', transport.cmd),
                    ('news_mvp.publish.api', transport.api),
                    ('news_mvp.publish.make_commit', transport.make_commit),
                    ('news_mvp.publish.matching_runs', transport.runs),
                    ('urllib.request.urlopen', transport.read),
                    ('news_mvp.editorial.HermesModel.call', blocked_model),
                    ('news_mvp.live.discover', lambda *a, **k: []),
                    ('news_mvp.frontpage.refresh', lambda *a, **k: frontpage.load(state)),
                    ('news_mvp.frontpage.refresh_if_enabled', lambda *a, **k: frontpage.load(state)),
                    ('news_mvp.junavahti.refresh', lambda *a, **k: junavahti.load(state)[0]),
                    ('news_mvp.live.schedule_prompt_resume', lambda *a, **k: None),
                    ('news_mvp.indexing.ping', lambda *a, **k: None)):
                stack.enter_context(patch(target, replacement))
            with database(state) as store:
                publish.ensure_table(store)
                publish.ensure_site_refresh_table(store)
                if historical:
                    report['batch'] = historical_batch(store, state)
                    report['phase'] = 'historical chart reconciliation'
                    batch = store.db.execute("SELECT anchor_job_id FROM image_backfill_batches WHERE status='active'").fetchone()
                    # The exact real anchor is passed through the candidate's
                    # actual publish entry before the renderer can mask the fault.
                    failure(publish.publish(store, store.get(batch[0]), state, config_path),
                            'historical chart reconciliation')
                report['phase'] = 'render'
                # Full PUBLIC render and contract, including all deployed articles.
                anchor, _, _ = publish._site_refresh_anchor(store)
                if not delta:
                    started = time.monotonic()
                    site, receipt = publish.public_bundle(store, anchor, state, site_refresh=True)
                    report['render_seconds'] = round(time.monotonic()-started,3)
                    if not content_only:
                        validate_bundle(site, receipt)
                    report['files'] = len(receipt['files'])
                def public_inventory(db):
                    return hashlib.sha256(json.dumps([tuple(r) for r in db.execute(
                        "SELECT j.id,j.packet,j.draft,j.review FROM jobs j JOIN publications p "
                        "ON p.job_id=j.id WHERE p.status='deployed' ORDER BY j.id")]).encode()).hexdigest()
                before_inventory = public_inventory(store.db)
                if not content_only:
                    report['phase'] = 'in-flight'
                    # Match scheduler ownership: an unresolved refresh reconciles
                    # before an admitted story may enter publication.
                    # Every scheduled round does one step and touches no story until it is
                    # done, so replay the steps (prepare, dispatch, readback) to the end.
                    for step in range(6):
                        active = publish.unresolved_site_refreshes(store)
                        if not active:
                            break
                        row = active[0]
                        report['coverage'].append('refresh:' + row['status'] + ':' + row['id'])
                        if row['remote_commit'] and row['remote_commit'] not in transport.pending:
                            transport.ref = row['remote_commit']
                        failure(publish.site_refresh(config, config_path), 'in-flight refresh ' + row['id'])
                    else:
                        raise Blocked('in-flight refresh did not finish: ' + row['id'])
                    jobs = list(store.db.execute(
                        "SELECT j.* FROM jobs j LEFT JOIN publications p ON p.job_id=j.id "
                        "WHERE (j.status IN ('ready','running','approved','rendered') AND "
                        "(p.job_id IS NULL OR p.status NOT IN ('deployed','failed'))) "
                        "OR p.status NOT IN ('deployed','failed') ORDER BY j.created_at,j.id"))
                    # Validate ALL backfill children, rather than only the scheduler's anchor.
                    from news_mvp import backfill
                    batch = backfill.active(store)
                    if batch:
                        for record in backfill.release_records(store, batch['anchor_job_id']):
                            media(record['packet'], record['draft'], policy_gate=False)
                            report['coverage'].append('backfill:' + record['job_id'])
                    for row in jobs:
                        job = dict(row)
                        pub = store.db.execute('SELECT * FROM publications WHERE job_id=?', (job['id'],)).fetchone()
                        report['coverage'].append((pub['status'] if pub else job['status']) + ':' + job['id'])
                        if pub and pub['status'] == 'backfill_prepared':
                            continue  # Covered through the anchor and validate_records below.
                        if job['status'] in ('ready', 'running') and not job['draft']:
                            raise Blocked('ready story requires a model call: ' + job['id'])
                        if not job['draft'] or not job['review']:
                            raise Blocked('in-flight story lacks saved draft/review: ' + job['id'])
                        if pub is None and job['status'] in ('ready', 'running', 'approved'):
                            outcome = live._advance_job(store, job, config, config_path)
                            refreshed = store.get(job['id'])
                            if refreshed['status'] in ('ready', 'running'):
                                raise Blocked('in-flight controller did not finish: ' + str(refreshed.get('error')))
                        else:
                            outcome = publish.publish(store, job, state, config_path)
                        if outcome.get('status') in ('policy_changed_before_publication', 'stale_at_publish'):
                            retired = store.get(job['id'])
                            if retired['status'] != 'failed' or (pub and pub['remote_commit']):
                                raise ValueError('unsafe retirement of an in-flight release: ' + job['id'])
                            report.setdefault('retired', []).append(job['id'])
                        failure(outcome, 'in-flight ' + job['id'])
            report['phase'] = 'dry tick'
            if not content_only:
                # Run the actual complete scheduler against the offline transport.
                # Discovery and refresh use frozen inputs; all external calls remain blocked.
                outcome = live.live_tick(config_path)
                report['tick'] = outcome
                failure(outcome, 'dry tick')
            if blocked_operations or transport.blocked:
                raise Blocked('dry replay required blocked operations: ' + ', '.join(blocked_operations + transport.blocked))
            if not delta:
                report['phase'] = 'contract'
                with database(state) as store:
                    anchor, _, _ = publish._site_refresh_anchor(store)
                    if public_inventory(store.db) != before_inventory:
                        site, receipt = publish.public_bundle(store, anchor, state, site_refresh=True)
                    else:
                        # A retired never-published draft does not change public
                        # inventory. Validate the actual last resulting bundle again
                        # without repeating the identical full public render.
                        site = state / 'live-site'
                        receipt = json.loads((state / 'release.json').read_text())
                    # A real release carries its request identity. On 23 Dec only the hosted check
                    # saw that field, and refused every upload. Validate the receipt as it is sent.
                    from news_mvp.release_contract import deployment_media
                    deployment_media(dict(receipt, refresh_request='0' * 64))
                    if not content_only:
                        receipt = dict(receipt, refresh_request='0' * 64)
                    # public_bundle already checked this exact bundle. The content
                    # lane makes no subsequent state/output mutations; retain that
                    # validation instead of parsing thousands of pages twice.
                    if not content_only or validated_bundle != (Path(site).resolve(), receipt):
                        validate_bundle(site, receipt)
                    from news_mvp.utility_guides import GUIDE_PATHS
                    rows = store.db.execute("SELECT j.* FROM jobs j JOIN publications p ON p.job_id=j.id "
                                            "WHERE p.status='deployed' ORDER BY j.created_at DESC").fetchall()
                    newest = '/' + browser_article_path(store, rows[0], article_path)
                    charts = [r for r in rows if 'data_chart' in (r['draft'] or '') or 'data-chart' in (r['draft'] or '')]
                    alerts = [r for r in rows if any(t in (r['packet'] or '') for t in ('fmi-warnings', 'fintraffic-traffic'))]
                    if not charts or not alerts:
                        raise ValueError('browser route inventory: chart or alert article is missing')
                    guides = sorted((p for p in GUIDE_PATHS if (site / p.strip('/') / 'index.html').is_file()),
                                    key=lambda p: (site / p.strip('/') / 'index.html').stat().st_size, reverse=True)[:3]
                    if len(guides) < 3:
                        raise ValueError('browser route inventory: three long guides required')
                    from news_mvp.site import CATEGORY_PAGES
                    category = '/categories/' + CATEGORY_PAGES[0][0].strip('/') + '/'
                    report['pages'] = list(dict.fromkeys([
                        '/', newest, '/' + browser_article_path(store, charts[0], article_path), '/' + browser_article_path(store, alerts[0], article_path),
                        category, '/tuoreimmat/', '/oppaat/', *guides, '/oma-kunta/', '/tanaan/', '/haku/', '/404.html']))
            if content_only:
                changed = []
                for page in site.rglob('*.html'):
                    rel = page.relative_to(site)
                    old = state / 'recorded-live-site' / rel
                    if not old.exists() or content_html(old.read_text()) != content_html(page.read_text()):
                        route = '/' + str(rel)
                        if route.endswith('index.html'):
                            route = route[:-10]
                        changed.append(route)
                report['pages'] = sorted(changed)
            report.update(ok=True, phase='complete', boundaries=transport.calls)
    except Exception as error:
        report['reason'] = report['phase'] + ': ' + type(error).__name__ + ': ' + str(error)
    return report


if __name__ == '__main__':
    candidate, config, commit, scratch, budget = sys.argv[1:6]
    report = run(Path(candidate), Path(config), commit, Path(scratch), int(budget),
                 '--historical-chart' in sys.argv, '--content-only' in sys.argv, '--delta' in sys.argv)
    (Path(scratch) / 'worker-result.json').write_text(json.dumps(report, indent=2))
    raise SystemExit(0 if report['ok'] else 1)
