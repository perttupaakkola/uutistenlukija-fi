"""One existing GitHub/Pages executor; SQLite remembers the exact release identity."""
from news_mvp import bundle_io
import base64
import functools
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import http.client
import urllib.request
from html.parser import HTMLParser
from functools import lru_cache
from pathlib import Path

from cutover.check_release import check
from . import archives, index_policy, junavahti_release, release_state, source_amendment, text_only
from .authorization import authorize
from .diagnostics import safe_error
from .editorial import ROOT, digest, timestamp, validate_review, validate_packet
from datetime import datetime, timedelta, timezone
from .release_contract import media, verify_intake, check_article, load_legacy_redirects, legacy_redirect_lines
from .site import (ABOUT_PATH, CORRECTIONS_PATH, CATEGORY_PAGES, EARNINGS_METHOD_PATH, LATEST_PATH,
                   OMA_KUNTA_PATH, OPPAAT_PATH, SEURAA_PATH, SOURCES_PATH, TANAAN_PATH,
                   atomic_write, article_path, esc, missing_page, page, render_site)
from .store import database
from . import slugs

REPO='perttupaakkola/uutistenlukija-fi'
WORKFLOW='246481423'
NEWS_SITEMAP_NS='http://www.google.com/schemas/sitemap-news/0.9'
NEWS_SITEMAP_LIMIT=1000


def cmd(*args):
    from .released import git_answer, public_source_paths
    answer = git_answer(ROOT, args)
    if answer is None:
        answer = subprocess.check_output(args,cwd=ROOT,text=True,stderr=subprocess.PIPE).strip()
    if args == ('git', 'ls-files'):
        return '\n'.join(public_source_paths(answer.splitlines()))
    return answer


class DispatchRefused(RuntimeError):
    """The provider returned an explicit dispatch refusal."""


class DispatchUnconfirmed(RuntimeError):
    """The dispatch command failed without saying whether GitHub took the request.

    release_state.settle() waits for a run and sends again when none appears.
    """


DISPATCH_REFUSAL_LIMIT = 16  # ~4 h of 15-minute ticks
_REFUSED_PREFIX = re.compile(r'^DispatchRefused (\d+): ')


def dispatch_deploy():
    """Start the deploy workflow; raise DispatchRefused with GitHub's own words on failure.

    4 Nov 2026: during a GitHub incident `gh workflow run` exited 1. The error was
    swallowed and the row left 'unknown', which every later tick read as "already
    dispatched, wait for the run to appear" - but no run existed, so the article
    would have waited forever.
    """
    try:
        cmd('gh','workflow','run','deploy.yml','--repo',REPO,'--ref','main')
    except subprocess.CalledProcessError as error:
        detail=(error.stderr or error.output or '').strip()[-300:]
        # An interrupted client can exit nonzero after GitHub has accepted
        # the request. Only an explicit HTTP refusal takes the bounded retry.
        if not release_state.explicit_refusal(error.returncode, detail):
            # Keep the tool's own words: on 31 Dec 2026 they were dropped and the cause was lost.
            raise DispatchUnconfirmed(f'gh workflow run exit {error.returncode}: {detail or "no message"}') from error
        raise DispatchRefused(f'gh workflow run exit {error.returncode}: {detail}') from error


def refused_dispatch_count(previous_error):
    """Next refusal counter, or None once DISPATCH_REFUSAL_LIMIT refusals are used up."""
    match=_REFUSED_PREFIX.match(previous_error or '')
    count=(int(match.group(1)) if match else 0)+1
    return count if count<=DISPATCH_REFUSAL_LIMIT else None


DISPATCH_LOST_AFTER_SECONDS = 1200
DISPATCH_LOST_LIMIT = 2
_DISPATCHED = re.compile(r'^Dispatched (\S+) lost=(\d+)(?: startup=(\d+))?$')


def dispatched_marker(lost=0, startup=None):
    from datetime import datetime, timezone
    # startup = newest 'startup_failure' run this dispatch answered (so it is never answered twice)
    return f'Dispatched {datetime.now(timezone.utc).isoformat()} lost={lost}'+(f' startup={startup}' if startup else '')


def lost_dispatch(previous_error, status):
    """Next lost-dispatch count when an accepted dispatch never produced a run for our commit.

    11 Nov 2026 real case: article f2b1b20b's commit 62137a85 was pushed to main at
    21:30:56 UTC and `gh workflow run --ref main` was accepted at 21:31:01, but GitHub
    resolved main to the previous commit f73cd97f. That run failed 'Reject superseded
    main' and no run ever existed for our commit, so the row would have sat in
    'dispatched' (awaiting visibility) forever. After DISPATCH_LOST_AFTER_SECONDS the
    dispatch is treated as lost and redispatched, at most DISPATCH_LOST_LIMIT times.
    Returns None while waiting (or once the limit is used up).
    """
    from datetime import datetime, timezone
    if status!='dispatched':return None
    match=_DISPATCHED.match(previous_error or '')
    if not match:return None
    try:
        when=datetime.fromisoformat(match.group(1))
    except ValueError:
        return None
    if (datetime.now(timezone.utc)-when).total_seconds()<DISPATCH_LOST_AFTER_SECONDS:return None
    count=int(match.group(2))+1
    return count if count<=DISPATCH_LOST_LIMIT else None


REF_UPDATE_RETRY_LIMIT = 8  # ~2 h of 15-minute ticks
_REF_RETRY = re.compile(r'^RefUpdateRetry (\d+):')
_REF_OBJECT_LAG = re.compile(r'PATCH git/refs/heads/main: HTTP 422 .*Object does not exist|API rate limit exceeded|HTTP 403 .*rate limit', re.S)


def ref_update_retry_count(previous_error, error):
    """Next retry number for a transient failure moving main to our commit, else None.

    Only upstream-outage errors (HTTP 5xx, dropped connections, timeouts) are
    retried; a 422 non-fast-forward or auth refusal is a real conflict and must
    stay blocked. After REF_UPDATE_RETRY_LIMIT the row goes to 'unknown' and the
    problem monitor flags it.
    """
    text=safe_error(error) if not isinstance(error,str) else error
    # 24 Nov 05:2x: right after creating commit 29b3d1dd GitHub refused the
    # fast-forward with 422 'Object does not exist'; minutes later the commit
    # and all its trees were readable. A definite refusal (main not moved) of
    # an object GitHub has not finished storing is lag, not a conflict.
    if not (_OUTAGE.search(text) or _REF_OBJECT_LAG.search(text)):return None
    match=_REF_RETRY.match(previous_error or '')
    count=(int(match.group(1)) if match else 0)+1
    return count if count<=REF_UPDATE_RETRY_LIMIT else None


# 24 Dec 2026 real case: site refresh 57a79351, commit 7608074721f7. GitHub answered the commit
# POST with its id and the REST API kept serving the commit, its trees and its blobs, yet the
# git storage behind it never had it (`git fetch <sha>`: 'not our ref') and every PATCH of main
# answered 422 'Object does not exist' for 37 minutes. commit_objects_missing asks the REST API,
# so it saw nothing wrong; the rebuild waited for two more 15-minute ticks and every article
# waited behind it. That 422 is the git storage's own definite answer: main has not moved.
# Give it about a minute to catch up, then drop the commit and rebuild it in the same tick.
_COMMIT_NOT_STORED = re.compile(r'PATCH git/refs/heads/main: HTTP 422 .*Object does not exist', re.S)
STORAGE_LAG_WAITS = (5, 10, 20, 40)


def commit_not_stored(error):
    return bool(_COMMIT_NOT_STORED.search(error if isinstance(error,str) else safe_error(error)))


def fast_forward_main(commit):
    """Move main to our commit, waiting out a short lag in GitHub's git storage.

    Repeating this one PATCH is safe: it is not forced, names one fixed commit, and only the
    definite 'Object does not exist' refusal (main not moved) is asked again.
    """
    refused = False
    for wait in (*STORAGE_LAG_WAITS, None):
        try:
            answer = api('git/refs/heads/main',{'sha':commit,'force':False},method='PATCH')
        except Exception as error:
            late = _deadline is not None and time.monotonic() >= _deadline
            if wait is None or late or not commit_not_stored(error):raise
            refused = True
            time.sleep(wait)
            continue
        if refused:
            print('Upload retry recovered: git/refs after HTTP 422 object lag',file=sys.stderr,flush=True)
        return answer


def rebuild_unstored_commit(step):
    """Run a release step once more when it dropped a commit GitHub never stored.

    Once per tick only: during the 24 Nov disruption rebuilt commits were lost as well, so
    further rebuilds keep the distance between ticks and stay within ORPHAN_REBUILD_LIMIT.
    """
    @functools.wraps(step)
    def run(*args, **kwargs):
        result = step(*args, **kwargs)
        if isinstance(result,dict) and result.pop('rebuild_now',False):
            print('Unstored commit dropped; rebuilding it in the same tick',file=sys.stderr,flush=True)
            result = step(*args, **kwargs)
            if isinstance(result,dict):result.pop('rebuild_now',None)
        return result
    return run


ORPHAN_REBUILD_LIMIT = 3
_ORPHAN = re.compile(r'(?:^|: )OrphanCommit (\d+):')


def orphan_rebuild_count(previous_error):
    """Next rebuild number for a commit whose tree GitHub lost, or None when used up."""
    match=_ORPHAN.search(previous_error or '')
    count=(int(match.group(1)) if match else 0)+1
    return count if count<=ORPHAN_REBUILD_LIMIT else None


def commit_tree_missing(commit):
    """True only when GitHub definitely cannot serve the root tree of our commit.

    Any other outcome (readable tree, network trouble, unexpected answer)
    returns False so the commit is kept and only the bounded ref retry runs.
    """
    try:
        tree=api('git/commits/'+commit)['tree']['sha']
    except Exception:
        return False
    misses=0
    for _ in range(3):
        result=subprocess.run(['gh','api',f'repos/{REPO}/git/trees/{tree}','--jq','.sha'],
                              cwd=ROOT,capture_output=True,text=True,timeout=30)
        if result.returncode==0 and result.stdout.strip()==tree:return False
        if 'HTTP 404' not in result.stderr and 'HTTP 422' not in result.stderr:return False
        misses+=1
        time.sleep(2)
    return misses==3



def _tree_gone(sha):
    """True only when GitHub answers 404/422 three times for one tree object."""
    for _ in range(3):
        result=subprocess.run(['gh','api',f'repos/{REPO}/git/trees/{sha}','--jq','.sha'],
                              cwd=ROOT,capture_output=True,text=True,timeout=30)
        if result.returncode==0 and result.stdout.strip()==sha:return False
        if 'HTTP 404' not in result.stderr and 'HTTP 422' not in result.stderr:return False
        time.sleep(2)
    return True


def commit_objects_missing(commit, depth=2):
    """True when GitHub definitely lost our commit's root tree or a changed subtree.

    24 Nov 07:16 real case: site refresh commit 239f18f0 and its root tree
    eb5eb01c were readable, but the changed subtrees 'public' (2853317b),
    'public/uutiset' and 17 article folders answered 404, so every fast-forward
    of main answered HTTP 500. Checking only the root tree missed it. Subtrees
    that differ from main's are checked down to `depth` levels (a few calls).
    Any unexpected answer counts as "not missing" so only the bounded retry runs.
    """
    if commit_tree_missing(commit):return True
    try:
        ours=api('git/commits/'+commit)['tree']['sha']
        main=api('git/commits/'+api('git/ref/heads/main')['object']['sha'])['tree']['sha']
        level=[(ours,main)]
        for _ in range(depth):
            following=[]
            for tree,base in level:
                old={e['path']:e['sha'] for e in api('git/trees/'+base)['tree']} if base else {}
                for entry in api('git/trees/'+tree)['tree']:
                    if entry.get('type')!='tree' or old.get(entry['path'])==entry['sha']:continue
                    if _tree_gone(entry['sha']):return True
                    following.append((entry['sha'],old.get(entry['path'])))
            level=following[:20]
    except Exception:
        return False
    return False


STARTUP_FAILURE_LIMIT = 3


def startup_failure_redispatch(runs, previous_error, status=None):
    """Split deploy runs; decide whether a GitHub 'startup_failure' run needs a redispatch.

    11 Nov 2026 real case: article f2b1b20b's deploy run 43096348961 ended
    'startup_failure' (GitHub never started a single job, during an Actions/webhooks
    disruption). Every non-success conclusion was treated as a final deploy failure,
    so the article was lost although nothing had been deployed. A run that never
    started is safe to redispatch; bounded to STARTUP_FAILURE_LIMIT runs per commit.

    The run already handled is read from the row's error text ('StartupFailure: run N'),
    so a later tick never redispatches twice for the same failed run.
    Returns (real_runs, action, newest_failed_id): action is None, 'redispatch' or 'exhausted'.
    """
    failed=[r for r in runs if r.get('conclusion')=='startup_failure']
    real=[r for r in runs if r.get('conclusion')!='startup_failure']
    if real or not failed:return real,None,None
    newest=max(r['databaseId'] for r in failed)
    match=re.match(r'^StartupFailure: run (\d+) ',previous_error or '')
    if match and match.group(1)==str(newest):return real,None,newest
    marker=_DISPATCHED.match(previous_error or '')
    if marker and marker.group(3)==str(newest):return real,None,newest
    # A redispatch GitHub then refused is owned by the bounded DispatchRefused path.
    if status=='prepared' and (previous_error or '').startswith('DispatchRefused '):return real,None,newest
    return real,('exhausted' if len(failed)>=STARTUP_FAILURE_LIMIT else 'redispatch'),newest


DEPLOY_STEP_RETRY_LIMIT = 2
# 22 Nov 2026 real case: article 81c3fc53, commit adf57a50, run 45071017866. wrangler printed
# 'Deployment complete!' and 11 ms later GitHub cancelled the job ('The operation was
# canceled.', nothing on our side cancels runs), so the bind step never ran and the run
# concluded 'cancelled'. Only 'failure' was redispatched, so a live article was marked
# failed for good. A cancel inside the Cloudflare step is the same kind of outcome as a
# failure there: redeploying the same commit is idempotent, bounded by the same limit.
DEPLOY_STEP_RETRY_CONCLUSIONS = ('failure','cancelled')
CLOUDFLARE_DEPLOY_STEP = 'Deploy to Cloudflare Pages'
# 2 Dec 2026 real case: article d5a5752d, run 46795823248. The deploy went live, then the
# bind step's Cloudflare status read got HTTP 503 and the run failed; the publisher only
# redispatched failures in the deploy step, so a live article was marked failed for good.
# The bind step only reads Cloudflare state, so redeploying the same commit is just as safe;
# it shares DEPLOY_STEP_RETRY_LIMIT.
BIND_STEP = 'Bind successful production deployment'
REDISPATCH_STEPS = (CLOUDFLARE_DEPLOY_STEP, BIND_STEP)


def failed_step(run_id):
    """Name of the first failed step of a deploy run ('' if none can be read)."""
    jobs=json.loads(cmd('gh','run','view',str(run_id),'--repo',REPO,'--json','jobs')).get('jobs') or []
    for job in jobs:
        for step in job.get('steps') or []:
            if step.get('conclusion') in DEPLOY_STEP_RETRY_CONCLUSIONS:return step.get('name') or ''
    return ''


def deploy_step_redispatch(runs, previous_error, step_of):
    """Decide whether a run that failed in the Cloudflare upload step is redispatched.

    13 Nov 2026 real case: article 884a46a6, commit 7515f29a, run 43451905694 passed
    every check, then wrangler answered 'Failed to publish your Function. Got error:
    Unknown internal error occurred.' (a Cloudflare-side fault the in-run retry did not
    recognise). Nothing was published, yet the article was marked failed for good.
    A failure confined to the Cloudflare step deploys the same commit again, which is
    safe; bounded to DEPLOY_STEP_RETRY_LIMIT redispatches per commit. Failures in the
    bundle/superseded-main checks stay final. The failed run already answered is read
    from the 'Dispatched ... startup=N' marker so one failure is answered only once.
    Returns None, 'wait' (redispatched, new run not visible yet) or 'redispatch'.
    """
    if not runs:return None
    newest=runs[0]
    if newest.get('status')!='completed' or newest.get('conclusion') not in DEPLOY_STEP_RETRY_CONCLUSIONS:return None
    marker=_DISPATCHED.match(previous_error or '')
    if marker and marker.group(3)==str(newest['databaseId']):return 'wait'
    if sum(1 for r in runs if r.get('conclusion') in DEPLOY_STEP_RETRY_CONCLUSIONS)>DEPLOY_STEP_RETRY_LIMIT:return None
    if not (step_of(newest['databaseId']) or '').startswith(REDISPATCH_STEPS):return None
    return 'redispatch'


