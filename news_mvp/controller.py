"""One bounded local tick: intake -> write -> review -> private render."""
from copy import deepcopy
import fcntl
import json
import subprocess
from contextlib import contextmanager, nullcontext
from datetime import datetime, timezone
from pathlib import Path

from . import text_only
from .diagnostics import safe_error
from .editorial import (FixtureModel, HermesModel, ModelUnavailable, digest, explainer_word_count, text,
                        validate_packet, validate_draft, validate_review)
from .site import render_site
from .store import ReviewInputChanged, database


# Image provider calls are deliberately bounded per scheduler tick. A failed candidate remains
# unpublished and can be retried by a later tick.
IMAGE_BACKFILL_LIMIT = 3
MAX_CORRECTION_ROUNDS = 2


class ImageConceptUnavailable(ValueError):
    """The classifier could not supply a usable concept before any media lookup."""


class ImagePending(RuntimeError):
    """Keep the saved draft retryable; never publish a missing image."""


def archive_rejection(state_dir, job_id, packet, draft, review, round_number):
    """Retain every rejected text version and its exact bound review for audit."""
    from .site import atomic_write
    directory = Path(state_dir) / 'revisions' / job_id
    stem = digest(draft)
    path = directory / (stem + '.json')
    suffix = 2
    while path.exists():
        path = directory / f'{stem}-{suffix}.json'
        suffix += 1
    record = {'packet': packet, 'draft': draft, 'review': review,
              'correction_round': round_number}
    atomic_write(path, json.dumps(record, ensure_ascii=False, sort_keys=True) + '\n')
    return path


def load_config(path):
    path = Path(path).resolve()
    config = json.loads(path.read_text())
    text_only.enabled(config)
    if type(config.get("enabled")) is not bool:
        raise ValueError("Configuration must explicitly set enabled to true or false")
    for key in ("state_dir", "output_dir"):
        value = text(config.get(key), key, 2000)
        config[key] = (path.parent / value).resolve()
    if config["state_dir"] == config["output_dir"]:
        raise ValueError("Site output must be separate from state")
    for key, default, maximum in (("max_attempts", 3, 5), ("retry_seconds", 60, 3600), ("max_source_age_hours", 48, 168)):
        config[key] = config.get(key, default)
        if type(config[key]) is not int or not 1 <= config[key] <= maximum:
            raise ValueError("Invalid " + key)
    config["editorial_timeout_seconds"] = config.get("editorial_timeout_seconds", 300)
    if (type(config["editorial_timeout_seconds"]) is not int or
            not 60 <= config["editorial_timeout_seconds"] <= 1800):
        raise ValueError("Invalid editorial_timeout_seconds")
    cap = config.get("max_new_per_day")
    if cap is not None and (type(cap) is not int or not 1 <= cap <= 30):
        raise ValueError("Invalid max_new_per_day")
    if config.get("backend") not in ("fixture", "hermes"):
        raise ValueError("Choose fixture or hermes backend")
    explainers = config.get("explainers")
    if explainers is not None:
        if (not isinstance(explainers, dict) or
                set(explainers) != {"enabled", "max_per_day", "max_per_tick"} or
                type(explainers.get("enabled")) is not bool or
                type(explainers.get("max_per_day")) is not int or
                not 1 <= explainers["max_per_day"] <= 2 or
                explainers.get("max_per_tick") != 1):
            raise ValueError("Invalid explainer admission settings")
    earnings = config.get("earnings")
    if earnings is not None and (not isinstance(earnings, dict) or
            set(earnings) != {"enabled", "max_per_day"} or
            type(earnings.get("enabled")) is not bool or
            earnings.get("max_per_day") != 6):
        raise ValueError("Invalid earnings admission settings")
    weekly = config.get("weekly_economy")
    if weekly is not None and (not isinstance(weekly, dict) or
            set(weekly) != {"enabled", "max_per_week"} or
            type(weekly.get("enabled")) is not bool or
            weekly.get("max_per_week") != 1):
        raise ValueError("Invalid weekly economy admission settings")
    reader = config.get("story_reader")
    if reader is not None and (not isinstance(reader, dict) or set(reader) != {"enabled"} or
                               type(reader["enabled"]) is not bool):
        raise ValueError("Invalid story reader settings")
    return config


