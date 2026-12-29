/* Browser measurements only. No mutations to application code or production data. */
(() => {
  'use strict';
  const main = document.querySelector('main');
  const styles=new WeakMap(), selectors=new WeakMap(), visibility=new WeakMap(), srCache=new WeakMap(), backgrounds=new WeakMap(), opacityCache=new WeakMap(), effects=new WeakMap(), colors=new Map();
  function style(e,pseudo){if(pseudo)return getComputedStyle(e,pseudo);if(!styles.has(e))styles.set(e,getComputedStyle(e));return styles.get(e);}
  const design=__READER_DESIGN__;
  const components=new WeakMap();
  function component(e){
    if(!e)return 'page';if(components.has(e))return components.get(e);
    const landmark=e.closest('dialog,header,footer,main,nav')?.tagName.toLowerCase()||'body';
    const tail=[];let name='';
    for(let n=e;n&&n!==document.documentElement;n=n.parentElement){
      const classes=[...n.classList].filter(c=>!/^(?:is-|has-|active$|selected$|visually-hidden$|sr-only$)/.test(c)&&!/[0-9]/.test(c));
      if(classes.length){name='.'+classes[0];break;}
      tail.unshift(n.tagName.toLowerCase());if(n.matches('main,header,footer,nav,dialog'))break;
    }
    const value=landmark+' '+[name,...tail].filter(Boolean).join(' > ');components.set(e,value);return value;
  }
  function accepted(rule,e,details){return design.entries.some(d=>d.rules.includes(rule)&&e.matches(d.selector)&&
    (!d.theme||d.theme===theme)&&(!d.colors||d.colors.includes(details.color))&&
    (!d.photo||imageBehind(e,e.getBoundingClientRect())));}
  const findings = [], groups = new Map(), tokens = [], dates = [], links = [], textRects = [];
  function selector(e) {
    if(!e||e===document.documentElement)return 'html';
    if(e===document.body)return 'body';
    if(selectors.has(e))return selectors.get(e);
    let value;
    if(e.id)value='#'+CSS.escape(e.id);
    else {
      const n=[...e.parentElement.children].filter(x=>x.tagName===e.tagName).indexOf(e)+1;
      value=(e.parentElement===document.body?'':selector(e.parentElement)+' > ')+e.tagName.toLowerCase()+':nth-of-type('+n+')';
    }
    selectors.set(e,value);return value;
  }
  function box(e) {
    let r=e.getBoundingClientRect();
    // Hidden text has no own geometry: show its nearest rendered container.
    for(let n=e.parentElement;(!r.width||!r.height)&&n;n=n.parentElement)r=n.getBoundingClientRect();
    return {x:r.x+scrollX,y:r.y+scrollY,width:r.width,height:r.height};
  }
  const approved=new Map();
  function add(rule,e,message,details={}) {
    if(accepted(rule,e,details)){
      const key=rule+'|'+component(e);if(!approved.has(key))approved.set(key,new Set());approved.get(key).add(e);return;
    }
    const name=component(e),row={selector:selector(e),component:name,message,box:box(e),...details};
    const identity=rule+'|'+name;if(!groups.has(identity))groups.set(identity,{rule,component:name,samples:[]});groups.get(identity).samples.push(row);
  }
  function shown(e) {
    if(!visibility.has(e))visibility.set(e,isShown(e));
    return visibility.get(e);
  }
  function isShown(e) {
    // Native paint visibility handles details' shadow content in both screen
    // and print. Cached layout rectangles alone do not prove text is painted.
    return e.checkVisibility({checkOpacity:true,checkVisibilityCSS:true});
  }
  function collapsed(e) {
    const d=e.closest('details:not([open])');
    if(d && d.querySelector('summary'))return true;
    for(let n=e;n&&n!==main;n=n.parentElement) {
      if(n.id && [...document.querySelectorAll('[aria-controls]')].some(c=>
        c.getAttribute('aria-controls').split(/\s+/).includes(n.id) && shown(c)))return true;
    }
    return false;
  }
  function leftOffPaper(e) {
    // Shop hours print for the chosen town only (all of them take over 200 pages), and the paper says how.
    // Without that visible note the same omission is a fault.
    if(media!=='print'||!e.closest('.guide-shop-hours>.guide-print-omit'))return false;
    const how=document.querySelector('.guide-shop-hours>.guide-print-note');
    return !!how&&shown(how);
  }
  function srOnly(e) {
    if(!e)return false;
    if(srCache.has(e))return srCache.get(e);
    const s=style(e),result=/rect\(0px,? 0px,? 0px,? 0px\)/.test(s.clip)||s.clipPath==='inset(50%)'||srOnly(e.parentElement);
    srCache.set(e,result);return result;
  }
  function color(s) {
    if(!colors.has(s)){const v=/^rgba?\(/.test(s)?s.match(/[\d.]+/g):null;colors.set(s,v?{r:+v[0],g:+v[1],b:+v[2],a:v.length>3?+v[3]:1}:null);}
    return colors.get(s);
  }
  function over(f,b){const a=f.a+b.a*(1-f.a);if(!a)return {r:0,g:0,b:0,a:0};
    return {r:(f.r*f.a+b.r*b.a*(1-f.a))/a,g:(f.g*f.a+b.g*b.a*(1-f.a))/a,b:(f.b*f.a+b.b*b.a*(1-f.a))/a,a};}
  function groupOpacity(e){if(!e)return 1;if(!opacityCache.has(e))opacityCache.set(e,+style(e).opacity*groupOpacity(e.parentElement));return opacityCache.get(e);}
  function ownPaintEffect(e){const s=style(e);return ['filter','clipPath','maskImage'].some(p=>s[p]&&s[p]!=='none')||s.mixBlendMode&&s.mixBlendMode!=='normal';}
  function paintEffect(e){if(!e)return false;if(!effects.has(e))effects.set(e,ownPaintEffect(e)||paintEffect(e.parentElement));return effects.get(e);}
  function flatten(e,paint){
    for(let n=e;n;n=n.parentElement){const s=style(n),bg=color(s.backgroundColor);
      if(s.backgroundImage!=='none'||!bg)return null;
      paint=over(paint,bg);paint.a*=+s.opacity;}
    return over(paint,{r:255,g:255,b:255,a:1});
  }
  function background(e) {
    if(!e)return {r:255,g:255,b:255,a:1};
    if(paintEffect(e))return null;
    if(groupOpacity(e)!==1)return flatten(e,{r:0,g:0,b:0,a:0});
    if(!backgrounds.has(e))backgrounds.set(e,computeBackground(e));
    return backgrounds.get(e);
  }
  function computeBackground(e) {
    if(!e)return {r:255,g:255,b:255,a:1};
    const s=style(e);
    if(s.backgroundImage!=='none')return null; // Image/gradient contrast needs pixel inspection.
    const c=color(s.backgroundColor);if(!c)return null;
    if(c.a===1)return c;
    const under=background(e.parentElement);return under?over(c,under):null;
  }
  function luminance(c){return [.2126,.7152,.0722].reduce((a,k,i)=>{
    const v=[c.r,c.g,c.b][i]/255;return a+k*(v<=.04045?v/12.92:((v+.055)/1.055)**2.4);},0);}
  function ratio(a,b){const x=luminance(a),y=luminance(b);return (Math.max(x,y)+.05)/(Math.min(x,y)+.05);}
  const theme=document.documentElement.dataset.theme||window.__readerTheme||'light';
  const media=window.__readerMedia||'screen';
  if(!main)add('missing-main',document.body,'Page has no main content');
  if(Math.max(document.documentElement.scrollWidth,document.body.scrollWidth)>innerWidth+2)
    add('sideways-overflow',main||document.body,'Page is wider than viewport',{scrollWidth:document.documentElement.scrollWidth,viewport:innerWidth});
  const imageRects=[...document.images].filter(shown).map(image=>({image,rect:image.getBoundingClientRect()}));
  function imageBehind(e,boxes){if(!Array.isArray(boxes))boxes=[boxes];return imageRects.some(({image,rect:r})=>{
    if(!boxes.some(box=>r.left<box.right&&r.right>box.left&&r.top<box.bottom&&r.bottom>box.top))return false;
    // An opaque badge or dialog can cover the photograph. Its solid background
    // remains measurable; a common ancestor behind the photo cannot cover it.
    for(let n=e;n&&!n.contains(image);n=n.parentElement){const c=color(style(n).backgroundColor);
      if(c?.a===1&&groupOpacity(n)===1)return false;}
    return true;
  });}
  const visibleText=new Set(),visibleTargets=new Set();
  const norm=t=>t.trim().replace(/\s+/g,' ');
  for(const e of (main||document.body).querySelectorAll('*'))if(shown(e)){
    for(const n of e.childNodes)if(n.nodeType===Node.TEXT_NODE&&norm(n.textContent))visibleText.add(norm(n.textContent));
    if(e.matches('a[href]'))visibleTargets.add(e.getAttribute('href'));
  }
  function duplicate(e,text){const a=e.closest('a[href]');return visibleText.has(norm(text))||!!(a&&visibleTargets.has(a.getAttribute('href')));}
  let unmeasuredContrast=0;
  const walker=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
  while(walker.nextNode()) {
    const node=walker.currentNode,e=node.parentElement,text=node.textContent.trim().replace(/\s+/g,' ');
    if(!text||e.closest('script,style,noscript,template,svg,option')||srOnly(e))continue;
    const skip=e.closest('a[href^="#"]');
    if(skip&&skip.getBoundingClientRect().right<0&&document.querySelector('main')?.id===skip.hash.slice(1))continue;
    const s=style(e),visible=shown(e);
    const repeated=!visible&&duplicate(e,text);
    const card=e.closest('.portal-teaser,.portal-row-card,.portal-feed-item');
    const visibleStoryTarget=card&&[...card.querySelectorAll('a[href]')].some(a=>new URL(a.href).pathname.startsWith('/uutiset/')&&shown(a));
    // Hidden optional card decks remain hidden-text faults, but a list of
    // readable story links is not an unreadable page. If the card or its
    // headline is hidden too, its text contributes to the severe threshold.
    const supportingDeck=!!(visibleStoryTarget&&e.closest('p')&&!e.closest('.single-article'));
    const token=main?.contains(e)?{selector:selector(e),component:component(e),text,visible,collapsed:collapsed(e)||repeated||leftOffPaper(e),supportingDeck}:null;
    if(token)tokens.push(token);
    if(!visible){if(main?.contains(e)&&media!=='print'&&!collapsed(e)&&!repeated)add('hidden-text',e,'Main text is hidden without a visible disclosure control',{text:text.slice(0,200)});continue;}
    const range=document.createRange();range.selectNodeContents(node);
    const rects=[...range.getClientRects()].filter(r=>r.width>0&&r.height>0);
    if(!rects.length&&main?.contains(e)&&!collapsed(e)){
      if(token)token.visible=false;
      if(media!=='print')add('hidden-text',e,'Main text has no rendered glyph area',{text:text.slice(0,200)});
      else if(e.closest('table'))add('print-hidden-text',e,'Printing removes the glyph area of table data',{text:text.slice(0,200)});
    }
    for(const r of rects)textRects.push({e,r,text:text.slice(0,100)});
    if(main?.contains(e)&&rects.some(r=>r.left < -2||r.right>innerWidth+2)){
      let scrollable=false;
      for(let n=e.parentElement;n&&n!==document.body;n=n.parentElement){
        if(/auto|scroll/.test(style(n).overflowX)&&n.scrollWidth>n.clientWidth+2){scrollable=true;break;}}
      if(!scrollable){add('offscreen-text',e,'Text extends outside the viewport without a reachable scroller',{text:text.slice(0,150)});
        if(token&&rects.every(r=>r.right<=0||r.left>=innerWidth))token.visible=false;}
    }
    const bg=imageBehind(e,rects)?null:background(e),fg=color(s.color);
    if(bg&&fg){const ink=groupOpacity(e)===1?over(fg,bg):flatten(e,fg),contrast=ratio(ink,bg);if(contrast<4.5-1e-6)add('contrast',e,'Text contrast is below 4.5:1',{text:text.slice(0,100),contrast:+contrast.toFixed(3),foreground:s.color,renderedForeground:ink,background:bg});}
    else {unmeasuredContrast++;add('contrast-unmeasured',e,'Contrast needs pixel review: no solid rendered background is available',{text:text.slice(0,100),foreground:s.color});}
    for(let n=e;n&&n!==main;n=n.parentElement){
      const st=style(n),r=n.getBoundingClientRect();
      if((/hidden|clip/.test(st.overflowY)&&rects.some(t=>t.bottom>r.bottom+2||t.top<r.top-2))||
         (/hidden|clip/.test(st.overflowX)&&rects.some(t=>t.right>r.right+2||t.left<r.left-2))){
        if(token&&rects.every(t=>(/hidden|clip/.test(st.overflowY)&&(t.bottom<=r.top||t.top>=r.bottom))||(/hidden|clip/.test(st.overflowX)&&(t.right<=r.left||t.left>=r.right))))token.visible=false;
        if(!(n.tagName==='P'&&parseInt(st.webkitLineClamp)>0&&parseInt(st.webkitLineClamp)<=4&&n.closest('.portal-teaser,.portal-row-card,.portal-feed-item,.portal-news-section')))add('clipped-text',n,'Text is clipped by an ancestor',{text:text.slice(0,120)});break;}
    }
    // Measure rendered fragments of individual words, not only CSS declarations.
    if((s.wordBreak==='break-all'||s.overflowWrap==='anywhere'||s.overflowWrap==='break-word')&&text.length>=5){
      const re=/[A-Za-zÅÄÖåäö]{6,}/g;let match;
      while((match=re.exec(node.textContent))!==null){range.setStart(node,match.index);range.setEnd(node,match.index+match[0].length);
        // A hyphen the browser adds is a box of its own on the same line: count lines, not boxes.
        const lines=[...range.getClientRects()].filter(r=>r.width>0).map(r=>r.top).sort((x,y)=>x-y).filter((top,i,all)=>!i||top-all[i-1]>2);
        if(lines.length>=3&&match[0].length/lines.length<=3){
          add('fragmented-words',e,'A word breaks every three letters or fewer',{word:match[0],lines:lines.length});break;}}
    }
    const a=e.closest('a[href]');
    if(a&&a.closest('p')&&!a.closest('nav')&&!a.querySelector('img,svg')&&s.textDecorationLine==='none'){
      const parent=a.parentElement,pc=color(style(parent).color),ac=color(style(a).color);
      if(pc&&ac&&ratio(pc,ac)<3)add('indistinguishable-link',a,'Running-text link lacks underline or 3:1 colour distinction',{text});
    }
  }
  // Compare rendered text fragments in nearby vertical bands. Ancestor text and
  // inline descendants are excluded; their rectangles legitimately share space.
  textRects.sort((a,b)=>a.r.top-b.r.top);
  for(let i=0;i<textRects.length;i++)for(let j=i+1;j<textRects.length;j++){
    const a=textRects[i],b=textRects[j];if(b.r.top>=a.r.bottom-2)break;
    if(a.e.contains(b.e)||b.e.contains(a.e))continue;
    const w=Math.min(a.r.right,b.r.right)-Math.max(a.r.left,b.r.left);
    const h=Math.min(a.r.bottom,b.r.bottom)-Math.max(a.r.top,b.r.top);
    if(w>Math.min(a.r.width,b.r.width)*.5&&h>Math.min(a.r.height,b.r.height)*.5)
      add('overlapping-text',a.e,'Unrelated text fragments overlap',{text:a.text,other:b.text,otherSelector:selector(b.e)});
  }
  for(const e of [document.documentElement,document.body,...document.querySelectorAll('body *')]) {
    if(!shown(e)||e.closest('svg,option')||e.tagName==='IMG'||srOnly(e))continue;
    const r=e.getBoundingClientRect(),s=style(e),own=color(s.backgroundColor);
    const covered=[...e.children].some(child=>{if(child.tagName!=='IMG'||!child.naturalWidth)return false;
      const b=child.getBoundingClientRect();return b.left<=r.left&&b.top<=r.top&&b.right>=r.right&&b.bottom>=r.bottom;});
    if(covered)continue;
    if(media!=='print'&&(s.backgroundImage!=='none'||!own||ownPaintEffect(e)))
      add('surface-unmeasured',e,'Surface needs pixel review: paint effects or unsupported colours prevent a solid-colour palette check',{backgroundImage:s.backgroundImage,filter:s.filter,clipPath:s.clipPath,maskImage:s.maskImage,mixBlendMode:s.mixBlendMode});
    const c=own&&own.a>0?background(e):null;
    if(c&&r.width>0&&r.height>0){
      const white=[c.r,c.g,c.b].every(v=>Math.abs(v-255)<1e-7);
      const navy=false; // Reviewed navy components are scoped in reader_design.json.
      if(theme==='light'&&media!=='print'&&!white&&!navy)
        add('nonwhite-light-surface',e,'Light-mode surface is neither white nor approved navy',{color:s.backgroundColor});
      if(theme==='dark'&&media!=='print'&&luminance(c)>.65)
        add('light-dark-surface',e,'Light surface remains in dark mode',{color:s.backgroundColor});
    }
  }
  const targets=[...document.querySelectorAll('a[href],button,input:not([type=hidden]),select,summary,[role=button]')].filter(shown);
  const targetRects=new WeakMap(targets.map(e=>[e,e.getBoundingClientRect()]));
  for(const e of targets){
    if(!shown(e)||srOnly(e)||e.closest('p')&&e.tagName==='A')continue;
    const r=targetRects.get(e),s=style(e);
    const dataLink=e.tagName==='A'&&e.closest('table,ul,ol')&&!e.closest('nav,[role=navigation],header,footer');
    const minimum=dataLink?24:44;
    const spaced=dataLink&&!targets.some(other=>{if(other===e||e.contains(other)||other.contains(e))return false;
      const b=targetRects.get(other),x=r.x+r.width/2,y=r.y+r.height/2;
      if(b.width<24||b.height<24)return Math.hypot(x-(b.x+b.width/2),y-(b.y+b.height/2))<24;
      return Math.hypot(x-Math.max(b.left,Math.min(x,b.right)),y-Math.max(b.top,Math.min(y,b.bottom)))<12;});
    // Nobody taps paper; there the printed web addresses also stretch and wrap the link boxes.
    if(media!=='print'&&(r.width<minimum||r.height<minimum)&&!spaced)add('small-target',e,'Pointer target fails '+minimum+' px size/spacing',{width:r.width,height:r.height,minimum,layout:[s.display,s.minWidth,s.minHeight,s.fontSize,s.lineHeight,s.padding,s.borderWidth].join('|'),text:e.textContent.trim().slice(0,100)});
    if((e.tagName==='BUTTON'||e.tagName==='INPUT'&&/button|submit|reset/.test(e.type))&&e.scrollWidth>e.clientWidth+2)
      add('clipped-control',e,'Control label does not fit');
    let label='',inkStyle=s,placeholder=false;
    if(e.tagName==='SELECT')label=e.selectedOptions[0]?.textContent||'';
    if(e.tagName==='INPUT'&&/^(text|search|email|url|tel|number|button|submit|reset|date|time|datetime-local)$/.test(e.type)){
      label=e.value||e.placeholder||'';
      placeholder=!e.value&&!!e.placeholder;
      if(placeholder)inkStyle=style(e,'::placeholder');
    }
    if(label){const bg=imageBehind(e,r)?null:background(e),raw=color(inkStyle.color);
      if(bg&&raw){const fg={...raw,a:raw.a*(placeholder?+inkStyle.opacity:1)};
        const ink=groupOpacity(e)===1?over(fg,bg):flatten(e,fg),contrast=ratio(ink,bg);
        if(contrast<4.5-1e-6)add('contrast',e,'Form-control text contrast is below 4.5:1',{text:label,contrast:+contrast.toFixed(3),foreground:inkStyle.color,renderedForeground:ink,background:bg});}
      else {unmeasuredContrast++;add('contrast-unmeasured',e,'Form-control contrast needs pixel review',{text:label,foreground:inkStyle.color});}
    }
  }
  const tables=[];
  for(const table of document.querySelectorAll('main table')) {
    if(!shown(table)){
      if(leftOffPaper(table))continue;
      if(table.rows.length){if(media==='print')add('print-hidden-table',table,'Printing hides an entire data table');else if(!collapsed(table))add('inaccessible-table',table,'Data table is hidden on screen');}
      continue;
    }
    if(media!=='print')for(const row of table.rows){
      if(!shown(row)&&row.textContent.trim()&&!collapsed(row))add('inaccessible-table',row,'Data row is hidden on screen');
      else for(const cell of row.cells)if(!shown(cell)&&cell.textContent.trim()&&!collapsed(cell))add('inaccessible-table',cell,'Data column or cell is hidden on screen');
    }
    if(media==='print')for(const row of table.rows){
      if(!shown(row)&&row.textContent.trim())add('print-hidden-row',row,'Printing hides a data row');
      else for(const cell of row.cells)if(!shown(cell)&&cell.textContent.trim())add('print-hidden-cell',cell,'Printing hides a data column or cell');
    }
    let x=table.parentElement,scroller=null;
    for(;x&&x!==main;x=x.parentElement){const s=style(x);
      if(/auto|scroll|hidden|clip/.test(s.overflowX+' '+s.overflowY)){scroller=x;break;}}
    const e=scroller||table,s=style(e),horizontal=e.scrollWidth>e.clientWidth+2,vertical=e.scrollHeight>e.clientHeight+2;
    const description=(e.getAttribute('aria-describedby')||'').split(/\s+/).map(id=>document.getElementById(id)?.innerText||'').join(' ');
    const pseudo=['::before','::after'].map(p=>{const s=style(e,p);return s.display==='none'?'':s.content;}).join(' ');
    const label=(e.getAttribute('aria-label')||'')+' '+description+' '+(e.previousElementSibling?.innerText||'')+' '+
      (e.querySelector('caption')?.innerText||'')+' '+pseudo;
    const cue=/vierit|pyyhkä|scroll|swipe/i.test(label);
    if((horizontal||vertical)&&(!cue||e.tabIndex<0||!/auto|scroll/.test(horizontal?s.overflowX:s.overflowY)))
      add('inaccessible-table',e,'Overflowing table lacks a scroll cue, keyboard access, or reachable rows/columns',{horizontal,vertical,cue,tabIndex:e.tabIndex,overflowX:s.overflowX,overflowY:s.overflowY});
    if(media==='print'&&(horizontal||vertical))add('print-clipped-table',e,'Printing clips table rows or columns');
    const primary=e.matches('table')?e:e.querySelector('table');
    const inputTemplate=[e.className,primary?.className,primary?.rows[0]?.cells.length,s.overflowX,s.overflowY,horizontal,vertical].join('|');
    tables.push({selector:selector(e),horizontal,vertical,box:box(e),input_template:inputTemplate});
  }
  const leafBlocks=[...(main||document.body).querySelectorAll('p,h1,h2,h3,li,[data-end],[data-expires],[data-valid-until]')];
  for(const e of leafBlocks){if(!shown(e))continue;
    if(e.tagName==='LI'&&e.querySelector('li')||e.tagName==='ARTICLE'&&e.querySelector('article'))continue;
    const text=e.innerText.trim();if(text.length>1800)continue;
    dates.push({selector:selector(e),component:component(e),text,end:e.dataset.end||e.dataset.expires||e.dataset.validUntil||null,box:box(e)});
    if(/ei voimassa olevia säävaroituksia/i.test(text)&&!e.closest('[data-weather-source]'))
      add('unsupported-warning-promise',e,'An absolute no-warning claim needs authoritative current coverage',{text});
  }
  if(window.__readerFacts?.roads){
    for(const script of document.querySelectorAll('script[type="application/ld+json"]')){
      let ld;try{ld=JSON.parse(script.textContent);}catch(_){continue;}
      const guids=JSON.stringify(ld.citation||[]).match(/GUID\d+/g)||[];
      for(const guid of guids){const road=window.__readerFacts.roads[guid];
        if(road?.ended_at&&Date.parse(road.ended_at)<Date.now()&&!/tilanne ohi|liikenne palautunut|tie avattu/i.test(main?.innerText||''))
          add('expired-road',main,'Ended road closure has no visible end notice',{guid,ended_at:road.ended_at});
      }
    }
  }
  for(const a of document.querySelectorAll('main a[href]')){
    if(!shown(a))continue;
    const path=new URL(a.href).pathname,section=a.closest('section');
    const current=location.pathname==='/'||/ajankoht|current|tulossa|juuri nyt/i.test(section?.querySelector('h2,h3')?.innerText||'');
    if(!current)continue;
    const event=window.__readerSemantics?.event_ends?.[path];
    // Date-only event ends include that local calendar day.
    const localDay=new Intl.DateTimeFormat('sv-SE',{timeZone:'Europe/Helsinki'}).format(new Date());
    const expired=event&&(event.length===10?event<localDay:Date.parse(event)<Date.now());
    if(expired)add('expired-promotion',a,'Current promotion links to an event whose last end date has passed',{end:event,path});
    const road=window.__readerSemantics?.road_ends?.[path];
    if(road&&Date.parse(road)<Date.now()&&!/tilanne ohi|tie avattu|liikenne palautunut/i.test(a.closest('article,li')?.innerText||a.innerText))
      add('expired-road-promotion',a,'Current promotion describes an ended road closure without an end notice',{ended_at:road,path});
  }
  for(const e of (main||document.body).querySelectorAll('section')){
    const heading=e.querySelector('h2,h3');
    if(shown(e)&&heading&&e.innerText.trim()===heading.innerText.trim()&&
       ![...e.querySelectorAll('img,input,select,button,a[href],summary')].some(shown)&&
       ![...e.querySelectorAll('table')].some(t=>shown(t)&&t.rows.length))
      add('empty-section',e,'Section contains only its heading');
  }
  for(const list of (main||document.body).querySelectorAll('ol,ul')){
    if(!shown(list))continue;
    const prev=list.previousElementSibling;
    const m=prev?.textContent.trim().match(/^(\d+)\s+(?:uutislähdettä|uutislähde|tulosta|kohtaa|juttua|kuntaa)\.?$/i);
    const more=[...list.parentElement.querySelectorAll('button,a[rel=next]')].some(e=>shown(e)&&(/näytä lisää|show more/i.test(e.innerText)||e.rel==='next'));
    const actual=[...list.children].filter(shown).length;
    if(m&&actual<+m[1]&&!more)
      add('short-list',prev,'List promises more items than it renders',{promised:+m[1],actual});
  }
  for(const heading of (main||document.body).querySelectorAll('h2,h3')){
    const count=heading.innerText.trim().match(/^(\d+)\s+suurinta\s+kuntaa/i);
    const table=heading.parentElement.querySelector('table');
    const actual=table?.tBodies[0]?[...table.tBodies[0].rows].filter(shown).length:null;
    if(count&&table&&shown(table)&&actual!==null&&actual<+count[1])
      add('short-list',heading,'Table promises more items than it renders',{promised:+count[1],actual});
  }
  for(const a of document.querySelectorAll('main a[href^="http"]'))links.push({url:a.href,text:a.innerText.trim(),selector:selector(a),box:box(a)});
  const images=[...document.images].filter(i=>shown(i)||i.dataset.fallbackApplied==='true').map(i=>({selector:selector(i),box:box(i),src:i.currentSrc||i.src,
    width:i.width,height:i.height,naturalWidth:i.naturalWidth,naturalHeight:i.naturalHeight,complete:i.complete,fallback:i.dataset.fallbackApplied}));
  for(const i of images){const e=document.querySelector(i.selector);
    if(!i.complete)add('image-not-ready',e,'Image did not settle within the bounded load wait',{src:i.src,complete:i.complete,naturalWidth:i.naturalWidth});
    else if(!i.naturalWidth||i.fallback==='true')add('broken-image',e,'Image failed to load',{src:i.src,complete:i.complete,naturalWidth:i.naturalWidth,fallback:i.fallback});
    else if(i.naturalWidth>Math.max(i.width*4,320)&&i.naturalHeight>i.height*4)
      add('oversized-image',e,'Image is far larger than its rendered size',{...i});
  }
  const mainTokens=tokens.filter(t=>!t.collapsed&&!t.supportingDeck),totalChars=mainTokens.reduce((a,t)=>a+t.text.length,0),hiddenChars=mainTokens.filter(t=>!t.visible).reduce((a,t)=>a+t.text.length,0);
  if(main&&(!main.innerText.trim()&&!main.querySelector('img,table,input')))add('missing-main',main,'Main content is empty');
  if(hiddenChars>80&&hiddenChars/Math.max(1,totalChars)>=.3)add('unreadable-page',main,'At least 30% of main text is hidden',{hiddenChars,totalChars,hiddenShare:hiddenChars/totalChars});
  const opportunities={};for(const e of document.querySelectorAll('body *')){const c=component(e);opportunities[c]=(opportunities[c]||0)+1;}
  for(const {rule,component,samples} of groups.values()){
    const unique=[...new Map(samples.map(s=>[s.selector+'|'+(s.word||s.text||''),s])).values()];
    // An approved element cannot fail, so it is no opportunity either. Otherwise the failure
    // share would move with the number of warnings in the list instead of with the code.
    const open=Math.max(1,(opportunities[component]||1)-(approved.get(rule+'|'+component)?.size||0));
    findings.push({rule,component,message:unique[0].message,selector:unique[0].selector,box:unique[0].box,count:unique.length,opportunities:open,samples:unique});
  }
  window.__readerComponent=component;
  return {findings,tokens,dates,tables,links,images,unmeasuredContrast,title:document.title,
    regions:['header','main','footer'].map(s=>({selector:s,box:document.querySelector(s)?box(document.querySelector(s)):null}))};
})()