def api(path, data=None, method=None):
    if data is None and method is None:
        return json.loads(cmd('gh','api',f'repos/{REPO}/{path}'))
    # Existing Git credential has repository/workflow write scope. The existing
    # gh credential owns Actions dispatch. Neither is copied or reconfigured.
    def build_request():
        # Read the credential afresh for every attempt so a retry after HTTP 401
        # uses whatever the credential store holds now, not a cached value.
        result=subprocess.run(['git','credential','fill'],input='protocol=https\nhost=github.com\n\n',
                              cwd=ROOT,capture_output=True,text=True,check=True,timeout=15)
        credential=dict(line.split('=',1) for line in result.stdout.splitlines() if '=' in line)
        return urllib.request.Request(f'https://api.github.com/repos/{REPO}/{path}',data=json.dumps(data).encode(),
            headers={'Authorization':'Bearer '+credential['password'],'User-Agent':'Uutistenlukija-MVP','Content-Type':'application/json'},method=method or 'POST')
    request=build_request()
    # Git blobs/trees are content addressed: retrying identical bytes creates no
    # second object. Commits, refs and dispatch retain their uncertain-outcome
    # handling and are never automatically replayed here.
    content_addressed = path in ('git/blobs','git/trees') and request.method == 'POST'
    attempts = 3 if content_addressed else 1
    # 25 Nov: GitHub answered one git/blobs POST with HTTP 401 'Bad credentials'
    # while the same stored token authenticated fine before and minutes after
    # (job 6f7b3dfe). A spurious 401 on an idempotent blob/tree upload is retried
    # with a freshly read credential; a truly revoked token still fails after
    # the bounded attempts and is NOT refunded as an outage (see _OUTAGE).
    retry_codes = (401,500,502,503,504) if content_addressed else (502,503,504)
    reason = None
    for attempt in range(attempts):
        if attempt:request=build_request()
        try:
            with urllib.request.urlopen(request,timeout=30) as response:answer=json.load(response)
            if reason:
                # 22 Dec: a retry that worked left no trace, so nobody could tell the
                # retries above from code that never ran. One fixed-form journal line.
                print(f'Upload retry recovered: {path} after {reason}',file=sys.stderr,flush=True)
            return answer
        except urllib.error.HTTPError as error:
            detail = ''
            try:
                body=json.loads(error.read(8000))
                detail=safe_error(ValueError(json.dumps({k:body[k] for k in ('message','errors') if k in body})))
            except (ValueError,TypeError,AttributeError):
                pass
            # 7 Nov: GitHub's edge answered one well-formed base64 blob upload
            # (522 identical-shape uploads in the same tick succeeded) with HTTP
            # 400 "We received a malformed request ... Please try resubmitting".
            # For content-addressed objects resubmitting identical bytes is safe.
            retryable = error.code in retry_codes or (content_addressed and is_github_resubmit_400(error.code,detail))
            if not retryable or attempt+1 == attempts:
                raise RuntimeError(f'GitHub {request.method} {path}: HTTP {error.code} {detail}') from None
            reason=f'HTTP {error.code}'
            time.sleep(2 ** attempt)
        except (http.client.RemoteDisconnected, ConnectionError, TimeoutError, urllib.error.URLError) as error:
            # 18 Nov: GitHub closed the connection on a git/blobs POST without
            # any response (http.client.RemoteDisconnected), failing the whole
            # tick. For content-addressed blobs/trees resending identical bytes
            # is safe, so network-level drops get the same bounded retry.
            if not content_addressed or attempt+1 == attempts:
                raise
            reason=type(error).__name__
            time.sleep(2 ** attempt)


_RESUBMIT_400 = re.compile(r'malformed request.*resubmit', re.I | re.S)


def is_github_resubmit_400(code, text):
    """GitHub's generic edge 400 that explicitly asks the client to resubmit."""
    return code == 400 and bool(_RESUBMIT_400.search(text or ''))


def guard(config_path):
    if json.loads(bundle_io.read_text(Path(config_path)))['enabled'] is not True:
        raise ValueError('Controller stopped')
    authorize(json.loads(bundle_io.read_text(Path(config_path))))
    if cmd('git','status','--porcelain','--untracked-files=no'):
        raise ValueError('Commit source changes before publishing')
    drain=json.loads(bundle_io.read_text(Path(json.loads(Path(config_path).read_text())['state_dir'])/'cutover/drain-verified.json'))
    if drain['legacy_processes_active'] or drain['legacy_actions_active']:
        raise ValueError('Legacy writers have not drained')


def ensure_table(store):
    store.db.execute('''CREATE TABLE IF NOT EXISTS publications (
        job_id TEXT PRIMARY KEY, packet_sha TEXT NOT NULL, draft_sha TEXT NOT NULL,
        image_sha TEXT, source_commit TEXT NOT NULL, remote_commit TEXT,
        run_id INTEGER, status TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
        error TEXT)''');store.db.commit()
    columns = list(store.db.execute('PRAGMA table_info(publications)'))
    if next(c for c in columns if c[1]=='image_sha')[3]:
        _image_constraint(store,required=False)


def ensure_site_refresh_table(store):
    store.db.execute('''CREATE TABLE IF NOT EXISTS site_refreshes (
        id TEXT PRIMARY KEY, source_commit TEXT NOT NULL, anchor_job_id TEXT NOT NULL,
        remote_commit TEXT, run_id INTEGER, status TEXT NOT NULL, error TEXT,
        created TEXT NOT NULL, style_sha256 TEXT NOT NULL)''')
    store.db.execute('''CREATE TABLE IF NOT EXISTS site_refresh_guide_hashes (
        refresh_id TEXT NOT NULL, url TEXT NOT NULL, content_hash TEXT NOT NULL,
        PRIMARY KEY(refresh_id,url))''')
    store.db.execute('''CREATE TABLE IF NOT EXISTS guide_indexnow_submissions (
        url TEXT PRIMARY KEY, content_hash TEXT NOT NULL, submitted_at TEXT NOT NULL)''')
    store.db.execute('''CREATE TABLE IF NOT EXISTS site_refresh_requests (
        refresh_id TEXT PRIMARY KEY, request TEXT NOT NULL)''')
    store.db.commit()


def site_refresh_guide_hashes(store, refresh_id):
    return {row['url']: row['content_hash'] for row in store.db.execute(
        'SELECT url,content_hash FROM site_refresh_guide_hashes WHERE refresh_id=? ORDER BY url',
        (refresh_id,))}


INDEXNOW_HUB_PATHS = (
    '/tanaan/',
    '/oma-kunta/',
    '/junavahti/',
    '/oppaat/',
    '/syysloma-2026/',
    '/seuraa/',
)


def guide_content_hashes(site):
    """Hashes for exactly the guide and public hub HTML shipped in this rendered bundle."""
    from .utility_guides import GUIDE_PATHS, without_news
    result = {}
    for path in (*GUIDE_PATHS, *INDEXNOW_HUB_PATHS):
        page_path = Path(site) / path.strip('/') / 'index.html'
        if page_path.is_file():
            result['https://uutistenlukija.fi' + path] = hashlib.sha256(
                without_news(bundle_io.read_bytes(page_path))).hexdigest()
    return result


def submit_changed_guides(store, rendered_hashes, result_callback=None, limit=50):
    """Best-effort IndexNow for changed deployed guides; this function never raises."""
    try:
        ensure_site_refresh_table(store)
        if isinstance(rendered_hashes, str):
            rendered_hashes = json.loads(rendered_hashes)
        if not isinstance(rendered_hashes, dict):
            return False
        previous = {row['url']: row['content_hash'] for row in store.db.execute(
            'SELECT url,content_hash FROM guide_indexnow_submissions')}
        changed = [(url, content_hash) for url, content_hash in sorted(rendered_hashes.items())
                   if previous.get(url) != content_hash][:limit]
        if not changed:
            return False
        from . import indexing
        if not indexing.ping([url for url, _content_hash in changed],
                             result_callback=result_callback):
            return False
        submitted_at = datetime.now(timezone.utc).isoformat()
        with store.db:
            store.db.executemany(
                'INSERT INTO guide_indexnow_submissions(url,content_hash,submitted_at) VALUES(?,?,?) '
                'ON CONFLICT(url) DO UPDATE SET content_hash=excluded.content_hash, '
                'submitted_at=excluded.submitted_at',
                [(url, content_hash, submitted_at) for url, content_hash in changed])
        return True
    except Exception:
        return False


def unresolved_site_refreshes(store):
    ensure_site_refresh_table(store)
    return store.db.execute(
        "SELECT * FROM site_refreshes WHERE status NOT IN ('deployed','failed') ORDER BY created,id"
    ).fetchall()


def _image_constraint(store,required):
    # Operator schema transition/rollback must hold the existing controller lock.
    expected=['job_id','packet_sha','draft_sha','image_sha','source_commit','remote_commit','run_id','status','attempts','error']
    if [c[1] for c in store.db.execute('PRAGMA table_info(publications)')] != expected:
        raise ValueError('Unknown publication schema; refuse migration')
    if store.db.execute("SELECT 1 FROM sqlite_master WHERE tbl_name='publications' AND type IN ('index','trigger') AND sql IS NOT NULL").fetchone():
        raise ValueError('Unknown publication index/trigger; refuse migration')
    if required and store.db.execute('SELECT 1 FROM publications WHERE image_sha IS NULL').fetchone():
        raise ValueError('Text-only publication exists; keep compatible candidate stopped')
    constraint=' NOT NULL' if required else ''
    with store.db:
        store.db.execute('BEGIN IMMEDIATE')
        store.db.execute('CREATE TABLE publications_transition (job_id TEXT PRIMARY KEY, packet_sha TEXT NOT NULL, draft_sha TEXT NOT NULL, image_sha TEXT'+constraint+', source_commit TEXT NOT NULL, remote_commit TEXT, run_id INTEGER, status TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, error TEXT)')
        store.db.execute('INSERT INTO publications_transition SELECT * FROM publications')
        store.db.execute('DROP TABLE publications')
        store.db.execute('ALTER TABLE publications_transition RENAME TO publications')


def restore_image_required_schema(store):
    """Pre-activation rollback only; never discard text-only rows to fit old code."""
    _image_constraint(store,required=True)


class _CanonicalLinks(HTMLParser):
    """Collect the `<link rel="canonical">` hrefs of a public page.

    A page is only a usable redirect target when it names exactly one canonical and that
    URL is exactly its own path, so every other shape - no link, several links, a
    valueless or duplicated href, a duplicated attribute - is recorded as an unusable
    value instead of being guessed at.
    """

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.hrefs=[]

    def handle_starttag(self,tag,attrs):
        if tag!='link':return
        values={}
        duplicated=False
        for name,value in attrs:
            name=name.lower()
            duplicated=duplicated or name in values
            values[name]=value
        # `rel` may itself be spelled more than once, so a canonical claim is judged from
        # the raw attribute values: a value the dict overwrote is still a claim, and the
        # element is unusable either way because no single rel/href pair can be trusted
        # while the markup is ambiguous. A duplicated attribute is recorded as an unusable
        # href rather than discarded, so an earlier valid canonical can never keep an
        # ambiguous page eligible.
        rels=[value for name,value in attrs if name.lower()=='rel']
        if not any('canonical' in (value or '').lower().split() for value in rels):
            return
        if duplicated:
            self.hrefs.append('')
            return
        href=values.get('href')
        self.hrefs.append(href if isinstance(href,str) else '')


def _canonical_links(html):
    """Canonical hrefs of a page in document order; unparseable markup fails closed."""
    return list(_parsed_canonical_links(html, _CanonicalLinks))


@lru_cache(maxsize=128)
def _parsed_canonical_links(html, parser_type):
    # Parsing is a pure projection of complete bytes, not a release decision.
    # Callers still read the actual file and check its path/identity each time.
    parser=parser_type()
    try:
        parser.feed(html)
        parser.close()
    except Exception:
        return ()
    return tuple(parser.hrefs)


class _NewsPageMetadata(_CanonicalLinks):
    """Collect canonical links and complete JSON-LD script bodies from one page."""

    def __init__(self):
        super().__init__()
        self.jsonld=[]
        self._jsonld_body=None
        self.invalid_jsonld=False

    def handle_starttag(self,tag,attrs):
        super().handle_starttag(tag,attrs)
        if tag!='script':return
        types=[value for name,value in attrs if name.lower()=='type']
        if not any(isinstance(value,str) and value.lower()=='application/ld+json'
                   for value in types):
            return
        names=[name.lower() for name,_value in attrs]
        if self._jsonld_body is not None or len(names)!=len(set(names)) or len(types)!=1:
            self.invalid_jsonld=True
        self._jsonld_body=[]

    def handle_data(self,data):
        if self._jsonld_body is not None:
            self._jsonld_body.append(data)

    def handle_endtag(self,tag):
        if tag=='script' and self._jsonld_body is not None:
            self.jsonld.append(''.join(self._jsonld_body))
            self._jsonld_body=None


def _published_news_metadata(site,path,title,published):
    """News fields only when this exact rendered page binds them to the fresh row."""
    index=_bundle_index(site,path)
    if index is None:
        return None
    try:
        html=bundle_io.read_text(index, encoding='utf-8')
    except (OSError,UnicodeDecodeError):
        return None
    parser=_NewsPageMetadata()
    try:
        parser.feed(html)
        parser.close()
    except Exception:
        return None
    expected_url='https://uutistenlukija.fi/'+path
    if (parser.hrefs!=[expected_url] or parser.invalid_jsonld
            or parser._jsonld_body is not None):
        return None

    def unique_object(pairs):
        result={}
        for key,value in pairs:
            if key in result:
                raise ValueError('Duplicate JSON-LD key')
            result[key]=value
        return result

    articles=[]
    for raw in parser.jsonld:
        try:
            payload=json.loads(raw,object_pairs_hook=unique_object)
        except (ValueError,TypeError):
            return None
        if isinstance(payload,dict) and payload.get('@type')=='NewsArticle':
            articles.append(payload)
    if len(articles)!=1:
        return None
    article=articles[0]
    rendered_date=article.get('datePublished')
    if (article.get('headline')!=title
            or article.get('mainEntityOfPage')!={'@type':'WebPage','@id':expected_url}
            or not isinstance(rendered_date,str)):
        return None
    try:
        if timestamp(rendered_date)!=published:
            return None
    except (ValueError,TypeError,OverflowError):
        return None
    if not _valid_xml_text(rendered_date):
        return None
    return {'publication_date':rendered_date,'title':article['headline']}


def _bundle_index(site,path):
    """The real `index.html` for a bundle-relative `path`, or None when there is none.

    Every node between the real bundle root and the file must be a real directory: the
    root, each ancestor directory and the file itself must not be symlinks, so a link can
    never make a file outside the bundle pass as a published page. Absolute paths and
    traversal segments are refused outright.
    """
    relative=Path(path)
    if relative.is_absolute() or not relative.parts or '..' in relative.parts:
        return None
    if site.is_symlink() or not site.is_dir():
        return None
    node=site
    for part in relative.parts:
        node=node/part
        if node.is_symlink():
            return None
    if not node.is_dir():
        return None
    index=node/'index.html'
    if index.is_symlink() or not index.is_file():
        return None
    return index


def _published_page(site,path):
    """True when this bundle serves `path` as a real page that canonicalises to itself."""
    index=_bundle_index(site,path)
    if index is None:
        return False
    try:
        html=bundle_io.read_text(index, encoding='utf-8')
    except (OSError,UnicodeDecodeError):
        return False
    return _canonical_links(html)==['https://uutistenlukija.fi/'+path]


def _valid_xml_text(value):
    """Whether a string can be emitted as XML 1.0 character data."""
    return isinstance(value,str) and all(
        char in '\t\n\r' or '\x20' <= char <= '\ud7ff'
        or '\ue000' <= char <= '\ufffd' or '\U00010000' <= char <= '\U0010ffff'
        for char in value)


def _recent_news_metadata(site,eligible_ids,rows,now):
    """Recent, rendered article metadata, deterministically capped for Google News."""
    cutoff=now-timedelta(hours=48)
    candidates=[]
    for row in rows:
        identifier=row['id']
        if identifier not in eligible_ids:
            continue
        try:
            published=timestamp(row['created_at'])
            raw_draft=row['draft']
            draft=json.loads(raw_draft) if isinstance(raw_draft,(str,bytes)) else raw_draft
            title=draft['title']
            path=article_path(row)
            if (published < cutoff or published > now or not _valid_xml_text(title)
                    or not title.strip() or len(title)>160):
                continue
            metadata=_published_news_metadata(site,path,title,published)
        except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
            continue
        if metadata is not None:
            candidates.append((published,identifier,metadata))
    candidates.sort(key=lambda item:(item[0],item[1]),reverse=True)
    return {identifier:metadata
            for _published,identifier,metadata in candidates[:NEWS_SITEMAP_LIMIT]}