def hermes_model(config):
    """Build the live adapter with this installation's bounded call budget."""
    return HermesModel(
        config.get("hermes_executable", "/home/pertt/.hermes/hermes-agent/venv/bin/hermes"),
        timeout=config["editorial_timeout_seconds"],
        diagnostics_dir=Path(config["state_dir"]) / "model-failures",
    )


@contextmanager
def single_tick(state_dir):
    Path(state_dir).mkdir(parents=True, exist_ok=True)
    with (Path(state_dir) / "controller.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        try:
            yield True
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


# A tick needs up to ~24 min (writer, review, image) between admission and the
# publish-time freshness check. On 8 Nov a story admitted at 47 h 50 min aged past
# 48 h mid-tick and crashed the publisher. New stories must stay fresh for a full tick.
ADMISSION_FRESHNESS_MARGIN_SECONDS = 3600


def ingest(config, packet, now=None):
    now = now or datetime.now(timezone.utc)
    validate_packet(packet, now, config["max_source_age_hours"])
    from datetime import timedelta
    try:
        validate_packet(packet, now + timedelta(seconds=ADMISSION_FRESHNESS_MARGIN_SECONDS),
                        config["max_source_age_hours"])
    except ValueError as error:
        if "stale" in str(error):
            raise ValueError("Source too close to the freshness limit to finish a tick") from error
        raise
    if config["backend"] == "fixture" and packet.get("fixture") is not True:
        raise ValueError("Fixture configuration requires explicitly labelled fixture data")
    with database(config["state_dir"]) as store:
        from .selection import available_today
        if not store.get(digest(packet['story_key'])) and not available_today(store, 'sports', packet, now.timestamp()):
            raise ValueError('Sports daily admission limit reached')
        job_id, added = store.admit(packet, now.isoformat())
    return {"id": job_id, "admitted": added}


def repair_title(model, packet, draft):
    """Ask the model once to fit an over-long headline into the 60-character budget.

    The writer is instructed to stay within 60 characters; when it misses, one bounded
    repair call trims the title without adding claims. A repair that fails, returns
    something unusable, or still exceeds the budget leaves the original title in place —
    the reviewer then judges the final draft exactly as it appears.
    """
    title = draft.get("title") or ""
    if len(title) <= 60:
        return draft
    try:
        value = model.call("titler", packet, draft)
    except (ValueError, TypeError, KeyError, RuntimeError, OSError, subprocess.SubprocessError):
        return draft
    candidate = value.get("title") if isinstance(value, dict) else None
    if isinstance(candidate, str) and 0 < len(candidate.strip()) <= 60:
        return {**draft, "title": candidate.strip()}
    return draft


EXPLAINER_LENGTH_REPAIRS = 1


def repair_explainer_length(model, packet, draft):
    """Give an explainer outside the 500–900 word rule one bounded, sourced length repair.

    31 Oct 2026: the writer under-shot the length on 8 of 23 explainers (222–493 words).
    The short draft was saved and reused on every retry, so the identical validation
    error repeated until the story failed. One reviser call is told the exact count and
    target; its result is used only if it keeps the explainer shape. Anything else
    leaves the draft unchanged and validate_draft fails it as before (no loop: the count
    is recomputed from the draft each time and the call is bounded per attempt).
    """
    if packet.get("kind") != "explainer" or not isinstance(draft, dict):
        return draft
    for _ in range(EXPLAINER_LENGTH_REPAIRS):
        count = explainer_word_count(draft)
        if 500 <= count <= 900:
            return draft
        direction = ("laajenna" if count < 500 else "tiivistä")
        review = {"approved": False, "fixable": True, "reasons": [
            f"Leipäteksti on {count} sanaa, mutta selittäjän pitää olla 500–900 sanaa. "
            f"Korjaus: {direction} teksti 600–800 sanaan. Laajenna vain lähdekatkelmissa "
            "olevilla tiedoilla (taustat, luvut, aikataulut, attribuutiot, ehdot); älä keksi "
            "mitään. Säilytä viisi osiota, lähdemerkinnät ja kuva muuttumattomina."]}
        try:
            revised = model.call("reviser", packet, draft, context={
                "review": review, "correction_round": 0, "length_repair": True})
        except (ValueError, TypeError, KeyError, RuntimeError, OSError, subprocess.SubprocessError):
            return draft
        if not isinstance(revised, dict) or revised.get("withhold") is True:
            return draft
        revised = {**revised, "kind": "explainer", "image": draft.get("image")}
        if abs(explainer_word_count(revised) - 700) >= abs(count - 700):
            return draft
        draft = revised
    return draft


def _publication_status(store, job_id):
    """Return a publication status when the live publication table exists."""
    db = getattr(store, "db", None)
    if db is None:
        return None
    try:
        table = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='publications'"
        ).fetchone()
        if table is None:
            return None
        row = db.execute("SELECT status FROM publications WHERE job_id=?", (job_id,)).fetchone()
        return row["status"] if row is not None else None
    except Exception:
        # A provider must never be called for an unverifiable publication state.
        return "unreadable"


