#!/usr/bin/env python3
"""Prepare at most three reviewed image-only changes, then explicitly activate them.

Preparation opens production SQLite read-only and writes only the scratch directory.
Activation calls the established backfill.install under controller.lock. This command
never publishes, renders production, dispatches or changes article text/dates.
"""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from news_mvp.editorial import digest, validate_review, HermesModel
from news_mvp.statfi_charts import evidence, prepare as prepare_chart
from news_mvp.release_contract import media, verify_intake
from ops.audit_statfi_charts import published


def commit():
    return subprocess.check_output(['git','rev-parse','HEAD'],text=True,
                                   cwd=Path(__file__).resolve().parents[1]).strip()


def prepare(config_path, output, ids, limit=3):
    from news_mvp.controller import load_config
    config=load_config(config_path); state=config['state_dir']; output=Path(output).resolve()
    if not 1 <= limit <= 3 or not 1 <= len(ids) <= limit or len(set(ids)) != len(ids):
        raise ValueError('Specify one to three distinct full job ids')
    if output.is_relative_to(state) or output.exists():
        raise ValueError('Use a new scratch directory outside production state')
    rows={r['id']:r for r in published(state)}
    # Verify the complete bounded selection before any model calls or output.
    candidates=[]
    for identifier in ids:
        row=rows[identifier]; packet=json.loads(row['packet']); draft=json.loads(row['draft'])
        if packet.get('image',{}).get('generated') is not True:
            raise ValueError('Only existing AI images can be replaced')
        if not validate_review(json.loads(row['review']),draft)['approved']:
            raise ValueError('Backfill predecessor lacks its original approval')
        verify_intake(packet,state,archive_image_only=True); evidence(packet,draft)
        candidates.append((row,packet,draft))
    output.mkdir(parents=True)
    model=HermesModel(config.get('hermes_executable','/home/pertt/.hermes/hermes-agent/venv/bin/hermes'),
        timeout=config['editorial_timeout_seconds'],diagnostics_dir=output/'model-failures')
    entries=[]
    for row,packet,draft in candidates:
        image=prepare_chart(packet,draft,output)
        if image is None:
            raise ValueError('Chart extraction or independent pixel review refused; nothing activated')
        candidate={**deepcopy(packet),'image':image}; candidate.pop('image_note',None)
        final={**deepcopy(draft),'image':image}
        review=model.call_archive_review(candidate,final,draft,row['created_at'],json.loads(row['review']))
        if not validate_review(review,final)['approved']:
            raise ValueError('Independent archive image review refused; nothing activated')
        media(candidate,final)
        entries.append(dict(job_id=row['id'],packet=candidate,draft=final,review=review,
            previous_packet_sha=digest(packet),previous_draft_sha=digest(draft)))
    manifest=dict(schema='statfi-chart-backfill-v1',source_commit=commit(),entries=entries)
    (output/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    print(f'Prepared {len(entries)} changes: {output}/manifest.json; production unchanged')


def activate(config_path, prepared):
    from news_mvp.controller import load_config, single_tick
    from news_mvp.publish import guard
    from news_mvp.store import database
    from news_mvp.backfill import install
    config=load_config(config_path); prepared=Path(prepared).resolve()
    manifest=json.loads((prepared/'manifest.json').read_text())
    if (set(manifest) != {'schema','source_commit','entries'}
            or manifest['schema'] != 'statfi-chart-backfill-v1'
            or manifest['source_commit'] != commit() or not 1 <= len(manifest['entries']) <= 3):
        raise ValueError('Invalid bounded backfill or changed code revision; prepare again')
    guard(config_path)  # includes the explicitly approved proposed_policy_v2
    with single_tick(config['state_dir']) as locked:
        if not locked:
            raise ValueError('Publisher is busy')
        with database(config['state_dir']) as store:
            for entry in manifest['entries']:
                from news_mvp.statfi_charts import validate, validate_rendered
                image=entry['draft']['image']
                validate(image,entry['draft'],entry['packet'])
                validate_rendered(image,(prepared/image['local_path']).read_bytes())
                original=store.get(entry['job_id'])
                if json.loads(original['packet']).get('image',{}).get('generated') is not True:
                    raise ValueError('Backfill predecessor no longer has an AI image')
            anchor=install(store,manifest['entries'],prepared,config['state_dir'],manifest['source_commit'])
    print(f'Activated bounded existing image-backfill batch, anchor {anchor}. Use the normal operator publisher.')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest='operation',required=True)
    prep=commands.add_parser('prepare'); prep.add_argument('--config',required=True)
    prep.add_argument('--output',required=True); prep.add_argument('--limit',type=int,default=3)
    prep.add_argument('--ids',nargs='+',required=True)
    act=commands.add_parser('activate');act.add_argument('--config',required=True)
    act.add_argument('--prepared',required=True)
    args=parser.parse_args()
    if args.operation=='prepare':prepare(args.config,args.output,args.ids,args.limit)
    else:activate(args.config,args.prepared)


if __name__=='__main__':main()