def _sitemap_url_entry(url,lastmod=None,news=None):
    body='<loc>'+esc(url)+'</loc>'
    if lastmod:
        body+='<lastmod>'+esc(lastmod)+'</lastmod>'
    if news:
        body+=('<news:news><news:publication>'
               '<news:name>Uutistenlukija</news:name><news:language>fi</news:language>'
               '</news:publication><news:publication_date>'+esc(news['publication_date'])+
               '</news:publication_date><news:title>'+esc(news['title'])+
               '</news:title></news:news>')
    return '<url>'+body+'</url>'


_GUIDE_UPDATED = re.compile(r'<div class="guide-updated">Päivitetty <time datetime="(\d{4}-\d{2}-\d{2})">')


def _guide_lastmod(site, path):
    """The date the guide itself shows readers as "Päivitetty"; None on every other page.

    Read from the finished page, so the sitemap can never claim a newer date than the page does.
    """
    shown = _GUIDE_UPDATED.search(bundle_io.read_text(site/path/'index.html', encoding='utf-8'))
    return shown[1] if shown else None


def _article_sitemap_entries(identifiers,title_by_id,article_mod,news_by_id,*,paths=None):
    """All ordinary article URLs, with news metadata on only the selected subset."""
    entries=[]
    for identifier in sorted(identifiers):
        # A NULL/unparsed draft still retains the historical id-only ordinary URL.
        draft=title_by_id.get(identifier)
        if draft is not None and not isinstance(draft,(str,bytes,dict)):
            draft=None
        path=paths[identifier] if paths is not None else article_path({'id':identifier,'draft':draft})
        if not index_policy.indexable(path):
            continue  # reviewed exclusion: readable but not offered in the sitemap
        entries.append(_sitemap_url_entry('https://uutistenlukija.fi/'+path,
                                           article_mod.get(identifier),
                                           news_by_id.get(identifier)))
    return entries


def _write_recrawl_sitemap(site, now):
    """Pages hidden from search that Google still listed when checked, with the day their noindex was added.

    Google drops a page only after reading it again, and these have left the main sitemap. The file is
    submitted in Search Console, never linked from robots.txt, and disappears after its end date.
    """
    target = site/'sitemap-poistuvat.xml'
    data = json.loads(bundle_io.read_text(Path(__file__).parent.parent/'data/recrawl_noindex.json', encoding='utf-8'))
    if now.date().isoformat() > data['until']:
        target.unlink(missing_ok=True)
        return
    if any(index_policy.indexable(path) for path, _ in data['pages']):
        raise ValueError('Recrawl sitemap may list only pages hidden from search')
    atomic_write(target, '<?xml version="1.0" encoding="UTF-8"?>'
                 '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' +
                 ''.join(_sitemap_url_entry('https://uutistenlukija.fi' + path, day)
                         for path, day in data['pages']) + '</urlset>')


def _bundle_content(site):
    """Every public name in the bundle: real file paths and the directories serving a page.

    Symlinked names are recorded but never followed, so a link can neither hide content
    behind it nor take the scan outside the bundle. Only a real (or symlinked)
    `index.html` marks a directory as a page.
    """
    files,pages=set(),set()
    if site.is_symlink() or not site.is_dir():
        return files,pages
    stack=[(site,'')]
    while stack:
        node,prefix=stack.pop()
        try:
            entries=list(os.scandir(node))
        except OSError:
            continue
        if any(entry.name=='index.html' and (entry.is_symlink() or entry.is_file()) for entry in entries) and prefix:
            pages.add(prefix.rstrip('/'))
        for entry in entries:
            relative=prefix+entry.name
            if entry.is_symlink():
                files.add(relative)
            elif entry.is_dir():
                stack.append((Path(entry.path),relative+'/'))
            else:
                files.add(relative)
    return files,pages


def _serves_public_content(source,files,pages):
    """True when a reviewed mapping source already is, holds or sits under public content.

    A redirect may not take over a path a reader can already reach: a real file
    (`404.html`, `rss.xml`, an asset), a directory page (`/tietosuoja/`,
    `/ai-kuvat/`, `/sivu/N/`, an article), a source underneath such a page (its
    subtree), or an ancestor of real content (`/sivu/` above `/sivu/2/`, `/uutiset/`
    above every article). The homepage is always content and can never be a source.
    """
    segments=source.split('/')[1:-1]
    if not segments:
        return True  # the homepage always serves content; never a redirect source
    for depth in range(1,len(segments)+1):
        prefix='/'.join(segments[:depth])
        if prefix in files or prefix in pages:
            return True
    source_path='/'.join(segments)
    if source_path in files:
        return True  # `/mvp-assets/style.css/` next to the real asset file
    return any(path.startswith(source_path+'/') for path in files)


@bundle_io.cached_reads
def public_bundle(store,job,state,*,site_refresh=False,correction_version=None,prior_files=None):
    index_policy.verify_policy()
    from .store import Store
    address_store = store if isinstance(store, Store) else Store(store.db, state)
    job = address_store.bind_address(job)
    if correction_version is None:
        source_amendment.require_idle(store)
    source_amendment.check_predecessors(store, [job])
    versions = source_amendment.projections(store, state, correction_version)
    current = versions.get(job['id'])
    if correction_version is not None:
        if (site_refresh or not current or digest(current) != correction_version or
                current['view']['evidence']['job_sha256'] != digest(job)):
            raise ValueError('Correction version does not own this predecessor')
    elif current:
        raise ValueError('Cannot release a superseded predecessor as a new article')
    deployed_ids = {r[0] for r in store.db.execute("SELECT job_id FROM publications WHERE status='deployed'")}
    ids = deployed_ids | {job['id']}
    from .backfill import release_records
    corrections = release_records(store,job['id'])
    if site_refresh and corrections:
        raise ValueError('Site refresh cannot own an archive correction')
    if corrections and (current or any(r['job_id'] in versions for r in corrections)):
        raise ValueError('Image backfill cannot own a source correction')
    ids.update(r['job_id'] for r in corrections)
    packet,draft=json.loads(job['packet']),json.loads(job['draft'])
    binding=media(packet,draft,policy_gate=not site_refresh and not current and not corrections)
    if 'publication_variant' in draft:
        binding = text_only.reviewed_binding(binding, packet, draft, json.loads(job['review']))
        text_only.check_state(store, job, packet, draft, deployed=site_refresh)
        if not site_refresh:
            text_only.original_packet(packet, state)
    from .release_contract import AMENDMENT_RELEASE
    amendment_mod = {key: record['review']['reviewed_at'] for key, record in versions.items()}
    # Reconstruct archived amendments too: an ordinary next release must not
    # silently drop their authenticated lastmod or exempt captured policy drift.
    amendment_rows = {row['id']: row for row in store.articles() if row['id'] in ids}
    amendment_rows[job['id']] = job
    for row in amendment_rows.values():
        row_packet = json.loads(row['packet'])
        row_draft = json.loads(row['draft'])
        if row['id'] != job['id'] and 'publication_variant' in row_draft:
            text_only.check_state(store, row, row_packet, row_draft, deployed=True)
        if row_packet.get('schema') != AMENDMENT_RELEASE:
            continue
        if corrections:
            raise ValueError('Amendment and image backfill cannot share a release')
        row_binding = media(row_packet, row_draft, policy_gate=True)
        if json.loads(row['review']) != row_packet['final_review_result']['review']:
            raise ValueError('Amendment row review differs from combined review')
        from .amendment_preparation import _reconstruct
        preparation = row_packet['final_review_input']['source_packet']['preparation']
        for role in ('original', 'update'):
            capture = preparation['captures'][role]
            raw = row_packet['capture_json'][role]
            _reconstruct(capture['packet'], capture['validation_draft'],
                         raw['packet'].encode(), raw['receipt'].encode(), state)
        amendment_mod[row['id']] = row_binding['amendment']['public_metadata']['dateModified']
    if (not current and 'amendment' not in binding and packet.get('publication_basis') is not None
            and (site_refresh or text_only.REVIEW_SHA not in binding)):
        verify_intake(packet,state,archive_image_only=bool(corrections))
    with store.db:
        address_store.record_address(job)
    job = address_store.bind_address(job)
    amendment_rows[job['id']] = job
    site=Path(state)/'live-site'  # Never reads or overlays the abandoned public-history tree.
    if current:
        site = Path(state) / 'source-corrections' / correction_version / 'site'
        site.mkdir(parents=True, exist_ok=False)
    # The reviewed legacy demand inventory is loaded before anything is written: a missing
    # or malformed inventory fails the release closed rather than producing a bundle whose
    # redirects silently lost the reviewed mappings. Eligibility of each mapping is judged
    # later, against the pages this render actually wrote.
    mappings=load_legacy_redirects()['mappings']
    from . import hosting
    previous_assets_root = Path(state)/'live-site' if current else site
    previous_assets = hosting.capture_assets(previous_assets_root)
    if current:
        hosting.seed_assets(site, previous_assets, previous_assets_root, atomic_write)
    # Only the article being published now must satisfy today's policy digest; the archive
    # was released under the policy in force then and is bound to its captured bytes.
    from .frontpage import load
    snapshot = load(state)
    render_site(store,site,state,public=True,include_ids=ids,
                verify_policy_ids=set() if site_refresh or corrections else {job['id']},snapshot=snapshot,
                **({'correction_version': correction_version} if current else {}))
    # A reused build directory must not re-publish the superseded generated
    # terms page. Remove only that known derived page after verifying its own
    # canonical identity; protected source/state/history is never touched.
    from .image_wording import RETIRED_IMAGE_STEM
    retired_terms = RETIRED_IMAGE_STEM + 'at/'
    retired_index = site/retired_terms/'index.html'
    if retired_index.is_symlink() or (site/retired_terms).is_symlink():
        raise ValueError('Refuse a linked retired image terms page')
    if retired_index.exists():
        if not _published_page(site, retired_terms):
            raise ValueError('Retired image terms page has an unexpected identity')
        retired_index.unlink()
    # One pass over the store builds the slug/mtime maps used by the sitemap. The
    # timezone-aware clock is sampled once for this bundle's 48-hour news window.
    news_now=datetime.now(timezone.utc)
    article_mod={}
    title_by_id={}
    job_rows=list(store.db.execute('SELECT id,created_at,draft FROM jobs'))
    for row in job_rows:
        title_by_id[row['id']]=row['draft']
        try: article_mod[row['id']]=timestamp(row['created_at']).astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S+00:00')
        except Exception: pass
    article_mod.update(amendment_mod)
    # Optional news metadata is paused: build-time expiry cannot guarantee served
    # 48-hour freshness while normal releases wait. Preserve all ordinary URLs.
    news_by_id={}
    entries=[_sitemap_url_entry('https://uutistenlukija.fi/'),
             _sitemap_url_entry('https://uutistenlukija.fi/tietosuoja/'),
             _sitemap_url_entry('https://uutistenlukija.fi'+ABOUT_PATH),
             _sitemap_url_entry('https://uutistenlukija.fi'+CORRECTIONS_PATH),
             _sitemap_url_entry('https://uutistenlukija.fi'+SOURCES_PATH),
             _sitemap_url_entry('https://uutistenlukija.fi'+EARNINGS_METHOD_PATH)]
    # Use the exact rendered paths, including packet-only explainer prefixes.
    # render_site validated every approval and its nonempty, draft-bound reasons.
    article_paths = {identifier: article_path(row) for identifier, row in amendment_rows.items()}
    article_urls = {'/' + path for path in article_paths.values()}
    if article_paths.keys() != ids or len(article_urls) != len(ids):
        raise ValueError('Incomplete or ambiguous news inventory')
    index_policy.verify_deployed_paths(article_paths[identifier] for identifier in deployed_ids)
    written = {identifier: path for identifier, path in article_paths.items()
               if _published_page(site, path)}
    if not deployed_ids <= written.keys():
        raise ValueError('Previously deployed article lost its real canonical page')
    eligible = ['/' + path for path in written.values()]
    entries += _article_sitemap_entries(written, title_by_id, article_mod, news_by_id, paths=written)
    # Inspect the home archives before removing any equivalent page.
    # Symlinked roots/directories/index files and nonnumeric or leading-zero names are not pages.
    archive_root=site/'sivu'
    archive_pages=[]
    if not archive_root.is_symlink() and archive_root.is_dir():
        for child in archive_root.iterdir():
            if child.is_symlink() or not child.is_dir(): continue
            if not (child.name.isascii() and child.name.isdigit()) or child.name.startswith('0'): continue
            if int(child.name)<2: continue
            index=child/'index.html'
            if index.is_symlink() or not index.is_file(): continue
            archive_pages.append(int(child.name))
    archive_redirects, distinct = archives.compare(site, archive_pages)
    archive_exit = archive_redirects.get('/sivu/2/', '/sivu/2/' if 2 in archive_pages else '/')
    entries += [_sitemap_url_entry('https://uutistenlukija.fi' + path) for path in distinct]
    # Category/latest/guides routes are sitemap entries only when the bundle really
    # contains a page whose canonical points back to that exact route. This keeps a
    # stale or tampered directory out without changing article/archive/legacy checks.
    listing_paths = [f'categories/{slug}/' for slug, _display in CATEGORY_PAGES]
    technology = archives.listing(site, '/categories/teknologia/')
    technology_populated = bool(technology.stories)
    if technology_populated and not technology.inventory(1):
        raise ValueError('Malformed technology inventory')
    if not technology_populated:
        listing_paths.remove('categories/teknologia/')
    category_roots = list(listing_paths)
    listing_paths += [LATEST_PATH.lstrip('/'), OPPAAT_PATH.lstrip('/'),
                      OMA_KUNTA_PATH.lstrip('/'), SEURAA_PATH.lstrip('/'), TANAAN_PATH.lstrip('/')]
    from .utility_guides import GUIDE_PATHS
    from .holiday_reference import PATH as HOLIDAY_REFERENCE_PATH
    from .junavahti import PATH as JUNAVAHTI_PATH
    listing_paths += [path.lstrip('/') for path in GUIDE_PATHS]
    listing_paths += [HOLIDAY_REFERENCE_PATH.lstrip('/')]
    listing_paths += [JUNAVAHTI_PATH.lstrip('/')]
    # Category and latest archives use the same finite /sivu/N/ convention as the
    # homepage. Discover only real, canonical pages under renderer-owned roots;
    # numeric leftovers, links and mis-canonical files never enter the sitemap.
    for root in category_roots + [LATEST_PATH.lstrip('/')]:
        page_root = site/root/'sivu'
        if page_root.is_symlink() or not page_root.is_dir():
            continue
        children=[]
        for child in page_root.iterdir():
            if (child.is_symlink() or not child.is_dir() or not child.name.isascii()
                    or not child.name.isdigit() or child.name.startswith('0')
                    or int(child.name) < 2):
                continue
            children.append(int(child.name))
        listing_paths += [root+'sivu/'+str(number)+'/' for number in sorted(children)]
    guide_paths = {path.lstrip('/') for path in GUIDE_PATHS}
    entries += [_sitemap_url_entry('https://uutistenlukija.fi/'+path,
                                   _guide_lastmod(site, path) if path in guide_paths else None)
                for path in listing_paths if _published_page(site, path)]
    atomic_write(site/'sitemap.xml','<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:news="'+NEWS_SITEMAP_NS+'">'+''.join(entries)+'</urlset>')
    privacy='''<article class="story"><h1>Tietosuoja ja evästeet</h1><p>Voit käyttää uutispalvelua sallimatta analytiikkaa. Luvallasi käytämme Google Analyticsia sivuston käytön mittaamiseen. Emme käytä mainonnan evästeitä.</p><p>Suostumus tallennetaan selaimeesi. Voit muuttaa valintaasi sivun Evästeasetukset-painikkeella. Analytiikan poistaminen käytöstä poistaa tämän sivuston Google Analytics -evästeet selaimesta.</p><p>Palvelun tuotantotapa kuvataan <a href="/tietoja/">Tietoa Uutistenlukijasta</a> -sivulla ja korjauskäytäntö <a href="/korjaukset/">Korjausperiaatteissa</a>.</p></article>'''
    atomic_write(site/'tietosuoja/index.html',page('Tietosuoja ja evästeet',privacy,'/tietosuoja/',snapshot=snapshot,
                 technology_populated=technology_populated))
    # Preserve the route in historic provenance without promoting a terms page.
    illustrations = '<article class="story"><h1>Kuvat</h1><p><a href="/lahteet/#kuvat">Kuvien lähteet</a></p></article>'
    atomic_write(site/'ai-kuvat/index.html',page('Kuvat', illustrations, '/ai-kuvat/',
                 head_meta='<meta name="robots" content="noindex">', snapshot=snapshot,
                 technology_populated=technology_populated))
    atomic_write(site/'404.html',missing_page(archive_exit, technology_populated=technology_populated))
    atomic_write(site/'robots.txt','User-agent: *\nAllow: /\nSitemap: https://uutistenlukija.fi/sitemap.xml\n')
    _write_recrawl_sitemap(site, news_now)
    from . import llms_exports
    _guides_list, _services_cat = llms_exports._build_guides_and_catalogue(news_now)
    atomic_write(site/'llms.txt', _llms_txt(
        news_now, technology_populated=technology_populated,
        services_catalogue=_services_cat, guides_list=_guides_list,
        include_seuraa=(site/'seuraa/index.html').is_file()))
    atomic_write(site/'llms-full.txt', llms_exports.llms_full_txt(
        news_now, guides_list=_guides_list, services_catalogue=_services_cat))
    from .calendar_feed import (KELA_PATH as KELA_CALENDAR_PATH, PATH as CALENDAR_PATH,
                                ics as calendar_ics, kela_ics)
    atomic_write(site/CALENDAR_PATH.lstrip('/'),calendar_ics(news_now))
    atomic_write(site/KELA_CALENDAR_PATH.lstrip('/'),kela_ics(news_now))
    # --- Redirects: reviewed legacy mappings plus same-article hash aliases -----
    # Reviewed legacy demand is data-driven and fail-closed: a malformed inventory, or a
    # mapping that is not a reviewed equivalence onto a page this bundle serves, fails the
    # release. An invalid mapping is never dropped so that a release can proceed without it.
    # A source that is, holds or lives under real public content (privacy, illustrations,
    # archive listings, article files, any ancestor or descendant of them) is refused: the
    # bundle already owns that path and a rule there would hijack what readers can reach.
    if mappings:
        files,pages=_bundle_content(site)
        for mapping in mappings:
            source=mapping['source']
            if _serves_public_content(source,files,pages):
                raise ValueError('Legacy mapping source already serves public content: '+source)
    # Preserve only reviewed historical addresses, bound to their exact original
    # canonical destination. New articles consume no redirect rule.
    aliases=slugs.frozen_aliases(written)
    lines=archives.redirect_lines(legacy_redirect_lines(mappings,eligible,aliases), archive_redirects)
    index_policy.quarantine_old_renders(site, (
        (row['id'], '/' + article_path(row)) for row in store.articles() if row['id'] not in ids
    ))
    if current:
        index_policy.preserve_reviewed_holds(Path(state)/'live-site', site, prior_files, article_urls)
    index_policy.check_article_files(site, article_urls, aliases)
    archives.consolidate(site, archive_redirects, distinct)
    archives.verify_access(site, distinct, article_urls)
    # Stable archive exits move in one redirect file. Pages does not support
    # host-level redirects here; the www rule is an operator zone setting.
    for base_path, last in json.loads(bundle_io.read_text(site/'mvp-assets/archive-pages.json')).items():
        if last != base_path:
            lines.append(base_path + 'viimeinen/ ' + last + ' 302')
    if lines:
        atomic_write(site/'_redirects','\n'.join(lines)+'\n')
    else:
        # No rules is not the same as no file: a leftover _redirects from an earlier
        # release would keep serving retired wildcards/paths this release does not own.
        stale=site/'_redirects'
        if stale.is_symlink() or stale.exists():
            stale.unlink()
    # A linked or ambiguous page is never eligible for an alias or the sitemap.
    # Check every deployed exclusion even if it is ineligible for a hash alias.
    index_policy.check_bundle(site, set(eligible) | (article_urls & index_policy.NOINDEX_PATHS),
                              archive_redirects, technology_populated)
    hosting.retain_assets(site, previous_assets, atomic_write,
                          previous_root=previous_assets_root)
    files = {str(p.relative_to(site)): hashlib.sha256(bundle_io.read_bytes(p)).hexdigest()
             for p in sorted(site.rglob('*')) if p.is_file()}
    source_commit = cmd('git','rev-parse','HEAD')
    if current:
        receipt = source_amendment.release_receipt(versions, job['id'], files, source_commit)
    else:
        receipt = bundle_receipt(job, binding, files, source_commit,
                                 site_refresh=site_refresh, corrections=corrections)
        if versions:
            receipt['source_corrections'] = versions
    receipt['hosting'] = {'capacity': hosting.check_hosting(site),
                          'omitted_aliases': slugs.omitted_aliases(written),
                          'missing_previous_assets': sorted(set(previous_assets.get('missing', [])))}
    train_files = junavahti_release.receipt_files(receipt['files'])
    if junavahti_release.product_digest(train_files) != junavahti_release.snapshot_digest(state):
        raise ValueError('Junavahti exports differ from the selected snapshot')
    check(site,receipt)
    atomic_write(site.parent/'release.json',json.dumps(receipt,ensure_ascii=False,indent=2)+'\n')
    return site,receipt