def _missing_image_jobs(store):
    """Yield reviewed/rendered jobs whose packet and draft are both text-only."""
    for job in store.articles():
        if job.get("status") not in (None, "approved", "rendered"):
            continue
        try:
            packet, draft = json.loads(job["packet"]), json.loads(job["draft"])
            # Only legacy, genuinely image-null pairs can request provider work.
            if (not isinstance(packet, dict) or not isinstance(draft, dict)
                    or packet.get("image", False) is not None or draft.get("image", False) is not None
                    or "publication_variant" in packet or "publication_variant" in draft
                    or text_only.forced(packet)):
                continue
            review = json.loads(job["review"])
            if not validate_review(review, draft)["approved"]:
                continue
        except (TypeError, ValueError, KeyError):
            continue
        publication_status = _publication_status(store, job["id"])
        if publication_status not in (None, "deployed"):
            continue
        yield job, packet, draft


def has_missing_images(store):
    """Whether this store has at least one safe, reviewed text-only candidate."""
    return next(_missing_image_jobs(store), None) is not None


def backfill_missing_images(store, state_dir, model, limit=IMAGE_BACKFILL_LIMIT):
    """Attach up to three independently reviewed images to existing text-only stories.

    ``imagery.build_image`` owns the provider order and all provenance/media checks. This
    function only supplies the normal reviewed draft to it, asks the independent reviewer to
    approve the resulting image-bearing draft, and persists the complete pair atomically.
    """
    if model is None:
        return []
    try:
        budget = max(0, min(IMAGE_BACKFILL_LIMIT, int(limit)))
    except (TypeError, ValueError, OverflowError):
        budget = IMAGE_BACKFILL_LIMIT
    if budget == 0:
        return []

    from . import imagery

    attached = []
    for job, packet, draft in list(_missing_image_jobs(store))[:budget]:
        try:
            decision = imagery.classify_draft(draft, model=model, packet=packet)
            image = imagery.build_image(draft, state_dir, category=draft.get("category", ""),
                                        decision=decision, packet=packet)
        except Exception:
            # Provider outages, malformed responses and an unavailable generator are all
            # retryable failures. The archive correction remains pending.
            continue
        if image is None:
            continue

        image_packet = {key: value for key, value in packet.items() if key != "image_note"}
        image_packet["image"] = image
        image_draft = {**draft, "image": image}
        try:
            validate_draft(image_draft, image_packet)
            raw_review = (model.call_archive_review(image_packet, image_draft, draft, job['created_at'], json.loads(job['review']))
                          if isinstance(model, HermesModel) else model.call('reviewer', image_packet, image_draft))
            review = validate_review(raw_review, image_draft)
        except Exception:
            # A new image is never attached without a fresh review bound to its exact record.
            continue
        if not review["approved"]:
            continue

        # The hashes are captured before any mutation. Store.save_reviewed_image uses them to
        # prove that a deployed story changed only through this image-backfill path.
        previous_packet_sha = digest(packet)
        previous_draft_sha = digest(draft)
        if hasattr(store, "save_reviewed_image"):
            store.save_reviewed_image(job["id"], image_packet, image_draft, review,
                                      previous_packet_sha, previous_draft_sha)
        else:
            # Small in-memory test doubles from the renderer suites predate the durable method.
            store.save_packet(job["id"], image_packet)
            store.save_draft(job["id"], image_draft, getattr(model, "name", "image-backfill"))
            store.finish_review(job["id"], review)
        attached.append(store.get(job["id"]) if hasattr(store, "get") else {
            **job, "packet": json.dumps(image_packet), "draft": json.dumps(image_draft),
            "review": json.dumps(review), "status": "approved",
        })
    return attached


