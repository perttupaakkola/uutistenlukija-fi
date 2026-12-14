"""One scheduled controller: explicit source recipes -> draft/review -> one publisher."""
import json
import time
from pathlib import Path

from .diagnostics import safe_error
from .controller import (backfill_missing_images, has_missing_images, hermes_model, ingest,
                          load_config, single_tick, tick)
from .editorial import ROOT, digest, web_url
from .intake import collect
from .discovery import discover,collect_modis
from .data_sources import FAMILIES as DATA_FAMILIES, collect as collect_data
from .earnings import collect as collect_earnings, can_admit as can_admit_earnings
from .weekly_economy import (collect as collect_weekly_economy,
                             can_admit as can_admit_weekly_economy)
from .publish import ensure_table, publish, guard, unresolved_site_refreshes, set_deadline, TICK_BUDGET_SECONDS
from .store import database

_RELATED_SEARCHER = None



def daily_cap_reached(store, config, now=None):
    """Owner rule 9 Dec 2026: fewer, fuller stories. True when max_new_per_day jobs were
    already admitted in the last 24 h (fixture jobs excluded). No cap when unset."""
    cap = config.get('max_new_per_day')
    if cap is None:
        return False
    from datetime import datetime, timedelta, timezone
    since = ((datetime.fromtimestamp(now, timezone.utc) if now is not None else datetime.now(timezone.utc))
             - timedelta(hours=24)).isoformat()
    count = 0
    for row in store.db.execute('SELECT packet FROM jobs WHERE created_at>=?', (since,)):
        try:
            if json.loads(row[0]).get('fixture') is True:
                continue
        except (TypeError, ValueError):
            pass
        count += 1
    return count >= cap

def _advance_job(store, job, config, config_path, errors=None):
    """Advance one admitted job before considering another discovery candidate."""
    if job['status'] in ('ready', 'running', 'approved'):
        tick(config_path, _already_locked=True, target_job_id=job['id'],
             image_backfill_limit=1)
        job = store.get(job['id'])
    if job['status'] in ('rendered', 'approved'):
        result = publish(store, job, config['state_dir'], config_path)
    else:
        result = {'status': job['status'], 'job_id': job['id']}
    if errors:
        result['source_errors'] = errors
    return result


def _image_pending(error):
    return isinstance(error, str) and error.startswith('Image pending')


def _related_searcher():
    """Lazily build the search backend used for related-coverage lookups.

    Returns None when no backend is importable, in which case collection proceeds with a
    single source exactly as before. Cached so a tick does not rebuild the client per story.
    """
    global _RELATED_SEARCHER
    if _RELATED_SEARCHER is not None:
        return _RELATED_SEARCHER or None
    try:
        from ddgs import DDGS
    except ImportError:
        _RELATED_SEARCHER = False
        return None

    def search(query, limit):
        results = []
        with DDGS() as client:
            for item in client.text(query, max_results=limit):
                url = item.get("href") or item.get("url")
                if url:
                    results.append({"url": url, "title": item.get("title") or ""})
        return results

    _RELATED_SEARCHER = search
    return search


# 4 Dec 2026 real case (articles 950a9421, 3a630e30): a tick that first spends
# ~17 min writing and drawing a story has only ~7 min left for the ~6 min
# blob upload of a release (~1,400 changed pages), so the budget stops it.
# The rest of the upload then waited for the timer's full 15 min idle gap
# (OnUnitInactiveSec) and the article went live ~20 min late, on most
# articles. A budget stop now books one prompt continuation tick; that tick
# goes straight to the pending publication (no new writing) and finishes from
# the blob checkpoints. Bounded per article so it can never become a loop.
RESUME_DELAY_SECONDS = 45
RESUME_TICKS_PER_JOB = 3
_RESUME_UNIT = 'uutistenlukija-mvp.service'


def _budget_stop(result):
    return (isinstance(result, dict) and result.get('status') == 'preparation_continues'
            and 'Tick time budget reached' in str(result.get('reason') or ''))


