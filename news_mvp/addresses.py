"""Write-once publication routes, separate from byte-bound editorial job evidence."""
import re
from pathlib import Path


class AddressedJob(dict):
    # Metadata deliberately stays outside the dict: old review digests and serialized
    # predecessors must keep their exact bytes when the address table is backfilled.
    published_path = None


def validate(identifier, path):
    if not isinstance(path, str) or not re.fullmatch(
            r'uutiset/[a-z0-9-]*' + re.escape(identifier[:12]) + r'/', path):
        raise ValueError('Invalid published article address: ' + str(path))
    return path


def initialize(store, state=None):
    from .slugs import load_frozen_aliases
    db = store.db
    db.execute('CREATE TABLE IF NOT EXISTS article_addresses (job_id TEXT PRIMARY KEY, path TEXT NOT NULL UNIQUE)')
    store.addresses = dict(db.execute('SELECT job_id,path FROM article_addresses'))
    for identifier, path in store.addresses.items():
        validate(identifier, path)
    if state is None or not db.execute("SELECT 1 FROM sqlite_master WHERE name='publications'").fetchone():
        return
    frozen = load_frozen_aliases()
    missing = {row[0] for row in db.execute("SELECT job_id FROM publications WHERE status='deployed'")
               if row[0] not in store.addresses}
    candidates = {}
    # Discover only unresolved identities, once at migration. Never pick a new title
    # as a substitute for an already public route. Withdrawn stories may be absent.
    unresolved = {i for i in missing if '/uutiset/' + i + '/' not in frozen}
    if unresolved:
        from .index_policy import read_signals
        prefixes = {i[:12]: i for i in unresolved}
        root = Path(state) / 'live-site/uutiset'
        if root.is_dir() and not root.is_symlink():
            for folder in root.iterdir():
                identifier = prefixes.get(folder.name.rsplit('-', 1)[-1])
                page = folder / 'index.html'
                if not identifier or folder.is_symlink() or page.is_symlink() or not page.is_file():
                    continue
                path = validate(identifier, 'uutiset/' + folder.name + '/')
                if read_signals(page).canonicals == ['https://uutistenlukija.fi/' + path]:
                    # Two pages can remain after an old headline change. Keep the one the
                    # last release wrote; raising here would stop every publisher round.
                    rank = (page.stat().st_mtime_ns, path)
                    if identifier not in candidates or rank > candidates[identifier]:
                        candidates[identifier] = rank
    with db:
        for identifier in missing:
            path = frozen.get('/uutiset/' + identifier + '/', '').lstrip('/') or candidates.get(identifier, (0, None))[1]
            if path:
                db.execute('INSERT OR IGNORE INTO article_addresses VALUES(?,?)', (identifier, path))
                store.addresses[identifier] = path


def bind(store, job):
    if job is None:
        return None
    result = AddressedJob(job)
    row = store.db.execute('SELECT path FROM article_addresses WHERE job_id=?', (job['id'],)).fetchone()
    result.published_path = row[0] if row else None
    return result


def record(store, job):
    """Caller owns the transaction, including the publication INSERT when publishing."""
    from .site import article_path
    path = article_path(bind(store, job))
    store.db.execute('INSERT OR IGNORE INTO article_addresses VALUES(?,?)', (job['id'], path))
    return store.db.execute('SELECT path FROM article_addresses WHERE job_id=?', (job['id'],)).fetchone()[0]
