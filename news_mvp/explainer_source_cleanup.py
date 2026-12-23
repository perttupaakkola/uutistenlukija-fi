"""Read-only operator inventory for removal of unused public source-list entries.

The renderer projects only cited sources. The existing guarded site-refresh path
publishes that correction without editing immutable job/packet/review records or
introducing an article modification date. This module never executes that command.
"""
import argparse
import json
from pathlib import Path
import sqlite3

from .editorial import digest
from .explainers import cited_sources
from .site import article_path


def plan(database):
    with sqlite3.connect('file:' + str(Path(database).resolve()) + '?mode=ro', uri=True) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute("""SELECT j.* FROM jobs j JOIN publications p ON p.job_id=j.id
            WHERE p.status='deployed' AND j.status='rendered' ORDER BY j.created_at,j.id""")
        result = []
        for row in rows:
            job = dict(row)
            packet, draft = (json.loads(job[key]) for key in ('packet', 'draft'))
            if packet.get('kind') != 'explainer':
                continue
            retained = cited_sources(packet, draft)
            used = {source['id'] for source in retained}
            removed = [source['id'] for source in packet['sources'] if source['id'] not in used]
            if not removed:
                continue
            result.append({'job_id': job['id'], 'route': '/' + article_path(job),
                           'title': draft['title'], 'published': job['created_at'],
                           'packet_sha256': digest(packet), 'draft_sha256': digest(draft),
                           'retained': sorted(used), 'removed': removed,
                           'removed_sources': [{key: source[key] for key in ('id', 'title', 'url')}
                                               for source in packet['sources'] if source['id'] not in used],
                           'operator_review_required': len(retained) < 2})
    return {'operation': 'public-source-list-projection', 'changes_manuscript': False,
            'changes_dates': False, 'affected': result,
            'fewer_than_two': [row['job_id'] for row in result if row['operator_review_required']],
            'operator_command_not_executed':
                'env -u PYTHONPATH /home/pertt/.hermes/hermes-agent/venv/bin/python -B '
                '-m news_mvp site-refresh --config /home/pertt/work/uutistenlukija/config.json'}


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--database', type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(plan(args.database), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
