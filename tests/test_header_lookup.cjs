/* Stub the DOM, clock, fetch and analytics loader. Never use the network. */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const code = name => fs.readFileSync(name, 'utf8');
const now = Date.parse('2026-12-14T10:00:00Z');
const iso = minutes => new Date(now + minutes * 60000).toISOString();
const data = (age, offset, temperature) => ({helsinki: {
  updated_at: iso(-age), hours: [{time: iso(offset), temperature}]
}});

async function weather(body, path = '/mvp-assets/header-data.json') {
  const slot = {hidden: true, dataset: {url: path}, classList: {
    toggle(name, on) { assert.equal(name, 'portal-weather'); slot.visible = on; }
  }};
  const value = {textContent: ''};
  const icon = {hidden: true, children: [], replaceChildren() { this.children = []; }, appendChild(child) { this.children.push(child); }};
  const rate = {dataset: {rateFrom: iso(-15), rateUntil: iso(2)}};
  const inflation = {dataset: {cpiFrom: iso(-15), cpiUntil: iso(200)}};
  const market = {};
  const elements = {'header-forecast': slot, 'weather-value': value, 'market-time': market, 'weather-icon': icon};
  const requests = [];
  let tick, time = now;
  const window = {addEventListener() {}, fetch: async (url, opts) => {
    requests.push({url, opts});
    if (body === 'network') throw new Error('offline');
    return {ok: body !== '404', json: async () => {
      if (body === 'broken') throw new Error('bad JSON');
      return body;
    }};
  }};
  const document = {getElementById: name => elements[name],
    createElementNS: () => ({attrs: {}, setAttribute(name, val) { this.attrs[name] = val; }}),
    querySelectorAll: selector => selector === '[data-rate-until]' ? [rate] : [inflation]};
  vm.runInNewContext(code('static/header.js'), {window, document, Date: {now: () => time, parse: Date.parse},
    setInterval(callback) { tick = callback; }});
  await new Promise(resolve => setImmediate(resolve));
  return {slot, value, icon, rate, inflation, market, requests, advance(minutes) {
    time += minutes * 60000;
    tick();
  }};
}

function lookup() {
  let click, focused, scrolled;
  const destination = {id: 'vihti', setAttribute() {}, focus() { focused = true; },
    scrollIntoView() { scrolled = true; }};
  const picker = {hidden: true};
  const nodes = {'guide-picker': picker, 'guide-town': {value: 'vihti'}, vihti: destination,
    'guide-go': {addEventListener(type, cb) { assert.equal(type, 'click'); click = cb; }}};
  const window = {location: {hash: ''}};
  const document = {documentElement: {style: {}, setAttribute() {}}, getElementById: name => nodes[name],
    addEventListener() {}};
  vm.runInNewContext(code('static/portal.js'), {window, document});
  assert.equal(picker.hidden, false);
  assert.equal(window.location.hash, '');
  click();
  assert.equal(window.location.hash, 'vihti');
  assert.ok(focused && scrolled);
}

function consent() {
  let click;
  const window = {};
  const location = {origin: 'https://uutistenlukija.fi', pathname: '/oppaat/joulu-2026/',
    hash: '#vaasa', search: '?private=123', reload() {}};
  let saved = null;
  const localStorage = {getItem: () => saved, setItem(k, v) { saved = v; }};
  const document = {head: {appendChild() {}}, createElement: () => ({}),
    getElementById: name => name === 'guide-picker' ? {} : null,
    addEventListener(type, cb) { if (type === 'click') click = cb; }};
  vm.runInNewContext(code('cutover/analytics.js'), {window, location, document, localStorage});
  assert.equal(click, undefined);
  window.newsAnalyticsConsent(true);
  const button = {id: 'guide-go', getAttribute: () => null};
  const event = {type: 'click', isTrusted: true,
    target: {closest: selector => selector.split(', ').includes('#guide-picker #guide-go') ? button : null}};
  const before = window.dataLayer.length;
  click({...event, isTrusted: false});
  click({...event, target: {closest: () => null}});
  assert.equal(window.dataLayer.length, before);
  click(event);
  assert.equal(window.dataLayer.length, before + 1);
  const args = Array.from(window.dataLayer.at(-1));
  assert.deepEqual(args.slice(0, 2), ['event', 'town_select']);
  assert.deepEqual({...args[2]}, {product: 'guide', surface: 'selector'});
  assert.ok(!JSON.stringify(args).includes('vaasa') && !JSON.stringify(args).includes('private'));
  window.newsAnalyticsConsent(false);
  click(event);
  assert.equal(window.dataLayer.length, before + 1);
}

(async () => {
  for (const body of ['network', '404', 'broken', {}, null, data(-1, 0, 7), data(1081, 0, 7),
    data(10, -91, 7), data(10, 0, 99), data(1, 0, '5'), data(1, 0, null),
    {helsinki: {updated_at: iso(-10), hours: [null]}}]) {
    const result = await weather(body);
    assert.ok(result.slot.hidden);
    assert.equal(result.value.textContent, '');
  }
  assert.equal((await weather({}, 'https://example.invalid/')).requests.length, 0);
  const result = await weather(data(1079, 0, -3.2));
  assert.equal(result.requests.length, 1);
  assert.equal(result.requests[0].url, '/mvp-assets/header-data.json');
  assert.deepEqual({...result.requests[0].opts},
    {mode: 'same-origin', credentials: 'omit', cache: 'no-cache', redirect: 'error', referrerPolicy: 'no-referrer'});
  assert.equal(result.value.textContent, '-3 °C');
  assert.ok(result.slot.visible && !result.slot.hidden);
  assert.ok(result.icon.hidden);
  result.advance(2);
  assert.ok(result.slot.hidden && !result.slot.visible && result.rate.hidden);
  assert.equal(result.inflation.hidden, false);
  result.advance(200);
  assert.ok(result.inflation.hidden);
  let dayPath;
  for (const symbol of ['clearsky_day', 'clearsky_night', 'snow', 'heavyrain', 'fog', 'unknown', null]) {
    const body = data(1, 0, 3);
    body.helsinki.hours[0].symbol_code = symbol;
    const shown = await weather(body);
    assert.equal(shown.icon.hidden, symbol === 'unknown' || symbol === null);
    if (symbol === 'clearsky_day') dayPath = shown.icon.children[0].attrs.d;
    if (symbol === 'clearsky_night') assert.notEqual(shown.icon.children[0].attrs.d, dayPath);
    shown.advance(1080);
    assert.ok(shown.icon.hidden);
  }
  lookup();
  consent();
})().catch(err => { console.error(err); process.exitCode = 1; });
