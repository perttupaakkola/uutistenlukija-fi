"use strict";

const assert = require("assert");
const fs = require("fs");
const vm = require("vm");
const source = fs.readFileSync((require.main === module ? process.argv[2] : null) || "static/search.js", "utf8");

class Element {
  constructor(tag, id) {
    this.tagName = tag.toUpperCase();
    this.id = id || "";
    this.attrs = {};
    this.children = [];
    this.handlers = {};
    this.className = "";
    this.textContent = "";
    this.value = "";
    Object.defineProperty(this, "innerHTML", {
      set() { throw new Error("search rendering must not use innerHTML"); },
    });
  }
  setAttribute(name, value) { this.attrs[name] = String(value); }
  getAttribute(name) { return Object.prototype.hasOwnProperty.call(this.attrs, name) ? this.attrs[name] : null; }
  addEventListener(type, handler) { (this.handlers[type] = this.handlers[type] || []).push(handler); }
  appendChild(child) { this.children.push(child); return child; }
  removeChild(child) { this.children.splice(this.children.indexOf(child), 1); return child; }
  get firstChild() { return this.children[0] || null; }
  querySelector(selector) {
    if (selector === 'a') return descendants(this, 'a')[0] || null;
    if (selector !== 'input[name="q"]') return null;
    const stack = this.children.slice();
    while (stack.length) {
      const item = stack.shift();
      if (item.tagName === "INPUT" && item.getAttribute("name") === "q") return item;
      stack.push(...(item.children || []));
    }
    return null;
  }
}

function textTree(node) {
  return (node.textContent || "") + (node.children || []).map(textTree).join("");
}

function descendants(node, tag) {
  const found = [];
  (node.children || []).forEach((child) => {
    if (child.tagName === tag.toUpperCase()) found.push(child);
    found.push(...descendants(child, tag));
  });
  return found;
}

async function run(search, payload, options) {
  options = options || {};
  const elements = {};
  const createdTags = [];
  const assigned = [];
  const fetchCalls = [];
  const windowHandlers = {};
  function register(tag, id) {
    const element = new Element(tag, id);
    elements[id] = element;
    return element;
  }
  function form(id, inputId) {
    const node = register("form", id);
    node.setAttribute("action", "https://www.google.com/search");
    node.setAttribute("data-first-party-action", "/haku/");
    const input = register("input", inputId);
    input.setAttribute("name", "q");
    node.appendChild(input);
    return node;
  }
  const headerForm = form("header-search-form", "header-search-input");
  const pageForm = form("search-page-form", "search-input");
  const count = register("p", "search-count");
  const list = register("ol", "search-results");
  const more = register("button", "search-more");
  const missing = options.missing ? register("ol", "missing-latest") : null;
  more.hidden = true;
  if (options.servicePaths) list.setAttribute("data-service-paths", options.servicePaths);
  const document = {
    querySelectorAll(selector) {
      return selector === "form[data-first-party-action]" ? [headerForm, pageForm] : [];
    },
    getElementById(id) { return elements[id] || null; },
    createElement(tag) { createdTags.push(tag.toLowerCase()); return new Element(tag); },
    createTextNode(value) { const node = new Element("#text"); node.textContent = String(value); return node; },
  };
  const window = {
    addEventListener(name, fn) { windowHandlers[name] = fn; },
    URL,
    URLSearchParams,
    location: {
      origin: "https://uutistenlukija.fi",
      search,
      assign(value) { assigned.push(value); },
    },
    fetch(path, init) {
      fetchCalls.push({ path, init });
      if (options.reject) return Promise.reject(new Error("offline"));
      return Promise.resolve({ ok: true, json: () => Promise.resolve(payload) });
    },
  };
  vm.runInNewContext(source, { window, document, Intl, Date, Number, Object, Array, String,
                               encodeURIComponent, Error });
  await new Promise((resolve) => setImmediate(resolve));
  await new Promise((resolve) => setImmediate(resolve));
  return { elements, count, list, missing, createdTags, assigned, fetchCalls, headerForm, pageForm, more, window, windowHandlers };
}

module.exports = {run, descendants, textTree};

