#!/usr/bin/env python3
"""Read retained logs and replay health/status/convergence decisions; no production writes."""
import argparse
import ast
from collections import Counter
from datetime import datetime
import json
from pathlib import Path
import re
import statistics

try:
    from .health import ACCEPT, WAIT, WRAPPERS, REFUSE, tick_ok
    from . import release
    from .content_lane import content_only
except ImportError:
    from health import ACCEPT, WAIT, WRAPPERS, REFUSE, tick_ok
    import release
    from content_lane import content_only


def ticks(text, prefixed=False):
    groups, current = [], []
    for line in text.splitlines():
        if 'Starting uutistenlukija-mvp.service' in line and current:
            groups.append(current); current=[]
        current.append(line)
    if current: groups.append(current)
    decoded=[]
    for lines in groups:
        stamp=None
        finished=None
        if prefixed:
            timestamps=[line.split(' ')[0] for line in lines if re.match(r'^\d{4}-',line)]
            stamp=timestamps[0] if timestamps else None
            finished=timestamps[-1] if timestamps else None
            lines=[re.sub(r'^\S+ \S+ \S+\[\d+\]: ', '',line) for line in lines]
        block='\n'.join(lines)
        result=None
        for m in re.finditer(r'(?m)^\{',block):
            try:
                value,_=json.JSONDecoder().raw_decode(block[m.start():])
                if isinstance(value,dict) and 'status' in value:
                    result=value;break
            except ValueError: pass
        if not result and not any(w in block for w in ('Traceback','Failed with result','status=')):
            continue
        failed=any(w in block for w in ('Traceback (most recent call last)', 'Failed with result', 'code=exited, status='))
        decoded.append({'started':stamp,'finished':finished,'exit_code':1 if failed else 0,
                        'result':result or {'status':'invalid_tick_output'},
                        'diagnostic': '\n'.join(l for l in lines if re.match(r'^\w+(?:Error|Exception):',l))})
    return decoded


def simulate(starts, changes, suite=713.005, full=120, delta=15, unavailable=()):
    """Event-clock model: every non-busy tick changes unfinished state at its real time.

    This is deliberately stricter than actual final-row/weather-only changes. State
    history is not available; event timing is real, change classes are conservative.
    Suite runs once. Full captures at its start, delta captures at its start, just as
    SQLite snapshot rehearsal does. An idle tail extends beyond retained history.
    """
    results=[]
    def ready(clock):
        for begin,end in unavailable:
            if begin<=clock<end:
                if end-clock>1200:
                    raise RuntimeError('simulation artifact wait exceeds default bound')
                clock=end
        return clock
    for start in starts:
        clock=ready(start+suite)
        captured=clock;clock+=full
        attempts=1
        while any(captured < event <= clock for event in changes):
            clock=ready(clock)
            captured=clock;clock+=delta;attempts+=1
            if attempts>1000: raise RuntimeError('simulation did not converge')
        results.append({'started':start,'attempts':attempts,'minutes':round((clock-start)/60,3),'suite_runs':1})
    return {'ships':len(results),'median_minutes':statistics.median(r['minutes'] for r in results),
            'worst_minutes':max(r['minutes'] for r in results),'max_attempts':max(r['attempts'] for r in results),
            'suite_seconds':suite,'full_seconds':full,'delta_seconds':delta, 'artifact_wait_intervals':len(unavailable),
            'assumption':'State-churn proof: every non-busy completed tick changes the fence; real completion times; dispatch artifact waits reported separately; idle tail after last retained tick',
            'results':results}


def replay(journal, history, repo):
    report={}
    for name,text,prefix in (('journal',journal,False),('history',history,True)):
        rows=ticks(text,prefix)
        outcomes=[]
        for i,row in enumerate(rows):
            try: verdict=tick_ok(row)
            except RuntimeError as error: verdict={'decision':'refuse','reason':str(error)}
            outcomes.append({'tick':i+1,**row,**verdict})
        report[name]={'ticks':len(rows),'decisions':dict(Counter(r['decision'] for r in outcomes)),
                      'statuses':dict(Counter(r['result']['status'] for r in rows)), 'results':outcomes}
    inventory={}
    for module in ('live','controller','publish'):
        path=Path(repo)/'news_mvp'/ (module+'.py')
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node,ast.Dict):
                for key,val in zip(node.keys,node.values):
                    if isinstance(key,ast.Constant) and key.value=='status' and isinstance(val,ast.Constant):
                        status=str(val.value)
                        inventory.setdefault(status,{'decision':'accept' if status in ACCEPT else 'wait' if status in WAIT else 'nested' if status in WRAPPERS else 'refuse', 'locations':[]})['locations'].append(module+':'+str(node.lineno))
                        if status not in ACCEPT|WAIT|WRAPPERS|REFUSE:
                            raise RuntimeError('unclassified source status '+status)
    report['source_statuses']=inventory
    timed=[r for r in report['history']['results'] if r['started']]
    starts=[datetime.fromisoformat(r['started']).timestamp() for r in timed]
    changes=[datetime.fromisoformat(r['finished'] or r['started']).timestamp() for r in timed if r['result']['status']!='busy']
    if starts:
        launches=sorted(set(starts + list(range(int(min(starts)),int(max(starts))+1,60))))
        intervals=[];opened=None
        for row in timed:
            outcome=row['result']
            while isinstance(outcome.get('result'),dict):outcome=outcome['result']
            moment=datetime.fromisoformat(row['finished'] or row['started']).timestamp()
            if outcome.get('status') in ('dispatched','deploying','awaiting_dispatch_visibility') and opened is None:
                opened=moment
            elif outcome.get('status') in ('deployed','idle') and opened is not None:
                intervals.append((opened,moment));opened=None
        report['simulation']=simulate(launches,changes)
        report['artifact_intervals']=[{'begin':begin,'end':end,'seconds':end-begin,
                                       'exceeds_default_wait':end-begin>1200} for begin,end in intervals]
        report['simulation']['unresolved_final_dispatch']=opened
        report['coverage']={'requested_hours':48,'retained_hours':round((max(starts)-min(starts))/3600,3),
                            'first_tick':timed[0]['started'],'last_tick':timed[-1]['started'],
                            'missing_earlier_history':True}
    commits=release.git(repo,'log','-60','--first-parent','--format=%H\t%s','main').splitlines()
    classified=[]
    for line in commits:
        sha,title=line.split('\t',1)
        classified.append({'commit':sha,'title':title,'lane':'content' if content_only(repo,sha+'^',sha) else 'full'})
    report['last_60_commits']=classified
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--journal',type=Path,required=True)
    p.add_argument('--history',type=Path,required=True)
    p.add_argument('--repo',type=Path,default=Path(__file__).resolve().parent.parent)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    result=replay(a.journal.read_text(),a.history.read_text(),a.repo)
    release.atomic_json(a.output,result)
    print(json.dumps({name:result[name]['decisions'] for name in ('journal','history')}))