def bundle_receipt(job, binding, files, source_commit, *, site_refresh=False, corrections=()):
    """Pure serialization shared by the release writer and offline contract tests."""
    packet,draft=json.loads(job['packet']),json.loads(job['draft'])
    receipt={'public_release_authorized':True,'hermes_step':5,'origin':'https://uutistenlukija.fi','ga4_id':'G-35XERS8V6J',
        'source_commit':source_commit,'job_id':job['id'],'packet_sha256':digest(packet),
        'draft_sha256':digest(draft),**binding,
        'new_article_files':[article_path(job)+'index.html'],
        'files':files}
    if site_refresh:
        receipt.update(schema_version=4,release_kind='site_refresh',anchor_job_id=job['id'],
                       anchor_article_file=article_path(job)+'index.html',new_article_files=[],
                       style_sha256=receipt['files']['mvp-assets/style.css'],packet=packet,
                       draft=draft,review=json.loads(job['review']))
    elif text_only.REVIEW_SHA in binding:
        receipt.update(schema_version=text_only.SCHEMA,packet=packet,draft=draft,review=json.loads(job['review']))
    elif 'amendment' in binding:
        receipt.update(schema_version=3,packet=packet,draft=draft,review=json.loads(job['review']))
    elif binding.get('text_only') or binding.get('text_provenance'):
        receipt.update(schema_version=2,packet=packet,draft=draft,review=json.loads(job['review']))
    if corrections:
        receipt.update(image_backfill=corrections,image_backfill_sha256=digest(corrections))
    return receipt


# 24 Nov 2026 real case (article f8bf45e1): blobs uploaded for a release that
# was never committed sat unreferenced on GitHub; about an hour later GitHub no
# longer served them (404), but the local checkpoint still said "uploaded", so
# the blob was skipped, the tree/commit were accepted, and every fast-forward
# of main to that commit failed (HTTP 500 / 422). A checkpoint is therefore only
# trusted while it is young, or when the blob is reachable from main itself.
CHECKPOINT_TRUST_SECONDS = 30 * 60


def upload_blob(site,data,force=False,reachable=frozenset()):
    expected=hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()
    if expected in reachable and not force:
        return expected
    checkpoint=Path(site).parent/'uploaded-git-blobs'/expected
    if checkpoint.exists() and not force and time.time()-checkpoint.stat().st_mtime<CHECKPOINT_TRUST_SECONDS:
        if bundle_io.read_text(checkpoint)!=expected+'\n':raise ValueError('Uploaded Git blob checkpoint changed')
        return expected
    actual=paced_blob_post(data)
    if actual!=expected:raise ValueError('Uploaded Git blob identity mismatch')
    atomic_write(checkpoint,expected+'\n')
    return expected


# 4 Dec 2026 real case (article 705f2e8b, tick 15:36 UTC): with 4 parallel
# workers the blob upload ran at ~320 POST/min. After ~600 blobs GitHub
# answered HTTP 403 "You have exceeded a secondary rate limit. Please wait a
# few minutes" (limit on content-creating requests). api() did not retry 403,
# so the tick crashed and burned one of the article's three preparation
# attempts. Blob POSTs now go through one shared pacer: a steady rate cap,
# and on a secondary-limit answer every worker pauses (GitHub asks for at
# least a minute), the cap drops to GitHub's documented 80/min and the same
# bytes are resent. Pauses are bounded per tick and deadline-aware.
SECONDARY_LIMIT = re.compile(r'HTTP 403 .*secondary rate limit', re.S)
BLOB_POSTS_PER_MINUTE = 240
BLOB_POSTS_PER_MINUTE_AFTER_LIMIT = 75
SECONDARY_LIMIT_PAUSE_SECONDS = 70
SECONDARY_LIMIT_PAUSES = 3


class _BlobPacer:
    def __init__(self):
        import threading
        self.lock = threading.Lock()
        self.reset()

    def reset(self):
        self.next_at = 0.0
        self.interval = 60.0 / BLOB_POSTS_PER_MINUTE
        self.pauses = 0

    def _sleep_until(self, when, stage):
        delay = when - time.monotonic()
        if delay <= 0:
            return
        if _deadline is not None and when >= _deadline:
            raise PreparationDeferred(f'Tick time budget reached during {stage}; resuming next tick')
        time.sleep(delay)

    def wait(self):
        with self.lock:
            now = time.monotonic()
            slot = max(now, self.next_at)
            self.next_at = slot + self.interval
        self._sleep_until(slot, 'blob upload')

    def limited(self, seen_pauses):
        """Record a secondary-limit answer; False once the per-tick pause budget is spent."""
        with self.lock:
            if self.pauses == seen_pauses:  # first worker to see this limit hit
                if self.pauses >= SECONDARY_LIMIT_PAUSES:
                    return False
                self.pauses += 1
                self.interval = max(self.interval, 60.0 / BLOB_POSTS_PER_MINUTE_AFTER_LIMIT)
                self.next_at = max(self.next_at, time.monotonic() + SECONDARY_LIMIT_PAUSE_SECONDS)
            return True


_blob_pacer = _BlobPacer()


def paced_blob_post(data):
    body = {'content': base64.b64encode(data).decode(), 'encoding': 'base64'}
    while True:
        seen = _blob_pacer.pauses
        _blob_pacer.wait()
        try:
            return api('git/blobs', body)['sha']
        except RuntimeError as error:
            if not SECONDARY_LIMIT.search(str(error)) or not _blob_pacer.limited(seen):
                raise


_OID = re.compile(r'[0-9a-f]{40}')


def existing_blobs(shas):
    """Subset of blob ids GitHub still stores, via batched GraphQL lookups; empty on any doubt."""
    # 2 Dec 2026 real case (site refresh 528a98c4c): a full-site refresh needs ~1,400
    # changed blobs, more than one 24 min tick uploads (~55/min). The next tick starts
    # ~40 min later, so every checkpoint from the previous tick was already older than
    # CHECKPOINT_TRUST_SECONDS and was uploaded again: the same ~1,300 blobs every tick,
    # PreparationDeferred forever, no articles. An old checkpoint is now re-verified
    # (100 ids per request, seconds) instead of re-uploaded; a blob GitHub really lost
    # (the 24 Nov case) is absent from the answer and is uploaded again as before.
    owner, name = REPO.split('/')
    wanted = sorted({sha for sha in shas if _OID.fullmatch(sha)})
    found = set()
    for offset in range(0, len(wanted), 100):
        check_deadline('blob existence check')
        chunk = wanted[offset:offset+100]
        fields = ' '.join(f'b{i}:object(oid:"{sha}"){{... on Blob{{oid}}}}' for i, sha in enumerate(chunk))
        try:
            answer = json.loads(cmd('gh', 'api', 'graphql', '-f',
                                    f'query={{repository(owner:"{owner}",name:"{name}"){{{fields}}}}}'))
            repository = answer['data']['repository']
            for i, sha in enumerate(chunk):
                entry = repository.get(f'b{i}')
                if isinstance(entry, dict) and entry.get('oid') == sha:
                    found.add(sha)
        except Exception:
            continue  # unknown means "upload it again", the safe path
    return found


def refresh_old_checkpoints(site, shas, reachable=frozenset()):
    """Re-trust old upload checkpoints whose blob GitHub confirms it still has."""
    folder = Path(site).parent/'uploaded-git-blobs'
    now = time.time()
    old = []
    for sha in set(shas) - set(reachable):
        checkpoint = folder/sha
        try:
            if now - checkpoint.stat().st_mtime >= CHECKPOINT_TRUST_SECONDS and bundle_io.read_text(checkpoint) == sha+'\n':
                old.append(sha)
        except OSError:
            continue
    confirmed = existing_blobs(old)
    for sha in confirmed:
        os.utime(folder/sha)
    return len(old), len(confirmed)


def git_blob_sha(data):
    return hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()


# 23 Dec 2026 real case (refresh 1c2c81d1a): the built site is ~930 MB, nearly all of it
# photos GitHub already has. A release read every file into memory twice (~1.9 GB held), the
# server pushed its other programs to disk, and the cron scheduler paused a running job because
# the gateway could not answer. A release now keeps blob ids and file paths; bytes are read
# one file at a time, only for what is really uploaded. Every upload still proves its blob id.
def blob_bytes(source):
    return source if isinstance(source, bytes) else Path(source).read_bytes()


# 4 Dec 2026 real case (article 4b3827ed): every new article changes the
# "Uusimmat"/"Samasta osastosta" lists on ~1,250 article pages, so one article
# release needs ~1,400 changed blobs. Uploaded one at a time (~55-60/min) that
# is more than one 24 min tick: 24 of 26 articles since 2 Dec needed a second
# tick, each adding ~40 min before the article went live, and a lost GitHub
# commit (rebuild) doubled it to 3 h. Blobs are content addressed and
# independent, so a few run in parallel (measured 4 Dec: 6 workers 465/min,
# 0 errors). Bounded worker count stays well inside GitHub's limits.
BLOB_UPLOAD_WORKERS = 4


# 23 Dec 2026 real case (site refresh 5e024b0d): a template change touched 1,577 files.
# One git/blobs POST per file tripped GitHub's secondary limit after ~250 requests, the
# pacer fell to 75/min as designed, and the upload needed 22+ min. The refresh held the
# publisher lock all that time and was killed before its commit. GitHub also accepts file
# text inside a git/trees request and stores each entry as an ordinary blob: 100 real
# pages (2.3 MB) in one request took 2.3 s, every blob id exact and confirmed stored.
# The scratch tree itself is never referenced by a commit.
BULK_UPLOAD_MIN_FILES = 20
BULK_UPLOAD_FILES = 100
BULK_UPLOAD_BYTES = 2 * 1024 * 1024


def bulk_upload_text(site, unique, force_for, reachable=frozenset()):
    """Upload changed text files many per request. Returns how many GitHub confirmed.

    Only an accelerator: a file is checkpointed solely when GitHub answers with its exact
    blob id. Anything else (binary, refused, odd answer) is left to the per-file path.
    """
    folder = Path(site).parent/'uploaded-git-blobs'
    waiting = []
    for sha, source in unique.items():
        if not force_for(sha):
            if sha in reachable:
                continue
            try:
                if time.time() - (folder/sha).stat().st_mtime < CHECKPOINT_TRUST_SECONDS:
                    continue
            except OSError:
                pass
        data = blob_bytes(source)
        try:
            data.decode('utf-8')
        except UnicodeDecodeError:
            continue
        waiting.append((sha, source, len(data)))
    if len(waiting) < BULK_UPLOAD_MIN_FILES:
        return 0
    batches, size = [[]], 0
    for item in waiting:
        if batches[-1] and (len(batches[-1]) >= BULK_UPLOAD_FILES or size + item[2] > BULK_UPLOAD_BYTES):
            batches.append([])
            size = 0
        batches[-1].append(item)
        size += item[2]
    stored = 0
    for batch in batches:
        body = {'tree': [{'path': sha, 'mode': '100644', 'type': 'blob',
                          'content': blob_bytes(source).decode('utf-8')}
                         for sha, source, _ in batch]}
        while True:
            check_deadline('blob upload')
            seen = _blob_pacer.pauses
            _blob_pacer.wait()
            try:
                answer = api('git/trees', body)
                confirmed = {entry['path'] for entry in answer['tree'] if entry['path'] == entry['sha']}
                break
            except PreparationDeferred:
                raise
            except Exception as error:
                if SECONDARY_LIMIT.search(str(error)) and _blob_pacer.limited(seen):
                    continue
                print(f'Bulk upload stopped after {stored} files, continuing file by file: {safe_error(error)}',
                      file=sys.stderr, flush=True)
                return stored
        for sha, _, _ in batch:
            if sha in confirmed:
                atomic_write(folder/sha, sha+'\n')
                stored += 1
    print(f'Bulk upload stored {stored} of {len(waiting)} text files in {len(batches)} requests',
          file=sys.stderr, flush=True)
    return stored


