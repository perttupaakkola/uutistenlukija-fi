#!/usr/bin/env python3
"""Read-only replay of captured ePressi releases; never collect, admit or publish."""
import argparse
from datetime import datetime, timedelta, timezone
import gzip
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from news_mvp.official_additional import _epressi_parts, Meta, sports_federation


def audit(captures, now, database=None):
    root=Path(captures).resolve().parent
    records=json.loads(Path(captures).read_text());known={}
    if database:
        with sqlite3.connect(Path(database).resolve().as_uri()+'?mode=ro',uri=True) as db:
            known={url:status for url,status in db.execute(
                "SELECT source_url,status FROM jobs WHERE source_url LIKE 'https://www.epressi.com/%'")}
    rows=[]
    for record in records:
        raw=gzip.decompress((root/record['file']).read_bytes())
        if hashlib.sha256(raw).hexdigest()!=record['sha256']:raise ValueError('Capture hash mismatch')
        meta=Meta();meta.feed(raw.decode());published=datetime.fromisoformat(meta.one('article:published_time'))
        if not now-timedelta(days=14)<=published<=now:continue
        row={key:record[key] for key in ('url','sha256','title','publisher')}
        row.update(published_at=published.isoformat(),stored_status=known.get(record['url']),
                   sports=sports_federation(record['publisher']),kept=False,
                   fresh_48h=0<=(now-published).total_seconds()<=48*3600)
        try:
            fields,_,_,reason=_epressi_parts(raw,record['url'],now)
            row.update(kept=True,reason=reason,characters=len(fields['text']))
        except ValueError as error:row['reason']=str(error)
        rows.append(row)
    rows.sort(key=lambda row:(row['published_at'],row['url']))
    return dict(as_of=now.isoformat(),start=(now-timedelta(days=14)).isoformat(),
        mode='read-only; kept means source/news eligibility, not editorial approval or admission',
        captures=len(rows),kept=sum(r['kept'] for r in rows),refused=sum(not r['kept'] for r in rows),
        fresh_kept=sum(r['kept'] and r['fresh_48h'] for r in rows),rows=rows)


def report(data):
    lines=['# ePressi: 14-day read-only dry run','',
        f"Window: {data['start']} – {data['as_of']}. {data['captures']} captured releases; "
        f"{data['kept']} source-eligible, {data['refused']} refused. "
        f"Only {data['fresh_kept']} eligible releases are also within 48 hours at the end of the window.",'',
        '“Kept” is permission/news eligibility only. No model calls, drafts, admissions, publication, '
        'quarantine changes or production writes. Normal consequence ranking, fact check and quality '
        'review still apply; at most one sports admission per rolling 24 hours, within the existing '
        'five-story cap. Stronger domestic/economic candidates rank first; ties prefer them too.','',
        '| Published | Release / publisher | Source decision | Fresh ≤48 h | Stored job |',
        '|---|---|---|---|---|']
    for row in data['rows']:
        lines.append(f"| {row['published_at']} | [{row['title']}]({row['url']}) · {row['publisher']} | "
            f"{'Kept' if row['kept'] else 'Refused'}: {row['reason']} | "
            f"{'yes' if row['fresh_48h'] else 'no'} | {row['stored_status'] or '—'} |")
    return '\n'.join(lines)+'\n'


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--captures',required=True);parser.add_argument('--now',required=True)
    parser.add_argument('--database');parser.add_argument('--output',required=True)
    args=parser.parse_args();now=datetime.fromisoformat(args.now)
    if now.tzinfo is None:parser.error('--now requires a timezone')
    output=Path(args.output).resolve()
    if args.database and output.is_relative_to(Path(args.database).resolve().parent):
        parser.error('Output must be outside production state')
    result=audit(args.captures,now,args.database)
    output.with_suffix('.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
    output.with_suffix('.md').write_text(report(result))
    print(f"{result['captures']} releases; kept={result['kept']}, refused={result['refused']}, fresh-kept={result['fresh_kept']}")


if __name__=='__main__':main()
