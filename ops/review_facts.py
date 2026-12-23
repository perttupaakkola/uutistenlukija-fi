#!/usr/bin/env -S -u PYTHONPATH /home/pertt/.hermes/hermes-agent/venv/bin/python -B
"""Second, reviewed copy of official figures that readers rely on.

The guides compute their totals from these data files, so a missing town or a mistyped date
makes the page and its tests agree with each other and still be wrong. The reviewed copy is
the independent side of that comparison (tests/test_reviewed_facts.py).

After checking a change against the official source:
    ops/review_facts.py --reason "Kela moved the May 2027 payment, kela.fi, checked 3.1.2027"
It prints every changed row. Read them before committing.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
REVIEWED = ROOT / 'tests/fixtures/reviewed_facts.json'
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def current():
    from news_mvp import calendar_feed
    data = lambda name: json.loads((ROOT / 'data' / name).read_text(encoding='utf-8'))
    facts = {
        'kuntavero_2027': {r['kunta']: [r['kuntanumero'], r['maakuntanumero'], r['asukasluku'],
                                        str(r['v2026']), str(r['v2027'])]
                           for r in data('kuntavero_2027.json')},
        'hiihtoloma_2027': {r['kunta']: [r['viikko'], r['talviloma'], r['kevat_alkaa'],
                                         r['lukuvuosi_paattyy'], r['lahde_url']]
                            for r in data('hiihtoloma_2027.json')},
        'kuun_vaiheet': {p['at']: p['phase'] for p in data('moon_phases_2026_2027.json')['phases']},
    }
    for name, events in (('kela_2026', calendar_feed.KELA_2026_EVENTS),
                         ('kela_2027', calendar_feed.KELA_EVENTS),
                         ('pyhapaivat', calendar_feed.EVENTS)):
        days = {}
        for event in events:
            days.setdefault(event[0].isoformat(), []).append(event[1])
        facts[name] = {day: sorted(labels) for day, labels in sorted(days.items())}
    return facts


def differences(reviewed, now):
    lines = []
    for name in sorted(set(reviewed) | set(now)):
        old, new = reviewed.get(name, {}), now.get(name, {})
        for key in sorted(set(old) | set(new)):
            if old.get(key) != new.get(key):
                lines.append(f'{name} / {key}: {old.get(key, "(not there)")} -> {new.get(key, "(missing)")}')
    return lines


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reason', required=True, help='what was checked, where and when')
    reason = parser.parse_args().reason.strip()
    if len(reason) < 20:
        parser.error('name the official source and the date it was checked')
    saved = json.loads(REVIEWED.read_text(encoding='utf-8')) if REVIEWED.is_file() else {'facts': {}, 'reviews': []}
    now = current()
    changed = differences(saved['facts'], now)
    if not changed:
        print('No changes')
        return
    print('\n'.join(changed))
    saved['reviews'].append({'at': datetime.now(timezone.utc).date().isoformat(), 'rows': len(changed), 'reason': reason})
    saved['facts'] = now
    REVIEWED.write_text(json.dumps(saved, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main()