def upload_blobs_parallel(site, datas, force_for, reachable=frozenset(), workers=None):
    """Upload distinct blobs concurrently; returns {sha: source}. Deadline-aware.

    ``datas`` is file contents, or {blob id: contents or path} when the ids are known.
    """
    import concurrent.futures
    unique = {}
    if isinstance(datas, dict):
        unique.update(datas)
    else:
        for data in datas:
            unique.setdefault(git_blob_sha(data), data)

    def one(item):
        sha, source = item
        check_deadline('blob upload')
        force = sha not in bulk and force_for(sha)
        if sha in reachable and not force:
            return sha  # GitHub's main already has it: do not even read the file
        if upload_blob(site, blob_bytes(source), force=force, reachable=reachable) != sha:
            raise ValueError('Uploaded Git blob identity mismatch')
        return sha

    _blob_pacer.reset()
    started = time.time()
    bulk = set()
    if bulk_upload_text(site, unique, force_for, reachable):
        # A forced upload is satisfied by the copy GitHub confirmed a moment ago.
        for sha in unique:
            checkpoint = Path(site).parent/'uploaded-git-blobs'/sha
            if force_for(sha) and checkpoint.exists() and checkpoint.stat().st_mtime >= started - 1:
                bulk.add(sha)
    pool = concurrent.futures.ThreadPoolExecutor(max_workers=workers or BLOB_UPLOAD_WORKERS)
    try:
        for future in concurrent.futures.as_completed([pool.submit(one, item) for item in unique.items()]):
            future.result()  # first failure (incl. PreparationDeferred) propagates
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
    return unique


class UncommittedPreparationError(RuntimeError):
    """Only content-addressed objects were attempted; no commit/ref/dispatch."""


class PreparationDeferred(UncommittedPreparationError):
    """The tick's time budget ran out before the commit; resume next tick."""


# 28 Oct: a tick spent 19 min writing a story, then systemd's 30 min start
# timeout SIGTERMed it mid-upload (~750 changed blobs). A tick now carries a
# wall-clock deadline; preparation stops cleanly before it and the pending
# publication resumes from the blob checkpoints on the next tick.
TICK_BUDGET_SECONDS = 24 * 60
# 23 Dec: a manual site refresh had no budget at all. It held the publisher lock 25 min
# (three ticks 'busy') until an outer `timeout` killed it. It now stops cleanly well
# inside one tick interval; the next publisher tick or refresh call resumes it.
SITE_REFRESH_BUDGET_SECONDS = 10 * 60
_deadline = None


def set_deadline(monotonic_deadline):
    global _deadline
    if monotonic_deadline != _deadline:
        from . import responsive
        responsive.tick_budget(monotonic_deadline)
    _deadline = monotonic_deadline


def check_deadline(stage):
    if _deadline is not None and time.monotonic() >= _deadline:
        raise PreparationDeferred(f'Tick time budget reached during {stage}; resuming next tick')


TREE_RETRIES = 12
INVALID_BLOB = re.compile(r'tree\.sha ([0-9a-f]{40}) is not a valid blob')


def incremental_tree(entries, base=None, reupload=None):
    """Bound GitHub's nested-path work while retaining every preceding chunk."""
    # Full public trees contain hundreds of nested article/image paths. GitHub
    # can reject one large request with a 422 server processing timeout.
    # A base tree makes successive chunks an exact cumulative tree; it does not
    # update a branch. Preserve last-entry replacement semantics for workflows.
    entries = {entry['path']: entry for entry in entries}
    ordered = [entries[path] for path in sorted(entries)]
    history = []  # (request, sha) of every chunk this call created

    def replay():
        # A chained base GitHub keeps rejecting for minutes is a tree it
        # acknowledged but did not persist. Trees are content addressed, so
        # re-POSTing the same chunks recreates exactly the same objects.
        for previous, expected in history:
            if api('git/trees', previous)['sha'] != expected:
                raise ValueError('Replayed Git tree identity mismatch')

    for offset in range(0, len(ordered), 64):
        request = {'tree': ordered[offset:offset+64]}
        if base is not None:
            request['base_tree'] = base
        healed = set()
        lag_retries = 0
        rebuilt = False
        while True:
            try:
                base = api('git/trees', request)['sha']
                break
            except RuntimeError as error:
                # GitHub's object store can briefly not see a just-created
                # tree/blob (replica lag), and a local upload checkpoint can
                # outlive GitHub's copy of an uncommitted object. Re-upload a
                # rejected blob once (content addressed, idempotent), then wait
                # and retry the identical chunk a bounded number of times.
                text = str(error)
                match = INVALID_BLOB.search(text)
                if match and reupload is not None and match.group(1) not in healed:
                    healed.add(match.group(1))
                    reupload(match.group(1))
                    continue
                if ('base_tree is not a valid tree oid' in text and history
                        and not rebuilt and lag_retries >= 2):
                    rebuilt = True
                    try:
                        replay()
                    except RuntimeError:
                        pass  # transient; the chunk retry below handles it
                    continue
                # 28 Oct: GitHub rejected ~30% of valid chained requests in
                # bursts (422 base_tree/tree invalid, HTTP 500) for hours. Each
                # request is independent, so many short retries beat a few
                # long exponential ones; worst case stays well under the
                # service's 30 min start timeout per release.
                # 29 Oct: GitHub also answers a valid 64-entry chunk with
                # 422 "Sorry, your request timed out" when its backend is slow.
                # That is a server-side timeout, not a bad request: retry it.
                transient = (match or 'base_tree is not a valid tree oid' in text
                             or 'is not a valid tree' in text
                             or 'request timed out' in text
                             or re.search(r'HTTP 50[0234]', text))
                if transient and lag_retries < TREE_RETRIES:
                    lag_retries += 1
                    check_deadline('tree retry')
                    time.sleep(min(2 * 2 ** lag_retries, 20))
                    continue
                raise
        history.append((request, base))
    if base is None:
        raise ValueError('Refuse an empty release tree')
    return base


def reachable_blobs(tree):
    """Blob ids reachable from main's tree (safe to skip); empty if GitHub truncates."""
    # Only an optimisation: any unexpected answer means "nothing known reachable",
    # which falls back to the safe path (re-upload anything with an old checkpoint).
    try:
        listing=api('git/trees/'+tree+'?recursive=1')
        if not isinstance(listing,dict) or listing.get('truncated'):return frozenset()
        return frozenset(e['sha'] for e in listing.get('tree',()) if isinstance(e,dict) and e.get('type')=='blob')
    except Exception:
        return frozenset()


def prepare_commit_tree(site,receipt,distrust_checkpoints=False):
    parent=api('git/ref/heads/main')['object']['sha'];base=api('git/commits/'+parent)['tree']['sha']
    reachable=reachable_blobs(base)
    paths=cmd('git','ls-files').splitlines()
    public_ids={name:git_blob_sha((site/name).read_bytes()) for name in receipt['files']}
    source_ids={name:git_blob_sha((ROOT/name).read_bytes()) for name in paths}
    if not distrust_checkpoints:
        refresh_old_checkpoints(site,[*public_ids.values(),*source_ids.values()],reachable)
    sources={}  # blob id -> path, or bytes for the few generated entries
    sources.update((sha,site/name) for name,sha in public_ids.items())
    sources.update((sha,ROOT/name) for name,sha in source_ids.items())
    force_for=lambda sha:distrust_checkpoints and sha not in reachable
    # Upload every changed blob up front in parallel; the tree build below then
    # only looks the ids up (no second, serial upload pass).
    uploaded=upload_blobs_parallel(site,dict(sources),force_for,reachable)
    def blob(data):
        check_deadline('blob upload')
        sha=git_blob_sha(data)
        if sha not in uploaded:
            sha=upload_blob(site,data,force=force_for(sha),reachable=reachable)
        sources[sha]=data;return sha
    def reupload(sha):
        if sha not in sources:raise ValueError('GitHub rejected an unknown blob')
        if upload_blob(site,blob_bytes(sources[sha]),force=True)!=sha:raise ValueError('Uploaded Git blob identity mismatch')
    public_tree=incremental_tree([{'path':name,'mode':'100644','type':'blob','sha':public_ids[name]} for name in receipt['files']],reupload=reupload)
    entries=[{'path':name,'mode':'100644','type':'blob','sha':source_ids[name]} for name in paths]
    entries += [{'path':'public','mode':'040000','type':'tree','sha':public_tree},
        {'path':'release/release.json','mode':'100644','type':'blob','sha':blob(json.dumps(receipt,ensure_ascii=False,indent=2).encode())},
        {'path':'.github/workflows/deploy.yml','mode':'100644','type':'blob','sha':blob(bundle_io.read_bytes(ROOT/'ops/deploy.yml'))},
        {'path':'.github/workflows/source-validation.yml','mode':'100644','type':'blob','sha':blob(bundle_io.read_bytes(ROOT/'ops/source-validation.yml'))}]
    if (ROOT/'ops/preview.yml').is_file():
        entries.append({'path':'.github/workflows/preview.yml','mode':'100644','type':'blob',
                        'sha':blob(bundle_io.read_bytes(ROOT/'ops/preview.yml'))})
    tree=incremental_tree(entries,base,reupload=reupload)
    return parent,tree


def make_commit(site,receipt,distrust_checkpoints=False):
    transport = os.environ.get('UUTIS_DELIVERY_TRANSPORT', 'github-api')
    if transport == 'git-pack':
        from ops.delivery import prepare_pack_commit
        return prepare_pack_commit(site, receipt, ROOT, cmd('git', 'ls-files').splitlines(),
                                   repo_url='https://github.com/' + REPO + '.git',
                                   cache=Path(site).parent / 'delivery-git')
    if transport != 'github-api':
        raise ValueError('Unsupported publisher delivery transport: ' + transport)
    try:
        parent,tree=prepare_commit_tree(site,receipt,distrust_checkpoints)
    except PreparationDeferred:
        raise
    except Exception as error:
        raise UncommittedPreparationError(safe_error(error)) from error
    # Beyond this point an uncertain response must remain blocked. Never replay
    # a commit, ref update or workflow dispatch as a preparation retry.
    message = ('Refresh Uutistenlukija site from '+receipt['source_commit'][:12]
               if receipt.get('release_kind') == 'site_refresh'
               else 'Fresh MVP reviewed article '+receipt['job_id'][:12])
    body={'message':message, 'tree':tree,'parents':[parent],
          'author':{'name':'Uutistenlukija MVP','email':'news-mvp@localhost'}}
    for attempt in range(COMMIT_TREE_RETRIES+1):
        try:
            return api('git/commits',body)['sha']
        except RuntimeError as error:
            # 13 Nov: GitHub acknowledged our final tree, then answered the
            # commit with 422 "Tree SHA does not exist" (object-store lag, the
            # same class as the base_tree lag above). A 422 validation refusal
            # is a definite "no commit was created", not an uncertain outcome,
            # so it must not park the release in 'unknown' for good. Wait and
            # retry a bounded number of times; then hand it back as an
            # uncommitted preparation so the next tick re-POSTs the
            # content-addressed trees (recreating any GitHub lost) and retries.
            if not is_missing_commit_tree(str(error)):
                raise
            if attempt == COMMIT_TREE_RETRIES:
                raise UncommittedPreparationError(safe_error(error)) from error
            time.sleep(min(4 * 2 ** attempt, 20))


COMMIT_TREE_RETRIES = 4
# 24 Nov: GitHub answered POST git/commits with 404 'Not Found' when it had acknowledged
# but never stored a subtree (tests/ tree 2124574c): also a definite 'no commit created'.
_MISSING_TREE = re.compile(r'GitHub POST git/commits: HTTP (?:422 .*Tree SHA does not exist|404 )', re.S)


def is_missing_commit_tree(text):
    """GitHub's definite refusal to create a commit whose tree it cannot see."""
    return bool(_MISSING_TREE.search(text or ''))


RUN_LOOKUP_RECENT = 30


# 20 Dec 2026 real case: site refresh ef30e341c, commit b8271ccc, run 50691569578. GitHub
# accepted the dispatch but left the run 'queued' with no job for 37 minutes (no other run
# held the concurrency group, no GitHub status incident). The refresh process sat in an
# unbounded `gh run watch`, holding the publisher lock, so the 23:05 and 23:20 ticks were
# 'busy' and no article could publish. A cancel + rerun started the run in seconds.
# 29 Dec 2026 second real case: site refresh f6560231, run 52471241539. 'queued' with no job
# from 07:15:49 UTC; GitHub answered cancel and force-cancel with HTTP 409 "Cannot cancel a
# workflow run that has not been queued yet.", so the rescue raised every 35 s and the rerun
# never came. A fresh dispatch of the same commit started in seconds beside that ghost run.
# So: cancel + rerun when GitHub allows it, else a fresh run. Deploying one commit twice is
# idempotent, the newest run decides, and fresh runs are bounded by QUEUED_REDISPATCH_LIMIT.
# Of 500 deploys (4-29 Dec) no healthy one took over 164 s from dispatch to finish.
QUEUED_STALL_SECONDS = 4*60
QUEUED_REDISPATCH_LIMIT = 3
WATCH_TIMEOUT_SECONDS = 240


def _run_info(run_id):
    return json.loads(cmd('gh','api',f'repos/{REPO}/actions/runs/{run_id}'))


def _run_jobs_never_ran(run_id):
    jobs=json.loads(cmd('gh','api',f'repos/{REPO}/actions/runs/{run_id}/jobs')).get('jobs') or []
    return all(not job.get('runner_name') and not any(step.get('conclusion') or step.get('started_at')
                                                     for step in job.get('steps') or []) for job in jobs)


def _refused(*args):
    """Run one gh command; GitHub's own words when it refuses, else None."""
    try:
        cmd(*args)
    except subprocess.CalledProcessError as error:
        return (error.stderr or error.output or '').strip()[-200:] or f'exit {error.returncode}'
    return None


def rescue_queued_run(run, now=None, sleep=time.sleep, previous_error=None):
    """Get a deploy run that GitHub never started going again.

    None: nothing to do. 'cancelling': cancel accepted, rerun next tick. 'rerun': done.
    'redispatch': the caller must start a fresh run. 'wait': that fresh run was started
    and is not visible yet. Never raises for a GitHub refusal: an article whose rescue
    raised would be parked as 'unknown' and wait for the ghost run forever.
    """
    if not run or (run.get('status')!='queued' and run.get('conclusion')!='cancelled'):return None
    try:
        return _rescue_queued_run(run, now or datetime.now(timezone.utc), sleep, previous_error)
    except (subprocess.CalledProcessError, ValueError):
        return None  # GitHub could not be read; the next tick looks again.


def _rescue_queued_run(run, now, sleep, previous_error):
    run_id=run['databaseId']
    parse=lambda text:datetime.fromisoformat(text.replace('Z','+00:00'))
    marker=_DISPATCHED.match(previous_error or '')
    answered=bool(marker and marker.group(3)==str(run_id))
    if answered and (now-parse(marker.group(1))).total_seconds()<QUEUED_STALL_SECONDS:return 'wait'
    fresh=None if marker and int(marker.group(2))>=QUEUED_REDISPATCH_LIMIT else 'redispatch'
    info=_run_info(run_id)
    first=int(info.get('run_attempt') or 1)==1
    if info.get('status')=='queued':
        since=parse(info['created_at'] if first else info.get('run_started_at') or info['created_at'])
        if (now-since).total_seconds()<QUEUED_STALL_SECONDS:return None
        if not _run_jobs_never_ran(run_id):return None
        if answered or not first:return fresh
        refusal=_refused('gh','run','cancel',str(run_id),'--repo',REPO)
        for _ in range(1 if refusal else 12):
            if not refusal:sleep(5)
            info=_run_info(run_id)
            if info.get('status')=='completed':break
        if info.get('status')=='queued':
            print(f'Deploy run {run_id} never started at GitHub and cannot be cancelled'
                  f' ({refusal or "cancel had no effect"}); fresh run: {fresh or "limit reached"}',file=sys.stderr)
            return fresh
        if info.get('status')!='completed':return None if refusal else 'cancelling'
    if not first or info.get('status')!='completed' or info.get('conclusion')!='cancelled':return None
    if not _run_jobs_never_ran(run_id):return None
    refusal=_refused('gh','run','rerun',str(run_id),'--repo',REPO)
    return fresh if refusal else 'rerun'


