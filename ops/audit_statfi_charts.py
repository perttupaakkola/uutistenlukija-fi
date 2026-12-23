#!/usr/bin/env python3
"""Read-only inventory of published StatFi charts; renders only to explicit scratch."""
import argparse
import gzip
import json
from pathlib import Path
import sqlite3
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from news_mvp.editorial import digest
from news_mvp.release_contract import verify_intake
from news_mvp.statfi_charts import evidence, render, NoChart, fi, VERSION


def published(state):
    with sqlite3.connect((Path(state)/'jobs.sqlite').resolve().as_uri()+'?mode=ro', uri=True) as db:
        db.row_factory = sqlite3.Row
        return [dict(r) for r in db.execute(
            "SELECT j.* FROM jobs j JOIN publications p ON p.job_id=j.id "
            "WHERE p.status='deployed' AND j.source_url LIKE 'https://stat.fi/fi/julkaisu/%' "
            "ORDER BY j.created_at")]


def audit(state, scratch, *, cohort=None):
    scratch = Path(scratch).resolve(); state = Path(state).resolve()
    if scratch.is_relative_to(state):
        raise ValueError('Audit output must be outside production state')
    scratch.mkdir(parents=True, exist_ok=True)
    results = []
    for i, row in enumerate(published(state) if cohort is None else cohort):
        packet, draft = json.loads(row['packet']), json.loads(row['draft'])
        result = dict(index=i, job_id=row['id'], title=draft['title'], source_url=row['source_url'],
                      chart=False, reason='', previous_ai=packet.get('image',{}).get('generated') is True)
        try:
            # This reconstructs the article's original immutable HTML/rights capture,
            # including the established archive-only extraction compatibility rules.
            verify_intake(packet, state, archive_image_only=True)
            e = evidence(packet, draft)
            raw = render(e['data'])
            path = scratch / f'chart-{i:03}.jpg'; path.write_bytes(raw)
            result.update(chart=True, reason='Lähde, oikeudet ja täsmällinen lukusarja varmennettu',
                          path=str(path), evidence=e, evidence_sha256=digest(e))
        except (NoChart, ValueError, OSError, KeyError) as error:
            result['reason'] = str(error)
        results.append(result)
    (scratch/'results.json').write_text(json.dumps(results,ensure_ascii=False,indent=2)+'\n')
    return results


def report(results):
    count = sum(r['chart'] for r in results)
    lines = ['# Tilastokeskuksen kuvioauditointi', '',
        f'Koodi: `{VERSION}`. Julkaistuja juttuja {len(results)}. Kuvio {count}/{len(results)} '
        f'({count/len(results):.1%}); ei kuviota {len(results)-count}.', '',
        'Elävä inventaario käyttää SQLite mode=ro -tilaa; jäädytetty kohortti luetaan erillisestä auditointitiedostosta. Alkuperäiset lähde- ja oikeuskaappaukset '
        'tarkistettiin verify_intake(archive_image_only=True) -reitillä. Kuvia piirrettiin vain '
        'scratch-hakemistoon. Ei mallikutsuja, julkaisua tai tuotantotilan muutoksia.', '',
        '| # | Juttu ja lähde | Tulos ja syy / luvut |', '|---|---|---|']
    for r in results:
        details = 'Ei kuviota: '+r['reason']
        if r['chart']:
            data = r['evidence']['data']
            details = 'Kuvio: '+data['measure']+'; '+data['period']+'; '+data['group']+'; '+ '; '.join(
                p['label']+' = '+fi(p['value'])+' '+data['unit'] for p in data['points'])
        lines.append(f"| {r['index']} | [{r['title']}]({r['source_url']}) · `{r['job_id']}` | {details} |")
    return '\n'.join(lines)+'\n'


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--state',required=True); parser.add_argument('--scratch',required=True)
    parser.add_argument('--report',required=True)
    parser.add_argument('--cohort',type=Path,help='Frozen read-only JSON/gzip job rows for a stable before/after cohort')
    args=parser.parse_args()
    output=Path(args.report).resolve()
    if output.is_relative_to(Path(args.state).resolve()):
        parser.error('Report must be outside production state')
    cohort=None
    if args.cohort:
        raw=args.cohort.read_bytes()
        cohort=json.loads(gzip.decompress(raw) if args.cohort.suffix=='.gz' else raw)
        if not isinstance(cohort,list) or any(not isinstance(row,dict) or not {'id','source_url','packet','draft'}<=row.keys() for row in cohort):
            parser.error('Invalid frozen cohort rows')
    results=audit(args.state,args.scratch,cohort=cohort); output.write_text(report(results))
    print(f"{sum(r['chart'] for r in results)}/{len(results)} charts; {output}")


if __name__ == '__main__':
    main()
