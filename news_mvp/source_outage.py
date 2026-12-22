"""Bounded retry for a source whose server is down.

NASA MODIS refused every connection worldwide from 29 Oct 2026; discovery still asked it on
every tick 54 days later and logged the same failure each time. A source that has been
unreachable for a day is asked again only every few hours until it answers. The record is
kept in the state directory so the monitor can name a long outage.

Only a server that does not answer counts (refused, timed out, 5xx). A page that answers with
something we refuse is our problem to look at, so it is never paused.
"""
import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

FILE = 'source-outages.json'
GRACE = timedelta(hours=24)
RETRY = timedelta(hours=6)
UNREACHABLE = re.compile(
    r'^(?:URLError|ConnectionRefusedError|ConnectionResetError|TimeoutError|RemoteDisconnected)\b'
    r'|^HTTPError: HTTP Error 5\d\d\b')


def load(state_dir):
    try:
        data = json.loads((Path(state_dir) / FILE).read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(state_dir, data):
    path = Path(state_dir) / FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, indent=1, sort_keys=True) + '\n')
    os.replace(tmp, path)


def _stamp(value):
    stamp = datetime.fromisoformat(value)
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)


def paused(state_dir, provider, now):
    """True while a long outage is waiting for its next bounded retry."""
    if not state_dir:
        return False
    row = load(state_dir).get(provider)
    try:
        return bool(row) and now - _stamp(row['since']) >= GRACE and \
            timedelta(0) <= now - _stamp(row['tried']) < RETRY
    except (KeyError, TypeError, ValueError):
        return False


def record(state_dir, provider, now, failures):
    """Remember an unreachable server, or forget it as soon as the source answers."""
    if not state_dir:
        return
    data = load(state_dir)
    down = [f for f in failures if UNREACHABLE.search(f)]
    if down:
        old = data.get(provider) if isinstance(data.get(provider), dict) else {}
        data[provider] = {'since': old.get('since') or now.isoformat(),
                          'tried': now.isoformat(), 'error': down[0][:200]}
    elif provider in data:
        del data[provider]
    else:
        return
    _save(state_dir, data)
