"""Private selection state, independent of signed packets and source failure backoff."""
import json
from dataclasses import asdict
from datetime import datetime, timedelta, timezone

from . import consequence, story_reader
from .editorial import timestamp


# Declined releases that do not use one of the day's places; the bound keeps model calls limited.
DECLINED_FREE = 2


def _declined(status, review):
    if status != "rejected" or not review:
        return False
    try:
        return json.loads(review).get("draft_sha256", "") is None
    except (AttributeError, TypeError, ValueError):
        return False


def limits(store, config, now):
    """Count all outcomes in (now - 24h, now], including retries' original slots.

    A story the writer declined before writing gives its place to the next one, at most DECLINED_FREE
    times in 24 h: on 26 and 27 Dec 2026 a declined release left the paper one story short each day.
    """
    reviewed = config.get("discovery", {}).get("family") == "news-reviewed-v2"
    cap = config.get("max_new_per_day")
    if reviewed:
        cap = min(cap or 5, 5)
    if cap is None:
        return False, False
    current = datetime.fromtimestamp(now, timezone.utc)
    local = current.astimezone(consequence.HELSINKI)
    since = current - timedelta(hours=24)
    rolling = routine = declined = 0
    # Narrow the scan, then compare actual instants (offsets, DST, microseconds).
    rows = store.db.execute("SELECT created_at,packet,status,review FROM jobs WHERE created_at>=?",
                            ((since.date() - timedelta(days=1)).isoformat(),))
    for created_at, packet, status, review in rows:
        created = timestamp(created_at)
        if not since < created <= current:
            continue
        try:
            if json.loads(packet).get("fixture") is True:
                continue
        except (AttributeError, TypeError, ValueError):
            pass
        if declined < DECLINED_FREE and _declined(status, review):
            declined += 1
            continue
        rolling += 1
        if created.astimezone(consequence.HELSINKI).date() == local.date():
            routine += 1
    return rolling >= cap, local.hour < 15 and routine >= 3


def available(store, config, now):
    if any(limits(store, config, now)):
        return False
    cap = config.get("migration_publication_limit")
    if cap is not None and config.get("authorization_mode", "migration") == "migration":
        return store.db.execute("SELECT count(*) FROM publications WHERE status='deployed'").fetchone()[0] < cap
    return True


def unread_tries(store):
    """How many times in a row the story reader has failed on each release."""
    return {row[0]: json.loads(row[1]).get("unread_tries", 0) for row in store.db.execute(
        "SELECT identity,detail FROM editorial_selection WHERE outcome='held'")}


def recent_holds(store, now):
    """Give alternate feed entries a turn. A hold is neither a failure nor a job.

    A release that nobody has read, because the reader failed, was not judged and comes back sooner.
    """
    with store.db:
        store.db.execute("""CREATE TABLE IF NOT EXISTS editorial_selection (
            identity TEXT PRIMARY KEY, checked REAL NOT NULL, outcome TEXT NOT NULL,
            url TEXT NOT NULL, detail TEXT NOT NULL)""")
        store.db.execute("DELETE FROM editorial_selection WHERE outcome!='admitted' AND checked<?",
                         (now - 7 * 86400,))
    held = set()
    for url, checked, raw in store.db.execute(
            "SELECT url,checked,detail FROM editorial_selection WHERE outcome='held' AND checked>?",
            (now - 6 * 3600,)):
        detail = json.loads(raw)
        if (detail.get("reason") == "unread" and detail.get("unread_tries", 0) < story_reader.TRIES
                and checked <= now - story_reader.RETRY):
            continue
        held.add(url)
    return held


def record(store, identity, url, now, outcome, decision=None, reason="", unread_tries=0):
    detail = {}
    if decision:
        detail = dict(asdict(decision), score=decision.total)
        reason = reason or decision.rejection or ("below-threshold" if not decision.eligible else "")
    if reason:
        detail["reason"] = reason
    if unread_tries:
        detail["unread_tries"] = unread_tries
    with store.db:
        store.db.execute("""INSERT OR REPLACE INTO editorial_selection
                         (identity,checked,outcome,url,detail) VALUES (?,?,?,?,?)""",
                         (identity, now, outcome, url, json.dumps(detail, ensure_ascii=False)))


def inventory(store):
    """Combine the existing URL/title exclusions and event scan in a single pass."""
    from .official_additional import (press_wire_body_key, press_wire_generic_title,
                                      press_wire_title_key)
    excluded, events = set(), set()
    rows = store.db.execute(
        "SELECT j.packet,j.source_url,j.story_key,j.status,p.status FROM jobs j "
        "LEFT JOIN publications p ON j.id=p.job_id")
    for raw, url, story_key, status, publication in rows:
        terminal = status in ("rejected", "failed") or publication in ("deployed", "failed")
        if terminal:
            # Individual FMI keys remain distinct despite their shared source URL.
            excluded.update((url, story_key))
        try:
            packet = json.loads(raw)
            if packet.get("fixture") is True:
                continue
            if terminal:
                for source in packet.get("sources", []):
                    if isinstance(source.get("title"), str):
                        excluded.add("title:" + press_wire_title_key(source["title"]))
                        if (press_wire_generic_title(source["title"])
                                and isinstance(source.get("text"), str)):
                            excluded.add("body:" + press_wire_body_key(source["text"]))
            key = consequence.event_key(packet)
            # An incident whose first story never appeared may still be told from another source.
            if key and not (key[1] == "state-incident" and
                            (status in ("rejected", "failed") or publication == "failed")):
                events.add(key)
        except (AttributeError, KeyError, TypeError, ValueError):
            continue
    return excluded, events


