#!/usr/bin/env python3
"""Offline stylesheet equivalence: computed boxes/styles, pixels and real PDFs.

Uses one reader browser slot, immutable local builds and a fixed content clock.
Never visits an external origin. Reports missing coverage instead of approving it.
"""
from __future__ import annotations
import argparse
import base64
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import time

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ops import reader_check as reader

WIDTHS = (320, 390, 768, 1024, 1440)
CLOCK = datetime.fromisoformat('2026-12-23T14:30:00+00:00')


def capture_transport(cdp):
    # WebSocket.recv() strictly decodes the complete text message using Python's
    # native UTF-8 codec. Avoid its additional pure-Python byte validation pass,
    # which dominates large snapshots and PNGs. Invalid UTF-8 still raises.
    if cdp.socket.cont_frame.fire_cont_frame:
        raise ValueError('Style capture requires complete WebSocket messages')
    cdp.socket.cont_frame.skip_utf8_validation=True


def cases(root):
    pages = reader.discover('', root)
    pages = [p for p in pages if not p['path'].startswith('/oppaat/') or p['path']=='/oppaat/']
    pages += [dict(type='guide', path='/'+str(p.parent.relative_to(root))+'/')
              for p in sorted((root/'oppaat').glob('*/index.html'))]
    query = json.loads((root/'assets/search-index.json').read_text())[0]['title'].split()[0]
    for p in pages:
        p['path'] = p['path'].replace('__READER_QUERY__', query)
    articles = [(p, p.read_text()) for p in sorted((root/'uutiset').glob('*/index.html'))]
    if articles:
        longest = max(articles, key=lambda x:len(x[1]))[0]
        pages.append(dict(type='article-long', path='/'+str(longest.parent.relative_to(root))+'/'))
    pages.extend(dict(type=kind,path='/') for kind in ('consent','menu-open','header-search-open','front-town','front-data-error'))
    pages.extend((dict(type='search-idle',path='/haku/'),dict(type='search-error',path='/haku/?q='+query),dict(type='search-expanded',path='/haku/?q='+query)))
    image=next((p['path'] for p in pages if p['type']=='article'),None)
    if image:pages.append(dict(type='image-error',path=image))
    # Path alone cannot deduplicate the consent and municipality UI states.
    return list({(p['type'],p['path']):p for p in pages}.values())


def boundary(cdp, base):
    from urllib.parse import urlsplit
    uri=urlsplit(base)
    cdp.allowed_origin=(uri.scheme,uri.netloc)
    cdp.test_offline=True
    cdp.call('Fetch.enable', {'patterns':[{'urlPattern':'*','requestStage':'Request'}]})


def prepare(cdp, base, case, width, theme, medium):
    boundary(cdp,base)
    blocked=([base+'/assets/search-index.json'] if case['type']=='search-error' else [base+'/mvp-assets/header-data.json',base+'/mvp-assets/oma-kunta.json'] if case['type']=='front-data-error' else [])
    cdp.call('Network.setBlockedURLs',{'urls':blocked})
    reader.navigate(cdp,base+case['path'],width,theme,medium,now=CLOCK)
    cdp.call('Emulation.setEmulatedMedia',{'media':medium,'features':[{'name':'prefers-color-scheme','value':theme},{'name':'prefers-reduced-motion','value':'no-preference'}]})
    cdp.evaluate("document.documentElement.style.removeProperty('scroll-behavior')")
    # All lazy images must settle at their final decoded geometry.
    reader.settle_page(cdp)
    if case['type'] in ('municipality','municipality-town'):
        reader.wait(cdp,"document.querySelector('#oma-kunta-select')?.options.length>1")
    if case['path']=='/' and case['type']!='front-data-error':
        reader.wait(cdp,"document.querySelector('#front-municipality-select')?.options.length>1")
    if case['type'] in ('article','chart'):
        if not cdp.evaluate("!!document.querySelector('.article-hero img')?.naturalWidth"):
            raise RuntimeError('Required local article/chart image did not decode: '+case['path'])
    if case['type']=='consent':
        cdp.evaluate("document.querySelector('[data-consent-settings]').click()")
        reader.wait(cdp,"document.querySelector('#consent-dialog').open")
    if case['type']=='municipality-town':
        reader.wait(cdp,"document.querySelector('#oma-kunta-select')?.options.length>1")
        cdp.evaluate("(()=>{const s=document.querySelector('#oma-kunta-select');if(s){s.value=[...s.options].find(o=>o.value)?.value;s.dispatchEvent(new Event('change',{bubbles:true}));}})()")
    if case['type']=='menu-open':
        cdp.evaluate("document.querySelector('#hamburger').click()")
        reader.wait(cdp,"document.querySelector('#main-nav-menu').classList.contains('nav-open')")
    if case['type']=='header-search-open':
        cdp.evaluate("if(document.querySelector('#header-search').classList.contains('site-search--collapsed'))document.querySelector('#header-search-toggle').click()")
        reader.wait(cdp,"!document.querySelector('#header-search').classList.contains('site-search--collapsed')")
    if case['type']=='front-town':
        reader.wait(cdp,"document.querySelector('#front-municipality-select')?.options.length>1")
        cdp.evaluate("(()=>{const s=document.querySelector('#front-municipality-select');s.value=[...s.options].find(o=>o.value)?.value;document.querySelector('#front-municipality-form').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));})()")
        reader.wait(cdp,"document.querySelector('#front-municipality-title').textContent.includes(':')")
    if case['type']=='image-error':
        cdp.evaluate("document.querySelector('.article-hero img').dispatchEvent(new Event('error'))")
        reader.wait(cdp,"!!document.querySelector('.image-unavailable')")
    if case['type']=='search-error':
        reader.wait(cdp,"document.querySelector('#search-count').textContent==='Haku ei ole juuri nyt käytettävissä.'")
    if case['type']=='search-results':
        reader.wait(cdp,"document.querySelectorAll('.search-result-item').length>0")
    if case['type']=='search-expanded':
        reader.wait(cdp,"document.querySelectorAll('.search-result-item').length>0")
        cdp.evaluate("(()=>{const b=document.querySelector('#search-more');while(b&&!b.hidden)b.click()})()")
    if case['type']=='search-empty' and cdp.evaluate("document.querySelectorAll('.search-result-item').length"):
        raise RuntimeError('Empty search unexpectedly has results')
    if case['type']=='front-data-error' and cdp.evaluate("document.querySelector('#front-municipality-select').options.length>1"):
        raise RuntimeError('Front-page data error was not exercised')
    cdp.evaluate("window.scrollTo({top:0,left:0,behavior:'instant'})")
    cdp._style_viewport=width


