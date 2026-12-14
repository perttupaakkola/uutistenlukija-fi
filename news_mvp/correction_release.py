"""Operator-only single-story source correction, using the existing locked publisher."""
import argparse
import base64
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shutil
import tempfile

from . import controller, publish, reviewed_correction as desk, source_amendment as amendment, text_only
from .amendment_preparation import _object
from .amendments import _sha, require_idle_publications
from .editorial import digest, encode
from .release_contract import _deployment_fields, deployment_media, check_article
from .site import article_path
from .store import database


def _schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS source_corrections (
        version TEXT PRIMARY KEY NOT NULL, job_id TEXT NOT NULL, inputs TEXT NOT NULL,
        review_sha TEXT NOT NULL UNIQUE,
        prior_commit TEXT NOT NULL, prior_tree TEXT NOT NULL, prior_receipt_sha TEXT NOT NULL,
        started_at TEXT NOT NULL, status TEXT NOT NULL, receipt_sha TEXT,
        remote_commit TEXT, run_id INTEGER, rollback_commit TEXT, rollback_run INTEGER)""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS source_correction_transition BEFORE UPDATE ON source_corrections
        WHEN NOT (
            (OLD.status='preparing' AND NEW.status IN ('updating','abandoned')) OR
            (OLD.status='updating' AND NEW.status IN ('dispatching','deployed')) OR
            (OLD.status='dispatching' AND NEW.status IN ('dispatched','deployed','rollback_updating')) OR
            (OLD.status='dispatched' AND NEW.status IN ('deployed','rollback_updating')) OR
            (OLD.status='deployed' AND NEW.status='rollback_updating') OR
            (OLD.status='rollback_updating' AND NEW.status IN ('rollback_dispatching','rolled_back')) OR
            (OLD.status='rollback_dispatching' AND NEW.status IN ('rollback_dispatched','rolled_back')) OR
            (OLD.status='rollback_dispatched' AND NEW.status='rolled_back'))
        OR (OLD.remote_commit IS NOT NULL AND NEW.remote_commit IS NOT OLD.remote_commit)
        OR (OLD.receipt_sha IS NOT NULL AND NEW.receipt_sha IS NOT OLD.receipt_sha)
        OR (OLD.rollback_commit IS NOT NULL AND NEW.rollback_commit IS NOT OLD.rollback_commit)
        OR (OLD.run_id IS NOT NULL AND NEW.run_id IS NOT OLD.run_id)
        BEGIN SELECT RAISE(ABORT,'Invalid correction state change'); END""")
    db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS one_source_replacement ON source_corrections(job_id)
                  WHERE status NOT IN ('rolled_back','abandoned')""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS source_correction_immutable BEFORE UPDATE OF
                  version,job_id,inputs,review_sha,prior_commit,prior_tree,prior_receipt_sha,started_at
                  ON source_corrections BEGIN SELECT RAISE(ABORT,'Immutable source correction'); END""")
    db.execute("""CREATE TRIGGER IF NOT EXISTS source_correction_history BEFORE DELETE ON source_corrections
                  BEGIN SELECT RAISE(ABORT,'Immutable source correction'); END""")


def _idle(store):
    require_idle_publications(store.db)
    if store.db.execute("SELECT 1 FROM sqlite_master WHERE name='site_refreshes'").fetchone():
        if store.db.execute("SELECT 1 FROM site_refreshes WHERE status IS NULL OR status NOT IN ('deployed','failed')").fetchone():
            raise ValueError('Unresolved site refresh')


def _guard(config_path, state, *, admitting=None):
    config = controller.load_config(config_path)
    if (config['backend'] != 'hermes' or config['state_dir'] != state or
            config.get('authorization_mode') != 'steady_state' or
            config.get('discovery', {}).get('family') != 'news-reviewed-v2'):
        raise ValueError('Correction requires the isolated approved Hermes configuration')
    if admitting and desk.pin(admitting)['media'] == 'omit' and not text_only.enabled(config):
        raise ValueError('This reviewed omission requires allow_text_only')
    publish.guard(config_path)


def _head():
    return publish.api('git/ref/heads/main')['object']['sha']