def headline_hold(recipe):
    title = recipe.get("_headline") or recipe.get("title") or ""
    if consequence.is_police(recipe.get("provider")) and consequence.police_event(title):
        return ""  # the full text is still checked by assess()
    return consequence.hold(title)


POLICE_PER_DAY = 2


def police_available(store, packet, now):
    """At most two police stories in 24 h: the paper is a broad one, not a crime page."""
    if not consequence.is_police((packet.get('publication_basis') or {}).get('provider')):
        return True
    current = datetime.fromtimestamp(now, timezone.utc)
    since = current - timedelta(hours=24)
    count = 0
    for created_at, raw in store.db.execute(
            'SELECT created_at,packet FROM jobs WHERE created_at>=?',
            ((since.date() - timedelta(days=1)).isoformat(),)):
        prior = json.loads(raw)
        count += (prior.get('fixture') is not True and since < timestamp(created_at) <= current and
                  consequence.is_police((prior.get('publication_basis') or {}).get('provider')))
    return count < POLICE_PER_DAY


BREACH_PER_DAY = 2


def breach_available(store, packet, now):
    """At most two breach stories in 24 h. In December 2026 one supplier's breach (Basware) was reported
    by a dozen cities and welfare areas, each in a release of its own that is news where it lives."""
    if not consequence.breach_story(packet):
        return True
    current = datetime.fromtimestamp(now, timezone.utc)
    since = current - timedelta(hours=24)
    count = 0
    for created_at, raw in store.db.execute(
            'SELECT created_at,packet FROM jobs WHERE created_at>=?',
            ((since.date() - timedelta(days=1)).isoformat(),)):
        prior = json.loads(raw)
        count += (prior.get('fixture') is not True and since < timestamp(created_at) <= current and
                  bool(consequence.breach_story(prior)))
    return count < BREACH_PER_DAY


def routine_weather(packet):
    """A yellow FMI notice. Orange and red warnings are never limited."""
    if (packet.get('publication_basis') or {}).get('provider') != 'fmi-warnings':
        return False
    return not consequence.is_severe_fmi((packet.get('sources') or [{}])[0], packet)


def weather_available(store, packet, now):
    """At most one yellow notice in 24 h: on 27 Dec 2026 three of them, each for a later day, took
    three of the five daily stories while a fatal crash waited. The day's forecast is on its own page."""
    if not routine_weather(packet):
        return True
    current = datetime.fromtimestamp(now, timezone.utc)
    since = current - timedelta(hours=24)
    for created_at, raw in store.db.execute(
            'SELECT created_at,packet FROM jobs WHERE created_at>=?',
            ((since.date() - timedelta(days=1)).isoformat(),)):
        prior = json.loads(raw)
        if (prior.get('fixture') is not True and since < timestamp(created_at) <= current
                and routine_weather(prior)):
            return False
    return True


def sports_packet(packet):
    from .official_additional import sports_federation
    basis = packet.get('publication_basis') or {}
    sources = packet.get('sources') or [{}]
    return (basis.get('provider') == 'epressi' and
            sports_federation(sources[0].get('publisher', '').removesuffix(' / ePressi')))


def sports_available(store, packet, now):
    """Reserve at most one sports admission in 24 h, counting failed/retried slots."""
    if not sports_packet(packet):
        return True
    current = datetime.fromtimestamp(now, timezone.utc)
    since = current - timedelta(hours=24)
    for created_at, raw in store.db.execute(
            'SELECT created_at,packet FROM jobs WHERE created_at>=?',
            ((since.date() - timedelta(days=1)).isoformat(),)):
        prior = json.loads(raw)
        if (prior.get('fixture') is not True and since < timestamp(created_at) <= current
                and sports_packet(prior)):
            return False
    return True


def spent_limit(store, packet, now):
    """The daily limit that refuses this story now, or ''."""
    for name, available in (("sports", sports_available), ("weather", weather_available),
                            ("police", police_available), ("breach", breach_available)):
        if not available(store, packet, now):
            return name + "-daily-limit"
    return ""


def rank(candidates):
    # Equal scores go to the story with more time pressure: on 30 Dec 2026 a breach that had closed a
    # town's service (2) lost to a finished search (1) only because of the feed order. Stable ties
    # after that preserve reviewed source rotation. An explainer has no priority
    # over a stronger ordinary packet and can never bypass the same threshold.
    return sorted(candidates, key=lambda row: (-(row[0].total if row[0] else 0),
                                                sports_packet(row[1]),
                                                -(row[0].pressure[0] if row[0] else 0)))