def computed(cdp):
    # CSSOM supplies the browser's complete supported property list, including
    # vendor visual properties. Capture pseudo elements and text boxes as well.
    properties=cdp.evaluate("Array.from(getComputedStyle(document.documentElement)).filter(p=>!p.startsWith('--'))")
    snapshot=cdp.call('DOMSnapshot.captureSnapshot',{'computedStyles':properties,'includeDOMRects':True,'includePaintOrder':True})
    visible=set(cdp.evaluate("""(()=>{const out=[];function visit(n,path){const counts={};for(const e of n.childNodes){const tag=e.nodeName;counts[tag]=(counts[tag]||0)+1;const p=path+'/'+tag.toLowerCase()+'['+counts[tag]+']';if(e.nodeType===1&&e.checkVisibility({checkOpacity:true,checkVisibilityCSS:true,contentVisibilityAuto:true}))out.push(p);if(e.childNodes.length)visit(e,p);}}visit(document,'/#document[1]');return out;})()"""))
    if '/#document[1]/html[1]/body[1]' not in visible:raise RuntimeError('Visibility inventory unexpectedly small: '+str(len(visible)))
    strings=snapshot['strings'];doc=snapshot['documents'][0];nodes=doc['nodes'];layout=doc['layout']
    cdp._style_snapshot_scroll=(doc['scrollOffsetX'],doc['scrollOffsetY'])
    parents=nodes['parentIndex'];names=nodes['nodeName'];types=nodes['nodeType']
    paths=[];siblings={}
    for i,(parent,name,typ) in enumerate(zip(parents,names,types)):
        tag=strings[name]
        key=(parent,tag)
        siblings[key]=siblings.get(key,0)+1
        paths.append((paths[parent] if parent>=0 else '')+'/'+tag.lower()+'['+str(siblings[key])+']')
    rows={};style_cache={}
    for i,node in enumerate(layout['nodeIndex']):
        path=paths[node]
        if '/head[' in path:continue
        host=node
        while host>=0 and (types[host]!=1 or strings[names[host]].startswith('::')):host=parents[host]
        if host>=0 and paths[host] not in visible:continue
        encoded=tuple(layout['styles'][i])
        style=style_cache.get(encoded)
        if style is None:
            style=dict(zip(properties,(strings[v] if v>=0 else '' for v in encoded)));style_cache[encoded]=style
        box=layout['bounds'][i]
        if style.get('visibility') in ('hidden','collapse') or style.get('opacity')=='0' or box[2]<=0 or box[3]<=0:continue
        # Stylesheet link counts only affect /head; backend ids never identify rows.
        rows[path]={'box':box,'style':style,'text':strings[layout['text'][i]]}
    return rows


def differences(old,new):
    result=[]
    for path in sorted(old.keys()|new.keys()):
        a,b=old.get(path),new.get(path)
        if a==b:continue
        if a is None or b is None:
            result.append({'element':path,'before':a,'after':b});continue
        changes={}
        for key in ('box','text'):
            if a[key]!=b[key]:changes[key]={'before':a[key],'after':b[key]}
        changes.update({prop:{'before':a['style'].get(prop),'after':b['style'].get(prop)}
                        for prop in a['style'].keys()|b['style'].keys()
                        if a['style'].get(prop)!=b['style'].get(prop)})
        result.append({'element':path,'changes':changes})
    return result


def settle_paint(cdp):
    cdp.evaluate("(async()=>{for(let i=0;i<2;i++){document.documentElement.offsetWidth;document.getAnimations().forEach(a=>{try{a.finish()}catch(_){a.pause();a.currentTime=0}});await new Promise(r=>requestAnimationFrame(r));}})()")


def screenshot(cdp):
    # Compare real computed caret colours before this temporary paint-only mask.
    # Caret blinking follows the browser's monotonic clock, not the content clock.
    cdp.evaluate("window.__styleCaretMask=document.createElement('style');window.__styleCaretMask.textContent='input,textarea,[contenteditable]{caret-color:transparent!important;transition:none!important}';document.head.append(window.__styleCaretMask)")
    try:
        cdp.evaluate("(async()=>{await Promise.all([...document.images].filter(i=>i.naturalWidth).map(i=>i.decode().catch(()=>{})));await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));})()")
        # captureBeyondViewport resizes Chromium's surface and removes its
        # classic scrollbar gutter even after restoring emulation metrics.
        # Capture overlapping real viewports instead, preserving CSS geometry.
        maximum=cdp.evaluate('Math.max(0,document.scrollingElement.scrollHeight-innerHeight)')
        overlap=cdp.evaluate("Math.max(150,...[...document.querySelectorAll('body *')].filter(e=>['fixed','sticky'].includes(getComputedStyle(e).position)).map(e=>{const r=e.getBoundingClientRect();return r.top<=1&&r.bottom>0?r.bottom:0}))")
        step=max(100,int(900-overlap-1))
        positions=list(range(0,int(maximum)+1,step))
        if positions[-1]!=maximum:positions.append(maximum)
        tiles=[];actual=[]
        for y in positions:
            cdp.evaluate("scrollTo({top:"+str(y)+",left:0,behavior:'instant'})")
            at=cdp.evaluate('scrollY')
            if actual and at==actual[-1]:break
            actual.append(at)
            settle_paint(cdp)
            data=cdp.call('Page.captureScreenshot',{'format':'png','captureBeyondViewport':False})['data']
            tiles.append(base64.b64decode(data))
        cdp._style_pixel_coverage={'viewport':[cdp._style_viewport,900],'maximum_scroll':maximum,'scroll_positions':actual,'bottom_reached':bool(actual and abs(actual[-1]-maximum)<1),'settle_frames':2}
        return tiles
    finally:
        cdp.evaluate("window.__styleCaretMask.remove();scrollTo({top:0,left:0,behavior:'instant'});document.documentElement.offsetWidth;document.getAnimations().forEach(a=>{try{a.finish()}catch(_){a.pause();a.currentTime=0}})")
        cdp.call('Emulation.setDeviceMetricsOverride', {'width':cdp._style_viewport,'height':900,'deviceScaleFactor':1,'mobile':False})


def pixel_diff(a,b):
    from PIL import Image,ImageChops
    from io import BytesIO
    if len(a)!=len(b):return {'tiles_before':len(a),'tiles_after':len(b)}
    pixels=0;bounds=[];maximum=0
    for i,(left,right) in enumerate(zip(a,b)):
        if left==right:continue
        x,y=Image.open(BytesIO(left)).convert('RGB'),Image.open(BytesIO(right)).convert('RGB')
        if x.size!=y.size:return {'tile':i,'size_before':x.size,'size_after':y.size}
        difference=ImageChops.difference(x,y);box=difference.getbbox()
        if box:
            maximum=max(maximum,max(channel[1] for channel in difference.getextrema()))
            channels=difference.split();mask=ImageChops.lighter(ImageChops.lighter(channels[0],channels[1]),channels[2]).point(lambda p:255 if p else 0)
            pixels+=mask.histogram()[255];bounds.append([i,box])
    return {'changed_pixels':pixels,'bounds':bounds,'max_channel_delta':maximum}