def rescue_result(store, row, run, permit):
    """Act on a stalled deploy run for an article or a site refresh; None when it is healthy.

    `permit` holds the caller's own release checks; they run before anything is dispatched.
    """
    row.update(run_id=run['databaseId'],status='dispatched')
    rescued=rescue_queued_run(run,previous_error=row.get('error'))
    if not rescued:return None
    article='job_id' in row
    table,key=('publications','job_id') if article else ('site_refreshes','id')
    result={('job_id' if article else 'site_refresh_id'):row[key],'run_id':run['databaseId'],
            'remote_commit':row['remote_commit']}
    stuck='deploy run stuck queued at GitHub; '
    if rescued=='wait':return dict(result,status='awaiting_dispatch_visibility',reason=stuck+'fresh run started')
    if rescued!='redispatch':return dict(result,status='deploying',reason=stuck+rescued)
    marker=_DISPATCHED.match(row.get('error') or '')
    count=int(marker.group(2))+1 if marker else 1
    permit()
    cmd('gh','workflow','enable',WORKFLOW,'--repo',REPO)
    try:
        release_state.dispatch(store.db,row,dispatch_deploy,answered=run['databaseId'])
    except DispatchRefused as refused:
        refusals=refused_dispatch_count(row.get('error'))
        if refusals is None:raise
        with release_state.record(store.db,row):
            store.db.execute(f"UPDATE {table} SET status='prepared',error=? WHERE {key}=?",
                             (f'DispatchRefused {refusals}: '+safe_error(refused),row[key]))
        return dict(result,status='dispatch_retry',reason=safe_error(refused))
    with release_state.record(store.db,row):
        store.db.execute(f"UPDATE {table} SET status='dispatched',error=? WHERE {key}=?",
                         (dispatched_marker(count,run['databaseId']),row[key]))
    return dict(result,status='dispatched',reason=stuck+'fresh run dispatched')


def watch_run(run_id, timeout=WATCH_TIMEOUT_SECONDS):
    """Wait for a deploy run, but never longer than `timeout` (the caller re-checks)."""
    try:
        subprocess.run(['gh','run','watch',str(run_id),'--repo',REPO,'--exit-status'],cwd=ROOT,
                       capture_output=True,text=True,timeout=timeout)
    except subprocess.TimeoutExpired:
        pass


def matching_runs(commit):
    """Deploy runs for one commit, newest first.

    2 Dec 2026 real case: site refresh 0a5ad9730, commit b580120b. Two deploy runs
    (46925254579, 46929400524) ran and succeeded for that commit, yet GitHub's
    head_sha-filtered listing (`gh run list --commit`, the API's ?head_sha=) returned
    zero runs for it, while the unfiltered workflow listing showed both. The publisher
    took 'no run' as a lost dispatch and redeployed, and would have ended stuck in
    'dispatched' with the live site never reconciled. The filtered index is not
    trusted alone: recent runs are also listed unfiltered and matched on headSha here.
    """
    fields='databaseId,status,conclusion,headSha'
    filtered=json.loads(cmd('gh','run','list','--repo',REPO,'--workflow',WORKFLOW,'--commit',commit,
                            '--event','workflow_dispatch','--limit','10','--json',fields))
    # The event filter lagged the same way (runs from 16:24 UTC on were missing from
    # ?event=workflow_dispatch an hour later), so the fallback uses no server-side filter.
    recent=json.loads(cmd('gh','run','list','--repo',REPO,'--workflow',WORKFLOW,
                          '--limit',str(RUN_LOOKUP_RECENT),'--json',fields+',event'))
    merged={r['databaseId']:{k:r[k] for k in r if k!='event'} for r in recent
            if r.get('headSha')==commit and r.get('event')=='workflow_dispatch'}
    merged.update({r['databaseId']:r for r in filtered if r.get('headSha')==commit})
    return sorted(merged.values(),key=lambda r:r['databaseId'],reverse=True)


def _site_refresh_anchor(store):
    skip = ("AND NOT EXISTS (SELECT 1 FROM source_corrections c WHERE c.job_id=p.job_id "
            "AND c.status='deployed') " if source_amendment.exists(store) else "")
    row = store.db.execute(
        "SELECT p.* FROM publications p JOIN jobs j ON j.id=p.job_id "
        "WHERE p.status='deployed' " + skip + "ORDER BY j.created_at DESC,j.id DESC LIMIT 1"
    ).fetchone()
    if row is None:
        raise ValueError('Site refresh requires an already-deployed article')
    publication = dict(row)
    job = store.get(publication['job_id'])
    if job is None or not job.get('draft') or not job.get('review'):
        raise ValueError('Site refresh anchor job is missing its reviewed draft')
    packet, draft = json.loads(job['packet']), json.loads(job['draft'])
    binding = media(packet, draft, policy_gate=False)
    if 'publication_variant' in draft:
        binding = text_only.reviewed_binding(binding, packet, draft, json.loads(job['review']))
        text_only.check_state(store, job, packet, draft, deployed=True)
    if (publication['packet_sha'] != digest(packet) or
            publication['draft_sha'] != digest(draft) or
            publication['image_sha'] != binding['image_sha256'] or
            not validate_review(json.loads(job['review']), draft)['approved']):
        raise ValueError('Site refresh anchor differs from its deployed publication')
    return job, publication, binding


def _read_live(url):
    request = urllib.request.Request(url, headers={'User-Agent':'Mozilla/5.0'})
    with urllib.request.urlopen(request, timeout=25) as response:
        status = getattr(response, 'status', None)
        if status is None and hasattr(response, 'getcode'):
            status = response.getcode()
        if status != 200:
            raise ValueError('Live readback did not return HTTP 200')
        return response.read()


# Cloudflare serves a mix of old and new files for up to a minute after a deploy. All 18 mismatches
# of 14-29 Dec 2026 were gone 28-65 s later; one of them had already undone a good release.
SETTLE_SECONDS, SETTLE_PAUSE = 120, 10
_SETTLING = re.compile('Live .* differs? from ')


def _settled(verify):
    """Read the live site back; look again while the edge servers are still changing over."""
    deadline = time.monotonic() + SETTLE_SECONDS
    while True:
        try:
            return verify()
        except ValueError as error:
            if not _SETTLING.match(str(error)) or time.monotonic() + SETTLE_PAUSE > deadline:
                raise
            time.sleep(SETTLE_PAUSE)


def _read_article(job, binding, read):
    """New articles have one address. Only frozen history may use old readback."""
    path = '/' + article_path(job)
    url = 'https://uutistenlukija.fi' + path
    try:
        return url, read(url)
    except urllib.error.HTTPError as error:
        source = '/uutiset/' + job['id'] + '/'
        if (error.code != 404 or text_only.REVIEW_SHA in binding or
                slugs.load_frozen_aliases().get(source) != path):
            raise
        legacy = 'https://uutistenlukija.fi' + source
        return legacy, read(legacy)


def _superseded_preparation(row, refresh_id):
    """An interrupted refresh that never recorded a remote commit has no external effect."""
    return (row['id'] != refresh_id and row['status'] == 'preparing' and
            not row['remote_commit'] and not row['run_id'])


def site_refresh_ref_failure(store, row, error, created_now):
    """Bounded handling of a failed fast-forward of main to a site refresh commit.

    24 Nov 2026 real case: refresh a52460bf's commit 239f18f0 referenced
    subtrees GitHub had acknowledged but never stored; every PATCH of main
    answered HTTP 500 and the refresh re-sent the identical PATCH every tick for
    hours while blocking all article publishing. Same policy as articles: a
    transient refusal gets a counted retry; after two retries (or when GitHub
    definitely lost objects) a commit main never pointed at is dropped and the
    content-addressed trees are re-uploaded into a new commit (bounded rebuilds).
    Exhausted -> 'unknown', which the problem monitor flags. Returns None to re-raise.
    """
    previous = _REF_RETRY.match(row.get('error') or '')
    rebuilds = orphan_rebuild_count(row.get('error'))
    unstored = commit_not_stored(error)  # already asked again for about a minute
    if rebuilds is not None and (unstored or (not created_now and
            ((previous and int(previous.group(1)) >= 2) or
             commit_objects_missing(row['remote_commit'])))):
        try:
            moved = api('git/ref/heads/main')['object']['sha'] == row['remote_commit']
        except Exception:
            moved = None
        if moved is False:
            with release_state.record(store.db, row):
                store.db.execute(
                    "UPDATE site_refreshes SET remote_commit=NULL,status='preparing',error=? "
                    "WHERE id=? AND remote_commit=?",
                    (f'OrphanCommit {rebuilds}: GitHub cannot fast-forward to '
                     f'{row["remote_commit"][:12]} (lost objects); rebuilding',
                     row['id'], row['remote_commit']))
            return {'status':'preparation_continues','site_refresh_id':row['id'],
                    'rebuild_now':unstored,
                    'reason':'Commit objects missing on GitHub; rebuilding commit'}
    count = ref_update_retry_count(row.get('error'), error)
    if count is None:
        with release_state.record(store.db, row):
            store.db.execute("UPDATE site_refreshes SET status='unknown',error=? WHERE id=?",
                             (safe_error(error), row['id']))
        return None
    orphan = _ORPHAN.search(row.get('error') or '')
    carried = f'OrphanCommit {orphan.group(1)}: ' if orphan else ''
    with release_state.record(store.db, row):
        store.db.execute("UPDATE site_refreshes SET status='prepared',error=? WHERE id=?",
                         (f'RefUpdateRetry {count}: '+carried+safe_error(error), row['id']))
    return {'status':'ref_update_retry','site_refresh_id':row['id'],
            'remote_commit':row['remote_commit'],'reason':safe_error(error)}


def _refresh_bundle(store, job, publication, state, source_commit, refresh_id, request=None):
    """Validate both initial and resumed preparations before any remote write."""
    site, receipt = public_bundle(store, job, state, site_refresh=True)
    if request:
        receipt['refresh_request'] = request
        from .release_contract import deployment_media
        deployment_media(receipt)  # The hosted check refuses what this refuses; fail before uploading.
        atomic_write(site.parent/'release.json',json.dumps(receipt,ensure_ascii=False,indent=2)+'\n')
    if (receipt['source_commit'] != source_commit or
            receipt['packet_sha256'] != publication['packet_sha'] or
            receipt['draft_sha256'] != publication['draft_sha'] or
            receipt['image_sha256'] != publication['image_sha']):
        raise ValueError('Site refresh receipt differs from its deployed anchor')
    files = junavahti_release.receipt_files(receipt['files'])
    product = junavahti_release.product_digest(files)
    from . import current_facts
    facts = current_facts.manifest_digest(receipt['files'])
    if refresh_id != junavahti_release.refresh_id(source_commit, job['id'], product, facts, request):
        raise ValueError('Junavahti changed during site refresh preparation')
    return site, receipt


