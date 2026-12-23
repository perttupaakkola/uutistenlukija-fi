#!/usr/bin/env python3
"""Build current source into scratch from read-only production inputs, without a publisher.

This is evidence tooling, not a release builder. No policy, source, image or
publication approval is granted. A Python audit hook forbids any write outside
scratch and any network connection. The source database is backed up read-only;
the renderer sees that private backup and cannot mark live records rendered.
"""
import argparse
import ast
from datetime import datetime
import json
from pathlib import Path
import sqlite3
import sys
import time
from unittest.mock import patch


def support_pages(root, snapshot):
    """Render public support surfaces without importing or calling the publisher.

    The deployed bundler owns two literal information-page bodies. Read those
    literals as AST data, then use the existing pure page templates. This avoids
    inventing substitute copy while keeping the publisher entirely unexecuted.
    """
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from news_mvp import site, archives
    root=Path(root).resolve()
    for protected in (Path('/home/pertt/.local/share/uutistenlukija'),Path('/home/pertt/work/uutistenlukija')):
        if root==protected or protected in root.parents:
            raise ValueError('Support surfaces must be rendered in scratch')
    tree=ast.parse((Path(site.__file__).with_name('publish.py')).read_text())
    function=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='public_bundle')
    bodies={n.targets[0].id:ast.literal_eval(n.value) for n in ast.walk(function)
            if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name)
            and n.targets[0].id in ('privacy','illustrations')}
    numbers=[int(p.name) for p in (root/'sivu').glob('*') if p.is_dir() and p.name.isdigit()
             and not p.name.startswith('0') and int(p.name)>=2 and (p/'index.html').is_file()]
    redirects,_=archives.compare(root,numbers)
    archive=redirects.get('/sivu/2/','/sivu/2/' if 2 in numbers else '/')
    technology=bool(archives.listing(root,'/categories/teknologia/').stories)
    pages={
        'tietosuoja/index.html':site.page('Tietosuoja ja evästeet',bodies['privacy'],'/tietosuoja/',snapshot=snapshot,technology_populated=technology),
        'ai-kuvat/index.html':site.page('Kuvat',bodies['illustrations'],'/ai-kuvat/',head_meta='<meta name="robots" content="noindex">',snapshot=snapshot,technology_populated=technology),
        '404.html':site.missing_page(archive,technology_populated=technology),
    }
    for name,html in pages.items():
        target=(root/name).resolve()
        if root not in target.parents:
            raise ValueError('Support surface escapes scratch through a symlink')
        site.atomic_write(target,html)
    return list(pages)


def build(state, scratch, now, database=None, snapshot_file=None):
    state, scratch = Path(state).resolve(), Path(scratch).resolve()
    protected = (Path('/home/pertt/.local/share/uutistenlukija'), Path('/home/pertt/work/uutistenlukija'))
    if any(scratch == p or p in scratch.parents for p in protected):
        raise ValueError('Snapshot output must be outside production')
    if scratch.exists():
        raise ValueError('Use a new scratch directory')
    scratch.mkdir(parents=True)
    started = time.monotonic()
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from news_mvp import site, frontpage
    from news_mvp.store import Store
    def inside(path):
        if isinstance(path, int):
            return True
        p = Path(path).resolve()
        return p == scratch or scratch in p.parents
    def guard(event, args):
        if event == 'open':
            path, mode, flags = args
            if (isinstance(mode, str) and any(c in mode for c in 'wax+') or flags & (1 | 2 | 64 | 512 | 1024)) and not inside(path):
                raise PermissionError('Reader snapshot write outside scratch: '+str(path))
        elif event in ('os.mkdir', 'os.remove', 'os.rmdir', 'os.chmod', 'os.utime') and not inside(args[0]):
            raise PermissionError('Reader snapshot mutation outside scratch')
        elif event == 'os.rename' and (not inside(args[0]) or not inside(args[1])):
            raise PermissionError('Reader snapshot rename outside scratch')
        elif event in ('os.link', 'os.symlink') and not inside(args[1]):
            raise PermissionError('Reader snapshot destination outside scratch')
        elif event in ('socket.connect', 'subprocess.Popen', 'os.system'):
            raise PermissionError('Reader snapshot cannot use network or subprocesses')
    sys.addaudithook(guard)
    database = Path(database).resolve() if database else state/'jobs.sqlite'
    with sqlite3.connect(database.as_uri()+'?mode=ro', uri=True) as src, sqlite3.connect(scratch/'jobs.sqlite') as dst:
        src.backup(dst)
    # Store now initializes its durable-address schema. Only the private
    # backup may be writable; the captured input remains mode=ro above.
    db = sqlite3.connect(scratch/'jobs.sqlite')
    db.row_factory = sqlite3.Row
    store = Store(db, state)
    store.mark_rendered = lambda ids: None
    ids = {row[0] for row in db.execute("SELECT job_id FROM publications WHERE status='deployed'")}
    snapshot = json.loads(Path(snapshot_file).read_text()) if snapshot_file else frontpage.load(state)
    (scratch/'snapshot.json').write_text(json.dumps(snapshot, ensure_ascii=False))
    with patch.object(site, 'ClockDateTime', wraps=datetime) as clock:
        clock.now.return_value = now
        rendered = site.render_site(store, scratch/'site', state, public=True, include_ids=ids,
                                    verify_policy_ids=set(), snapshot=snapshot)
        support = support_pages(scratch/'site',snapshot)
    db.close()
    receipt = {'rendered': rendered, 'deployed_ids':len(ids), 'clock':now.isoformat(),
               'elapsed_seconds':round(time.monotonic()-started,3), 'production_writes':0,
               'site':str(scratch/'site'),'support_pages':support}
    (scratch/'build.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2)+'\n')
    return receipt


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--state',default='/home/pertt/.local/share/uutistenlukija')
    parser.add_argument('--scratch',required=True)
    parser.add_argument('--now',required=True)
    parser.add_argument('--database',help='Optional prior read-only evidence database for an exact replay')
    parser.add_argument('--snapshot',help='Optional prior front-page snapshot for an exact replay')
    args=parser.parse_args()
    print(json.dumps(build(args.state,args.scratch,datetime.fromisoformat(args.now),args.database,args.snapshot),ensure_ascii=False))