def _run_image_backfill(config, store, state_dir, model=None, limit=IMAGE_BACKFILL_LIMIT):
    """Run the bounded backfill only when the configured imagery path is enabled."""
    if not config.get("illustrations", True) or not has_missing_images(store):
        return []
    if model is None:
        model = FixtureModel() if config["backend"] == "fixture" else hermes_model(config)
    return backfill_missing_images(store, state_dir, model, limit=limit)



def _archive_image_rejection(config, job, packet, draft, review):
    from .site import atomic_write
    history = Path(config['state_dir'])/'image-rejections'/job['id']/(digest(draft)+'.json')
    atomic_write(history,json.dumps({'packet':packet,'draft':draft,'review':review},ensure_ascii=False)+'\n')
    from .imagery import discard_generated_candidate
    discard_generated_candidate(draft.get('image'), draft, config['state_dir'])


def _defer_image_only_rejection(store, config, job, packet, draft, review, model):
    """Archive an image-only refusal, drop the image and defer the job for a new image."""
    store.finish_review(job["id"], review)
    _archive_image_rejection(config, job, packet, draft, review)
    packet={**packet,'image':None};draft={**draft,'image':None}
    store.save_packet(job['id'],packet);store.save_draft(job['id'],draft,model.name)
    raise ImagePending('Image pending: editorial image-only rejection; candidate retained for audit')

def article_first_image(draft, packet, state_dir, model, *, classifier_feedback=None):
    """Rank the final article before considering even an intake-supplied photograph."""
    from .imagery import (build_image, classify_draft, CONCEPT_REFUSALS,
                          concept_refusal_feedback, load_concept_refusals, save_concept_refusals)
    from .statfi_charts import prepare as prepare_chart
    chart = prepare_chart(packet, draft, state_dir)
    if chart is not None:
        return chart
    text_draft = {key: value for key, value in draft.items() if key != 'image'}
    text_packet = {key: value for key, value in packet.items() if key != 'image'}
    story_key = packet.get('story_key')
    # Scenes whose generated pictures were refused as a whole are handed to the classifier,
    # in every round including after a text correction, so it never proposes them again
    # (13 Nov 2026: the correction path re-chose the same refused meeting-table scene).
    feedback = concept_refusal_feedback(load_concept_refusals(state_dir, story_key),
                                        classifier_feedback) or classifier_feedback
    try:
        decision = classify_draft(text_draft, model=model, packet=text_packet, feedback=feedback)
    except (ValueError, TypeError) as error:
        raise ImageConceptUnavailable(str(error)) from error
    # The rights-pinned intake photo is only one candidate in the ranked search.
    candidate_draft = {**text_draft, 'image': packet.get('image')}
    refusals = []
    token = CONCEPT_REFUSALS.set(refusals)
    try:
        return build_image(candidate_draft, state_dir, category=draft.get('category', ''),
                           decision=decision, packet=packet, allow_open_sources=True)
    finally:
        CONCEPT_REFUSALS.reset(token)
        try:
            save_concept_refusals(state_dir, story_key, refusals)
        except OSError:
            pass


def _optional_input(store, job, config, model, packet, draft, *, previous=None):
    """Save corrected text before lookup, then the exact pair the reviewer will see."""
    state = config['state_dir']
    old_draft = previous if previous is not None else draft
    if draft.get('image') != packet['image'] and not (previous is not None and draft.get('image') is None):
        raise ValueError('Writer or reviser changed the image record')
    if 'publication_variant' in draft:
        text_only.validate_variant(packet, draft)
        if 'publication_variant' not in old_draft or not job['draft']:
            raise ValueError('Only the controller can select a publication variant')
    if packet['image'] is not None:
        text_only.validate_candidate(packet, old_draft, state)
    if previous is None and packet['image'] is None and job.get('review'):
        original = text_only.deferred_original(job, packet, draft, state)
        draft = {**draft, 'publication_variant': text_only.variant(original)}
        old_draft = draft
    else:
        original = text_only.original_packet(packet, state)
    if text_only.forced(original):
        draft = {**draft, 'image': None, 'publication_variant': text_only.variant(original)}
        text_only.validate_candidate(original, draft, state)
        return store.save_review_input(job, original, draft, model.name), original, draft
    # A resumed image-bearing input retains its validated image. A revision invalidates
    # the previous pixel decision. An already typed text-only revision stays text-only.
    if packet['image'] is not None and previous is None:
        return store.save_review_input(job, packet, draft, model.name), packet, draft
    draft = {**draft, 'image': None}
    validate_draft(draft, original)
    job = store.save_review_input(job, original, draft, model.name)
    image = None
    if config.get('illustrations', True) and 'publication_variant' not in old_draft:
        try:
            image = article_first_image(deepcopy(draft), deepcopy(original), state, model)
        except (ImageConceptUnavailable, TimeoutError, ConnectionError):
            pass
    if image is None:
        packet = original
        draft = {**draft, 'publication_variant': text_only.variant(packet)}
    else:
        packet = {**original, 'image': image}
        packet.pop('image_note', None)
        draft = {**draft, 'image': image}
    text_only.validate_candidate(packet, draft, state)
    return store.save_review_input(job, packet, draft, model.name), packet, draft


