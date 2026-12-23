/* Exercise the real latest-news consumer without network or dependencies. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const code = fs.readFileSync('static/article-news.js', 'utf8');
function node(tag) {
  return {tag, children: [], hidden: true, appendChild(child) {this.children.push(child);}};
}
async function run(rows, options = {}) {
  const classes = new Set(), requests = [], timers = new Map();
  const list = node('ul'), fallback = {hidden: false};
  let ready;
  const section = {
    getAttribute: () => options.url || '/mvp-assets/latest-stories.json',
    querySelector: name => name === '.article-latest__list' ? list : fallback
  };
  const document = {documentElement: {classList: {add: c => classes.add(c), remove: c => classes.delete(c)}},
    readyState: 'loading', addEventListener(type, cb) { assert.equal(type, 'DOMContentLoaded'); ready = cb; },
    querySelector: () => section, querySelectorAll: () => [{pathname: '/uutiset/related/'}],
    createElement: node, createDocumentFragment: () => node('fragment'),
    createTextNode: text => ({textContent: text})};
  const fetch = async (url, opts) => {
    requests.push({url, opts});
    if (options.fail) throw new Error('offline');
    return {ok: !options.httpFailure, json: async () => rows};
  };
  vm.runInNewContext(code, {document, window: {URL, fetch: options.noFetch ? undefined : fetch},
    location: {pathname: '/uutiset/current/'}, URL, fetch, Date, Intl,
    setTimeout(cb) { const id = timers.size; timers.set(id, cb); return id; }, clearTimeout(id) {timers.delete(id);}});
  if (ready) ready();
  await new Promise(resolve => setImmediate(resolve));
  return {classes, requests, list, fallback, timers};
}
const row = (url, title = 'Otsikko ' + url) => ({url, title, date: '2026-12-22T10:00:00Z', category: 'Kotimaa'});
(async () => {
  const rows = [row('/uutiset/current/'), row('/uutiset/related/'),
    ...Array.from({length: 7}, (_, i) => row('/uutiset/story-' + i + '/'))];
  const result = await run(rows);
  assert.equal(result.requests.length, 1);
  assert.equal(result.requests[0].opts.cache, 'no-cache');
  assert.equal(result.requests[0].opts.credentials, 'omit');
  assert.equal(result.list.hidden, false);
  assert.equal(result.fallback.hidden, true);
  assert.equal(result.list.children[0].children.length, 5);
  assert.equal(result.list.children[0].children[0].children[0].href, '/uutiset/story-0/');
  assert.equal(result.timers.size, 0);
  for (const options of [{fail: true}, {httpFailure: true}, {url: 'https://other.invalid/feed'}, {noFetch: true}]) {
    const failed = await run(rows, options);
    assert.equal(failed.classes.size, 0);
    assert.equal(failed.fallback.hidden, false);
    assert.equal(failed.list.hidden, true);
  }
  for (const invalid of [null, {}, [], Array(11).fill(rows[0]), [row('javascript:alert(1)')], [row('//outside.invalid/')]]) {
    const failed = await run(invalid);
    assert.equal(failed.classes.size, 0);
    assert.equal(failed.fallback.hidden, false);
  }
  const malicious = await run([row('/uutiset/safe/', '<img src=x onerror=alert(1)>'), row('/uutiset/safe/')]);
  assert.equal(malicious.list.children[0].children.length, 1);
  assert.equal(malicious.list.children[0].children[0].children[0].children[0].textContent, '<img src=x onerror=alert(1)>');
  console.log('PASS: one fetch, five rows, exclusions, safe text, validation, failure and no-JS fallbacks');
})().catch(error => { console.error(error); process.exitCode = 1; });