@rebuild_unstored_commit
def site_refresh(config, config_path):
    """Ship the committed renderer/assets with a deployed article as immutable anchor."""
    state = config['state_dir']
    guard(config_path)
    site = receipt = None
    with database(state) as store:
        source_amendment.require_idle(store)
        ensure_table(store)
        ensure_site_refresh_table(store)
        unresolved = store.db.execute(
            "SELECT job_id,status FROM publications WHERE status NOT IN ('deployed','failed') "
            "ORDER BY rowid"
        ).fetchall()
        if unresolved:
            raise ValueError('Unresolved publications must be reconciled before site refresh')
        active = unresolved_site_refreshes(store)
        if len(active) > 1:
            raise ValueError('Multiple unresolved site refreshes require operator reconciliation')
        request = os.environ.get('UUTIS_REFRESH_REQUEST') or None
        if request and not re.fullmatch('[0-9a-f]{64}', request):
            raise ValueError('Invalid refresh request identity')
        if active:
            saved_request = store.db.execute('SELECT request FROM site_refresh_requests WHERE refresh_id=?',
                                             (active[0]['id'],)).fetchone()
            request = saved_request[0] if saved_request else None

        job, publication, binding = _site_refresh_anchor(store)
        if not active or not active[0]['remote_commit']:
            from .frontpage import refresh_if_enabled as refresh_frontpage
            refresh_frontpage(config)
        source_commit = cmd('git','rev-parse','HEAD')
        # A recorded remote commit is immutable. Its deployment artifact, not
        # today's on-disk train snapshot, will be checked against the row.
        if active and active[0]['remote_commit']:
            refresh_id = active[0]['id']
        else:
            from . import current_facts
            refresh_id = junavahti_release.refresh_id(
                source_commit, job['id'], junavahti_release.snapshot_digest(state), current_facts.snapshot_digest(state), request)
        if active and _superseded_preparation(dict(active[0]), refresh_id):
            # 3 Nov: refresh d433e567 was left in 'preparing' (no remote commit) when its
            # run was interrupted; the next guide commit moved HEAD and every refresh and
            # publisher tick then failed with 'earlier site refresh must be reconciled
            # first'. Nothing external happened for a row without a remote commit (the
            # ref update and dispatch only follow a recorded commit), so a newer source
            # supersedes it and the new refresh ships both changes.
            with release_state.record(store.db, dict(active[0])):
                store.db.execute(
                    "UPDATE site_refreshes SET status='failed',error='SupersededBeforeRemoteCommit' WHERE id=?",
                    (active[0]['id'],))
            active = []
        if active:
            row = dict(active[0])
            # A newer commit after dispatch must not strand the earlier refresh: once it
            # has a remote commit its outcome no longer depends on HEAD, so reconcile it.
            if row['id'] != refresh_id or row['anchor_job_id'] != job['id']:
                raise ValueError('An earlier site refresh must be reconciled first')
        else:
            previous = store.db.execute('SELECT * FROM site_refreshes WHERE id=?',
                                        (refresh_id,)).fetchone()
            if previous is not None:
                row = dict(previous)
                status = 'idle' if row['status'] == 'deployed' else row['status']
                if row['status'] == 'deployed':
                    submit_changed_guides(store, site_refresh_guide_hashes(store, row['id']))
                return {'status':status,'site_refresh_id':row['id'],
                        'anchor_job_id':row['anchor_job_id'],
                        'remote_commit':row['remote_commit'],'run_id':row['run_id']}
            site, receipt = _refresh_bundle(store, job, publication, state, source_commit, refresh_id, request)
            with release_state.record(store.db, {'id': refresh_id}):
                store.db.execute(
                    "INSERT INTO site_refreshes VALUES(?,?,?,NULL,NULL,'preparing',NULL,?,?)",
                    (refresh_id,source_commit,job['id'],datetime.now(timezone.utc).isoformat(),
                     receipt['style_sha256']))
                store.db.executemany(
                    'INSERT INTO site_refresh_guide_hashes(refresh_id,url,content_hash) VALUES(?,?,?)',
                    [(refresh_id,url,content_hash)
                     for url,content_hash in guide_content_hashes(site).items()])
                if request:
                    store.db.execute('INSERT INTO site_refresh_requests VALUES(?,?)', (refresh_id, request))
            row = dict(store.db.execute('SELECT * FROM site_refreshes WHERE id=?',
                                        (refresh_id,)).fetchone())

        if row['status'] == 'deployed':
            submit_changed_guides(store, site_refresh_guide_hashes(store, row['id']))
            return {'status':'idle','site_refresh_id':row['id'],
                    'anchor_job_id':row['anchor_job_id'],'remote_commit':row['remote_commit'],
                    'run_id':row['run_id']}
        if row['status'] == 'failed':
            return {'status':'failed','site_refresh_id':row['id'],
                    'anchor_job_id':row['anchor_job_id'],'error':row['error']}
        if row['status'] == 'unknown' and not row['remote_commit']:
            return {'status':'site_refresh_blocked','site_refresh_id':row['id'],
                    'reason':'Unknown remote commit outcome'}
        if row['status'] not in ('preparing','prepared','dispatching','dispatched','unknown'):
            return {'status':'site_refresh_blocked','site_refresh_id':row['id'],
                    'reason':'Unknown site refresh state'}

        external_started = False
        created_now = False
        try:
            if not row['remote_commit']:
                if source_commit != row['source_commit']:
                    raise ValueError('Site refresh source changed during preparation')
                if receipt is None:
                    site, receipt = _refresh_bundle(store, job, publication, state, source_commit, refresh_id, request)
                if receipt['style_sha256'] != row['style_sha256']:
                    raise ValueError('Site refresh stylesheet changed during preparation')
                guard(config_path)
                external_started = True
                created_now = True
                remote_commit = make_commit(site, receipt, distrust_checkpoints=bool(
                    _ORPHAN.search(row.get('error') or '')))
                with release_state.record(store.db, row):
                    store.db.execute(
                        "UPDATE site_refreshes SET remote_commit=?,status='prepared',error=NULL WHERE id=?",
                        (remote_commit,row['id']))
                row['remote_commit'], row['status'] = remote_commit, 'prepared'

            guard(config_path)
            current = api('git/ref/heads/main')['object']['sha']
            if current != row['remote_commit']:
                if row['status'] in ('dispatching', 'dispatched', 'unknown'):
                    return {'status':'site_refresh_blocked','site_refresh_id':row['id'],
                            'reason':'Remote ref update outcome is unresolved',
                            'remote_commit':row['remote_commit']}
                external_started = True
                try:
                    fast_forward_main(row['remote_commit'])
                except Exception as error:
                    handled = site_refresh_ref_failure(store, row, error, created_now)
                    if handled is not None:
                        return handled
                    raise

            all_runs = release_state.settle(store.db, row, matching_runs(row['remote_commit']), DISPATCH_REFUSAL_LIMIT)
            runs, startup, failed_id = startup_failure_redispatch(all_runs, row.get('error'), row['status'])
            if startup == 'exhausted':
                with release_state.record(store.db, row):
                    store.db.execute(
                        "UPDATE site_refreshes SET status='failed',error='ConfirmedCompletedRunFailure' WHERE id=?",
                        (row['id'],))
                raise ValueError('Site refresh deployment failed; no automatic redispatch')
            if startup == 'redispatch':
                with release_state.record(store.db, row):
                    store.db.execute("UPDATE site_refreshes SET status='prepared',run_id=?,error=? WHERE id=?",
                                     (failed_id, f'StartupFailure: run {failed_id} never started; redispatching', row['id']))
                row['status'] = 'prepared'
                row['run_id'] = failed_id
                row['error'] = f'StartupFailure: run {failed_id} never started; redispatching'
            # A lost-dispatch or deploy-step redispatch legitimately leaves several runs for
            # one commit (2 Dec 2026: 0a5ad9730 had two successful runs). Deploying the same
            # commit is idempotent, so the newest run decides, as on the article path.
            runs = runs[:1]
            if not runs:
                lost = 0
                if row['status'] in ('dispatching','dispatched','unknown'):
                    lost = lost_dispatch(row.get('error'), row['status'])
                    if lost is None:
                        return {'status':'awaiting_dispatch_visibility','site_refresh_id':row['id'],
                                'remote_commit':row['remote_commit']}
                else:
                    previous = _DISPATCHED.match(row.get('error') or '')
                    lost = int(previous.group(2)) if previous else 0
                guard(config_path)
                cmd('gh','workflow','enable',WORKFLOW,'--repo',REPO)
                external_started = True
                try:
                    release_state.dispatch(store.db, row, dispatch_deploy, answered=failed_id, lost_retry=lost)
                except DispatchRefused as refused:
                    count = refused_dispatch_count(row.get('error'))
                    if count is None:
                        raise
                    with release_state.record(store.db, row):
                        store.db.execute("UPDATE site_refreshes SET status='prepared',error=? WHERE id=?",
                                         (f'DispatchRefused {count}: '+safe_error(refused),row['id']))
                    return {'status':'dispatch_retry','site_refresh_id':row['id'],
                            'remote_commit':row['remote_commit'],'reason':safe_error(refused)}
                with release_state.record(store.db, row):
                    store.db.execute("UPDATE site_refreshes SET status='dispatched',error=? WHERE id=?",
                                     (dispatched_marker(lost, failed_id),row['id']))
                return {'status':'dispatched','site_refresh_id':row['id'],
                        'anchor_job_id':job['id'],'remote_commit':row['remote_commit']}

            run = runs[0]
            if run.get('headSha') not in (None, row['remote_commit']):
                raise ValueError('Site refresh deploy run commit mismatch')
            if row['run_id'] != run['databaseId'] or row['status'] != 'dispatched':
                with release_state.record(store.db, row):
                    store.db.execute("UPDATE site_refreshes SET run_id=?,status='dispatched' WHERE id=?",
                                     (run['databaseId'],row['id']))
            rescued = rescue_result(store, row, run, lambda: guard(config_path))
            if rescued:
                return rescued
            if run['status'] != 'completed':
                watch_run(run['databaseId'])
                visible = [candidate for candidate in matching_runs(row['remote_commit'])
                           if candidate['databaseId'] == run['databaseId']]
                if visible:
                    run = visible[0]
                if run['status'] != 'completed':
                    return {'status':'deploying','site_refresh_id':row['id'],
                            'run_id':run['databaseId'],'remote_commit':row['remote_commit']}
            if run['conclusion'] != 'success':
                with release_state.record(store.db, row):
                    store.db.execute(
                        "UPDATE site_refreshes SET status='failed',error='ConfirmedCompletedRunFailure' WHERE id=?",
                        (row['id'],))
                raise ValueError('Site refresh deployment failed; no automatic redispatch')

            receipt_dir = Path(state)/'site-refresh-deployments'/str(run['databaseId'])
            receipt_dir.mkdir(parents=True,exist_ok=True)
            artifact = receipt_dir/'live-deployment.json'
            if not artifact.exists():
                cmd('gh','run','download',str(run['databaseId']),'--repo',REPO,
                    '--name','live-deployment','--dir',str(receipt_dir))
            live = json.loads(bundle_io.read_text(artifact))
            expected = {'release_kind':'site_refresh','remote_commit':row['remote_commit'],
                        'source_commit':row['source_commit'],'anchor_job_id':row['anchor_job_id'],
                        'job_id':row['anchor_job_id'],'packet_sha256':publication['packet_sha'],
                        'draft_sha256':publication['draft_sha'],'image_sha256':publication['image_sha'],
                        'style_sha256':row['style_sha256']}
            if any(live.get(key) != value for key,value in expected.items()):
                raise ValueError('Site refresh deployment artifact binding mismatch')
            source_amendment.check_history(store, state, live)
            check_deployment_amendment(live,binding)
            text_only.check_deployment(live, binding, job['id'])
            if text_only.REVIEW_SHA in binding:
                url = 'https://uutistenlukija.fi/' + article_path(job)
                from . import current_facts
                facts = _settled(lambda: current_facts.verify_live(live, _read_live))
                html = _read_live(url).decode()
                projected = current_facts.article_packet(json.loads(job['packet']), html, facts)
                check_article(html, json.loads(job['packet']), json.loads(job['draft']), canonical=url,
                              status_projection=projected.get('article_status') if projected != json.loads(job['packet']) else None)
            def read_site():
                home = _read_live('https://uutistenlukija.fi/')
                style = _read_live('https://uutistenlukija.fi/mvp-assets/style.css')
                if hashlib.sha256(style).hexdigest() != row['style_sha256']:
                    raise ValueError('Live stylesheet differs from site refresh bundle')
                junavahti_release.verify_live(live, _read_live, row)
                return home, style
            home, style = _settled(read_site)
            live.update(live_home_sha256=hashlib.sha256(home).hexdigest(),
                        live_style_sha256=hashlib.sha256(style).hexdigest())
            atomic_write(receipt_dir/'live-readback.json',json.dumps(live,indent=2)+'\n')
            with release_state.record(store.db, row):
                store.db.execute("UPDATE site_refreshes SET status='deployed',error=NULL WHERE id=?",
                                 (row['id'],))
                junavahti_release.confirm(state, live)
            submit_changed_guides(
                store, site_refresh_guide_hashes(store, row['id']), result_callback=lambda result:
                atomic_write(receipt_dir/'guide-indexnow-notification.json',
                             json.dumps(result,indent=2)+'\n'))
            return {'status':'deployed','site_refresh_id':row['id'],'anchor_job_id':job['id'],
                    'run_id':run['databaseId'],'remote_commit':row['remote_commit'],
                    'deployment_id':live['deployment_id']}
        except Exception as error:
            saved = store.db.execute('SELECT status,remote_commit FROM site_refreshes WHERE id=?',
                                     (row['id'],)).fetchone()
            if saved['status'] in ('failed','prepared','dispatching','dispatched'):
                outcome = saved['status']
            else:
                outcome = 'unknown' if external_started or saved['remote_commit'] else 'failed'
            if isinstance(error,UncommittedPreparationError) and not saved['remote_commit']:
                outcome = 'preparing'
            with release_state.record(store.db, row):
                store.db.execute('UPDATE site_refreshes SET status=?,error=? WHERE id=?',
                                 (outcome,safe_error(error),row['id']))
            if isinstance(error,DispatchUnconfirmed):
                return {'status':'awaiting_dispatch_visibility','site_refresh_id':row['id'],
                        'remote_commit':row['remote_commit'],'reason':safe_error(error)}
            raise


def check_deployment_amendment(live, binding):
    """Hosted evidence must carry exactly the amendment binding, or neither does."""
    if (('amendment' in live) != ('amendment' in binding) or
            live.get('amendment') != binding.get('amendment')):
        raise ValueError('Deployment amendment binding mismatch')


def _require_text_only_config(config_path, state, packet=None):
    from .controller import load_config
    config = load_config(config_path)
    if (not config['enabled'] or not text_only.enabled(config, packet) or config['backend'] != 'hermes'
            or config['state_dir'] != Path(state).resolve()):
        raise ValueError('Text-only publication is disabled for this state')


def _release_committed(store, job_id):
    row = store.db.execute('SELECT remote_commit FROM publications WHERE job_id=?', (job_id,)).fetchone()
    return row is not None and bool(row['remote_commit'])


def _archive_correction(store, job_id):
    from .backfill import active
    return active(store, job_id) is not None


def _retire_outdated_policy(store, job, error):
    """A never-released story bound to a replaced policy can never pass: retire it once.

    source_write_guard.py keeps a policy change waiting while such stories exist, so this
    is the backstop that turns an endless crash into one recorded failure.
    """
    reason = 'Source policy changed before publication: ' + str(error)
    if store.db.execute('SELECT 1 FROM publications WHERE job_id=?', (job['id'],)).fetchone():
        with release_state.record(store.db, {'job_id': job['id']}):
            store.db.execute("UPDATE publications SET status='failed',error=? WHERE job_id=? "
                             "AND remote_commit IS NULL", (reason, job['id']))
    with store.db:
        store.db.execute("UPDATE jobs SET status='failed',error=? WHERE id=?", (reason, job['id']))
    return {'status': 'policy_changed_before_publication', 'job_id': job['id']}