def _review_candidate(store, job, config, config_path, model, packet, draft, optional):
    """At most one image refusal and one new, independent text-only decision."""
    from .explainers import validate_cited_sources
    validate_cited_sources(packet, draft)
    while True:
        current = load_config(config_path)
        if not current['enabled']:
            return job, packet, draft, None
        if optional and (not text_only.enabled(current, packet) or current['state_dir'] != config['state_dir']
                         or current['backend'] != config['backend']):
            raise ValueError('Optional publication settings changed during review')
        review = validate_review(model.call('reviewer', deepcopy(packet), deepcopy(draft)), draft)
        if optional:
            # Recheck both the selected asset and the original evidence after the model call.
            text_only.validate_candidate(packet, draft, config['state_dir'])
            if draft['image'] is None:
                text_only.original_packet(packet, config['state_dir'])
        if not optional or review.get('image_retryable') is not True:
            return job, packet, draft, review
        original = text_only.original_packet(packet, config['state_dir'])
        _archive_image_rejection(config, job, packet, draft, review)
        packet = original
        draft = {**draft, 'image': None, 'publication_variant': text_only.variant(packet)}
        text_only.validate_candidate(packet, draft, config['state_dir'])
        job = store.save_review_input(job, packet, draft, model.name)


def tick(config_path, model=None, now=None, _already_locked=False, target_job_id=None,
         image_backfill_limit=IMAGE_BACKFILL_LIMIT):
    config = load_config(config_path)
    if not config["enabled"]:
        return {"status": "stopped"}
    now = now or datetime.now(timezone.utc)
    with (nullcontext(True) if _already_locked else single_tick(config["state_dir"])) as locked:
        if not locked:
            return {"status": "busy"}
        with database(config["state_dir"]) as store:
            store.recover(config["max_attempts"])
            # A render interrupted after review resumes without another model call.
            if any(j["status"] == "approved" for j in store.articles()):
                backfilled = _run_image_backfill(config, store, config["state_dir"], model,
                                                 limit=image_backfill_limit)
                if backfilled:
                    return {"status": "rendered", "articles": render_site(
                        store, config["output_dir"], config["state_dir"]),
                            "image_backfilled": len(backfilled)}
                return {"status": "rendered", "articles": render_site(store, config["output_dir"], config["state_dir"])}
            job = store.claim(now.timestamp(), config["max_attempts"], target_job_id)
            if job is None:
                backfilled = _run_image_backfill(config, store, config["state_dir"], model,
                                                 limit=image_backfill_limit)
                if backfilled:
                    return {"status": "rendered", "articles": render_site(
                        store, config["output_dir"], config["state_dir"]),
                            "image_backfilled": len(backfilled)}
                return {"status": "idle"}
            if model is None:
                model = FixtureModel() if config["backend"] == "fixture" else hermes_model(config)
            try:
                packet = json.loads(job["packet"])
                try:
                    validate_packet(packet, now, config["max_source_age_hours"])
                except ValueError as error:
                    # 22 Nov 2026: a story admitted at ~47 h waited for an image, aged past
                    # the limit and was re-claimed as an ordinary retryable failure. A source
                    # that aged out can never become fresh again: retire it, never retry.
                    if "stale" not in str(error) or store.has_publication(job["id"]):
                        raise
                    store.retire_stale(job["id"], safe_error(error))
                    return {"status": "stale_retired", "id": job["id"]}
                draft = json.loads(job["draft"]) if job["draft"] else model.call("writer", packet)
                if not isinstance(draft, dict):
                    raise ValueError("Draft must be an object")
                if draft.get("withhold") is True:
                    reason = text(draft.get("reason"), "withholding reason", 2000)
                    store.finish_review(job["id"], {"approved": False, "reasons": [reason], "draft_sha256": None})
                    return {"status": "rejected", "id": job["id"]}
                if packet.get("kind") == "explainer":
                    draft = {**draft, "kind": "explainer"}
                # Fit an over-long headline into the SERP budget before the reviewer and the
                # illustration step see the draft; both use the final title.
                # A saved draft is reused on retry, so a too-short explainer must be repaired
                # here, before the image work, or every retry repeats the same failure.
                draft = repair_explainer_length(model, packet, draft)
                draft = repair_title(model, packet, draft)
                if packet.get('kind') in ('earnings', 'weekly-economy'):
                    if packet.get('kind') == 'earnings':
                        from .earnings import figure_check
                    else:
                        from .weekly_economy import figure_check
                    try:
                        figure_check(draft, packet)
                    except ValueError as figure_error:
                        # One bounded deterministic repair. The second comparison is final;
                        # a model review can never waive a numerical mismatch.
                        revised = model.call("reviser", packet, draft, context={
                            'figure_check': str(figure_error), 'correction_round': 1})
                        if not isinstance(revised, dict):
                            raise ValueError('Figure-check revision must be an object')
                        draft = repair_title(model, packet, revised)
                        figure_check(draft, packet)
                # Stop source-dependent copy before image work, including on retries.
                from .source_policy import check_copy
                if packet.get("fixture") is not True:
                    check_copy(packet, draft)
                optional = text_only.enabled(config, packet) and text_only.eligible(packet)
                if optional:
                    job, packet, draft = _optional_input(store, job, config, model, packet, draft)
                else:
                    # Keep the completed writing work across image-provider outages.
                    if 'publication_variant' in draft:
                        raise ValueError('Text-only publication is disabled for this input')
                    store.save_draft(job["id"], draft, model.name)
                # Understand the complete reviewed draft before searching for an image. The
                # classifier and provider tree must produce a reviewed relevant image.
                # Fixture packets are deliberately network-free; their model adapter is only a
                # contract test and must never make a provider or generation request.
                # The opt-in is scoped to verified text sources. Image-dependent sources
                # retain the full ranked path even when optional lookups are disabled.
                ranked = config.get("illustrations", True) or text_only.enabled(config)
                if not optional and ranked and not packet.get("fixture", False):
                    try:
                        prior_review = None
                        raw_prior_review = (job.get('review') if isinstance(job, dict)
                                            else job['review'])
                        if raw_prior_review:
                            try:
                                candidate_review = json.loads(raw_prior_review)
                                if candidate_review.get('image_retryable') is True:
                                    prior_review = candidate_review
                            except (TypeError, ValueError, AttributeError):
                                pass
                        illustration = article_first_image(
                            draft, packet, config["state_dir"], model,
                            classifier_feedback=prior_review)
                    except Exception as error:
                        illustration = None
                        # Preserve the exact classified refusal; never hide a parser/provider
                        # error behind a healthy-looking ready/image-pending loop.
                        raise ImagePending('Image pending: ' + safe_error(error) +
                                           '; publication withheld') from error
                    if illustration is not None:
                        # Drop the collection-time "no image" note: it must never coexist with
                        # an actual image, or the reviewer rightly reads the packet as
                        # self-contradictory.
                        packet = {k: v for k, v in packet.items() if k != "image_note"}
                        packet = {**packet, "image": illustration}
                        job = {**job, "packet": json.dumps(packet)}
                        store.save_packet(job["id"], packet)
                elif not optional and packet.get('image') and not packet.get('fixture', False):
                    # Retain the explicitly disabled legacy controller mode used by
                    # isolated migration tests. The live production config enables
                    # illustrations and always takes the ranked article-first path.
                    from .imagery import reviewed_image
                    try:
                        packet = {**packet, 'image': reviewed_image(
                            packet['image'], draft, config['state_dir'])}
                    except (ValueError, KeyError, RuntimeError, OSError):
                        packet = {**packet, 'image': None}
                    store.save_packet(job['id'], packet)
                if not optional:
                    draft["image"] = packet.get("image")
                    if not packet.get('fixture') and not draft['image']:
                        raise ImagePending('Image pending: no relevant reviewed candidate; publication withheld')
                    validate_draft(draft, packet)
                    store.save_draft(job["id"], draft, model.name)
                job, packet, draft, review = _review_candidate(
                    store, job, config, config_path, model, packet, draft, optional)
                if review is None:
                    return {"status": "stopped", "id": job["id"]}
                correction_round = 0
                while not review['approved'] and review.get('image_retryable') is not True:
                    archive_rejection(config['state_dir'], job['id'], packet, draft, review,
                                      correction_round)
                    # A missing fixable field is deliberately the legacy, fail-closed case.
                    if (review.get('fixable') is not True or
                            correction_round >= MAX_CORRECTION_ROUNDS):
                        break
                    correction_round += 1
                    revised = model.call('reviser', deepcopy(packet), deepcopy(draft), context={
                        'review': review, 'correction_round': correction_round})
                    if not isinstance(revised, dict):
                        raise ValueError('Revised draft must be an object')
                    if packet.get('kind') == 'explainer':
                        revised = {**revised, 'kind': 'explainer'}
                    revised = repair_title(model, packet, revised)
                    if packet.get("fixture") is not True:
                        check_copy(packet, revised)
                    if packet.get('kind') in ('earnings', 'weekly-economy'):
                        if packet.get('kind') == 'earnings':
                            from .earnings import figure_check
                        else:
                            from .weekly_economy import figure_check
                        figure_check(revised, packet)
                    if optional:
                        job, packet, revised = _optional_input(
                            store, job, config, model, packet, revised, previous=draft)
                    elif ranked and not packet.get("fixture", False):
                        # Image reviews are bound to the exact article text, so a corrected
                        # article needs its image chosen and pixel-reviewed again.
                        try:
                            illustration = article_first_image(revised, packet, config["state_dir"], model)
                        except Exception as error:
                            raise ImagePending('Image pending after correction: ' + safe_error(error)) from error
                        if illustration is None:
                            raise ImagePending('Image pending after correction: no reviewed candidate')
                        packet = {**{k: v for k, v in packet.items() if k != "image_note"}, "image": illustration}
                        job = {**job, "packet": json.dumps(packet)}
                        store.save_packet(job["id"], packet)
                        revised = {**revised, "image": illustration}
                    validate_draft(revised, packet)
                    draft = revised
                    if not optional:
                        store.save_draft(job['id'], draft, model.name)
                    job, packet, draft, review = _review_candidate(
                        store, job, config, config_path, model, packet, draft, optional)
                    if review is None:
                        return {'status': 'stopped', 'id': job['id']}
                if optional:
                    store.finish_review(job['id'], review, expected=job)
                elif review.get('image_retryable') is True:
                    # Preserve the required-image queue for both an initial
                    # image refusal and one following the last text revision.
                    _defer_image_only_rejection(store, config, job, packet, draft, review, model)
                else:
                    store.finish_review(job['id'], review)
            except ReviewInputChanged:
                # A stale review must never overwrite the new owner's state, even as a failure.
                return {'status': 'review_input_changed', 'id': job['id']}
            except ImagePending as error:
                store.defer_image(job['id'], now.timestamp(), max(900, config['retry_seconds']), str(error))
                return {'status': 'image_pending', 'id': job['id'], 'retryable': True}
            except ModelUnavailable as error:
                # The model is down, not the story: refund the attempt and wait 15 min.
                # Without this a login outage marked every new story failed (7 Nov 2026).
                store.defer_model_unavailable(job['id'], now.timestamp(), max(900, config['retry_seconds']),
                                              safe_error(error))
                return {'status': 'model_unavailable', 'id': job['id'], 'retryable': True}
            except (ValueError, TypeError, KeyError, RuntimeError, OSError, subprocess.SubprocessError) as error:
                # Record a bounded, redacted message: a bare class name made every
                # failure undisagnosable, while raw provider output may hold secrets.
                store.fail(job["id"], now.timestamp(), config["max_attempts"],
                           config["retry_seconds"], safe_error(error))
                return {"status": store.get(job["id"])["status"], "id": job["id"], "error": safe_error(error)}
            if not review["approved"]:
                return {"status": "rejected", "id": job["id"]}
            if not load_config(config_path)["enabled"]:
                return {"status": "stopped", "id": job["id"]}
            # Rendering exceptions leave the approved record for the next local tick.
            count = render_site(store, config["output_dir"], config["state_dir"])
            return {"status": "rendered", "id": job["id"], "articles": count, "adapter": model.name}