def schedule_prompt_resume(result, config_path, runner=None):
    """After a budget stop, start the sole publisher again shortly (bounded)."""
    if not _budget_stop(result) or not result.get('job_id'):
        return None
    import re, subprocess
    job_id = re.sub(r'[^0-9a-f]', '', str(result['job_id']))[:16] or 'job'
    try:
        state = Path(load_config(config_path)['state_dir'])
    except Exception:
        return None
    marker = state / 'tick-resumes' / job_id
    try:
        count = int(marker.read_text()) if marker.exists() else 0
    except ValueError:
        count = RESUME_TICKS_PER_JOB
    if count >= RESUME_TICKS_PER_JOB:
        return {'scheduled': False, 'reason': 'resume limit reached'}
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(str(count + 1))
    command = ['systemd-run', '--user', '--collect', '--quiet',
               f'--on-active={RESUME_DELAY_SECONDS}', '--timer-property=AccuracySec=5s',
               f'--unit=uutistenlukija-resume-{job_id}-{count + 1}',
               'systemctl', '--user', 'start', '--no-block', _RESUME_UNIT]
    try:
        done = (runner or subprocess.run)(command, capture_output=True, text=True, timeout=30)
    except Exception as error:
        return {'scheduled': False, 'reason': safe_error(error)}
    if getattr(done, 'returncode', 1) != 0:
        return {'scheduled': False, 'reason': (getattr(done, 'stderr', '') or '')[:200]}
    return {'scheduled': True, 'attempt': count + 1}


def live_tick(config_path):
    set_deadline(time.monotonic() + TICK_BUDGET_SECONDS)
    try:
        result = _live_tick(config_path)
    finally:
        set_deadline(None)
    resume = schedule_prompt_resume(result, config_path)
    if resume is not None and isinstance(result, dict):
        result = dict(result, prompt_resume=resume)
    return result