@rebuild_unstored_commit
def publish(store,job,state,config_path):
    ensure_table(store);guard(config_path)
    source_amendment.require_idle(store)
    if unresolved_site_refreshes(store):
        return {'status':'publication_blocked',
                'reason':'An unresolved site refresh requires operator reconciliation'}
    packet,draft=json.loads(job['packet']),json.loads(job['draft'])
    from .site import display_image
    from .release_contract import PolicyChanged
    # Today's source policy decides what may be released, not what already was. On 23 Dec
    # 2026 a new source was approved ten minutes after a chart correction batch had been
    # deployed; this check then refused the finished release on every tick and blocked all
    # new articles. A recorded remote commit was built under the policy of its day, and an
    # archive correction re-ships an already released article: neither is gated again.
    policy_gate = not (_release_committed(store, job['id']) or _archive_correction(store, job['id']))
    try:
        if 'publication_variant' in draft:
            binding = text_only.reviewed_binding(media(packet, draft, policy_gate=policy_gate), packet, draft, json.loads(job['review']))
            existing = text_only.check_state(store, job, packet, draft)
            # Disabling new text-only work must not strand an already dispatched release.
            if existing is None or existing['status'] in ('preparing', 'prepared') or not existing['remote_commit']:
                _require_text_only_config(config_path, state, packet)
            text_only.original_packet(packet, state)
        else:
            if not display_image(draft.get('image')):
                return {'status': 'image_pending', 'job_id': job['id'], 'retryable': True}
            binding=media(packet,draft,policy_gate=policy_gate)
    except PolicyChanged as error:
        return _retire_outdated_policy(store, job, error)
    if not validate_review(json.loads(job['review']),draft)['approved']:raise ValueError('Unapproved publication')
    from .release_contract import AMENDMENT_RELEASE
    if packet.get('schema') == AMENDMENT_RELEASE:
        predecessor = store.db.execute('SELECT * FROM publications WHERE job_id=?', (job['id'],)).fetchone()
        if predecessor is not None and (
                predecessor['packet_sha'] != digest(packet) or
                predecessor['draft_sha'] != digest(draft) or
                predecessor['image_sha'] != binding['image_sha256']):
            raise ValueError('Publication packet changed')
        # The job-keyed row cannot own an append-only amendment version. Refuse
        # both admission and reconciliation before insert, dispatch or idle/deployed.
        raise ValueError('Amendment publication version ownership is not installed')
    if store.db.execute('SELECT 1 FROM publications WHERE job_id=?',(job['id'],)).fetchone() is None:
        try:
            validate_packet(packet,datetime.now(timezone.utc),48)
        except ValueError as error:
            # 8 Nov 12:20: a source aged past 48 h during the tick and this raise killed
            # the whole publisher run. An unpublished story that aged out is retired, not
            # retried (it can never become fresh again) and the tick ends cleanly.
            if 'stale' not in str(error):raise
            with store.db:
                store.db.execute("UPDATE jobs SET status='failed',error=? WHERE id=?",
                                 ('Source aged out before publication: '+str(error),job['id']))
            return {'status':'stale_at_publish','job_id':job['id']}
    if packet.get('publication_basis') is not None and text_only.REVIEW_SHA not in binding:
        from .backfill import active
        verify_intake(packet,state,archive_image_only=active(store,job['id']) is not None)
    from .store import Store
    address_store = store if isinstance(store, Store) else Store(store.db, state)
    with store.db:
        address_store.record_address(job)
        store.db.execute('INSERT OR IGNORE INTO publications(job_id,packet_sha,draft_sha,image_sha,source_commit,status) VALUES(?,?,?,?,?,?)',
            (job['id'],digest(packet),digest(draft),binding['image_sha256'],cmd('git','rev-parse','HEAD'),'preparing'))
    job = address_store.bind_address(job)
    row=dict(store.db.execute('SELECT * FROM publications WHERE job_id=?',(job['id'],)).fetchone())
    if row['packet_sha']!=digest(packet) or row['draft_sha']!=digest(draft) or row['image_sha']!=binding['image_sha256']:raise ValueError('Publication packet changed')
    if row['status']=='deployed':return {'status':'idle','job_id':job['id'],'remote_commit':row['remote_commit']}
    if row['status']=='failed':return {'status':'failed','job_id':job['id']}
    if row['attempts']>=3 and not row['remote_commit']:return {'status':'publication_blocked','job_id':job['id'],'reason':'Unresolved preparation attempts'}
    if row['status'] not in ('preparing','prepared','dispatching','dispatched','unknown'):
        return {'status':'publication_blocked','job_id':job['id'],'reason':'Unknown publication state'}
    if row['status']=='unknown' and not row['remote_commit']:
        return {'status':'publication_blocked','job_id':job['id'],'reason':'Unknown remote commit outcome'}
    def guard_text_dispatch():
        if text_only.REVIEW_SHA in binding:
            _require_text_only_config(config_path, state, packet)
            text_only.check_state(store, job, packet, draft, remote_commit=row['remote_commit'])
            text_only.original_packet(packet, state)

    external_started=False
    try:
        if not row['remote_commit']:
            check_deadline('bundle preparation')
            with release_state.record(store.db, row):store.db.execute('UPDATE publications SET attempts=attempts+1 WHERE job_id=?',(job['id'],))
            site,receipt=public_bundle(store,job,state);guard(config_path)
            guard_text_dispatch()
            external_started=True
            # A rebuild after a commit GitHub could not fast-forward to re-uploads
            # every blob not reachable from main instead of trusting checkpoints.
            row['remote_commit']=make_commit(site,receipt,distrust_checkpoints=bool(_ORPHAN.search(row.get('error') or '')))
            with release_state.record(store.db, row):store.db.execute('UPDATE publications SET remote_commit=?,status=? WHERE job_id=?',(row['remote_commit'],'prepared',job['id']))
            row['status']='prepared'
        guard(config_path)
        if row['status'] in ('preparing','prepared'):
            guard_text_dispatch()
            try:
                current=api('git/ref/heads/main')['object']['sha']
                if current!=row['remote_commit']:
                    fast_forward_main(row['remote_commit'])
            except Exception as error:
                # 24 Nov 2026 real case: article f8bf45e1's commit ac6bf17b was
                # created, then GitHub answered the fast-forward PATCH of main
                # with HTTP 500. The generic handler parked the row in
                # 'unknown', which skips the ref step for good, so no deploy
                # ever started. A non-forced fast-forward to one fixed commit
                # is safe to repeat: next tick re-reads main first and GitHub
                # refuses (422) anything that is not a fast-forward. Bounded.
                # Bottom of the 24 Nov why-chain: GitHub had stored commit
                # ac6bf17b but its root tree 7fee2750 answered 404 on every
                # read, so every PATCH of main to it failed with an empty
                # HTTP 500. Retrying the PATCH can never succeed. main never
                # pointed at that commit and no deploy ran, so it is dropped
                # and the next tick rebuilds the content-addressed trees (blob
                # checkpoints and re-uploads cover lost blobs) and a new commit.
                # A ref update that keeps failing after two retries means the
                # commit references objects GitHub lost: rebuild it as well.
                # 24 Nov 06:32: a commit created seconds earlier in this same
                # tick was judged lost (GitHub not yet serving its tree) and
                # dropped. A fresh commit is only dropped on the git storage's own
                # answer, repeated for about a minute (commit_not_stored).
                previous=_REF_RETRY.match(row.get('error') or '')
                rebuilds=orphan_rebuild_count(row.get('error'))
                unstored=commit_not_stored(error)
                if rebuilds is not None and (unstored or (not external_started and ((previous and int(previous.group(1))>=2)
                                             or commit_objects_missing(row['remote_commit'])))):
                    # A commit GitHub lost is not a failed attempt of the article: the three
                    # attempts stopped f8bf45e1 for good on 24 Nov. Rebuilds have their own limit.
                    with release_state.record(store.db, row):store.db.execute(
                        "UPDATE publications SET remote_commit=NULL,status='preparing',attempts=max(attempts-1,0),error=? WHERE job_id=? AND remote_commit=?",
                        (f'OrphanCommit {rebuilds}: GitHub cannot fast-forward to {row["remote_commit"][:12]} (lost objects); rebuilding',job['id'],row['remote_commit']))
                    return {'status':'preparation_continues','job_id':job['id'],'rebuild_now':unstored,
                            'reason':'Commit tree missing on GitHub; rebuilding commit'}
                count=ref_update_retry_count(row.get('error'),error)
                if count is None:raise
                # Carry the rebuild count forward so rebuilds stay bounded.
                orphan=_ORPHAN.search(row.get('error') or '')
                carried=f'OrphanCommit {orphan.group(1)}: ' if orphan else ''
                with release_state.record(store.db, row):store.db.execute("UPDATE publications SET status='prepared',error=? WHERE job_id=?",
                                               (f'RefUpdateRetry {count}: '+carried+safe_error(error),job['id']))
                return {'status':'ref_update_retry','job_id':job['id'],'remote_commit':row['remote_commit'],'reason':safe_error(error)}
        all_runs = release_state.settle(store.db, row, matching_runs(row['remote_commit']), DISPATCH_REFUSAL_LIMIT)
        runs,startup,failed_id=startup_failure_redispatch(all_runs,row.get('error'),row['status'])
        if startup=='exhausted':
            with release_state.record(store.db, row):store.db.execute("UPDATE publications SET status='failed',error='ConfirmedCompletedRunFailure' WHERE job_id=?",(job['id'],))
            raise ValueError('Public deployment failed; no automatic redispatch')
        if startup=='redispatch':
            with release_state.record(store.db, row):store.db.execute("UPDATE publications SET status='prepared',run_id=?,error=? WHERE job_id=?",
                                           (failed_id,f'StartupFailure: run {failed_id} never started; redispatching',job['id']))
            row['status']='prepared';row['run_id']=failed_id;row['error']=f'StartupFailure: run {failed_id} never started; redispatching'
        if not runs:
            lost=0
            if row['status'] in ('dispatching','dispatched','unknown'):
                lost=lost_dispatch(row.get('error'),row['status'])
                if lost is None:
                    return {'status':'awaiting_dispatch_visibility','job_id':job['id'],'remote_commit':row['remote_commit']}
            else:
                previous=_DISPATCHED.match(row.get('error') or '')
                lost=int(previous.group(2)) if previous else 0
            guard(config_path)
            guard_text_dispatch()
            cmd('gh','workflow','enable',WORKFLOW,'--repo',REPO)
            try:
                release_state.dispatch(store.db, row, dispatch_deploy, answered=failed_id, lost_retry=lost)
            except DispatchRefused as refused:
                # GitHub refused the dispatch, so no run exists: go back to
                # 'prepared' so the next tick checks for a run first and then
                # dispatches again. Bounded; after the limit the row stays
                # 'unknown' and the problem monitor flags it.
                count=refused_dispatch_count(row.get('error'))
                if count is None:raise
                with release_state.record(store.db, row):store.db.execute("UPDATE publications SET status='prepared',error=? WHERE job_id=?",
                                               (f'DispatchRefused {count}: '+safe_error(refused),job['id']))
                return {'status':'dispatch_retry','job_id':job['id'],'remote_commit':row['remote_commit'],'reason':safe_error(refused)}
            with release_state.record(store.db, row):store.db.execute("UPDATE publications SET status='dispatched',error=? WHERE job_id=?",(dispatched_marker(lost,failed_id),job['id']))
            return {'status':'dispatched','job_id':job['id'],'remote_commit':row['remote_commit']}
        retry=deploy_step_redispatch(runs,row.get('error'),failed_step)
        if retry=='wait':
            return {'status':'awaiting_dispatch_visibility','job_id':job['id'],'remote_commit':row['remote_commit']}
        if retry=='redispatch':
            answered=runs[0]['databaseId']
            guard(config_path)
            guard_text_dispatch()
            cmd('gh','workflow','enable',WORKFLOW,'--repo',REPO)
            try:
                release_state.dispatch(store.db, row, dispatch_deploy, answered=answered)
            except DispatchRefused as refused:
                count=refused_dispatch_count(row.get('error'))
                if count is None:raise
                with release_state.record(store.db, row):store.db.execute("UPDATE publications SET status='prepared',error=? WHERE job_id=?",
                                               (f'DispatchRefused {count}: '+safe_error(refused),job['id']))
                return {'status':'dispatch_retry','job_id':job['id'],'remote_commit':row['remote_commit'],'reason':safe_error(refused)}
            with release_state.record(store.db, row):store.db.execute("UPDATE publications SET status='dispatched',error=? WHERE job_id=?",(dispatched_marker(0,answered),job['id']))
            return {'status':'dispatched','job_id':job['id'],'remote_commit':row['remote_commit'],'reason':'Cloudflare deploy step failed; redispatched'}
        run=runs[0]
        if row['run_id'] != run['databaseId'] or row['status'] != 'dispatched':
            with release_state.record(store.db, row):
                store.db.execute("UPDATE publications SET run_id=?,status='dispatched' WHERE job_id=?",
                                 (run['databaseId'], job['id']))
        rescued=rescue_result(store,row,run,lambda:(guard(config_path),guard_text_dispatch()))
        if rescued:return rescued
        if run['status']!='completed':return {'status':'deploying','job_id':job['id'],'run_id':run['databaseId']}
        if run['conclusion']!='success':
            with release_state.record(store.db, row):store.db.execute("UPDATE publications SET status='failed',error='ConfirmedCompletedRunFailure' WHERE job_id=?",(job['id'],))
            raise ValueError('Public deployment failed; no automatic redispatch')
        receipt_dir=Path(state)/'deployments'/str(run['databaseId'])
        receipt_dir.mkdir(parents=True,exist_ok=True)
        if not (receipt_dir/'live-deployment.json').exists():
            cmd('gh','run','download',str(run['databaseId']),'--repo',REPO,'--name','live-deployment','--dir',str(receipt_dir))
        live=json.loads(bundle_io.read_text(receipt_dir/'live-deployment.json'))
        if (live['remote_commit'] != row['remote_commit'] or live['packet_sha256'] != row['packet_sha']
                or live['draft_sha256'] != row['draft_sha'] or live['image_sha256'] != row['image_sha']):
            raise ValueError('Deployment article identity mismatch')
        source_amendment.check_history(store, state, live)
        check_deployment_amendment(live, binding)
        text_only.check_deployment(live, binding, job['id'])
        if (('stock_image' in live) != ('stock_image' in binding) or
                live.get('stock_image') != binding.get('stock_image')):
            raise ValueError('Deployment stock binding mismatch')
        if (('data_chart' in live) != ('data_chart' in binding) or
                live.get('data_chart') != binding.get('data_chart')):
            raise ValueError('Deployment data-chart binding mismatch')
        if live.get('text_only') != binding.get('text_only'):
            raise ValueError('Deployment text policy/provenance mismatch')
        # Legacy image deployment records predate text_provenance, so only new
        # receipts carrying the additive marker must match it exactly.
        if 'text_provenance' in live and live['text_provenance'] != binding.get('text_provenance'):
            raise ValueError('Deployment text policy/provenance mismatch')
        from .backfill import release_records, complete as complete_backfill
        corrections=release_records(store,job['id'])
        if corrections and live.get('image_backfill_sha256')!=digest(corrections):
            raise ValueError('Deployment archive correction binding mismatch')
        def read(url):
            with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'Mozilla/5.0'}),timeout=25) as r:return r.read()
        # URL-scheme migration: a deployment dispatched before slugs shipped published the
        # article at the hash path, and the slug now 404s until a slug-built bundle deploys.
        # Read whichever form this exact deployment actually produced, and record which one,
        # so reconciliation is not wedged by the scheme change. The canonical URL written to
        # the receipt is still the slug, which is what the site will serve going forward.
        url,html=_read_article(job, binding, read)
        image_sha=None
        if row['image_sha'] is not None:
            image=read('https://uutistenlukija.fi/mvp-assets/'+row['image_sha']+'.jpg')
            image_sha=hashlib.sha256(image).hexdigest()
            assert image_sha==row['image_sha']
        check_article(html.decode(),packet,draft,canonical=url)
        _settled(lambda: junavahti_release.verify_live(live, _read_live, confirmed=junavahti_release.published(state)))
        if text_only.REVIEW_SHA in binding:
            text_only.check_state(store, job, packet, draft, remote_commit=row['remote_commit'])
        complete_backfill(store,job['id'],row['remote_commit'],run['databaseId'],read)
        live.update(canonical_article=url,live_html_sha256=hashlib.sha256(html).hexdigest(),live_image_sha256=image_sha)
        atomic_write(receipt_dir/'live-readback.json',json.dumps(live,indent=2)+'\n')
        with release_state.record(store.db, row):
            store.db.execute("UPDATE publications SET status='deployed',error=NULL WHERE job_id=?",(job['id'],))
            junavahti_release.confirm(state, live)
        # Best-effort search-engine ping; must never affect the publication outcome.
        try:
            from .indexing import article_urls as _article_indexnow_urls, ping
            ping(_article_indexnow_urls(url, locals().get('draft')), result_callback=lambda result:
                 atomic_write(receipt_dir/'indexnow-notification.json',
                              json.dumps(result,indent=2)+'\n'))
        except Exception:
            pass
        return {'status':'deployed','job_id':job['id'],'run_id':run['databaseId'],'remote_commit':row['remote_commit'],'deployment_id':live['deployment_id']}
    except Exception as error:
        saved=store.db.execute('SELECT status,remote_commit FROM publications WHERE job_id=?',(job['id'],)).fetchone()
        outcome='failed' if saved['status']=='failed' else ('unknown' if external_started or saved['remote_commit'] else 'failed')
        if isinstance(error,UncommittedPreparationError) and not saved['remote_commit']:
            outcome='preparing'
        transient=upstream_outage_count(error,store,job['id'])
        lost=_ORPHAN.search(row.get('error') or '')
        lost=f'OrphanCommit {lost.group(1)}: ' if lost else ''
        if transient is not None and not saved['remote_commit']:
            # 30 Oct: GitHub had a service disruption and answered blob uploads
            # with HTTP 500 even after the in-call retries. An upstream outage
            # is not a fault of this publication, so it must not burn the three
            # preparation attempts (which would block the story for good after
            # ~45 min of outage). Refund the attempt and resume next tick, but
            # only TRANSIENT_OUTAGE_TICKS times; after that the normal attempt
            # count applies again so a persistent fault still stops.
            with release_state.record(store.db, row):store.db.execute(
                "UPDATE publications SET status='preparing',error=?,attempts=CASE WHEN ? THEN max(attempts-1,0) ELSE attempts END WHERE job_id=?",
                (f'Transient {transient}: '+lost+safe_error(error),1 if external_started else 0,job['id']))
            return {'status':'preparation_continues','job_id':job['id'],'reason':'Upstream outage: '+safe_error(error)}
        if isinstance(error,PreparationDeferred) and not saved['remote_commit']:
            # A budget stop is not a failed attempt: blob checkpoints keep the
            # progress, so refund the attempt and let the next tick resume.
            with release_state.record(store.db, row):store.db.execute(
                "UPDATE publications SET status='preparing',error=?,attempts=CASE WHEN ? THEN max(attempts-1,0) ELSE attempts END WHERE job_id=?",
                ('Deferred: '+lost+safe_error(error),1 if external_started else 0,job['id']))
            return {'status':'preparation_continues','job_id':job['id'],'reason':str(error)}
        with release_state.record(store.db, row):store.db.execute("UPDATE publications SET status=?,error=? WHERE job_id=?",(outcome,safe_error(error),job['id']))
        if isinstance(error,DispatchUnconfirmed):
            return {'status':'awaiting_dispatch_visibility','job_id':job['id'],'remote_commit':row['remote_commit'],
                    'reason':safe_error(error)}
        raise


TRANSIENT_OUTAGE_TICKS = 48  # ~12 h of 15-minute ticks
_OUTAGE = re.compile(r'HTTP 5\d\d|HTTP 400 .*malformed request.*resubmit|timed out|URLError|RemoteDisconnected|Remote end closed connection|Connection (reset|refused|aborted)|Temporary failure', re.I)
_TRANSIENT_PREFIX = re.compile(r'^Transient (\d+): ')


def upstream_outage_count(error,store,job_id):
    """Next outage counter if `error` is an upstream outage before any commit, else None."""
    if not isinstance(error,UncommittedPreparationError) or isinstance(error,PreparationDeferred):return None
    # A GitHub secondary rate limit that outlasts the in-tick pauses is still
    # GitHub telling us to wait, not a fault of the article (4 Dec, 705f2e8b).
    if not (_OUTAGE.search(str(error)) or SECONDARY_LIMIT.search(str(error))):return None
    previous=store.db.execute('SELECT error FROM publications WHERE job_id=?',(job_id,)).fetchone()
    match=_TRANSIENT_PREFIX.match((previous[0] if previous else None) or '')
    count=(int(match.group(1)) if match else 0)+1
    return count if count<=TRANSIENT_OUTAGE_TICKS else None


def requeue_failed(config, job_id=None):
    """Reset failed publications to 'preparing' so live ticks can retry them.

    'failed' is normally terminal: it records a confirmed bad outcome. This operator
    path exists for the other class - outcomes that failed because of a since-fixed
    pipeline bug. It re-derives packet/draft/image hashes from the stored records (a
    failed attempt may predate an attached illustration) and clears run state; the
    normal publish path then re-validates everything before anything reaches the
    public site.
    """
    state=config['state_dir']
    reset,skipped=[],[]
    with database(state) as store:
        ensure_table(store)
        source_amendment.require_idle(store)
        query="SELECT job_id FROM publications WHERE status='failed'"
        rows=store.db.execute(query+(" AND job_id=?" if job_id else "")+" ORDER BY rowid",
                              ((job_id,) if job_id else ())).fetchall()
        for row in rows:
            identifier=row['job_id']
            job=store.get(identifier)
            if job is None or not job.get('draft') or not job.get('review'):
                skipped.append({'job_id':identifier,'reason':'No reviewed draft'})
                continue
            try:
                packet,draft=json.loads(job['packet']),json.loads(job['draft'])
                binding=media(packet,draft)
                if 'publication_variant' in draft:
                    if not text_only.enabled(config, packet):
                        raise ValueError('Text-only publication disabled')
                    text_only.reviewed_binding(binding, packet, draft, json.loads(job['review']))
                    text_only.check_state(store, job, packet, draft)
                    text_only.original_packet(packet, state)
            except (ValueError,TypeError,KeyError,OSError) as error:
                skipped.append({'job_id':identifier,'reason':safe_error(error)})
                continue
            with release_state.record(store.db, {'job_id': identifier}):
                store.db.execute("UPDATE publications SET packet_sha=?,draft_sha=?,image_sha=?,status='preparing',attempts=0,remote_commit=NULL,run_id=NULL,error=NULL WHERE job_id=?",
                                 (digest(packet),digest(draft),binding['image_sha256'],identifier))
            reset.append(identifier)
        remaining=store.db.execute("SELECT count(*) FROM publications WHERE status='failed'").fetchone()[0]
    return {'reset':reset,'skipped':skipped,'remaining_failed':remaining}


def _llms_txt(now, *, technology_populated=False, services_catalogue=None,
              guides_list=None, include_seuraa=True):
    """Plain index for AI assistants (llms.txt convention): what the site is and its guides."""
    from . import llms_exports
    return llms_exports.llms_txt(
        now,
        technology_populated=technology_populated,
        services_catalogue=services_catalogue,
        guides_list=guides_list,
        include_seuraa=include_seuraa,
    )