(async function () {
  const empty = await run("", []);
  assert.strictEqual(empty.count.textContent, "Kirjoita hakusana.");
  assert.strictEqual(empty.fetchCalls.length, 0);
  const recovery = await run('', [{title:'Tilastokeskuksen kuvio', url:'/uutiset/kuvio/',
    date:'2026-12-22T19:00:47.273330+00:00', category:'Talous',
    thumbnail:{src:'/mvp-assets/'+'a'.repeat(64)+'.jpg',alt:'Todelliset luvut',width:1200,height:630,
      candidates:['/mvp-assets/responsive/'+'a'.repeat(64)+'-160-'+'b'.repeat(64)+'.jpg 160w'],chart:true}}], {missing:true});
  assert.strictEqual(recovery.missing.children.length, 1, 'Real fractional publication timestamps must show in 404 recovery');
  assert.strictEqual(descendants(recovery.missing, 'img').length, 1);
  assert.strictEqual(descendants(recovery.missing, 'img')[0].className, 'missing-story-thumb missing-story-thumb--chart');
  empty.elements["search-input"].value = "  syys loma  ";
  let prevented = false;
  empty.pageForm.handlers.submit[0]({ preventDefault() { prevented = true; } });
  assert.strictEqual(prevented, true);
  assert.deepStrictEqual(empty.assigned, ["/haku/?q=syys%20loma"]);
  assert.strictEqual(empty.pageForm.getAttribute("action"), "https://www.google.com/search");

  const published = "2026-10-07T08:15:30Z";
  const payload = [
    { title: "Päiväkoti ja syysloma <img onerror=alert(1)>", summary: "Turvallinen ohjelma.",
      path: "/uutiset/uusin-0123456789ab/", published },
    { title: "Päiväkoti", summary: "Vain yksi hakusana.",
      path: "/uutiset/osuma-vain-yhteen-0123456789ab/", published: "2026-10-07T09:15:30Z" },
    { title: "Päiväkoti ja ohjelma", summary: "Syysloma alkaa myöhemmin.",
      path: "/uutiset/vanhempi-0123456789ab/", published: "2025-10-07T08:15:30Z" },
    { title: "Päiväkodin syysloma", summary: "Pois", path: "javascript:alert(1)", published },
    { title: "Päiväkodin syysloma", summary: "Pois", path: "https://evil.invalid/x", published },
    { title: "Päiväkodin syysloma", summary: "Pois", path: "/uutiset/debug-0123456789ab/",
      published, debug: "/private" },
  ];
  const matches = await run("?q=PÄIVÄKOTI%20syysloma", payload);
  assert.strictEqual(matches.fetchCalls.length, 1);
  assert.strictEqual(matches.fetchCalls[0].path, "/assets/search-index.json");
  assert.strictEqual(matches.fetchCalls[0].init.credentials, "same-origin");
  assert.strictEqual(matches.count.textContent, "2 tulosta.");
  assert.strictEqual(matches.list.children.length, 2);
  const links = descendants(matches.list, "a");
  assert.deepStrictEqual(links.map((link) => link.getAttribute("href")),
                         ["/uutiset/uusin-0123456789ab/", "/uutiset/vanhempi-0123456789ab/"]);
  assert(textTree(matches.list).includes("<img onerror=alert(1)>"));
  assert(!matches.createdTags.includes("img"));
  const times = descendants(matches.list, "time");
  assert.strictEqual(times[0].getAttribute("datetime"), published);

  const none = await run("?q=%3Cscript%3Ealert(1)%3C%2Fscript%3E", payload);
  assert.strictEqual(none.count.textContent, "Ei tuloksia.");
  assert.strictEqual(none.list.children.length, 2);
  assert.deepStrictEqual(descendants(none.list, "a").map(link => link.getAttribute("href")), ["/oppaat/"]);
  assert(textTree(none.list).includes("Katso myös arjen oppaat ja viranomaisohjeet."));
  assert(textTree(none.list).includes("<script>alert(1)</script>"));
  assert(!none.createdTags.includes("script"));

  const many = [];
  for (let index = 0; index < 25; index += 1) {
    many.push({ title: "Syysloma ohjelma " + index, summary: "Päiväkoti",
      path: "/uutiset/tulos-" + String(index).padStart(2, "0") + "-0123456789ab/",
      published: "2026-09-" + String(index + 1).padStart(2, "0") + "T08:00:00Z" });
  }
  const bounded = await run("?q=syysloma", many);
  assert.strictEqual(bounded.list.children.length, 20);
  assert.strictEqual(bounded.more.hidden, false);
  bounded.more.onclick();
  assert.strictEqual(bounded.list.children.length, 25);
  assert.strictEqual(bounded.more.hidden, true);
  bounded.elements["search-input"].value = "lumi";
  bounded.windowHandlers.pageshow({persisted: true});
  await new Promise(resolve => setImmediate(resolve));
  assert.strictEqual(bounded.elements["search-input"].value, "syysloma");
  assert.strictEqual(bounded.list.children.length, 25, "Back must preserve expanded batches");

  const failed = await run("?q=syysloma", [], { reject: true });
  assert.strictEqual(failed.count.textContent, "Haku ei ole juuri nyt käytettävissä.");
  assert.strictEqual(descendants(failed.list, "a").length, 0);
  assert.strictEqual(bounded.count.textContent, "25 tulosta.");
  assert.strictEqual(descendants(empty.list, "a").length, 0);

  const service = { path: "/oppaat/joulu-2026/", title: "Joulu 2026", summary: "Aukioloajat.",
                    current: true, places: ["Helsinki"] };
  const hostile = [
    { ...service, path: "/oppaat/unlisted/" }, { ...service, path: "/junavahti/" },
    { ...service, path: "/oppaat/../debug/" }, { ...service, path: "//evil.invalid/path/" },
    { ...service, path: "/oppaat/joulu-2026/?q=x" }, { ...service, path: "/oppaat/joulu-2026/#x" },
    { ...service, places: [42] }, { ...service, places: Array(401).fill("a") },
    { ...service, current: 1 }, { ...service, path: "/uutiset/joulu/" },
    { ...service, published }, { ...service, private: "private" },
    { path: service.path, published, title: service.title, summary: "" },
  ];
  const safe = await run("?q=joulu", [...hostile, service], { servicePaths: service.path });
  assert.deepStrictEqual(descendants(safe.list, "a").map(a => a.getAttribute("href")), [service.path]);
  assert.strictEqual(descendants(safe.list, "time").length, 0);
  assert(!textTree(safe.list).includes("Julkaistu"));
  const closed = await run("?q=joulu", [service]);
  assert.strictEqual(closed.count.textContent, "Ei tuloksia.");
  const archive = { ...service, path: "/oppaat/joulu-2025/", title: "Joulu", current: false };
  const ranked = await run("?q=joulu", [archive, service], { servicePaths: archive.path + " " + service.path });
  assert.deepStrictEqual(descendants(ranked.list, "a").map(a => a.getAttribute("href")), [service.path, archive.path]);

  // The Python integration test supplies real generated page and index bytes.
  if (require.main === module && process.argv[3]) {
    const root = process.argv[3];
    const rows = JSON.parse(fs.readFileSync(root + "/assets/search-index.json", "utf8"));
    const html = fs.readFileSync(root + "/haku/index.html", "utf8");
    const paths = html.match(/data-service-paths="([^"]+)"/)[1];
    for (const [query, expected] of [
      ["Junavahti", "/junavahti/"], ["kunnallisvero", "/oppaat/kunnallisvero-2027/"],
      ["joulu", "/oppaat/joulu-2026/"], ["Vihti", "/oma-kunta/#vihti"],
      ["Vihti ilotulitukset", "/oppaat/uudenvuoden-ilotulitukset-2026/"],
      ["Koski Tl kunnallisvero", "/oppaat/kunnallisvero-2027/"],
      ["Raasepori Lucia", "/oppaat/lucian-paiva-2026/"],
      ["Helsinki aukioloajat", "/oppaat/joulu-2026/"],
    ]) {
      const result = await run("?q=" + encodeURIComponent(query), rows, { servicePaths: paths });
      assert.strictEqual(descendants(result.list, "a")[0].getAttribute("href"), expected, query);
      assert.strictEqual(result.fetchCalls.length, 1);
    }
  }

  process.stdout.write("PASS: empty, Enter/Back navigation, safe Finnish multiword, malformed index, no-hit, cap and fallback cases\n");
})().catch((error) => {
  process.stderr.write(error.stack + "\n");
  process.exitCode = 1;
});