def _live_tick(config_path):
    config=load_config(config_path)
    if not config['enabled']:return {'status':'stopped'}
    if config['backend']!='hermes':raise ValueError('Live scheduler refuses the fixture backend')
    if config.get('discovery',{}).get('family')=='finnish-official':
        raise ValueError('Official Finnish sources are private preparation only; public policy is not approved')
    with single_tick(config['state_dir']) as locked:
        if not locked:return {'status':'busy'}
        # The clean-tree guard must run only while holding controller.lock: guarded source
        # edits hold the same lock while their tree is dirty. On 30 Oct (06:52, 20:00) the
        # guard ran before the lock and crashed the tick mid guide commit.
        if config.get('discovery',{}).get('family')=='news-reviewed-v2':guard(config_path)
        train_day = None
        if config.get('frontpage_snapshots', False):
            from .frontpage import refresh
            refresh(config['state_dir'])
            from .junavahti import refresh as refresh_junavahti
            train_day = refresh_junavahti(config['state_dir'])
        with database(config['state_dir']) as store:
            ensure_table(store)
            # Expire image-waiting stories before ANY branch can return: on 29 Oct upload
            # reconciliation ticks skipped the age limit (5 h 10 min wait), and on 31 Oct
            # site-refresh ticks did the same (story 3130617e past 5 h). Jobs with a
            # publication row are never touched.
            store.expire_image_pending(time.time())
            if unresolved_site_refreshes(store):
                # 31 Oct: a guide refresh was dispatched at 18:15, the operator run ended
                # without the second reconcile call, and every tick only said "pending",
                # blocking articles for 45+ min. The tick now reconciles it itself (same
                # lock, no redispatch: site_refresh never replays an unknown dispatch).
                from .publish import site_refresh
                try:
                    reconciled = site_refresh(config, config_path)
                except Exception as error:
                    reconciled = {'status':'site_refresh_error','error':safe_error(error)}
                return {'status':'site_refresh_reconcile','result':reconciled}
            # Publication reconciliation owns the tick, even after its source disappears
            # or ages out. Never rotate providers while an outcome is unresolved.
            from .backfill import pending as pending_publications
            pending=pending_publications(store)
            if pending:
                if len(pending)!=1:
                    return {'status':'publication_blocked','reason':'Multiple unresolved publications require operator reconciliation'}
                job=store.get(pending[0]['job_id'])
                if job is None:
                    return {'status':'publication_blocked','job_id':pending[0]['job_id'],'reason':'Missing pending publication job'}
                return publish(store,job,config['state_dir'],config_path)
            # A timed-out/interrupted article must retain queue priority even if it has fallen
            # out of the newest discovery window. Without this step, fresh candidates can strand
            # a due retry forever.
            store.recover(config['max_attempts'])
            retry = None
            # A story waiting only for an acceptable image must not starve intake: its
            # 15 min image backoff is shorter than the tick spacing, so it was due on every
            # tick and blocked all newer stories for hours (29 Oct). Image-pending retries
            # yield to discovery and run only when no new story was advanced this tick.
            image_retry = None
            for candidate in store.db.execute(
                    "SELECT id,packet,error FROM jobs WHERE status='ready' AND next_attempt<=? "
                    "AND attempts<? ORDER BY next_attempt, created_at, id",
                    (time.time(), config['max_attempts'])):
                try:
                    fixture = json.loads(candidate['packet']).get('fixture') is True
                except (TypeError, ValueError):
                    fixture = False
                if not fixture:
                    if _image_pending(candidate['error']):
                        image_retry = image_retry or candidate
                        continue
                    retry = candidate
                    break
            if retry:
                return _advance_job(store, store.get(retry['id']), config, config_path)
            # A complete passenger day can ship even after the article cap.
            # Existing dispatches, corrections and due jobs keep priority.
            # An optional image wait must not strand the morning service.
            if train_day:
                from .junavahti_release import due
                from .publish import site_refresh
                if due(config, store, train_day):
                    result = site_refresh(config, config_path)
                    if result['status'] not in ('idle', 'failed'):
                        return {'status': 'junavahti_refresh', 'date': train_day['date'], 'result': result}
            errors=[]
            # An explainer uses the same job and publisher state machine.  Topic detection is
            # attempted once; if no source-complete topic qualifies, the normal discovery
            # rotation keeps this tick instead of being displaced.
            explainer_settings = config.get('explainers') or {}
            if explainer_settings.get('enabled') is True and not daily_cap_reached(store, config):
                from .explainers import can_admit, capture_packet, discover_one
                if can_admit(store, limit=explainer_settings.get('max_per_day', 2)):
                    searcher = _related_searcher()
                    if searcher is not None:
                        try:
                            relevance_model = hermes_model(config)
                            found = discover_one(
                                store, searcher,
                                relevance_checker=lambda request: relevance_model.call(
                                    'explainer_source_relevance', request))
                            if found is not None:
                                _topic, packet = found
                                capture_packet(packet, config['state_dir'])
                                admission = ingest(config, packet)
                                if admission['admitted']:
                                    return _advance_job(store, store.get(admission['id']),
                                                        config, config_path)
                        except (ValueError, OSError) as error:
                            errors = [{'provider':'explainer','stage':'collection',
                                       'url':'headline-search','error':safe_error(error)}]
            recipes=[json.loads((ROOT/path).read_text()) for path in config.get('source_recipes',[])]
            collection_excluded=store.collection_failure_urls(time.time())
            if config.get('discovery',{}).get('family')=='news-reviewed-v2':
                excluded=collection_excluded|{r[0] for r in store.db.execute("SELECT source_url FROM jobs WHERE status IN ('rejected','failed') OR id IN (SELECT job_id FROM publications WHERE status IN ('deployed','failed'))")}
                # FMI groups share one reader-facing warning page, so URL-only exclusion
                # would suppress every other date/type group after the first publication.
                # Carry exact story keys as well; ordinary URL-keyed sources are unchanged.
                for row in store.db.execute(
                        "SELECT packet FROM jobs WHERE status IN ('rejected','failed') OR "
                        "id IN (SELECT job_id FROM publications WHERE status IN ('deployed','failed'))"):
                    try:
                        saved=json.loads(row[0]);excluded.add(saved['story_key'])
                        for source in saved.get('sources',[]):
                            title=source.get('title')
                            if isinstance(title,str):
                                from .official_additional import press_wire_title_key
                                excluded.add('title:'+press_wire_title_key(title))
                    except (TypeError,ValueError,KeyError): pass
                last=store.db.execute('SELECT packet FROM jobs ORDER BY created_at DESC,rowid DESC LIMIT 1').fetchone()
                previous=json.loads(last[0]) if last else {}
                after=previous.get('publication_basis',{}).get('provider') or ('nasa-modis' if previous.get('sources') and 'nasa.gov' in previous['sources'][0]['url'] else None)
                recent_categories=[]
                for row in store.db.execute(
                    "SELECT jobs.draft FROM jobs JOIN publications ON publications.job_id=jobs.id "
                    "WHERE publications.status='deployed' ORDER BY jobs.created_at DESC,jobs.id DESC LIMIT 4"):
                    try: recent_categories.append(json.loads(row[0])['category'])
                    except (TypeError,ValueError,KeyError): recent_categories.append(None)
                recipes+=discover(config,excluded=excluded,errors=errors,after_provider=after,
                                  recent_categories=recent_categories)
                # A press-wire pick rejected after its page fetch is remembered per URL;
                # otherwise the same release is re-fetched and re-rejected every tick.
                for failure in errors:
                    if failure.get('stage')=='filtering' and failure.get('url'):
                        try:
                            store.record_collection_failure(
                                failure['url'],failure['provider'],
                                'rejected release: '+failure['error'],time.time())
                        except ValueError:pass
            else:recipes+=discover(config)
            seen=set()
            for recipe in recipes:
                if recipe.get('family') == 'earnings' and not can_admit_earnings(store):
                    continue
                if (recipe.get('family') == 'weekly-economy' and
                        not can_admit_weekly_economy(store)):
                    continue
                identity=recipe.get('story_key','url:'+web_url(recipe['url']))
                failure_key=(recipe.get('failure_url',web_url(recipe['url']))
                             if recipe.get('family') in DATA_FAMILIES else web_url(recipe['url']))
                if failure_key in collection_excluded:continue
                job_id=digest(identity)
                publication=store.db.execute('SELECT * FROM publications WHERE job_id=?',(job_id,)).fetchone()
                if job_id in seen:continue
                seen.add(job_id)
                if publication and publication['status'] in ('deployed','failed'):continue
                job=store.get(job_id)
                if job and job['status'] in ('rejected','failed'):continue
                if job and job['status']=='ready' and _image_pending(job.get('error')):continue
                if job is None and daily_cap_reached(store, config):continue
                if job is None:
                    cap=config.get('migration_publication_limit')
                    if config.get('authorization_mode','migration')=='migration' and cap is not None:
                        if store.db.execute("SELECT count(*) FROM publications WHERE status='deployed'").fetchone()[0]>=cap:continue
                    try:
                        collector=(collect_modis if recipe.get('family')=='nasa-modis' else
                                   collect_earnings if recipe.get('family')=='earnings' else
                                   collect_weekly_economy if recipe.get('family')=='weekly-economy' else
                                   collect_data if recipe.get('family') in DATA_FAMILIES else collect)
                        # Related-coverage search turns the single-source packet into a
                        # multi-source one so the writer synthesises instead of restating one
                        # publisher. Best-effort by design: no searcher (or a failing one)
                        # leaves the packet exactly as it was.
                        collector_options = {}
                        if collector is collect and config.get('related_sources') is True:
                            searcher = _related_searcher()
                            if searcher is not None:
                                collector_options['search'] = searcher
                        packet,intake_receipt=collector(recipe,config['state_dir'],**collector_options)
                    except (ValueError,OSError) as error:
                        provider=recipe.get('provider',recipe.get('family','explicit'))
                        detail=safe_error(error)
                        store.record_collection_failure(failure_key,provider,detail,time.time())
                        errors.append({'provider':provider,'stage':'collection','url':recipe['url'],'error':detail})
                        continue
                    store.clear_collection_failure(failure_key)
                    # 8 Nov 14:15: a source collected at 47+ h passed the collector but hit the
                    # 1 h admission freshness margin; the refusal escaped this loop and crashed
                    # the run (and would repeat each tick). Remember it and move on instead.
                    try:
                        admission=ingest(config,packet)
                    except ValueError as error:
                        if 'too close to the freshness limit' not in str(error):raise
                        provider=recipe.get('provider',recipe.get('family','explicit'))
                        detail=safe_error(error)
                        store.record_collection_failure(failure_key,provider,detail,time.time())
                        errors.append({'provider':provider,'stage':'admission','url':recipe['url'],'error':detail})
                        continue
                    if admission['id']!=job_id:raise ValueError('Source identity mismatch')
                    job=store.get(job_id)
                # Public publication state is one-row-at-a-time; keep any image backfill
                # attached to this live tick inside the same atomic release.
                return _advance_job(store, job, config, config_path, errors)
            if image_retry:
                return _advance_job(store, store.get(image_retry['id']), config, config_path, errors)
            # Existing published/text-only stories use the same reviewed image chain as new
            # stories. A live release tracks one publication row at a time; the private
            # controller may fill up to three, but the public tick attaches one atomically.
            if config.get('illustrations', True) and has_missing_images(store):
                model=hermes_model(config)
                backfilled=backfill_missing_images(store,config['state_dir'],model,limit=1)
                if backfilled:
                    result=publish(store,backfilled[0],config['state_dir'],config_path)
                    result['image_backfilled']=len(backfilled)
                    return result
            result={'status':'idle','publications':store.db.execute("SELECT count(*) FROM publications WHERE status='deployed'").fetchone()[0]}
            if errors:result['source_errors']=errors
            return result
