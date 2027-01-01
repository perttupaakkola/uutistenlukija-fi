"""A reader for releases that the picker's word rules do not understand.

consequence.assess() knows news by lists of Finnish words. A release worded in a way nobody had listed
scored 0 and was dropped without a trace; from 22 to 30 Dec 2026 that hid a missile, airspace
violations, data breaches and unsafe tap water, and each was repaired by adding more words. On 88 real
releases the rules of 22 Dec found 10 of 41 news stories; the same rules with this reader found 36.

The reader can only ADD a story the rules gave no meaning to. It never lifts a police hold, a headline
hold, a duplicate, an expired deadline or a daily limit, and the writer and reviewer still check the
story. If the model does not answer, the rules decide alone, as before.
"""
import json
import re
from dataclasses import replace
from datetime import timedelta

from . import consequence
from .editorial import digest, timestamp

BATCH = 8
CHARS = 4000
TIMEOUT = 150
KEEP = 7 * 86400
RETRY = 1800  # a release the reader failed to read gets another try after this ...
TRIES = 3  # ... until it has failed this many times; then it waits like any held release
VERDICTS = ("news", "not_news", "unsure")
SENSITIVE = ("child", "sexual", "family_violence", "self_harm", "private_person", "accused_person", "unconfirmed")
OVER = ("over", "background")
# Structured notices have exact rules of their own; there is no prose to misunderstand.
STRUCTURED = ("fmi-warnings", "fintraffic-traffic", "stat", "earnings", "weekly-economy", "nasa-modis")


def enabled(config):
    return (config.get("story_reader") or {}).get("enabled") is True


def _table(store):
    with store.db:
        store.db.execute("""CREATE TABLE IF NOT EXISTS story_readings (
            text_sha256 TEXT PRIMARY KEY, read_at REAL NOT NULL, url TEXT NOT NULL, reading TEXT NOT NULL)""")


def _key(packet):
    source = packet["sources"][0]
    return digest([source.get("title", ""), source.get("text", "")])


def unread(packet, decision):
    """Only a release the rules could not place: no score, or a body word that sounded sensitive."""
    provider = (packet.get("publication_basis") or {}).get("provider")
    if packet.get("fixture") or packet.get("kind") == "explainer" or provider in STRUCTURED or decision.eligible:
        return False
    if decision.rejection:
        return (decision.rejection == "sensitive-or-unverified" and not consequence.is_police(provider)
                and not consequence.hold(packet["sources"][0].get("title", "")))
    return decision.total < 5


def _squash(text):
    return re.sub(r"\s+", " ", str(text).replace("\u00ad", "")).strip().casefold()


def check(row, packet):
    """Turn one answer into a reading, or raise ValueError. The quote must stand in the release."""
    if not isinstance(row, dict) or row.get("verdict") not in VERDICTS or row.get("language") not in ("fi", "sv", "en", "other"):
        raise ValueError("Unknown story reading")
    reading = {"verdict": row["verdict"], "language": row["language"], "status": str(row.get("status", ""))[:20]}
    for name in ("reach", "urgency", "usefulness"):
        if type(row.get(name)) is not int or not 0 <= row[name] <= 2:
            raise ValueError("Story reading outside its scale")
        reading[name] = row[name]
    if not isinstance(row.get("sensitive"), list) or type(row.get("already_told")) is not bool:
        raise ValueError("Incomplete story reading")
    # A label the code does not know is kept, and holds the story like a known one.
    reading["sensitive"] = [str(x)[:40] for x in row["sensitive"]]
    reading["already_told"] = row["already_told"]
    reading["why"] = re.sub(r"\s+", " ", str(row.get("why", "")))[:160]
    source = packet["sources"][0]
    quote = _squash(row.get("quote", ""))
    reading["proved"] = len(quote) >= 20 and quote in _squash(source.get("title", "") + " " + source.get("text", ""))
    return reading


def read(store, model, packets, now, recent=()):
    """Read at most BATCH releases that have no reading yet, in one call. Returns how many were read."""
    _table(store)
    with store.db:
        store.db.execute("DELETE FROM story_readings WHERE read_at<?", (now - KEEP,))
    known = {row[0] for row in store.db.execute("SELECT text_sha256 FROM story_readings")}
    todo = {}
    for packet in packets:
        if _key(packet) not in known:
            todo.setdefault(_key(packet), packet)
    todo = list(todo.items())[:BATCH]
    if not todo:
        return 0
    request = {"already_published": list(recent), "releases": [
        {"n": n, "publisher": p["sources"][0].get("publisher", ""), "title": p["sources"][0].get("title", ""),
         "text": re.sub(r"\s+", " ", p["sources"][0].get("text", ""))[:CHARS]}
        for n, (_, p) in enumerate(todo, 1)]}
    answer = model.call("story_reader", request)
    rows = answer.get("readings")
    if not isinstance(rows, list):
        raise ValueError("Story reader gave no readings")
    by_number = {r["n"]: r for r in rows if isinstance(r, dict) and type(r.get("n")) is int}
    done, bad = 0, 0
    for n, (key, packet) in enumerate(todo, 1):
        try:
            reading = check(by_number.get(n), packet)
        except ValueError:
            bad += 1  # one unusable answer must not cost the others theirs
            continue
        with store.db:
            store.db.execute("INSERT OR REPLACE INTO story_readings VALUES (?,?,?,?)",
                             (key, now, packet["sources"][0].get("url", ""), json.dumps(reading, ensure_ascii=False)))
        done += 1
    if bad:
        raise ValueError(f"Story reader left {bad} of {len(todo)} releases without a usable answer")
    return done


def reading(store, packet):
    _table(store)
    row = store.db.execute("SELECT reading FROM story_readings WHERE text_sha256=?", (_key(packet),)).fetchone()
    return json.loads(row[0]) if row else None


def apply(store, packet, decision):
    """The rules' decision, or an eligible one when the reader understood what they could not."""
    if not unread(packet, decision):
        return decision
    seen = reading(store, packet)
    if not seen or seen["verdict"] != "news" or not seen["proved"] or seen["already_told"]:
        return decision
    score = seen["reach"] + seen["urgency"] + seen["usefulness"]
    # A word rule that already found the text sensitive needs a reading with nothing sensitive in it.
    if (seen["language"] != "fi" or seen["status"] in OVER or seen["sensitive"]
            or not seen["reach"] or not seen["usefulness"] or score < 4):
        return decision
    return replace(decision, audience=(seen["reach"], "Readers the release concerns"),
                   pressure=(seen["urgency"], "How new or pressing it is"),
                   addition=(seen["usefulness"], "Concrete detail in the release"),
                   action=(max(0, 5 - score), "Counts as news when read in full"),
                   consequence="Story reader: " + seen["why"], rejection="")


def recent_titles(store, now, days=4):
    """Our own latest headlines, so that a repeat release is recognised whatever its wording."""
    since = (now - timedelta(days=days))
    titles = []
    for created_at, draft in store.db.execute(
            "SELECT created_at,draft FROM jobs WHERE draft IS NOT NULL AND status NOT IN ('rejected','failed') "
            "AND created_at>=? ORDER BY created_at DESC LIMIT 40", ((since - timedelta(days=1)).date().isoformat(),)):
        try:
            if timestamp(created_at) >= since:
                titles.append(json.loads(draft)["title"])
        except (KeyError, TypeError, ValueError):
            continue
    return titles