def _snapshot(commit):
    """Read the actual remote commit and manifest. Never infer them from live-site."""
    if not re.fullmatch('[a-f0-9]{40}', commit):
        raise ValueError('Bad correction commit')
    obj = publish.api('git/commits/' + commit)
    tree = obj['tree']['sha']
    node = tree
    for part, kind in (('release', 'tree'), ('release.json', 'blob')):
        listing = publish.api('git/trees/' + node)
        if listing.get('truncated'):
            raise ValueError('Incomplete prior release tree')
        node, = [entry['sha'] for entry in listing['tree']
                 if entry['path'] == part and entry['type'] == kind]
    blob = publish.api('git/blobs/' + node)
    data = base64.b64decode(blob['content'])
    if blob.get('encoding') != 'base64' or publish.git_blob_sha(data) != node:
        raise ValueError('Remote release blob mismatch')
    receipt = _object(data)
    if (receipt['origin'] != amendment.ORIGIN or receipt['public_release_authorized'] is not True or
            receipt['hermes_step'] != 5):
        raise ValueError('Wrong prior release')
    deployment_media(receipt)
    return tree, receipt, [parent['sha'] for parent in obj['parents']]


def _live(store, identifier, receipt):
    job = store.get(identifier)
    path = article_path(job)
    article = path + 'index.html'
    names = [article, 'korjaukset/index.html', 'rss.xml', 'assets/search-index.json', 'sitemap.xml']
    entry = receipt.get('source_corrections', {}).get(identifier)
    if entry:
        packet, draft = entry['view']['packet'], entry['view']['draft']
    else:
        packet, draft = _object(job['packet']), _object(job['draft'])
    image = draft['image']
    if image and image.get('hotlink'):
        accepted = desk.pin(identifier)
        expected = accepted['image'] if accepted['media'] == 'hotlink' else image['pixel_review']['image_sha256']
        # The pool photo is being removed. Only the exact observed predecessor
        # can be acknowledged, even when it will no longer be displayed.
        if not entry and identifier == 'd0725b324ab4c58368987648f4fe39ac7f842faa4e9c4799e19e63d1575c5779':
            expected = 'c89c5755965c4dedf06ae9c4922572c26d1b7441ff235ef04afde3221f02df45'
        if amendment.sha(publish._read_live(image['url'])) != expected:
            raise ValueError('Live hotlink pixels changed')
    elif image:
        names.append('mvp-assets/' + _sha(image['sha256']) + '.jpg')
        if receipt['files'].get(names[-1]) != image['sha256']:
            raise ValueError('Wrong live image manifest')
    for name in names:
        url = amendment.ORIGIN + '/' + name.removesuffix('index.html')
        raw = publish._read_live(url)
        if amendment.sha(raw) != receipt['files'].get(name):
            raise ValueError('Live bytes differ from committed correction surface ' + name)
        if name == article:
            if publish._canonical_links(raw.decode()) != [url]:
                raise ValueError('Wrong canonical predecessor')
            if entry:
                amendment.check_story(raw.decode(), entry, receipt['files'])
            else:
                check_article(raw.decode(), packet, draft, canonical=url)


def _run(commit):
    runs = publish.matching_runs(commit)
    if not runs or any(run.get('headSha') != commit or run['status'] != 'completed' for run in runs):
        return None
    return runs[0]


def _proof(store, identifier, commit, receipt, run):
    if run['conclusion'] != 'success' or type(run['databaseId']) is not int:
        raise ValueError('Deployment has no verified successful outcome')
    # Never trust a stale cached file with the same name.
    with tempfile.TemporaryDirectory() as tmp:
        publish.cmd('gh', 'run', 'download', str(run['databaseId']), '--repo', publish.REPO,
                    '--name', 'live-deployment', '--dir', tmp)
        live = _object((Path(tmp) / 'live-deployment.json').read_bytes())
    if not live.get('deployment_id') or not live.get('deployment_url'):
        raise ValueError('Missing canonical deployment identity')
    expected = _deployment_fields(receipt, deployment_media(receipt), commit)
    fields = {k:v for k,v in live.items() if k not in ('deployment_id','deployment_url')}
    if digest(fields) != digest(expected):
        raise ValueError('Deployment evidence differs from remote release')
    _live(store, identifier, receipt)
    if _head() != commit or _run(commit) != run:
        raise ValueError('Remote head or run advanced during live readback')


def _row(store, identifier, version):
    row = store.db.execute('SELECT * FROM source_corrections WHERE job_id=? AND version=?',
                           (identifier, _sha(version))).fetchone()
    if not row:
        raise ValueError('Unknown correction version for this job')
    return dict(row)


def _transition(store, state, row, status, **fields):
    # Reconstruct again under a write reservation. Never hold it over transport.
    with store.db:
        store.db.execute('BEGIN IMMEDIATE')
        _idle(store)
        if _row(store, row['job_id'], row['version']) != row:
            raise ValueError('Correction ownership changed')
        if status != 'abandoned':
            amendment.restore(store, state, row)
        if row['status'] == 'deployed':
            amendment.require_idle(store)
        changes = ', '.join(key+'=?' for key in fields)
        store.db.execute('UPDATE source_corrections SET status=?' + (', '+changes if changes else '') +
                         ' WHERE version=?', (status, *fields.values(), row['version']))
    row.update(status=status, **fields)


