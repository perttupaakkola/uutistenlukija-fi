const fs = require('fs'), vm = require('vm'), assert = require('assert');
const code=fs.readFileSync('cutover/analytics.js','utf8');
function run(origin,prefs,broken=false){
 let loads=0,reloads=0,stored=JSON.stringify(prefs);
 const events={};
 const ctx={window:{},location:{origin,pathname:'/oppaat/joulu-2026/',reload(){reloads++;}},localStorage:{getItem(){if(broken)throw Error();return stored;},setItem(k,v){if(broken)throw Error();stored=v;}},document:{createElement(){return{};},head:{appendChild(){loads++;}},
   addEventListener(type, fn){assert(!events[type], 'duplicate event listener'); events[type]=fn;}
 }};
 vm.runInNewContext(code,ctx);
 return {ctx,events,loads:()=>loads,reloads:()=>reloads};
}
for(const prefs of [null,{v:1,analytics:true},{v:2,analytics:false}])assert.equal(run('https://uutistenlukija.fi',prefs).loads(),0);
assert.equal(run('http://127.0.0.1:8000',{v:2,analytics:true}).loads(),0);
assert.equal(run('https://uutistenlukija.fi',null,true).loads(),0);
assert.equal(run('https://www.uutistenlukija.fi',{v:2,analytics:true}).loads(),1);
assert.equal(run('https://www.uutistenlukija.fi',null).loads(),0);
for(const other of ['http://www.uutistenlukija.fi','https://uutistenlukija.fi.invalid','https://wwwxuutistenlukija.fi','https://x.uutistenlukija.fi'])
 assert.equal(run(other,{v:2,analytics:true}).loads(),0);
const yes=run('https://uutistenlukija.fi',{v:2,analytics:true});assert.equal(yes.loads(),1);
yes.ctx.window.newsAnalyticsConsent(true);assert.equal(yes.loads(),1);
yes.ctx.window.newsAnalyticsConsent(false);assert.equal(yes.reloads(),1);
const origin='https://uutistenlukija.fi';
const session=run(origin,null);
assert.deepStrictEqual(Object.keys(session.events),[]);
session.ctx.window.newsAnalyticsConsent(true);
session.ctx.window.newsAnalyticsConsent(true);
const layer=session.ctx.window.dataLayer;
assert.deepStrictEqual(Array.from(layer,call=>call[0]), ['js','config']);
function click(href, container, isTrusted=true) {
 const url=new URL(href,origin);
 const link={
   pathname:url.pathname, origin:url.origin,
   getAttribute:k=>k==='href'?href:null, matches:()=>false,
   closest:s=>container && s.split(', ').includes(container)
 };
 session.events.click({type:'click',isTrusted,target:{closest:()=>link}});
}
click('#private-town','.guide-town-jump');
click('/junavahti/?q=private-query#private-town','main nav');
click('/rss.xml',null);
click('webcal://uutistenlukija.fi/kalenteri/suomen-pyhapaivat.ics','.calendar-subscribe');
session.events.change({type:'change',isTrusted:true,target:{
  closest:()=>null,matches:s=>s==='select[data-town-select]',value:'private-town'
}});
assert.deepStrictEqual(Array.from(layer.slice(2),args=>[args[0],args[1],args[2].product,args[2].surface]),[
 ['event','town_select','guide','anchor'],
 ['event','related_click','guide','trains'],
 ['event','follow_action','guide','rss'],
 ['event','follow_action','guide','calendar'],
 ['event','town_select','guide','selector']
]);
assert(!JSON.stringify(layer).includes('private-'));
click('/oppaat/joulu-2026/#anchor','main nav');
click('https://outside.invalid/uutiset/a/','main nav');
click('/uutiset/xyz/','main nav',false);
click('/oppaat/abc/',null);
session.ctx.localStorage.setItem('cookie_consent_v2','{"v":2,"analytics":false}');
click('/rss.xml',null);
session.ctx.localStorage.setItem('cookie_consent_v2','{"v":2,"analytics":true}');
session.ctx.window.newsAnalyticsConsent(false);
click('/rss.xml',null);
assert.equal(layer.length,7);
assert.equal(layer.filter(call=>call[0]==='config').length,1);
assert.equal(layer.filter(call=>call[1]==='page_view').length,0);
// Both reading lists live inside .related; dynamically inserted latest rows use
// the same delegated consent-only listener as server-rendered recommendations.
session.ctx.window.newsAnalyticsConsent(true);
const beforeReading = layer.length;
click('/uutiset/earlier-story/', '.related');
click('/uutiset/latest-story/', '.related');
assert.equal(layer.length, beforeReading + 2);
assert.deepStrictEqual(Array.from(layer.slice(-2), call => [call[1], call[2].surface]),
  [['related_click', 'story'], ['related_click', 'story']]);
console.log('PASS: consent, revocation, action allowlist and deduplication, no network');