def pixel_evidence(output,label,before,after):
    """Keep every changed native RGB pixel losslessly, with bounded context.

    Sparse RGBA maps avoid keeping hundreds of MB of unchanged photo pixels.
    A preview shows up to 16 affected 64px regions per tile before/after and
    an amplified delta; the sparse maps retain ALL changes, without thresholds.
    """
    from PIL import Image,ImageChops,ImageDraw
    from io import BytesIO
    files=[]
    for tile,(a,b) in enumerate(zip(before,after)):
        a,b=Image.open(BytesIO(a)).convert('RGB'),Image.open(BytesIO(b)).convert('RGB')
        if a.size!=b.size:continue
        delta=ImageChops.difference(a,b);box=delta.getbbox()
        if not box:continue
        channels=delta.split();mask=ImageChops.lighter(ImageChops.lighter(channels[0],channels[1]),channels[2]).point(lambda p:255 if p else 0)
        for side,source in (('before',a),('after',b)):
            sparse=Image.new('RGBA',a.size);sparse.paste(source,(0,0),mask)
            name=f'{label}-{tile}-{side}-changed.png';sparse.save(output/name);files.append(name)
        regions=[]
        for y in range(box[1]//64*64,box[3],64):
            for x in range(box[0]//64*64,box[2],64):
                region=(x,y,min(x+64,a.width),min(y+64,a.height))
                if mask.crop(region).getbbox():regions.append(region)
        preview=Image.new('RGB',(768,88*((min(len(regions),16)+3)//4)), 'white');draw=ImageDraw.Draw(preview)
        for i,region in enumerate(regions[:16]):
            x=(i%4)*192;y=(i//4)*88;draw.text((x,y),f'{tile}: {region[0]},{region[1]}',fill='black')
            for column,source in enumerate((a,b,delta.point(lambda p:min(255,p*8)))):preview.paste(source.crop(region),(x+column*64,y+20))
        name=f'{label}-{tile}-preview.png';preview.save(output/name);files.append(name)
    return files


def controls(cdp):
    result=cdp.evaluate("""(()=>{const result=[];const modal=document.querySelector('dialog:modal');for(const e of document.querySelectorAll('a,button,input,select,textarea,summary,[role=button],[tabindex]:not([tabindex="-1"]),[contenteditable="true"]')){
      if(modal&&!modal.contains(e))continue;
      if(!e.checkVisibility({checkOpacity:true,checkVisibilityCSS:true})||!e.getClientRects().length)continue;
      const chain=[];let n=e;while(n&&n.nodeType===1){const tag=n.tagName.toLowerCase();let k=1;for(let p=n.previousElementSibling;p;p=p.previousElementSibling)if(p.tagName===n.tagName)k++;chain.unshift(tag+':nth-of-type('+k+')');n=n.parentElement;}result.push({selector:chain.join('>'),tag:e.tagName});}return result;})()""")
    found,backend=dom_inventory(cdp)
    cdp._style_control_nodes=found
    extras=[]
    # Chromium can make a scroll region keyboard-focusable without tabindex.
    # Its accessibility tree supplies those controls, as well as custom widgets.
    for node in cdp.call('Accessibility.getFullAXTree')['nodes']:
        if node.get('ignored') or not any(p['name']=='focusable' and p['value'].get('value') is True for p in node.get('properties',[])):continue
        item=backend.get(node.get('backendDOMNodeId'))
        if not item:
            if node.get('role',{}).get('value')=='RootWebArea':continue
            raise RuntimeError('Focusable accessibility node has no document element: '+str(node.get('role')))
        selector,tag,attributes=item
        try:negative=int(attributes.get('tabindex','0'))<0
        except ValueError:negative=False
        if negative and tag not in ('A','BUTTON','INPUT','SELECT','TEXTAREA','SUMMARY') and attributes.get('role')!='button':continue
        extras.append(selector)
    extra=cdp.evaluate('(()=>{const modal=document.querySelector("dialog:modal");return '+json.dumps(extras)+'.map(s=>({selector:s,element:document.querySelector(s)})).filter(({element:e})=>e&&(!modal||modal.contains(e))&&e.checkVisibility({checkOpacity:true,checkVisibilityCSS:true})&&e.getClientRects().length).map(({selector,element:e})=>({selector,tag:e.tagName}));})()')
    return list({c['selector']:c for c in result+extra}.values())


def dom_inventory(cdp):
    found={};backend={}
    def visit(node,path=''):
        counts={}
        for child in node.get('children',[]):
            if child['nodeType']!=1:continue
            name=child['nodeName'].lower();counts[name]=counts.get(name,0)+1
            selector=(path+'>' if path else '')+name+':nth-of-type('+str(counts[name])+')'
            found[selector]=child['nodeId']
            attrs=child.get('attributes',[])
            backend[child['backendNodeId']]=(selector,child['nodeName'],dict(zip(attrs[::2],attrs[1::2])))
            visit(child,selector)
    visit(cdp.call('DOM.getDocument',{'depth':-1})['root'])
    return found,backend


def control_nodes(cdp,targets):
    # Reuse the native inventory gathered with the accessibility control census.
    found=getattr(cdp,'_style_control_nodes',None)
    if found is None:found,_=dom_inventory(cdp)
    result=[found.get(c['selector']) for c in targets]
    if any(not n for n in result):raise RuntimeError('A visible control was lost before state comparison')
    return result


def state(cdp,control,mode):
    selector=control['selector']
    cdp.call('DOM.enable');root=cdp.call('DOM.getDocument')['root']['nodeId']
    node=cdp.call('DOM.querySelector',{'nodeId':root,'selector':selector})['nodeId']
    if not node:raise RuntimeError('Missing control '+selector)
    # Force native pseudo states without following links or submitting forms.
    cdp.call('CSS.enable')
    cdp.call('CSS.forcePseudoState',{'nodeId':node,'forcedPseudoClasses':[mode] if mode!='open' else []})
    if mode=='open':cdp.evaluate('document.querySelector('+json.dumps(selector)+').parentElement.open=true')
    return node


def force_pseudo_batch(cdp,nodes,forced):
    """Apply native cohort states with every reply checked before capture."""
    for start in range(0,len(nodes),256):
        pending={};errors=[]
        for node in nodes[start:start+256]:
            cdp.serial+=1;pending[cdp.serial]=node
            cdp.socket.send(json.dumps({'id':cdp.serial,'method':'CSS.forcePseudoState','params':{'nodeId':node,'forcedPseudoClasses':forced}}))
        original_recv=cdp.socket.recv
        def receive():
            raw=original_recv();message=json.loads(raw)
            if message.get('id') in pending:
                node=pending.pop(message['id'])
                if 'error' in message:errors.append({'node':node,'error':message['error']})
            return raw
        cdp.socket.recv=receive
        try:
            # Preserve CDP.call's normal Fetch boundary and error/event handling.
            # This ordered sentinel follows every synchronous CSS command.
            cdp.call('Runtime.evaluate',{'expression':'void 0'})
        finally:cdp.socket.recv=original_recv
        if errors:raise reader.BrowserFailure('CSS cohort command failed: '+json.dumps(errors))
        if pending:raise reader.BrowserFailure('CSS cohort acknowledgements missing: '+str(list(pending)))
    return len(nodes)


def pdf(cdp,base,route,selected=False):
    prepare(cdp,base,{'path':route,'type':'guide'},1024,'light','screen')
    if selected:
        cdp.evaluate("(()=>{const s=document.querySelector('#aukioloajat .guide-town-jump select');if(!s)throw Error('Missing shop-hours town picker');s.value=[...s.options].find(o=>o.value)?.value;document.querySelector('#guide-go').click();})()")
        reader.wait(cdp,"!!document.getElementById(decodeURIComponent(location.hash.slice(1)))?.closest('.guide-shop-hours>section')")
    payload=base64.b64decode(cdp.call('Page.printToPDF',{'printBackground':True,'preferCSSPageSize':True})['data'])
    count=len(re.findall(rb'/Type\s*/Page\b',payload))
    if not count:raise RuntimeError('PDF contained no pages')
    return payload,count


def install_candidate(cdp, text):
    cdp.evaluate("window.__styleOriginal=[...document.styleSheets];window.__styleCandidate=document.createElement('style');window.__styleCandidate.textContent="+json.dumps(text)+";document.head.append(window.__styleCandidate);window.__styleCandidate.disabled=true;")


def switch(cdp,candidate):
    cdp.evaluate("(async()=>{window.__styleOriginal.forEach(s=>s.disabled="+str(candidate).lower()+");window.__styleCandidate.disabled="+str(not candidate).lower()+";document.documentElement.offsetWidth;document.getAnimations().forEach(a=>{try{a.finish()}catch(_){a.pause();a.currentTime=0}});await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));})()")


def control_style(cdp,selector):
    return cdp.evaluate("""(()=>{const e=document.querySelector("""+json.dumps(selector)+""");const props=Array.from(getComputedStyle(e)).filter(p=>!p.startsWith('--'));const result=[];
      for(const n of [e,...e.querySelectorAll('*')])for(const pseudo of [null,'::before','::after']){const style=getComputedStyle(n,pseudo);const values={};for(const p of props)values[p]=style.getPropertyValue(p);const r=n.getBoundingClientRect();result.push({tag:n.tagName,pseudo,box:[r.x,r.y,r.width,r.height],style:values});}return result;})()""")


def initialize_control_capture(cdp):
    cdp.evaluate(r"""(()=>{
      window.__styleStateProperties=Array.from(getComputedStyle(document.documentElement)).filter(p=>!p.startsWith('--'));
      window.__styleStateRows=new Map();window.__styleStateSignatures=new Map();window.__styleStateStyles=[];
      const selectors=new Set();function visit(rules){for(const r of rules){if(r.selectorText&&/:hover|:focus|\[open\]|:open|aria-expanded/.test(r.selectorText))selectors.add(r.selectorText);else if(r.cssRules&&(!r.media||matchMedia(r.conditionText).matches))visit(r.cssRules);}}
      [...window.__styleOriginal,window.__styleCandidate.sheet].forEach(s=>visit(s.cssRules));window.__styleStateSelectors=[...selectors];
      window.__styleNodePath=function(e){const parts=[];while(e&&e.nodeType===1){let i=1;for(let p=e.previousElementSibling;p;p=p.previousElementSibling)if(p.nodeName===e.nodeName)i++;parts.unshift(e.nodeName.toLowerCase()+'['+i+']');e=e.parentElement;}return '/'+parts.join('/');};
      window.__styleCaptureControl=function(selector,key,candidate,mode){
        const target=document.querySelector(selector);if(!target)throw Error('Missing control '+selector);
        if(mode.startsWith('focus'))target.focus({preventScroll:true});
        let open=null;if(mode==='open'){open=target.parentElement.open;target.parentElement.open=true;}
        document.documentElement.offsetWidth;document.getAnimations().forEach(a=>{try{a.finish()}catch(_){a.pause();a.currentTime=0}});
        if(mode==='hover'&&!target.matches(target.localName+':hover'))throw Error('Hover state lost before capture: '+selector);
        const elements=new Set([target,...target.querySelectorAll('*')]);
        if(mode==='open')target.parentElement.querySelectorAll('*').forEach(e=>elements.add(e));
        const component=target.parentElement.closest('details,article,section,header,footer,main');if(component)elements.add(component);
        // Only the pseudo state being changed can introduce a new dependency.
        // In particular, do not recapture every unchanged open table for each
        // link in a large guide. Full-page open-cohort snapshots follow below.
        const relevant=mode==='hover'?/:hover/:mode.startsWith('focus')?/:focus/:/\[open\]|:open/;
        for(const selector of window.__styleStateSelectors){if(!relevant.test(selector))continue;let matches=[];try{matches=document.querySelectorAll(selector)}catch(_){}for(const e of matches)if((mode!=='open'||e.contains(target)||target.parentElement.contains(e))&&e.checkVisibility({checkOpacity:true,checkVisibilityCSS:true,contentVisibilityAuto:true})){elements.add(e);e.querySelectorAll('*').forEach(n=>elements.add(n));}}
        const rows={};for(const e of elements){const rect=e.getBoundingClientRect();for(const pseudo of [null,'::before','::after']){const style=getComputedStyle(e,pseudo);if(pseudo&&['none','normal'].includes(style.content))continue;const values=window.__styleStateProperties.map(p=>style.getPropertyValue(p));const signature=JSON.stringify(values);let id=window.__styleStateSignatures.get(signature);if(id===undefined){id=window.__styleStateStyles.length;window.__styleStateSignatures.set(signature,id);window.__styleStateStyles.push(values);}rows[window.__styleNodePath(e)+(pseudo||'')]={box:[rect.x+scrollX,rect.y+scrollY,rect.width,rect.height],style:id};}}
        if(open!==null)target.parentElement.open=open;
        if(!candidate){window.__styleStateRows.set(key,rows);return null;}
        const previous=window.__styleStateRows.get(key);if(!previous)throw Error('Missing original control state '+key);
        const changes=[];for(const path of new Set([...Object.keys(previous),...Object.keys(rows)])){const a=previous[path],b=rows[path];if(!a||!b){changes.push({element:path,before:a,after:b});continue;}const delta={};if(JSON.stringify(a.box)!==JSON.stringify(b.box))delta.box={before:a.box,after:b.box};if(a.style!==b.style){const old=window.__styleStateStyles[a.style],next=window.__styleStateStyles[b.style];window.__styleStateProperties.forEach((p,i)=>{if(old[i]!==next[i])delta[p]={before:old[i],after:next[i]};});}if(Object.keys(delta).length)changes.push({element:path,changes:delta});}return changes;
      };
    })()""")


def hover_point(cdp,selector):
    # An inline link's union rectangle can put its centre between wrapped
    # lines. Hit-test individual fragments, as the reader's pointer helper does.
    return cdp.evaluate('(()=>{const e=document.querySelector('+json.dumps(selector)+');e.scrollIntoView({block:"center",inline:"center",behavior:"instant"});const point=r=>({x:Math.max(1,Math.min(innerWidth-2,r.x+r.width/2)),y:Math.max(1,Math.min(innerHeight-2,r.y+r.height/2))});for(const r of e.getClientRects()){if(r.width<=0||r.height<=0)continue;const p=point(r);if(e.contains(document.elementFromPoint(p.x,p.y)))return p;}return point(e.getBoundingClientRect());})()')


def remember_scroll_pose(cdp,name):
    cdp.evaluate('window['+json.dumps(name)+']=[...document.querySelectorAll("*")].filter(e=>e.scrollWidth>e.clientWidth||e.scrollHeight>e.clientHeight||e.scrollLeft||e.scrollTop).map(e=>[e,e.scrollLeft,e.scrollTop])')


def restore_scroll_pose(cdp,name):
    # Restore with instant API scrolling without overriding the actual CSS
    # scroll-behavior being compared. Refuse clamping
    # or detached scrollers, which could otherwise hide a geometry change.
    return cdp.evaluate('(()=>{const pose=window['+json.dumps(name)+'];if(!pose)throw Error("Missing scroll pose");for(const [e,x,y] of pose){if(!e.isConnected)throw Error("Scroll pose element detached");e.scrollTo({left:x,top:y,behavior:"instant"});if(e.scrollLeft!==x||e.scrollTop!==y)throw Error("Scroll pose cannot be restored: "+e.tagName+" "+x+","+y+" -> "+e.scrollLeft+","+e.scrollTop);}return {scrollers:pose.length,root:[scrollX,scrollY]};})()')


def keyboard_modality(cdp):
    # A trusted non-navigation key enables native :focus-visible without Tab's
    # default scroll to the next control. Each target still receives real focus
    # and must satisfy the native :focus/:focus-visible assertions below.
    for kind in ('keyDown','keyUp'):
        cdp.call('Input.dispatchKeyEvent',{'type':kind,'key':'F24','code':'F24','windowsVirtualKeyCode':135})


def native_control(cdp,control,node,mode,native_focus):
    """Compare a large control using complete native document snapshots.

    Reading every property separately in JS becomes prohibitively expensive
    for disclosures containing entire town directories. Native snapshots cover
    the whole visible document, including dependencies outside the control.
    """
    selector=json.dumps(control['selector'])
    original_open=None
    try:
        switch(cdp,False)
        cdp.call('Input.dispatchMouseEvent',{'type':'mouseMoved','x':0,'y':0,'button':'none'})
        cdp.evaluate('scrollTo({top:0,left:0,behavior:"instant"})')
        remember_scroll_pose(cdp,'__styleNativeScrolls')
        if mode=='hover':
            point=hover_point(cdp,control['selector'])
            cdp.call('Input.dispatchMouseEvent',dict(type='mouseMoved',button='none',**point))
            forced=['hover']
        elif mode.startswith('focus'):
            if mode=='focus-visible':
                keyboard_modality(cdp)
            if native_focus:
                valid=cdp.evaluate('(()=>{const e=document.querySelector('+selector+');e.focus({preventScroll:true});return e.matches(":focus")&&('+str(mode!='focus-visible').lower()+'||e.matches(":focus-visible"));})()')
                if not valid:raise RuntimeError('Native focus coverage lost: '+control['selector'])
                forced=[]
            else:forced=['focus','focus-visible'] if mode=='focus-visible' else ['focus']
        else:
            original_open=cdp.evaluate('document.querySelector('+selector+').parentElement.open')
            cdp.evaluate('document.querySelector('+selector+').parentElement.open=true')
            forced=[]
        cdp.call('CSS.forcePseudoState',{'nodeId':node,'forcedPseudoClasses':forced})
        if mode=='hover':remember_scroll_pose(cdp,'__styleNativeScrolls')
        restore_scroll_pose(cdp,'__styleNativeScrolls')
        # Opening a disclosure can introduce new scroll boxes.
        remember_scroll_pose(cdp,'__styleNativeScrolls')
        settle_paint(cdp)
        before=computed(cdp)
        camera=cdp._style_snapshot_scroll
        switch(cdp,True)
        restore_scroll_pose(cdp,'__styleNativeScrolls');settle_paint(cdp)
        after=computed(cdp)
        if camera!=cdp._style_snapshot_scroll:raise RuntimeError('Native control snapshot camera changed: '+str((camera,cdp._style_snapshot_scroll)))
        return differences(before,after)
    finally:
        cdp.call('CSS.forcePseudoState',{'nodeId':node,'forcedPseudoClasses':[]})
        if original_open is not None:
            cdp.evaluate('document.querySelector('+selector+').parentElement.open='+str(original_open).lower())
        switch(cdp,False)


def compare_controls(cdp,targets,*,native_threshold=512):
    initialize_control_capture(cdp)
    remember_scroll_pose(cdp,'__styleStateScrolls')
    nodes=control_nodes(cdp,targets)
    native_focus=set(cdp.evaluate('('+json.dumps([c['selector'] for c in targets])+').map((s,i)=>{const e=document.querySelector(s);return (e.tabIndex>=0||e.isContentEditable)&&!e.disabled?i:-1}).filter(i=>i>=0)'))
    sizes=cdp.evaluate('('+json.dumps([c['selector'] for c in targets])+').map(s=>{const e=document.querySelector(s);return [e.querySelectorAll("*").length,e.tagName==="SUMMARY"?e.parentElement.querySelectorAll("*").length:0]})')
    changes=[];count=0
    cdp._style_native_control_states=0
    for mode in ('hover','focus','focus-visible','open'):
        indices=[i for i,c in enumerate(targets) if mode!='open' or c['tag']=='SUMMARY']
        large=[i for i in indices if sizes[i][mode=='open']>=native_threshold]
        indices=[i for i in indices if i not in large]
        for candidate in (False,True):
            switch(cdp,candidate)
            restore_scroll_pose(cdp,'__styleStateScrolls')
            if mode!='hover':cdp.call('Input.dispatchMouseEvent',{'type':'mouseMoved','x':0,'y':0,'button':'none'})
            if mode.startswith('focus'):
                # Keyboard modality makes :focus-visible native. Batch small
                # synchronous groups to avoid thousands of protocol round trips;
                # each control still receives focus and its own complete capture.
                if mode=='focus-visible':
                    keyboard_modality(cdp)
                cdp.evaluate("window.scrollTo({top:0,left:0,behavior:'instant'})")
                restore_scroll_pose(cdp,'__styleStateScrolls')
                batch_indices=[i for i in indices if i in native_focus]
                for start in range(0,len(batch_indices),32):
                    batch=[(i,targets[i]['selector']) for i in batch_indices[start:start+32]]
                    results=cdp.evaluate('(()=>{const changes=[];for(const [i,s] of '+json.dumps(batch)+'){const e=document.querySelector(s);e.focus({preventScroll:true});if(!e.matches(":focus")||('+str(mode=='focus-visible').lower()+'&&!e.matches(":focus-visible")))throw Error("Native focus coverage lost: "+s);const delta=window.__styleCaptureControl(s,'+json.dumps(mode+'/')+'+i,'+str(candidate).lower()+','+json.dumps(mode)+');if(delta?.length)changes.push({index:i,details:delta});}return changes;})()')
                    if candidate:
                        count+=len(batch)
                        changes.extend({'control':targets[d['index']],'state':mode,'details':d['details']} for d in results)
                current_indices=[i for i in indices if i not in native_focus]
            else:current_indices=indices
            previous=None
            for i in current_indices:
                control=targets[i];node=nodes[i]
                if previous:cdp.call('CSS.forcePseudoState',{'nodeId':previous,'forcedPseudoClasses':[]})
                if mode=='hover':
                    point=hover_point(cdp,control['selector'])
                    cdp.call('Input.dispatchMouseEvent',{'type':'mouseMoved','x':point['x'],'y':point['y'],'button':'none'})
                    # The real pointer already supplies native ancestor hover
                    # and :has() dependencies. Re-forcing an existing hover
                    # makes Chromium recalculate the entire long document.
                    # Keep the fallback for clipped/covered controls, and refuse
                    # to capture a control that never entered the requested state.
                    # The type prefix also avoids the special standalone
                    # :hover selector restriction in quirks-mode test fixtures.
                    hover_query='(()=>{const e=document.querySelector('+json.dumps(control['selector'])+');return e.matches(e.localName+":hover")})()'
                    hovered=cdp.evaluate(hover_query)
                    if not hovered:
                        cdp.call('CSS.forcePseudoState',{'nodeId':node,'forcedPseudoClasses':['hover']});previous=node
                    if not cdp.evaluate(hover_query):
                        raise RuntimeError('Hover coverage lost: '+control['selector'])
                else:
                    forced=['focus','focus-visible'] if mode=='focus-visible' else ['focus'] if mode=='focus' else []
                    cdp.call('CSS.forcePseudoState',{'nodeId':node,'forcedPseudoClasses':forced})
                    previous=node
                delta=cdp.evaluate('window.__styleCaptureControl('+','.join((json.dumps(control['selector']),json.dumps(mode+'/'+str(i)),str(candidate).lower(),json.dumps(mode)))+')')
                if candidate:
                    count+=1
                    if delta:changes.append({'control':control,'state':mode,'details':delta})
            if previous:cdp.call('CSS.forcePseudoState',{'nodeId':previous,'forcedPseudoClasses':[]})
        cdp.evaluate('window.__styleStateRows.clear();window.__styleStateSignatures.clear();window.__styleStateStyles.length=0;')
        for i in large:
            delta=native_control(cdp,targets[i],nodes[i],mode,i in native_focus)
            count+=1;cdp._style_native_control_states+=1
            if delta:changes.append({'control':targets[i],'state':mode,'backend':'native-full-document','details':delta})
    switch(cdp,False);cdp.evaluate('window.scrollTo({top:0,left:0,behavior:"instant"})')
    return changes,count,nodes

def normalized_html(text):
    return re.sub(r'<style data-reader-module="guide-layout">.*?</style>|<link\b[^>]*rel="stylesheet"[^>]*>', '', text,flags=re.S)


def html_contract(old,new):
    changes=[]
    old_files={p.relative_to(old) for p in old.rglob('*.html')}
    new_files={p.relative_to(new) for p in new.rglob('*.html')}
    changes.extend('new HTML: '+str(p) for p in sorted(new_files-old_files))
    for p in sorted(old.rglob('*.html')):
        q=new/p.relative_to(old)
        if not q.is_file():changes.append(str(p.relative_to(old)));continue
        a,b=p.read_text(),q.read_text()
        if p.relative_to(old).parts[0]=='uutiset':
            a=re.sub(r'<link\b[^>]*rel="stylesheet"[^>]*>','',a);b=re.sub(r'<link\b[^>]*rel="stylesheet"[^>]*>','',b)
        else:a,b=normalized_html(a),normalized_html(b)
        if a!=b:changes.append(str(p.relative_to(old)))
    return changes


def case_key(row):
    return (row['page']['type'],row['page']['path'],row['width'],row['theme'],row['medium'])


def restore_checkpoint(path,report,pages,output):
    """Reuse only completed cases, with explicit tool and checkpoint provenance.

    The destination must be empty. Completed artifacts are linked into it and
    skipped forever, so later writes cannot mutate their shared source inodes.
    Interrupted, uncheckpointed artifacts are never reused.
    """
    raw=path.read_bytes();saved=json.loads(raw)
    for field in ('clock','candidate_css_sha256','old','new','html_differences'):
        if saved[field]!=report[field]:raise ValueError('Checkpoint mismatch: '+field)
    if saved.get('complete') or saved.get('pdf'):
        raise ValueError('Resume requires an incomplete pre-PDF checkpoint')
    wanted={(p['type'],p['path'],w,t,m) for p in pages for w in WIDTHS for t in ('light','dark') for m in ('screen','print')}
    completed=set();names=set()
    for row in saved['cases']:
        key=case_key(row)
        expected_id=hashlib.sha256(json.dumps([row['page'],row['width'],row['theme'],row['medium']],sort_keys=True).encode()).hexdigest()[:14]
        if key not in wanted or key in completed or row['id']!=expected_id:
            raise ValueError('Invalid or duplicate checkpoint case: '+str(key))
        if row['computed_differences'] or any(row.get('state_computed_differences',{}).values()):
            raise ValueError('Checkpoint contains computed differences')
        if row['medium']=='screen' and row.get('control_states',-1)<3*(row.get('controls',0)+row.get('expanded_controls',0)):
            raise ValueError('Checkpoint lacks individual control coverage')
        completed.add(key)
        artifacts=list(path.parent.glob(row['id']+'-*'))
        if not (path.parent/(row['id']+'-contact.jpg')).is_file():
            raise ValueError('Checkpoint contact artifact missing')
        names.update(p.name for p in artifacts if p.is_file())
    for diff in saved['differences']:
        if case_key(diff) not in completed or diff.get('details'):
            raise ValueError('Checkpoint has uncompleted or computed difference')
        for name in diff.get('pixel_pictures',[]):
            if name not in names:raise ValueError('Checkpoint difference artifact missing: '+name)
    if any(output.iterdir()):raise ValueError('Resume destination must be empty')
    for name in sorted(names):os.link(path.parent/name,output/name)
    report['cases']=saved['cases'];report['differences']=saved['differences']
    report['segments']=saved.get('segments',[])+[dict(tool_sha256=saved['tool_sha256'],completed_cases=len(saved['cases']),checkpoint=str(path),checkpoint_sha256=hashlib.sha256(raw).hexdigest())]
    return completed


def run(old,new,output,*,quick=False,only=None,interactions=True,resume=None):
    output.mkdir(parents=True,exist_ok=True)
    if not resume and any(output.iterdir()):raise ValueError('Comparison destination must be empty')
    pages=cases(old)
    if only:pages=[p for p in pages if any(s in p['path'] or s==p['type'] for s in only)]
    if quick:pages=[p for p in pages if p['type'] in ('front','article','guide','municipality','search-results','consent')][:10]
    contract=html_contract(old,new)
    tool_hash=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    report={'clock':CLOCK.isoformat(),'process_id':os.getpid(),'tool_sha256':tool_hash,'candidate_css_sha256':hashlib.sha256((new/'mvp-assets/style.css').read_bytes()).hexdigest(),'motion_policy':'normal-motion CSS; finite animations finished and infinite animations paused at time zero; screenshot-only caret mask after comparing the real computed caret colours','old':str(old),'new':str(new),'html_differences':contract,'cases':[],'differences':[], 'pdf':[], 'complete':False,
      'method':'Separate fresh old/new navigations for the full resting matrix; same-DOM original/candidate stylesheet toggles for individual control states; separate fresh navigations for control-cohort pixels after proving equal HTML except stylesheet tags. Every visible layout/text box and supported computed property is compared, excluding nonvisual custom-property definitions. Each visible control, descendant, containing component and changed-pseudo-state selector target is compared individually under native hover/focus/keyboard-focus and native disclosure open, with forced states for nonfocusable controls. Full-page computed snapshots and pixels also cover simultaneous control states. Pixels use overlapping real scrolled 900px viewports, without captureBeyondViewport, so Chromium keeps its original scrollbar gutter and layout.'}
    if contract:raise ValueError('HTML changed outside stylesheet tags: '+str(contract[:10]))
    if resume and (quick or only or not interactions):raise ValueError('Resume requires the full matrix')
    completed=restore_checkpoint(resume,report,pages,output) if resume else set()
    report['resumed_cases']=len(completed)
    report['native_large_control_threshold']=512
    report['scroll_policy']='New segment: identical root/nested scroll poses; F24 establishes native keyboard modality without Tab navigation; no CSS overrides; restoration clamping/detachment and mismatched native snapshot cameras refuse'
    report['transport']='Complete WebSocket text messages; strict native UTF-8 decode, without the redundant pure-Python validation pass'
    report['method']+=' Large control subtrees (512 or more elements, including the parent disclosure for open) use native full-document snapshots for each individual state; all visible document dependencies, text and pseudo boxes are included.'
    (output/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    css=(new/'mvp-assets/style.css').read_text()
    started=time.monotonic()
    with reader.serve(old) as old_base,reader.serve(new) as new_base,reader.chromium() as cdp:
        capture_transport(cdp)
        cdp.call('DOM.enable');cdp.call('CSS.enable');cdp.call('Network.setCacheDisabled',{'cacheDisabled':False})
        for page in pages:
            for medium in ('screen','print'):
                for width in ((390,1024) if quick else WIDTHS):
                    for theme in ('light','dark'):
                        label=hashlib.sha256(json.dumps([page,width,theme,medium],sort_keys=True).encode()).hexdigest()[:14]
                        row=dict(page=page,width=width,theme=theme,medium=medium,id=label)
                        if case_key(row) in completed:continue
                        context=dict(row)
                        pair=[]
                        for base in (old_base,new_base):
                            prepare(cdp,base,page,width,theme,medium)
                            settle_paint(cdp)
                            sheets=cdp.evaluate('[...document.styleSheets].map(s=>s.href)')
                            if base==new_base and (len(sheets)!=1 or not sheets[0] or not sheets[0].endswith('/style.css')):raise RuntimeError('Candidate does not use exactly one stylesheet: '+str(sheets))
                            pair.append((computed(cdp),screenshot(cdp)))
                            row.setdefault('pixel_coverage',[]).append(cdp._style_pixel_coverage)
                        diff=differences(pair[0][0],pair[1][0]);px=pixel_diff(pair[0][1],pair[1][1])
                        row.update(elements=len(pair[0][0]),computed_differences=len(diff),pixels=px,pixel_hashes=[[hashlib.sha256(t).hexdigest() for t in tiles] for _,tiles in pair])
                        if diff or px.get('changed_pixels',0) or 'changed_pixels' not in px:
                            row['pixel_pictures']=pixel_evidence(output,label,pair[0][1],pair[1][1])
                            report['differences'].append(dict(context,pixels=px,details=diff,pixel_pictures=row['pixel_pictures']))
                        # Every native tile is compared; a compact contact image
                        # is retained for each equal pair. Changed native tiles
                        # are retained with a bounded three-tile sample per case.
                        from PIL import Image
                        from io import BytesIO
                        if width==390 and theme=='light' and medium=='screen':
                            row['native_samples']=[]
                            for side,(_,tiles) in zip(('before','after'),pair):
                                for position,index in (('top',0),('bottom',len(tiles)-1)):
                                    name=f'{label}-{side}-{position}.jpg'
                                    Image.open(BytesIO(tiles[index])).convert('RGB').save(output/name,quality=88)
                                    row['native_samples'].append(name)
                        tile=Image.open(BytesIO(pair[1][1][0]));tile=tile.crop((0,0,tile.width,min(900,tile.height)));tile.thumbnail((240,675));tile.convert('RGB').save(output/f'{label}-contact.jpg',quality=65)
                        if diff:
                            for side,(_,tiles) in zip(('before','after'),pair):
                                for i,tile in enumerate(tiles[:3]):(output/f'{label}-{side}-{i}.png').write_bytes(tile)
                        pair=[(None,tiles) for _,tiles in pair]
                        if interactions and medium=='screen':
                            prepare(cdp,old_base,page,width,theme,medium)
                            install_candidate(cdp,css)
                            targets=controls(cdp);row['controls']=len(targets);row['control_states']=0
                            state_changes,state_count,nodes=compare_controls(cdp,targets)
                            row['native_control_states']=cdp._style_native_control_states
                            # Closed disclosures contain additional real controls.
                            # Open the cohort, compare every newly visible target,
                            # then restore the exact original disclosure states.
                            cdp.evaluate("window.__styleExpanded=[...document.querySelectorAll('details')].map(e=>[e,e.open]);window.__styleExpanded.forEach(([e])=>e.open=true)")
                            expanded=[c for c in controls(cdp) if c['selector'] not in {t['selector'] for t in targets}]
                            if expanded:
                                extra_changes,extra_count,extra_nodes=compare_controls(cdp,expanded)
                                row['native_control_states']+=cdp._style_native_control_states
                                state_changes+=extra_changes;state_count+=extra_count;nodes+=extra_nodes;targets+=expanded
                            row['expanded_controls']=len(expanded)
                            row['control_states']=state_count
                            report['differences'].extend(dict(context,**d) for d in state_changes)
                            # Pixel coverage for every control's native state;
                            # forcing the cohort together keeps long-guide work bounded.
                            row['state_pixels']={}
                            modes=('hover','focus','focus-visible')+(('open',) if any(c['tag']=='SUMMARY' for c in targets) else ())
                            cdp.evaluate('window.__styleExpanded.forEach(([e,open])=>e.open=open)')
                            for mode in modes:
                                captures=[];inventories=[]
                                for base in (old_base,new_base):
                                    prepare(cdp,base,page,width,theme,medium)
                                    cdp.call('Input.dispatchMouseEvent',{'type':'mouseMoved','x':0,'y':0,'button':'none'})
                                    cdp.evaluate("document.querySelectorAll('details').forEach(e=>e.open=true)")
                                    cohort=controls(cdp);inventories.append(cohort)
                                    if mode.startswith('focus') and cohort:
                                        cdp.evaluate('(()=>{const a='+json.dumps([c['selector'] for c in cohort])+'.map(s=>document.querySelector(s));(a.find(e=>e.closest("header"))||a[0]).focus({preventScroll:true})})()')
                                    if mode!='open':
                                        forced=['focus','focus-visible'] if mode=='focus-visible' else [mode]
                                        force_pseudo_batch(cdp,control_nodes(cdp,cohort),forced)
                                    settle_paint(cdp)
                                    captures.append((computed(cdp),screenshot(cdp)))
                                    row.setdefault('state_pixel_coverage',{}).setdefault(mode,[]).append(cdp._style_pixel_coverage)
                                delta=pixel_diff(captures[0][1],captures[1][1]);row['state_pixels'][mode]=delta
                                visual=differences(captures[0][0],captures[1][0])
                                captures=[(None,tiles) for _,tiles in captures]
                                row.setdefault('state_computed_differences',{})[mode]=len(visual)
                                if inventories[0]!=inventories[1]:visual.append({'control_inventory':inventories})
                                if visual or delta.get('changed_pixels',0) or 'changed_pixels' not in delta:
                                    pictures=pixel_evidence(output,label+'-'+mode,captures[0][1],captures[1][1])
                                    report['differences'].append(dict(context,state=mode,pixels=delta,details=visual,pixel_pictures=pictures))
                                tile=Image.open(BytesIO(captures[1][1][0]));tile=tile.crop((0,0,tile.width,min(900,tile.height)));tile.thumbnail((180,510));tile.convert('RGB').save(output/f'{label}-{mode}-contact.jpg',quality=50)
                        report['cases'].append(row)
                        print(json.dumps({k:row[k] for k in ('id','page','width','theme','medium','computed_differences','pixels')}),flush=True)
                        (output/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
        christmas='/oppaat/joulu-2026/'
        school=next((p['path'] for p in pages if 'koulu' in p['path']),None)
        article=next((p['path'] for p in pages if p['type']=='article'),None)
        if not quick and not only and (not school or not article):
            raise RuntimeError('Required school/article PDF coverage missing')
        for route,selected in ((christmas,False),(christmas,True),(school,False),(article,False)):
            if not route:continue
            counts=[]
            for side,base in (('before',old_base),('after',new_base)):
                payload,count=pdf(cdp,base,route,selected);counts.append(count)
                name=hashlib.sha256((route+str(selected)).encode()).hexdigest()[:10]
                (output/f'{name}-{side}.pdf').write_bytes(payload)
            report['pdf'].append({'path':route,'selected':selected,'counts':counts})
    report.update(complete=not quick and not only and interactions,elapsed_seconds=round(time.monotonic()-started,3))
    if hashlib.sha256(Path(__file__).read_bytes()).hexdigest()!=tool_hash:raise RuntimeError('Comparison tool changed during measurement')
    report['computed_equal']=not any(d.get('details') for d in report['differences'])
    report['pixel_equal']=not any(d.get('pixels',{}).get('changed_pixels',0) or 'changed_pixels' not in d.get('pixels',{}) for d in report['differences'])
    report['ok']=not report['differences'] and all(p['counts'][0]==p['counts'][1] for p in report['pdf'])
    (output/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--old',type=Path,required=True);parser.add_argument('--new',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True);parser.add_argument('--quick',action='store_true')
    parser.add_argument('--only',action='append');parser.add_argument('--no-interactions',action='store_true')
    parser.add_argument('--resume',type=Path,help='Completed-case report from a separate immutable output directory')
    args=parser.parse_args()
    report=run(args.old.resolve(),args.new.resolve(),args.output.resolve(),quick=args.quick,only=args.only,interactions=not args.no_interactions,resume=args.resume.resolve() if args.resume else None)
    print(json.dumps({k:v for k,v in report.items() if k not in ('cases','differences')}))
    raise SystemExit(0 if report['ok'] else 1)