def _result(row):
    return {key: row[key] for key in ('job_id', 'version', 'status', 'remote_commit',
                                      'run_id', 'rollback_commit', 'rollback_run')}


def _dispatch(store, state, config_path, row, *, undo=False):
    prefix = 'rollback_' if undo else ''
    commit = row['rollback_commit' if undo else 'remote_commit']
    if _head() != commit:
        raise ValueError('Correction requires its exact remote head')
    _guard(config_path, state, admitting=None if undo else row['job_id'])
    _transition(store, state, row, prefix+'dispatching')
    if _head() != commit:
        raise ValueError('Remote head advanced before correction dispatch')
    publish.dispatch_deploy()
    _transition(store, state, row, prefix+'dispatched')
    return _result(row)


def _advance(store, state, config_path, row, parent, commit, *, undo=False):
    _guard(config_path, state, admitting=None if undo else row['job_id'])
    if _head() != parent:
        raise ValueError('Remote parent changed')
    publish.api('git/refs/heads/main', {'sha': commit, 'force': False}, method='PATCH')
    return _dispatch(store, state, config_path, row, undo=undo)


def _preserve_articles(prior, receipt):
    for name in prior['files']:
        if name.startswith('uutiset/') and name.endswith('/index.html') and name not in receipt['files']:
            raise ValueError('Reconcile unlisted article before correction: ' + name)


def execute(store, state, config_path, identifier, directory, view_sha):
    amendment.case_for(identifier)
    _guard(config_path, state, admitting=identifier)
    _idle(store)
    amendment.require_idle(store)
    raw = desk.inputs(directory, identifier)
    raw['operator.json'] = encode({'accepted_view': _sha(view_sha),
                                   'at': datetime.now(timezone.utc).isoformat()}).encode()
    record = amendment.assemble(store, identifier, state, raw)
    if record['review']['view_sha256'] != _sha(view_sha):
        raise ValueError('Wrong individually selected review input')
    version = digest(record)
    parent = _head()
    tree, prior, _ = _snapshot(parent)
    history = amendment.projections(store, state)
    if identifier in history or digest(prior.get('source_corrections', {})) != digest(history):
        raise ValueError('Remote correction history differs from local ownership')
    run = _run(parent)
    if not run:
        raise ValueError('Prior production release is unresolved')
    _proof(store, identifier, parent, prior, run)
    with store.db:
        store.db.execute('BEGIN IMMEDIATE')
        _schema(store.db)
        _idle(store)
        amendment.require_idle(store)
        if digest(amendment.assemble(store, identifier, state, raw)) != version:
            raise ValueError('Correction predecessor changed before reservation')
        store.db.execute("""INSERT INTO source_corrections
            (job_id,version,inputs,review_sha,prior_commit,prior_tree,prior_receipt_sha,started_at,status)
            VALUES(?,?,?,?,?,?,?,?,'preparing')""",
            (identifier, version, encode({k: base64.b64encode(v).decode() for k,v in raw.items()}),
             digest(record['review']), parent, tree, digest(prior), datetime.now(timezone.utc).isoformat()))
    row = _row(store, identifier, version)
    try:
        site, receipt = publish.public_bundle(store, store.get(identifier), state,
                                              correction_version=version, prior_files=prior['files'])
        _guard(config_path, state, admitting=identifier)
        _preserve_articles(prior, receipt)
        if _head() != parent or publish.cmd('git','rev-parse','HEAD') != receipt['source_commit']:
            raise ValueError('Source or deployment moved during preparation')
        commit = publish.make_commit(site, receipt)
        _, remote, parents = _snapshot(commit)
        if parents != [parent] or digest(remote) != digest(receipt):
            raise ValueError('Correction commit parent or receipt mismatch')
        # Keep the private manifest. Avoid retaining another entire copy of
        # the archive per version after the immutable remote tree is bound.
        if site == state / 'source-corrections' / version / 'site':
            shutil.rmtree(site)
        _transition(store, state, row, 'updating', remote_commit=commit, receipt_sha=digest(receipt))
    except Exception:
        # Even a created object is unreachable until the ref update below.
        if row['status'] == 'preparing':
            _transition(store, state, row, 'abandoned')
        raise
    return _advance(store, state, config_path, row, parent, commit)


