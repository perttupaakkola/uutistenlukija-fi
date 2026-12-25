"""Major press-wire releases seen in any feed, kept until a round can open them.

24 Dec 2026: a story slot opened at 17:54 UTC, the clock had that round read ePressi's sports
feed, and the Border Guard's airspace report in the general feed was not looked at. The general
feeds hold only the newest 20-25 releases, so on a working day a major one is gone within hours,
while the daily story cap can keep rounds from searching at all for longer than that.

So every feed that is read leaves its major items here, and a round that may not search reads the
two general feeds instead (at most every 30 minutes). Feed text only decides which page is opened
first; it is never evidence for publication.
"""
import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

FILE = 'wire-majors.json'
WATCH_EVERY = timedelta(minutes=30)
MAX_AGE = timedelta(hours=48)
WIRES = ('sttinfo', 'epressi')


def turn(now, size):
    """Whose turn it is: one step per 15-minute round, plus one per day.

    The cap frees a slot 24 hours after it was used, and a day is 96 rounds, so with the bare
    clock a slot met the same feed every day. 97 steps a day is prime: every turn comes round.
    """
    rounds = int(now.timestamp() // 900)
    return (rounds + rounds // 96) % size


def _load(state_dir):
    try:
        data = json.loads((Path(state_dir) / FILE).read_text(encoding='utf-8'))
        if isinstance(data, dict) and isinstance(data.get('items'), dict):
            return data
    except (OSError, ValueError):
        pass
    return {'watched': 0, 'items': {}}


def _save(state_dir, data):
    path = Path(state_dir) / FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + '\n',
                         encoding='utf-8')
    os.replace(temporary, path)


def _fresh(published, now):
    return timedelta(0) <= now - datetime.fromtimestamp(published, timezone.utc) <= MAX_AGE


def remember(state_dir, provider, rows, now):
    """Keep the major ones of (url, title, lead, published) rows; returns how many are new."""
    from .consequence import wire_rank
    major = {url: [provider, title, lead, published.timestamp()]
             for url, title, lead, published in rows if wire_rank(title, lead)}
    if not state_dir:
        return 0
    data = _load(state_dir)
    kept = {url: row for url, row in data['items'].items() if _fresh(row[3], now)}
    new = len(set(major) - set(kept))
    if new or len(kept) != len(data['items']):
        _save(state_dir, dict(data, items={**kept, **major}))
    return new


def recall(state_dir, provider, spec, now, excluded=()):
    """Remembered (url, title, lead) rows this round may still open."""
    if not state_dir:
        return []
    return [(url, title, lead)
            for url, (wire, title, lead, published) in sorted(_load(state_dir)['items'].items())
            if wire == provider and _fresh(published, now) and url not in excluded
            and 'url:' + url not in excluded and re.fullmatch(spec['article_pattern'], url)]


def watch(config, now=None):
    """Read the general feeds in a round that may not search. Never stops the round.

    One police feed is read as well, each in its turn, so that a refused one has a copy of the last hours.
    An unreachable feed is reported by the next searching round, which asks the same address.
    """
    from . import official
    from .official_additional import WIRE_ROWS, wire_watch_index
    state_dir = config.get('state_dir')
    if not state_dir:
        return
    now = now or datetime.now(timezone.utc)
    data = _load(state_dir)
    if 0 <= now.timestamp() - data.get('watched', 0) < WATCH_EVERY.total_seconds():
        return
    police = (int(data.get('police', -1)) + 1) % len(official.POLICE_PROVIDERS)
    _save(state_dir, dict(data, watched=now.timestamp(), police=police))
    for provider in WIRES:
        spec = official.policy()['providers'][provider]
        try:
            raw = official.response(wire_watch_index(provider, spec), spec['hosts'])
            remember(state_dir, provider, WIRE_ROWS[provider](raw, spec, now), now)
        except (OSError, ValueError):
            continue
    provider = official.POLICE_PROVIDERS[police]
    try:
        official.police_feed(provider, official.policy()['providers'][provider], state_dir, now)
    except (OSError, ValueError):
        pass
