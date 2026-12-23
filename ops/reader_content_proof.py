#!/usr/bin/env python3
"""Content-only differential proof from captured SQLite and a rendered bundle.

Uses the current pure templates on both sides. No publisher, network data fetch,
production write or engine edit. The baseline subsets replay earlier inventories
from the captured deployed records; stories are never invented or re-approved.
Two hardlink clones are restored between cases. Run separately from offline tests.
"""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import time

try:
    from . import reader_check as r
    from .reader_check_proof import atomic_text
except ImportError:
    import reader_check as r
    from reader_check_proof import atomic_text


def run(source, database, snapshot_file, output):
    import sys
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    from news_mvp import site, editions, responsive, road_status, utility_guides, frontpage, current_facts
    started=time.monotonic()
    source,database,output=map(lambda p:Path(p).resolve(),(source,database,output))
    protected=(Path('/home/pertt/.local/share/uutistenlukija'),Path('/home/pertt/work/uutistenlukija'))
    if any(v==p or p in v.parents for v in (source,database,output) for p in protected):
        raise ValueError('Content proof uses captured scratch inputs only')
    if output.exists() or source==output or source in output.parents or output in source.parents:
        raise ValueError('Use fresh evidence outside the source bundle')
    output.mkdir(parents=True)
    before,after=output/'live',output/'candidate'
    for root in (before,after):shutil.copytree(source,root,copy_function=os.link)
    snapshot=json.loads(Path(snapshot_file).read_text())
    now=datetime(2026,12,23,14,30,tzinfo=timezone.utc)
    db=sqlite3.connect(database.as_uri()+'?mode=ro',uri=True);db.row_factory=sqlite3.Row
    raw=[dict(row) for row in db.execute("SELECT j.* FROM jobs j JOIN publications p ON p.job_id=j.id WHERE p.status='deployed' ORDER BY j.created_at DESC")];db.close()
    articles=[];items=[]
    for job in raw:
        packet,draft,review=(json.loads(job[k]) for k in ('packet','draft','review'))
        if road_status.notice(packet,snapshot,job['created_at'],now):continue
        link='/'+site.article_path(job)
        file=source/(link.strip('/')+'/index.html')
        if not file.is_file():continue
        image=site.display_image(draft.get('image'));url=None
        if image:
            hero=re.search(r'<figure class="article-hero\b.*?</figure>',file.read_text(),re.S)
            if hero:
                url=next((a.get('src') for tag,a in r.Document(hero[0]).tags if tag=='img'),None)
            if not url:image=None
            else:image=site.rendered_image_dimensions(image,url,source)
        articles.append((job,packet,draft,review))
        items.append((job,draft,link,site.time_html(job['created_at']),'',None if site.alert_label(job) else image,None if site.alert_label(job) else url))
    changes=[]
    def rendition_write(path,data):
        path=Path(path)
        if not any(f==path for f,_ in changes):changes.append((path,path.read_bytes() if path.exists() else None))
        path.parent.mkdir(parents=True,exist_ok=True)
        temp=path.with_name(path.name+'.rendition-tmp');temp.write_bytes(data);temp.replace(path)
    def front(inventory, clock, forced=None, bundle=None):
        rows=[a for a in articles if a[0]['id'] in {i[0]['id'] for i in inventory}]
        edition=editions.choose(rows,clock,site.PAGE_SIZE)
        if forced:edition=editions.Edition(forced,None,None)
        page=edition.order(inventory[:site.PAGE_SIZE])
        lead,latest,alerts,sections=site.homepage_inventory(page,inventory,edition,clock)
        visible=([lead] if lead else [])+latest+alerts+[i for _,s in sections for i in s]
        features={s[0][2] for _,s in sections}
        delivery=responsive.Renditions(bundle or source,rendition_write)
        feature_items=[]
        for item in visible:
            job=dict(item[0],_responsive_feature=item[2] in features)
            feature_items.append((job,*item[1:]))
        delivery.prepare(feature_items)
        candidates={i[2]:delivery.candidates(i[5],i[6],'lead' if lead and i[2]==lead[2] else 'section-feature' if i[2] in features else 'portal-row-card__thumb') for i in visible}
        listing=site.listing_page_html(page,1,len(site.archive_pages(inventory)),archive_items=inventory,snapshot=snapshot,
            candidates=candidates,edition=edition,now=clock)
        return site.page('Uusimmat uutiset','<section class="intro homepage-intro visually-hidden"><h1>Uusimmat uutiset</h1></section>'+listing,'/',snapshot=snapshot)
    def change(root,name,text):
        file=root/name
        if not any(f==file for f,_ in changes):changes.append((file,file.read_bytes()))
        atomic_text(file,text)
    rows=[]
    with r.serve(before) as live,r.serve(after) as candidate,r.chromium() as cdp:
        cdp.call('Network.setCacheDisabled',{'cacheDisabled':False})
        all_pages=r.discover(live,before)
        front_page=[p for p in all_pages if p['type']=='front']
        warning_doc=deepcopy(snapshot['warnings'])
        if not any(warning_doc['regions'].values()):raise ValueError('Captured snapshot needs actual active warnings')
        town_data=json.loads((source/'mvp-assets/oma-kunta.json').read_text())['municipalities']
        town=next(m for m in town_data if warning_doc['regions'].get(m['region_code']))
        guide=deepcopy(next(g for g in utility_guides.guides(now) if g['path']=='/oppaat/kunnallisvero-2027/'))
        chart=next(i for i in items if i[5] and i[5].get('kind')=='statfi-data-chart-v1')
        ordinary=next(i for i in items if i[5] and i[5].get('kind')!='statfi-data-chart-v1')
        road_file=next(f for f in (source/'uutiset').glob('*/index.html') if 'article-status' in f.read_text() and re.search(r'GUID\d+',f.read_text()))
        road_path='/'+str(road_file.parent.relative_to(source))+'/'
        for name in ('one new story','five new stories','story leaves front','new guide row','tomorrow clock','new weather warnings','weather warnings end','ended road closure','chart story leads','category and archive turnover'):
            pair_started=time.monotonic();clock=now;pages=front_page
            cdp.call('Network.clearBrowserCache')
            metadata={}
            if name in ('one new story','five new stories'):
                n=1 if name=='one new story' else 5
                change(before,'index.html',front(items[n:],now,bundle=before));change(after,'index.html',front(items,now,bundle=after))
                metadata['added_captured_job_ids']=[i[0]['id'] for i in items[:n]]
            elif name=='story leaves front':
                change(before,'index.html',front(items,now,bundle=before))
                change(after,'index.html',front([i for i in items if i!=ordinary],now,bundle=after))
                metadata['removed_job']=ordinary[0]['id']
            elif name=='chart story leads':
                change(before,'index.html',front(items,now,ordinary[0]['id'],bundle=before))
                chart_first=[chart]+[i for i in items if i!=chart]
                change(after,'index.html',front(chart_first,now,chart[0]['id'],bundle=after));metadata['lead_job']=chart[0]['id']
            elif name=='tomorrow clock':
                clock=now+timedelta(days=1)
                change(before,'index.html',front(items,now,bundle=before));change(after,'index.html',front(items,clock,bundle=after))
                metadata['same_measurement_clock']=clock.isoformat()
            elif name=='new guide row':
                short=deepcopy(guide);sections=list(short['sections'])
                index=next(i for i,(_,html) in enumerate(sections) if '<tbody>' in html and len(re.findall('<tr',html))>30)
                title,html=sections[index];matches=list(re.finditer(r'<tr\b[^>]*>.*?</tr>',html,re.S));match=matches[-1]
                sections[index]=(title,html[:match.start()]+html[match.end():]);short['sections']=tuple(sections)
                file=guide['path'].lstrip('/')+'index.html'
                change(before,file,utility_guides.render_guide(short,site.page,True,snapshot))
                change(after,file,utility_guides.render_guide(guide,site.page,True,snapshot))
                pages=[{'type':'guide','path':guide['path'],'tables':True,'picker':True}]
                metadata['added_row']=re.sub('<[^>]+>',' ',match[0])
            elif name in ('new weather warnings','weather warnings end'):
                active=deepcopy(snapshot);active['warnings']=warning_doc
                empty=deepcopy(snapshot);empty['warnings']=deepcopy(warning_doc);empty['warnings']['regions']={k:[] for k in warning_doc['regions']}
                a,b=(empty,active) if name=='new weather warnings' else (active,empty)
                change(before,'mvp-assets/header-data.json',frontpage.header_data(a));change(after,'mvp-assets/header-data.json',frontpage.header_data(b))
                change(before,'data/current-facts.json',current_facts.content(a,clock))
                change(after,'data/current-facts.json',current_facts.content(b,clock))
                pages=[{'type':'municipality-town','path':'/oma-kunta/#'+town['slug'],'tables':True}]
                metadata['town']=town['slug'];metadata['warning_counts']=[sum(map(len,a['warnings']['regions'].values())),sum(map(len,b['warnings']['regions'].values()))]
            elif name=='ended road closure':
                text=road_file.read_text();change(before,str(road_file.relative_to(source)),re.sub(r'<section class="article-status[^>]*>.*?</section>','',text,count=1,flags=re.S))
                facts=json.loads((source/'data/current-facts.json').read_text());guids=set(re.findall(r'GUID\d+',text))
                for guid in guids:
                    if guid in facts.get('roads',{}):facts['roads'][guid].pop('ended_at',None)
                change(before,'data/current-facts.json',json.dumps(facts));pages=[{'type':'alert','path':road_path}]
                metadata['ended_road']=sorted(guids)
            else:
                pages=[p for kind in ('category','archive') for p in all_pages if p['type']==kind][:1]+[p for p in all_pages if p['type']=='archive'][:1]
                for p in pages:
                    selected=[i for i in items if p['type']=='archive' or site.category_page_slug(i[1].get('category'))==p['path'].split('/')[2]]
                    for root,inventory in ((before,selected[5:]),(after,selected)):
                        body=site.category_page_body('Uutiset','Uusimmat uutiset',inventory[:30],'Ei uutisia',base_path=p['path'],total_count=len(inventory),page_count=len(site.archive_pages(inventory)))
                        change(root,p['path'].lstrip('/')+'index.html',site.page('Uutiset',body,p['path'],snapshot=snapshot))
            try:
                measurements=[];rendered=[]
                for label,base,root in (('live',live,before),('candidate',candidate,after)):
                    cases,findings,_,_=r.inspect(cdp,base,pages,output/name/label,clock,profile='release',evidence=False,
                        semantics=r.semantic_inventory(base,root,pages))
                    measurements.append((cases,findings))
                    text=cdp.evaluate("document.querySelector('main')?.innerText||''")
                    state={'side':label,'main_text_sha256':hashlib.sha256(text.encode()).hexdigest()}
                    if 'weather warnings' in name:
                        state.update(cdp.evaluate("({selected_town:document.querySelector('#oma-kunta-select').value,visible_warnings:[...document.querySelectorAll('.oma-kunta-warnings li')].filter(e=>e.checkVisibility({checkOpacity:true,checkVisibilityCSS:true})).length})"))
                    rendered.append(state)
                refused,remaining=r.release_decision(measurements[1][1],measurements[0][1])
                weather_proven=True
                if 'weather warnings' in name:
                    counts=[state['visible_warnings'] for state in rendered]
                    weather_proven=all(state['selected_town']==town['slug'] for state in rendered) and ((counts[0]==0 and counts[1]>0) if name=='new weather warnings' else (counts[0]>0 and counts[1]==0))
                row={'case':name,'ok':not refused and weather_proven,'rendered_states':rendered,'weather_transition_proven':weather_proven if 'weather warnings' in name else None,'clock':clock.isoformat(),'variants_per_side':len(measurements[1][0]),
                    'input_changes':[{'side':str(f.relative_to(output)).split('/')[0],'file':str(f.relative_to(before if before in f.parents else after)),
                    'before':hashlib.sha256(original).hexdigest() if original is not None else None,'after':hashlib.sha256(f.read_bytes()).hexdigest()} for f,original in changes],
                    'refusals':refused,'remaining_components':len(remaining),'elapsed_seconds':round(time.monotonic()-pair_started,3),**metadata}
                rows.append(row);print(name,'PASS' if row['ok'] else 'REFUSED',flush=True)
            finally:
                for file,original in changes:
                    if original is None:
                        file.unlink(missing_ok=True);continue
                    temp=file.with_name(file.name+'.restore');temp.write_bytes(original);temp.replace(file)
                changes.clear()
    report={'ok':all(row['ok'] for row in rows) and len(rows)>=8,'pairs':rows,'elapsed_seconds':round(time.monotonic()-started,3),
        'database_sha256':hashlib.sha256(database.read_bytes()).hexdigest(),'captured_deployed_records':len(raw),
        'templates':'Identical pure renderer functions on both sides; no publisher. Only captured content selection/data/clock changes.',
        'scope':'Affected page types at all release variants, HTTP caching enabled on separate sound/candidate origins and cleared per pair. Separate strict full-discovery cold/warm timing receipts cover the complete hook.'}
    (output/'content-proof.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for flag in ('source','database','snapshot','output'):parser.add_argument('--'+flag,required=True)
    args=parser.parse_args();report=run(args.source,args.database,args.snapshot,args.output)
    print(json.dumps({k:v for k,v in report.items() if k!='pairs'},ensure_ascii=False))
    raise SystemExit(0 if report['ok'] else 1)
