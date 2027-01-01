"""One scheduled controller: explicit source recipes -> draft/review -> one publisher."""
import json
import os
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import consequence, editions, selection, story_reader
from .diagnostics import safe_error
from .controller import (backfill_missing_images, has_missing_images, hermes_model, ingest,
                          load_config, single_tick, tick)
from .editorial import ROOT, digest, timestamp, web_url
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
    """The absolute rolling cap, independent of the Helsinki morning allowance."""
    return selection.limits(store, config, time.time() if now is None else now)[0]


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


def _one_related_search():
    used = False

    def search(query, limit):
        nonlocal used
        if used:
            return []
        used = True
        backend = _related_searcher()
        return backend(query, limit) if backend is not None else []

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
    from .discovery import SOURCE_HEALTH
    SOURCE_HEALTH.clear()
    set_deadline(time.monotonic() + TICK_BUDGET_SECONDS)
    try:
        result = _live_tick(config_path)
    finally:
        set_deadline(None)
    observation = os.environ.get('UUTIS_SOURCE_HEALTH_RECEIPT')
    if observation and SOURCE_HEALTH:
        # Private runner telemetry must not alter the publisher's public JSON.
        from .site import atomic_write
        atomic_write(Path(observation), json.dumps(SOURCE_HEALTH, sort_keys=True))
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
            from .source_amendment import pending as pending_correction
            correction = pending_correction(store)
            if correction:
                return {'status':'publication_blocked', 'job_id':correction['job_id'],
                        'reason':'An individual source correction needs operator reconciliation'}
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
            reviewed = config.get('discovery', {}).get('family') == 'news-reviewed-v2'
            if reviewed:
                # A crash can land after review/render but before a publication
                # row exists. A full cap must not strand that job or revive an
                # ancient abandoned preview.
                now = datetime.fromtimestamp(time.time(), timezone.utc)
                for row in store.db.execute(
                        "SELECT id,packet,created_at FROM jobs WHERE status IN ('approved','rendered') "
                        "AND draft IS NOT NULL AND review IS NOT NULL "
                        "AND NOT EXISTS (SELECT 1 FROM publications WHERE job_id=jobs.id) "
                        "ORDER BY created_at,id"):
                    if (timedelta(0) <= now - timestamp(row['created_at'])
                            <= timedelta(hours=config.get('max_source_age_hours', 48))
                            and json.loads(row['packet']).get('fixture') is False):
                        return _advance_job(store, store.get(row['id']), config, config_path)
                editions.check(store, now, train_day, state=config['state_dir'])
            errors=[]

            def decide(packet, at, events):
                decision = consequence.assess(packet, datetime.fromtimestamp(at, timezone.utc), events)
                return story_reader.apply(store, packet, decision) if story_reader.enabled(config) else decision

            if not selection.available(store, config, time.time()):
                if reviewed:
                    # The cap can stop all searching for most of a day, longer than a
                    # release stays in a press wire's feed.
                    discover(config, watch_only=True)
                return _finish(store, image_retry, config, config_path, errors)
            candidates = []
            unread = []
            events = set()
            recipes=[json.loads((ROOT/path).read_text()) for path in config.get('source_recipes',[])]
            collection_excluded=store.collection_failure_urls(time.time())
            if reviewed:
                collection_excluded |= selection.recent_holds(store, time.time())
                unread_tries = selection.unread_tries(store)
                excluded, events = selection.inventory(store)
                excluded.update(collection_excluded)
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
            if reviewed:
                recipes.sort(key=consequence.preview, reverse=True)
            related_search = _one_related_search()
            attempts = 0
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
                if job is not None:
                    # An existing record uses its original slot. Deferred jobs
                    # are advanced only by the due-queue pass above.
                    if job['status'] in ('approved', 'rendered'):
                        return _advance_job(store, job, config, config_path, errors)
                    continue
                if reviewed:
                    reason = selection.headline_hold(recipe)
                    if reason:
                        selection.record(store, job_id, failure_key, time.time(), 'held', reason=reason)
                        continue
                    if attempts >= config['discovery'].get('max_candidates', 5):
                        break
                    attempts += 1
                try:
                    collector=(collect_modis if recipe.get('family')=='nasa-modis' else
                               collect_earnings if recipe.get('family')=='earnings' else
                               collect_weekly_economy if recipe.get('family')=='weekly-economy' else
                               collect_data if recipe.get('family') in DATA_FAMILIES else collect)
                    # No more than one optional web search per pool. Only
                    # the primary can establish consequence or eligibility.
                    collector_options = {}
                    if collector is collect and config.get('related_sources') is True and not candidates:
                        if reviewed:
                            recipe = dict(recipe, _excluded_events=events)
                        collector_options['search'] = related_search
                    packet, _ = collector(recipe, config['state_dir'], **collector_options)
                    if reviewed and digest(packet['story_key']) != job_id:
                        raise ValueError('Source identity mismatch')
                except (ValueError,OSError) as error:
                    provider=recipe.get('provider',recipe.get('family','explicit'))
                    detail=safe_error(error)
                    store.record_collection_failure(failure_key,provider,detail,time.time())
                    errors.append({'provider':provider,'stage':'collection','url':recipe['url'],'error':detail})
                    continue
                store.clear_collection_failure(failure_key)
                if reviewed:
                    decision = decide(packet, time.time(), events)
                    selection.record(store, job_id, failure_key, time.time(),
                                     'candidate' if decision.eligible else 'held', decision)
                    if not decision.eligible:
                        if story_reader.enabled(config) and story_reader.unread(packet, decision):
                            unread.append((packet, failure_key, job_id))
                        continue
                    candidates.append((decision, packet, failure_key, job_id))
                    if decision.total == 8:
                        break
                else:
                    candidates.append((None, packet, failure_key, job_id))
                    break

            if unread and not any(row[0] and row[0].total >= 7 for row in candidates):
                now = time.time()
                try:
                    reader = hermes_model(config)
                    reader.timeout = min(reader.timeout, story_reader.TIMEOUT)
                    story_reader.read(store, reader, [row[0] for row in unread], now,
                                      story_reader.recent_titles(store, datetime.fromtimestamp(now, timezone.utc)))
                except (ValueError, KeyError, TypeError, AttributeError, OSError, RuntimeError,
                        subprocess.TimeoutExpired) as error:
                    # The word rules' choice stands; the round goes on without the reader.
                    errors.append({'provider': 'story-reader', 'stage': 'selection',
                                   'url': 'held-releases', 'error': safe_error(error)})
                for packet, failure_key, job_id in unread:
                    if story_reader.reading(store, packet) is None:
                        # Not judged, so not held for hours like a release that was.
                        selection.record(store, job_id, failure_key, time.time(), 'held', reason='unread',
                                         unread_tries=unread_tries.get(job_id, 0) + 1)
                        continue
                    decision = decide(packet, time.time(), events)
                    if decision.eligible:
                        selection.record(store, job_id, failure_key, time.time(), 'candidate', decision)
                        candidates.append((decision, packet, failure_key, job_id))

            settings = config.get('explainers') or {}
            if (settings.get('enabled') is True and selection.available(store, config, time.time())
                    and not any(row[0] and row[0].total == 8 for row in candidates)):
                from .explainers import can_admit, discover_one
                if can_admit(store, limit=settings.get('max_per_day', 2)):
                    searcher = _related_searcher()
                    if searcher is not None:
                        try:
                            relevance_model = hermes_model(config)
                            found = discover_one(
                                store, searcher,
                                relevance_checker=lambda request: relevance_model.call(
                                    'explainer_source_relevance', request))
                            if found is not None:
                                topic, packet = found
                                if not consequence.hold(topic.get('title', '')):
                                    job_id = digest(packet['story_key'])
                                    url = packet['sources'][0]['url']
                                    decision = consequence.assess(
                                        packet, datetime.fromtimestamp(time.time(), timezone.utc), events)
                                    if reviewed:
                                        selection.record(store, job_id, url, time.time(),
                                                         'candidate' if decision.eligible else 'held', decision)
                                    if decision.eligible:
                                        candidates.append((decision, packet, url, job_id))
                        except (ValueError, OSError) as error:
                            errors.append({'provider': 'explainer', 'stage': 'collection',
                                           'url': 'headline-search', 'error': safe_error(error)})

            for decision, packet, failure_key, job_id in selection.rank(candidates):
                # Search and collection may cross midnight, the reserve cutoff
                # or a source deadline. Recheck under the same controller lock.
                now = time.time()
                if not selection.available(store, config, now):
                    break
                if decision:
                    decision = decide(packet, now, events)
                    if not decision.eligible:
                        if reviewed:
                            selection.record(store, job_id, failure_key, now, 'held', decision)
                        continue
                if not selection.sports_available(store, packet, now):
                    selection.record(store, job_id, failure_key, now, 'held', reason='sports-daily-limit')
                    continue
                if not selection.weather_available(store, packet, now):
                    selection.record(store, job_id, failure_key, now, 'held', reason='weather-daily-limit')
                    continue
                if not selection.police_available(store, packet, now):
                    selection.record(store, job_id, failure_key, now, 'held', reason='police-daily-limit')
                    continue
                if not selection.breach_available(store, packet, now):
                    selection.record(store, job_id, failure_key, now, 'held', reason='breach-daily-limit')
                    continue
                provider = (packet.get('publication_basis') or {}).get('provider', 'explicit')
                try:
                    if packet.get('kind') == 'explainer':
                        from .explainers import capture_packet
                        capture_packet(packet, config['state_dir'])
                    if reviewed:
                        admission = ingest(config, packet, now=datetime.fromtimestamp(now, timezone.utc))
                    else:
                        admission = ingest(config, packet)
                except (ValueError, OSError) as error:
                    if packet.get('kind') != 'explainer' and 'too close to the freshness limit' not in str(error):
                        raise
                    detail = safe_error(error)
                    store.record_collection_failure(failure_key, provider, detail, time.time())
                    errors.append({'provider': provider, 'stage': 'admission', 'url': failure_key, 'error': detail})
                    continue
                if not admission['admitted']:
                    continue
                if admission['id'] != job_id:
                    raise ValueError('Source identity mismatch')
                if reviewed:
                    selection.record(store, job_id, failure_key, now, 'admitted', decision)
                return _advance_job(store, store.get(job_id), config, config_path, errors)
            return _finish(store, image_retry, config, config_path, errors)


def _finish(store, image_retry, config, config_path, errors):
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
    from . import current_facts
    reason = current_facts.due(config, store)
    if reason:
        from .publish import site_refresh
        result = {'status': 'current_facts_refresh', 'reason': reason, 'result': site_refresh(config, config_path)}
        # Discovery already ran in this tick; its source errors must reach the log and monitor.
        if errors:result['source_errors']=errors
        return result
    result={'status':'idle','publications':store.db.execute("SELECT count(*) FROM publications WHERE status='deployed'").fetchone()[0]}
    if errors:result['source_errors']=errors
    return result