def reconcile(store, state, config_path, identifier, version):
    _guard(config_path, state)
    row = _row(store, identifier, version)
    if row['status'] in ('deployed', 'rolled_back', 'abandoned'):
        if row['status'] == 'deployed':
            amendment.restore(store, state, row)
        return _result(row)
    if row['status'] == 'preparing':
        _transition(store, state, row, 'abandoned')
        return _result(row)
    undo = row['status'].startswith('rollback_')
    commit = row['rollback_commit' if undo else 'remote_commit']
    if _head() != commit:
        raise ValueError('Unresolved ref outcome. No automatic ref update or dispatch')
    tree, receipt, parents = _snapshot(commit)
    if (parents != [row['remote_commit' if undo else 'prior_commit']] or
            digest(receipt) != row['prior_receipt_sha' if undo else 'receipt_sha'] or
            (undo and tree != row['prior_tree']) or (not undo and receipt['correction_version'] != version)):
        raise ValueError('Correction remote ownership changed')
    run = _run(commit)
    if run is None:
        if row['status'] in ('updating', 'rollback_updating') and not publish.matching_runs(commit):
            # Only this phase proves dispatch was never attempted.
            return _dispatch(store, state, config_path, row, undo=undo)
        return _result(row)
    _proof(store, identifier, commit, receipt, run)
    if undo:
        _transition(store, state, row, 'rolled_back', rollback_run=run['databaseId'])
    else:
        _transition(store, state, row, 'deployed', run_id=run['databaseId'])
    return _result(row)


def rollback(store, state, config_path, identifier, version):
    _guard(config_path, state)
    _idle(store)
    row = _row(store, identifier, version)
    parent = row['remote_commit']
    if (row['status'] not in ('deployed', 'dispatching', 'dispatched') or _head() != parent
            or not _run(parent)):
        raise ValueError('Rollback requires this exact head and a settled deployment attempt')
    tree, receipt, _ = _snapshot(row['prior_commit'])
    _, current, parents = _snapshot(parent)
    if (tree != row['prior_tree'] or digest(receipt) != row['prior_receipt_sha'] or
            parents != [row['prior_commit']] or digest(current) != row['receipt_sha'] or
            current['correction_version'] != version):
        raise ValueError('Cannot prove exact prior tree')
    # Reuse the actual former tree, including public files, manifest and validator.
    # This creates a forward commit. Never force a ref or regenerate old articles.
    commit = publish.api('git/commits', {'message': 'Restore pre-correction tree '+identifier[:12],
                         'parents': [parent], 'tree': tree})['sha']
    restored, prior, parents = _snapshot(commit)
    if restored != tree or parents != [parent] or digest(prior) != row['prior_receipt_sha']:
        raise ValueError('Rollback commit differs from the original release')
    _transition(store, state, row, 'rollback_updating', rollback_commit=commit)
    return _advance(store, state, config_path, row, parent, commit, undo=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    actions = parser.add_subparsers(dest='action', required=True)
    for action in ('prepare', 'execute', 'status', 'reconcile', 'rollback'):
        p = actions.add_parser(action, allow_abbrev=False)
        p.add_argument('--config', required=True, type=Path)
        p.add_argument('--job', required=True, action='append')
        if action in ('prepare', 'execute'):
            p.add_argument('--evidence', required=True, type=Path)
        if action == 'execute':
            p.add_argument('--view-sha256', action='append', required=True)
        if action in ('reconcile', 'rollback'):
            p.add_argument('--version', required=True)
    args = parser.parse_args()
    if len(args.job) != 1:
        parser.error('Select one full job ID')
    args.job = args.job[0]
    if args.action == 'execute':
        if len(args.view_sha256) != 1:
            parser.error('Approve exactly one reviewed view')
        args.view_sha256 = args.view_sha256[0]
    amendment.case_for(args.job)
    state = controller.load_config(args.config)['state_dir']
    with controller.single_tick(state) as held:
        if not held:
            raise ValueError('Another controller owns the writer lock')
        with database(state) as store:
            if args.action == 'status':
                latest = (store.db.execute('SELECT * FROM source_corrections WHERE job_id=? ORDER BY rowid DESC LIMIT 1',
                                           (args.job,)).fetchone() if amendment.exists(store) else None)
                result = _result(latest) if latest else {'job_id': args.job, 'status': 'absent'}
            elif args.action == 'prepare':
                raw = desk.inputs(args.evidence, args.job)
                result = desk.prepare(store, args.job, state, raw)
            elif args.action == 'execute':
                result = execute(store, state, args.config, args.job, args.evidence, args.view_sha256)
            else:
                operation = reconcile if args.action == 'reconcile' else rollback
                result = operation(store, state, args.config, args.job, args.version)
            print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
