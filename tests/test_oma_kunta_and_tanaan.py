from style_support import css as stylesheet_css
"""Comprehensive tests for Oma kunta, Tänään, compact/category RSS, and 2027/Kela calendars."""
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch
from xml.etree import ElementTree as ET

import test_release_v2 as base
from news_mvp import (
    archives,
    calendar_feed,
    index_policy,
    junavahti,
    kunnallisvero,
    oma_kunta,
    publish,
    site,
    tanaan,
    utility_guides,
)
from news_mvp.editorial import digest
from news_mvp.store import database
from test_no_disclaimers import BANNED as BANNED_DISCLAIMERS


OMA_KUNTA_JS_DRIVER = r"""
"use strict";
const assert = require("assert");
const fs = require("fs");
const vm = require("vm");

const scriptPath = process.argv[2];
const dataPath = process.argv[3];
const dataUrl = process.argv[4];
const source = fs.readFileSync(scriptPath, "utf8");
const payload = JSON.parse(fs.readFileSync(dataPath, "utf8"));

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
    this.hidden = false;
    this.focused = 0;
    this.scrolled = 0;
    Object.defineProperty(this, "innerHTML", {
      set() { throw new Error("oma-kunta.js must not use innerHTML"); },
    });
  }
  setAttribute(name, value) {
    this.attrs[name] = String(value);
    if (name === "id") this.id = String(value);
  }
  getAttribute(name) {
    return Object.prototype.hasOwnProperty.call(this.attrs, name) ? this.attrs[name] : null;
  }
  addEventListener(type, handler) {
    (this.handlers[type] = this.handlers[type] || []).push(handler);
  }
  appendChild(child) { this.children.push(child); return child; }
  removeChild(child) {
    const idx = this.children.indexOf(child);
    if (idx !== -1) this.children.splice(idx, 1);
    return child;
  }
  get firstChild() { return this.children[0] || null; }
  focus() { this.focused += 1; }
  scrollIntoView() { this.scrolled += 1; }
}

function textTree(node) {
  return (node.textContent || "") + (node.children || []).map(textTree).join("");
}

function findById(node, id) {
  if (node.id === id) return node;
  for (const child of node.children || []) {
    const found = findById(child, id);
    if (found) return found;
  }
  return null;
}

function findTags(node, tag) {
  const out = [];
  if (node.tagName === tag.toUpperCase()) out.push(node);
  for (const child of node.children || []) out.push(...findTags(child, tag));
  return out;
}

async function runSession(initialHash, initialStorage) {
  const store = Object.assign({}, initialStorage || {});
  const elements = {};
  function reg(tag, id) {
    const el = new Element(tag, id);
    elements[id] = el;
    return el;
  }
  const app = reg("div", "oma-kunta-app");
  app.setAttribute("data-url", dataUrl);
  const search = reg("input", "oma-kunta-search");
  const select = reg("select", "oma-kunta-select");
  const go = reg("button", "oma-kunta-go");
  const status = reg("p", "oma-kunta-status");
  const card = reg("section", "oma-kunta-card");
  card.hidden = true;

  const windowHandlers = {};
  const fetches = [];
  const win = {
    location: { hash: initialHash || "" },
    localStorage: {
      getItem(k) { return Object.prototype.hasOwnProperty.call(store, k) ? store[k] : null; },
      setItem(k, v) { store[k] = String(v); },
      removeItem(k) { delete store[k]; },
    },
    addEventListener(type, fn) { (windowHandlers[type] = windowHandlers[type] || []).push(fn); },
    fetch(url, init) {
      fetches.push({ url, init });
      return Promise.resolve({ ok: true, json: () => Promise.resolve(payload) });
    },
  };
  const doc = {
    getElementById(id) { return elements[id] || findById(card, id) || null; },
    createElement(tag) { return new Element(tag); },
    createTextNode(val) { const n = new Element("#text"); n.textContent = String(val); return n; },
  };
  vm.runInNewContext(source, {
    window: win, document: doc, Number, String, Array, Object, Math, JSON, decodeURIComponent, Error,
  });
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));
  return { elements, store, win, windowHandlers, fetches, card, status, search, select, go };
}

(async function () {
  // 1. Hash lookup (#oulu)
  const s1 = await runSession("#oulu", {});
  assert.strictEqual(s1.fetches.length, 1);
  assert.strictEqual(s1.fetches[0].url, dataUrl);
  assert.strictEqual(s1.fetches[0].init.credentials, "same-origin");
  assert.strictEqual(s1.card.hidden, false);
  const t1 = textTree(s1.card);
  assert(t1.includes("Oulu"), "Oulu heading missing");
  assert(t1.includes("Pohjois-Pohjanmaa"), "Region missing");
  assert(t1.includes("Kunnallisvero 2027"), "Tax section missing");
  assert(t1.includes("Paikalliset uutiset"), "News section missing");
  assert(t1.includes("Ajankohtaiset oppaat ja tapahtumat"), "Guides section missing");
  assert(t1.includes("Junaliikenteen täsmällisyys"), "Rail section missing");
  assert(t1.includes("14.12.2026"), "Honest rail departure date missing");

  // 2. Save municipality to localStorage and verify reload without hash
  const saveBtn = findById(s1.card, "oma-kunta-save");
  assert(saveBtn, "Save button missing");
  saveBtn.handlers.click[0]();
  const saved = JSON.parse(s1.store["uutistenlukija_oma_kunta"]);
  assert.deepStrictEqual(saved, { slug: "oulu", name: "Oulu" });

  const s2 = await runSession("", s1.store);
  assert.strictEqual(s2.card.hidden, false);
  assert(textTree(s2.card).includes("Oulu"));
  assert(textTree(s2.card).includes("Tallennettu oma kunta"));

  // 3. Clear saved municipality
  const clearBtn = findById(s2.card, "oma-kunta-clear");
  assert(clearBtn, "Clear button missing");
  clearBtn.handlers.click[0]();
  assert.strictEqual(s2.store["uutistenlukija_oma_kunta"], undefined);

  // 4. Search with Finnish diacritics + Enter and hashchange to Koski Tl
  s2.search.value = "Jyväskylä";
  let prevented = false;
  s2.search.handlers.keydown[0]({ key: "Enter", preventDefault() { prevented = true; } });
  assert.strictEqual(prevented, true);
  assert.strictEqual(s2.win.location.hash, "#jyvaskyla");
  assert(textTree(s2.card).includes("Jyväskylä"));

  s2.win.location.hash = "#koski-tl";
  (s2.windowHandlers.hashchange || []).forEach((fn) => fn());
  const koskiText = textTree(s2.card);
  assert(koskiText.includes("Koski Tl"));
  assert(koskiText.includes("+480\u00a0€/vuosi"));
  const hrefs = findTags(s2.card, "a").map((a) => a.getAttribute("href"));
  assert(hrefs.includes("/oppaat/kunnallisvero-2027/#kunta-284"), "Koski Tl anchor missing");

  // 5. Change button focuses search input
  const changeBtn = findById(s2.card, "oma-kunta-change");
  assert(changeBtn);
  changeBtn.handlers.click[0]();
  assert.strictEqual(s2.search.focused, 1);

  // Swedish aliases, ambiguous prefixes, keyboard list changes and history reset.
  const s3 = await runSession("#olematon", s1.store);
  assert.strictEqual(s3.card.hidden, true);
  assert(textTree(s3.status).includes("Kuntaa ei löytynyt"));
  s3.search.value = "Kok";
  s3.search.handlers.keydown[0]({key: "Enter", preventDefault() {}});
  assert.strictEqual(s3.card.hidden, true);
  assert(textTree(s3.status).includes("Kokemäki, Kokkola"));
  s3.search.value = "Helsingfors";
  s3.search.handlers.keydown[0]({key: "Enter", preventDefault() {}});
  assert(textTree(s3.card).includes("Helsinki"));
  const focused = s3.card.focused;
  s3.select.value = "utsjoki";
  s3.select.handlers.change[0]();
  assert.strictEqual(s3.card.focused, focused, "keyboard selection must keep list focus");
  s3.win.location.hash = "";
  (s3.windowHandlers.hashchange || []).forEach(fn => fn());
  assert.strictEqual(s3.card.hidden, true);
  assert.strictEqual(s3.search.value, "");
  const unknown = await runSession("#constructor", {});
  assert.strictEqual(unknown.card.hidden, true);
  assert(textTree(unknown.status).includes("Kuntaa ei löytynyt"));
  unknown.search.value = "constructor";
  unknown.search.handlers.keydown[0]({key: "Enter", preventDefault() {}});
  assert.strictEqual(unknown.card.hidden, true);
  assert(textTree(unknown.status).includes("Kuntaa ei löytynyt"));
  const s4 = await runSession("#helsinki", {});
  findById(s4.card, "oma-kunta-save").handlers.click[0]();
  assert.strictEqual(findById(s4.card, "oma-kunta-save").focused, 1);
  findById(s4.card, "oma-kunta-clear").handlers.click[0]();
  assert.strictEqual(findById(s4.card, "oma-kunta-save").focused, 1);

  process.stdout.write("OK\n");
})().catch((err) => {
  process.stderr.write(err.stack + "\n");
  process.exitCode = 1;
});
"""


PORTAL_RAIL_DRIVER = r"""
"use strict";
const assert = require("assert");
const fs = require("fs");
const vm = require("vm");
const source = fs.readFileSync(process.argv[2], "utf8");
const storedValue = process.argv[3] === "NONE" ? null : process.argv[3];

let writes = 0;
const attrs = { href: "/oma-kunta/" };
const railLink = {
  textContent: "Oma kunta",
  setAttribute(k, v) { attrs[k] = String(v); },
  getAttribute(k) { return attrs[k] || null; },
};
const sandbox = {
  window: {
    localStorage: {
      getItem(k) { return k === "uutistenlukija_oma_kunta" ? storedValue : null; },
      setItem() { writes += 1; },
    },
    matchMedia: () => ({ matches: false }),
  },
  document: {
    documentElement: { setAttribute() {}, style: {} },
    getElementById(id) { return id === "rail-oma-kunta" ? railLink : null; },
    addEventListener() {},
  },
};
vm.runInNewContext(source, sandbox);
process.stdout.write(JSON.stringify({ href: attrs.href, text: railLink.textContent, writes }));
"""


def _story(title, created, category="Kotimaa", publisher="Toimitus", source_text="", prose="", status=None):
    url = "https://example.invalid/" + digest(title + created)
    source = {
        "id": "A", "title": title, "publisher": publisher, "url": url,
        "published_at": created, "text": source_text,
    }
    packet = {"fixture": True, "story_key": "url:" + url, "sources": [source], "image": None}
    if status:
        packet["article_status"] = status
    draft = {
        "title": title, "category": category, "summary": f"Tiivistelmä: {title}.",
        "paragraphs": [
            {"text": prose or "Ensimmäinen vahvistettu kappale.", "source_ids": ["A"]},
            {"text": "Toinen vahvistettu kappale.", "source_ids": ["A"]},
        ],
        "image": None,
    }
    review = {"approved": True, "draft_sha256": digest(draft), "reasons": ["Testi"]}
    return {
        "id": digest(packet["story_key"]), "created_at": created,
        "packet": json.dumps(packet), "draft": json.dumps(draft), "review": json.dumps(review),
    }


def _train_snapshot(day="2026-12-14"):
    trains = []
    stations = [
        {"stationShortCode": "HKI", "stationName": "Helsinki asema"},
        {"stationShortCode": "OL", "stationName": "Oulu asema"},
        {"stationShortCode": "KUT", "stationName": "Kupittaa"},
        {"stationShortCode": "KR", "stationName": "Karjaa"},
        {"stationShortCode": "KTS", "stationName": "Kotkan satama"},
        {"stationShortCode": "KE", "stationName": "Kerava asema"},
    ]

    def add(cat, start, end, delay, cancelled=False):
        trains.append({
            "trainCategory": cat, "trainType": "IC" if cat == "Long-distance" else "HL",
            "trainNumber": len(trains) + 1, "departureDate": day, "cancelled": cancelled,
            "timeTableRows": [
                {"stationShortCode": start, "type": "DEPARTURE"},
                {"stationShortCode": end, "type": "ARRIVAL",
                 "actualTime": None if cancelled else f"{day}T10:00:00Z",
                 "differenceInMinutes": None if cancelled else delay},
            ],
        })

    for delay in (0, 2, 4, 8, 1):
        add("Long-distance", "HKI", "OL", delay)
    for delay in (0, 1, 3, 2, 0):
        add("Long-distance", "HKI", "KUT", delay)
    for delay in (1, 2, 10, 0, 0):
        add("Long-distance", "HKI", "KR", delay)
    for delay in (0, 0, 1, 2, 4):
        add("Commuter", "HKI", "KE", delay)
    add("Commuter", "HKI", "KE", None, cancelled=True)
    for delay in (0, 3, 2, 1, 0):
        add("Commuter", "HKI", "KTS", delay)
    return junavahti.compute(trains, stations, day)


class FakeStore:
    def __init__(self, jobs):
        self.jobs = jobs

    def articles(self):
        return list(self.jobs)

    def mark_rendered(self, _ids):
        pass


class OmaKuntaAndTanaanTests(unittest.TestCase):
    def _write_train_state(self, state_dir, day="2026-12-14"):
        snap = _train_snapshot(day)
        jdir = Path(state_dir) / "junavahti"
        jdir.mkdir(parents=True, exist_ok=True)
        (jdir / "day.json").write_text(json.dumps(snap, ensure_ascii=False), encoding="utf-8")
        (jdir / "history.json").write_text(
            json.dumps(junavahti.update_history({}, snap), ensure_ascii=False), encoding="utf-8",
        )
        return snap

    def _render(self, jobs, now_iso, *, public=False, state_dir=None, snapshot=None):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        now = datetime.fromisoformat(now_iso)
        with patch.object(site, "ClockDateTime", wraps=datetime) as clock, \
                patch("news_mvp.release_contract.media"):
            clock.now.return_value = now
            site.render_site(FakeStore(jobs), root, state_dir=state_dir, public=public, snapshot=snapshot)
        return root

    def test_oma_kunta_dataset_html_308_municipalities_and_js(self):
        with tempfile.TemporaryDirectory() as state_tmp:
            self._write_train_state(state_tmp, "2026-12-14")
            now_iso = "2026-12-15T10:00:00+02:00"
            jobs = [
                _story(f"Oulun uutinen {i}", f"2026-12-15T0{i}:00:00+02:00", publisher="Oulun kaupunki")
                for i in range(1, 9)
            ] + [
                _story("Helsingin jouluohjelma valmistui", "2026-12-14T12:00:00+02:00", publisher="Helsingin kaupunki"),
            ]
            # Test public render via preview=False? Use public=False here because jobs have image=None.
            root = self._render(jobs, now_iso, public=False, state_dir=state_tmp)
            data_path = root / "assets/oma-kunta.json"
            self.assertTrue(data_path.is_file())
            self.assertTrue((root / "assets/oma-kunta.js").is_file())
            data = json.loads(data_path.read_text(encoding="utf-8"))
            self.assertEqual(data["rail_date"], "2026-12-14")
            self.assertEqual(len(data["municipalities"]), 308)
            by_slug = {m["slug"]: m for m in data["municipalities"]}
            self.assertEqual(len(by_slug), 308)

            # Allowlist check: no private fields or raw excerpts
            allowed_keys = {
                "slug", "name", "code", "region", "region_code", "region_anchor", "population",
                "tax_2026", "tax_2027", "tax_change", "tax_change_num",
                "euro_change_40k", "tax_link", "news", "guides", "rail", "aliases",
            }
            for muni in data["municipalities"]:
                self.assertEqual(set(muni), allowed_keys)

            # Tax & anchor check for Koski Tl
            koski = by_slug["koski-tl"]
            self.assertEqual(koski["name"], "Koski Tl")
            self.assertEqual(koski["tax_2026"], "7,4")
            self.assertEqual(koski["tax_2027"], "8,6")
            self.assertEqual(koski["tax_change"], "+1,2")
            self.assertEqual(koski["euro_change_40k"], 480)
            self.assertEqual(koski["tax_link"], "/oppaat/kunnallisvero-2027/#kunta-284")

            # Local news capped at 6 newest + local guides with anchors + train punctuality
            oulu = by_slug["oulu"]
            self.assertEqual(len(oulu["news"]), 6)
            self.assertEqual(oulu["news"][0]["title"], "Oulun uutinen 8")
            guide_paths = [g["path"] for g in oulu["guides"]]
            self.assertIn("/oppaat/joulu-2026/#oulu", guide_paths)
            self.assertIsNotNone(oulu["rail"])
            self.assertEqual(oulu["rail"]["date"], "2026-12-14")
            self.assertEqual(oulu["rail"]["arrivals"], 5)
            self.assertEqual(oulu["rail"]["on_time"], 4)
            self.assertEqual(oulu["rail"]["on_time_pct"], 80.0)

            # Station alias mapping: Kupittaa -> Turku, Karjaa -> Raasepori, Kotkan satama -> Kotka
            for slug in ("turku", "raasepori", "kotka", "kerava", "helsinki"):
                self.assertIsNotNone(by_slug[slug]["rail"], slug)
                self.assertEqual(by_slug[slug]["rail"]["date"], "2026-12-14")
            self.assertEqual(by_slug["kerava"]["rail"]["path"], "/junavahti/#reitti-hki-ke")

            # No-JS HTML checks (private build -> noindex, /assets/)
            page_html = (root / "oma-kunta/index.html").read_text(encoding="utf-8")
            self.assertIn("<h1>Oma kunta</h1>", page_html)
            self.assertIn("Kaikki 308 kuntaa maakunnittain", page_html)
            self.assertIn('href="/oma-kunta/#oulu"', page_html)
            self.assertIn('href="/oma-kunta/#koski-tl"', page_html)
            self.assertIn('href="/oma-kunta/#inari"', page_html)
            self.assertEqual(page_html.count('<details class="oma-kunta-region">'), 19)
            self.assertIn('noindex,nofollow', page_html)
            self.assertIn('/assets/oma-kunta.js?v=', page_html)
            self.assertNotIn("mvp-assets", page_html)
            self.assertNotIn("<b>", page_html)
            self.assertNotIn("<i>", page_html)

            # Exercise static/oma-kunta.js in Node against the real generated JSON!
            node = shutil.which("node")
            self.assertIsNotNone(node)
            driver = root / "driver.cjs"
            driver.write_text(OMA_KUNTA_JS_DRIVER, encoding="utf-8")
            match = re.search(r'id="oma-kunta-app"[^>]*data-url="([^"]+)"', page_html)
            self.assertIsNotNone(match)
            run = subprocess.run(
                [node, str(driver), str(site.ROOT / "static/oma-kunta.js"), str(data_path), match.group(1)],
                capture_output=True, text=True, timeout=20, check=False,
            )
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(run.stdout.strip(), "OK")

            # Exercise static/portal.js rail personalization
            p_driver = root / "portal_rail.cjs"
            p_driver.write_text(PORTAL_RAIL_DRIVER, encoding="utf-8")
            for raw_val, exp_href, exp_text in (
                ("NONE", "/oma-kunta/", "Oma kunta"),
                (json.dumps({"slug": "oulu", "name": "Oulu"}), "/oma-kunta/#oulu", "Oma kunta: Oulu"),
                ("tampere", "/oma-kunta/#tampere", "Oma kunta: Tampere"),
                ("javascript:alert(1)", "/oma-kunta/", "Oma kunta"),
            ):
                res = subprocess.run(
                    [node, str(p_driver), str(site.ROOT / "static/portal.js"), raw_val],
                    capture_output=True, text=True, timeout=15, check=False,
                )
                self.assertEqual(res.returncode, 0, res.stderr)
                parsed = json.loads(res.stdout)
                self.assertEqual(parsed, {"href": exp_href, "text": exp_text, "writes": 0})

    def test_tanaan_daily_briefing_with_data_and_honest_empty_48h(self):
        with tempfile.TemporaryDirectory() as state_tmp:
            self._write_train_state(state_tmp, "2026-12-23")
            now_iso = "2026-12-24T10:00:00+02:00"
            snapshot = {
                "helsinki": {
                    "updated_at": "2026-12-24T07:00:00+00:00",
                    "hours": [{"time": "2026-12-24T08:00:00+00:00", "temperature": -3.0, "wind": 4.0}],
                },
                "markets": {
                    "date": "2026-12-23",
                    "rates": {"USD": 1.0412, "SEK": 11.4520, "GBP": 0.8315},
                },
                "finnish_inflation": {
                    "month": "2026M11", "value": 1.4, "updated_at": "2026-12-14T06:00:00+00:00",
                },
            }
            jobs = [
                _story("Inflaatio hidastui 1,4 prosenttiin marraskuussa", "2026-12-24T06:30:00+00:00",
                       category="Talous", publisher="Tilastokeskus"),
                _story("Kuopio kysyy asukkailta torin kehittämisestä", "2026-12-23T12:00:00+00:00",
                       publisher="Kuopion kaupunki",
                       source_text="Kysely on avoinna 31.12.2026 saakka.",
                       prose="Kysely on auki 31. joulukuuta 2026 saakka."),
                _story("Korjattu uutinen joululiikenteestä", "2026-12-23T08:00:00+00:00",
                       status={"kind": "corrected", "at": "2026-12-24T07:00:00+00:00",
                               "note": "Bussilinjan kellonaika korjattiin."}),
            ]
            root = self._render(jobs, now_iso, public=False, state_dir=state_tmp, snapshot=snapshot)
            html = (root / "tanaan/index.html").read_text(encoding="utf-8")
            self.assertIn("<h1>Tänään</h1>", html)
            self.assertIn("torstai 24. joulukuuta 2026 · viikko 52", html)
            # Calendar today + 14-day lookahead includes Joulu + Uudenvuodenpäivä + Loppiainen + Kela 4.1.2027!
            self.assertIn("Tänään 24.12.2026:", html)
            self.assertIn("Jouluaatto", html)
            self.assertIn("Uudenvuodenpäivä", html)
            self.assertIn("Loppiainen", html)
            self.assertIn("Yleinen asumistuki, opintoraha ja työeläke", html)
            # Highlights: lead, deadline, correction
            self.assertIn("Pääuutinen", html)
            self.assertIn("Inflaatio hidastui 1,4 prosenttiin marraskuussa", html)
            self.assertIn("Määräpäivä", html)
            self.assertIn("31.12.2026", html)
            self.assertIn("Korjattu", html)
            self.assertIn("Bussilinjan kellonaika korjattiin.", html)
            # Weather slot uses shared header-data.json; markets, inflation, trains are rendered directly
            self.assertIn('id="tanaan-weather"', html)
            self.assertIn('id="tanaan-weather-value"', html)
            header_data = json.loads((root / "assets/header-data.json").read_text(encoding="utf-8"))
            self.assertEqual(header_data["helsinki"]["hours"][0]["temperature"], -3.0)
            self.assertIn("1,0412", html)
            self.assertIn("1,4 %", html)
            self.assertIn("23.12.2026", html)
            self.assertIn("Junavahti", html)
            # Tools & calendars
            self.assertIn('href="/oma-kunta/"', html)
            self.assertIn('href="/rss.xml"', html)
            self.assertIn("/kalenteri/suomen-pyhapaivat.ics", html)
            self.assertIn("/kalenteri/kelan-maksupaivat-2027.ics", html)

            # Honest empty 48h state when only old stories exist
            old_job = _story("Vanha uutinen viime viikolta", "2026-12-10T08:00:00+00:00")
            empty_root = self._render([old_job], now_iso, public=False)
            empty_html = (empty_root / "tanaan/index.html").read_text(encoding="utf-8")
            self.assertIn("Viimeisen 48 tunnin aikana ei ole julkaistu uusia uutisia.", empty_html)
            self.assertNotIn("Vanha uutinen viime viikolta", empty_html)
            self.assertIn('id="tanaan-weather-empty"', empty_html)
            self.assertIn("Valuuttakurssit ja inflaatioluku eivät ole nyt saatavilla.", empty_html)
            self.assertIn("Junavahti-aineistoa ei ole nyt saatavilla.", empty_html)

    def test_rss_main_cap_100_category_feeds_50_and_archives_verify_access(self):
        # 110 jobs: 60 Kotimaa, 50 Talous -> main RSS capped at 100, Kotimaa RSS capped at 50, Urheilu absent!
        base_dt = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
        jobs = []
        for i in range(110):
            cat = "Kotimaa" if i < 60 else "Talous"
            created = (base_dt - timedelta(minutes=i)).isoformat()
            jobs.append(_story(f"Uutinen numero {i}", created, category=cat))
        root = self._render(jobs, "2026-12-15T13:00:00+00:00", public=False)
        # Re-render with public=True? Need image for public=True; test public=True with ReleaseV2 fixture below,
        # and verify XML structure + caps here!
        main_rss = (root / "rss.xml").read_text(encoding="utf-8")
        self.assertIn('<rss version="2.0">', main_rss)
        self.assertIn('xmlns:atom="http://www.w3.org/2005/Atom"', main_rss)
        self.assertIn('href="https://uutistenlukija.fi/rss.xml" rel="self" type="application/rss+xml"', main_rss)
        self.assertIn("<lastBuildDate>", main_rss)
        doc = ET.fromstring(main_rss)
        items = doc.findall("./channel/item")
        self.assertEqual(len(items), 100)
        self.assertEqual(items[0].findtext("title"), "Uutinen numero 0")
        self.assertEqual(items[0].findtext("category"), "Kotimaa")
        self.assertEqual(items[-1].findtext("title"), "Uutinen numero 99")

        kotimaa_rss = (root / "categories/kotimaa/rss.xml").read_text(encoding="utf-8")
        kdoc = ET.fromstring(kotimaa_rss)
        self.assertEqual(kdoc.findtext("./channel/title"), "Uutistenlukija – Kotimaa")
        self.assertIn('href="https://uutistenlukija.fi/categories/kotimaa/rss.xml" rel="self"', kotimaa_rss)
        kitems = kdoc.findall("./channel/item")
        self.assertEqual(len(kitems), 50)
        self.assertTrue(all(it.findtext("category") == "Kotimaa" for it in kitems))

        talous_rss = (root / "categories/talous/rss.xml").read_text(encoding="utf-8")
        tdoc = ET.fromstring(talous_rss)
        self.assertEqual(len(tdoc.findall("./channel/item")), 50)
        self.assertFalse((root / "categories/urheilu/rss.xml").exists())
        self.assertFalse((root / "categories/teknologia/rss.xml").exists())

    def test_calendar_feeds_2027_flag_days_milestones_and_kela_72_events(self):
        now = datetime(2026, 12, 17, 8, 0, tzinfo=timezone.utc)
        hol_ics = calendar_feed.ics(now)
        self.assertTrue(hol_ics.startswith("BEGIN:VCALENDAR\r\n"))
        self.assertTrue(hol_ics.endswith("END:VCALENDAR\r\n"))
        for line in hol_ics.split("\r\n"):
            self.assertLessEqual(len(line.encode("utf-8")), 75)
        uids = [line for line in hol_ics.split("\r\n") if line.startswith("UID:")]
        self.assertEqual(len(uids), len(calendar_feed.EVENTS))
        self.assertEqual(len(uids), len(set(uids)))
        guide_paths = set(utility_guides.GUIDE_PATHS)
        for _day, _summary, path in calendar_feed.EVENTS:
            self.assertIn(path, guide_paths)
        for needle in (
            "DTSTART;VALUE=DATE:20270205",  # Runeberg
            "DTSTART;VALUE=DATE:20270207",  # Laskiaissunnuntai
            "DTSTART;VALUE=DATE:20270222",  # Hiihtoloma vko 8
            "DTSTART;VALUE=DATE:20270301",  # Hiihtoloma vko 9
            "DTSTART;VALUE=DATE:20270308",  # Hiihtoloma vko 10
            "DTSTART;VALUE=DATE:20270319",  # Minna Canth
            "DTSTART;VALUE=DATE:20270321",  # Palmusunnuntai
            "DTSTART;VALUE=DATE:20270407",  # Ennakkoäänestys
            "DTSTART;VALUE=DATE:20270409",  # Agricola
            "DTSTART;VALUE=DATE:20270427",  # Veteraanipäivä
            "DTSTART;VALUE=DATE:20270509",  # Eurooppa & äitienpäivä
            "DTSTART;VALUE=DATE:20270512",  # Snellman
            "DTSTART;VALUE=DATE:20270516",  # Helluntai & Kaatuneitten muistopäivä
            "DTSTART;VALUE=DATE:20270604",  # Puolustusvoimain lippujuhla
            "DTSTART;VALUE=DATE:20270706",  # Eino Leino
            "DTSTART;VALUE=DATE:20270828",  # Suomen luonnon päivä
            "DTSTART;VALUE=DATE:20271001",  # Miina Sillanpää
            "DTSTART;VALUE=DATE:20271010",  # Aleksis Kivi
            "DTSTART;VALUE=DATE:20271024",  # YK
            "DTSTART;VALUE=DATE:20271031",  # Talviaika 2027
            "DTSTART;VALUE=DATE:20271106",  # Pyhäinpäivä & Ruotsalaisuuden päivä
            "DTSTART;VALUE=DATE:20271114",  # Isänpäivä 2027
            "DTSTART;VALUE=DATE:20271120",  # Lapsen oikeuksien päivä
            "DTSTART;VALUE=DATE:20271208",  # Sibelius
        ):
            self.assertIn(needle, hol_ics)

        # Kela 2027 feed: 12 months * 6 benefits = 72 events
        kela_ics = calendar_feed.kela_ics(now)
        self.assertTrue(kela_ics.startswith("BEGIN:VCALENDAR\r\n"))
        self.assertTrue(kela_ics.endswith("END:VCALENDAR\r\n"))
        self.assertEqual(len(calendar_feed.KELA_EVENTS), 72)
        self.assertEqual(kela_ics.count("BEGIN:VEVENT"), 72)
        for line in kela_ics.split("\r\n"):
            self.assertLessEqual(len(line.encode("utf-8")), 75)
        kuids = [line for line in kela_ics.split("\r\n") if line.startswith("UID:")]
        self.assertEqual(len(kuids), 72)
        self.assertEqual(len(kuids), len(set(kuids)))
        self.assertIn("URL:https://uutistenlukija.fi/oppaat/kelan-maksupaivat-2026-2027/", kela_ics)
        self.assertIn("DTSTART;VALUE=DATE:20270104", kela_ics)
        self.assertIn("DTSTART;VALUE=DATE:20271223", kela_ics)

    def test_full_public_bundle_sitemap_llms_category_rss_and_kela_ics(self):
        case = base.ReleaseV2("source_fetch")
        case.setUp()
        self.addCleanup(case.doCleanups)
        job = case.ready()
        with database(case.state) as store, patch.object(publish, "cmd", return_value=base.COMMIT):
            root, receipt = publish.public_bundle(store, job, case.state)

        # Both new pages in sitemap, canonical, indexable, and in receipt files
        sitemap_paths = index_policy.sitemap_paths(root)
        self.assertIn("/oma-kunta/", sitemap_paths)
        self.assertIn("/tanaan/", sitemap_paths)
        for rel in (
            "oma-kunta/index.html",
            "tanaan/index.html",
            "mvp-assets/oma-kunta.json",
            "mvp-assets/oma-kunta.js",
            "kalenteri/kelan-maksupaivat-2027.ics",
            "kalenteri/suomen-pyhapaivat.ics",
            "categories/kulttuuri/rss.xml",
        ):
            self.assertIn(rel, receipt["files"], rel)
            self.assertTrue((root / rel).is_file(), rel)

        oma_html = (root / "oma-kunta/index.html").read_text(encoding="utf-8")
        self.assertIn('<link rel="canonical" href="https://uutistenlukija.fi/oma-kunta/">', oma_html)
        self.assertIn('/mvp-assets/oma-kunta.json?v=', oma_html)
        self.assertIn(site.asset_url('mvp-assets', 'oma-kunta.js'), oma_html)
        self.assertNotIn("noindex", oma_html)

        tanaan_html = (root / "tanaan/index.html").read_text(encoding="utf-8")
        self.assertIn('<link rel="canonical" href="https://uutistenlukija.fi/tanaan/">', tanaan_html)
        self.assertNotIn("noindex", tanaan_html)

        # Homepage municipality strip replaces the RSS card; follow links remain in the shell
        home_html = (root / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="front-municipality-link" href="/oma-kunta/"', home_html)
        self.assertIn('href="/tanaan/"', home_html)
        self.assertEqual(home_html.count('href="/rss.xml">RSS-syöte</a>'), 1)

        # Populated category page advertises its category RSS in <head> and body
        cat_html = (root / "categories/kulttuuri/index.html").read_text(encoding="utf-8")
        self.assertIn(
            '<link rel="alternate" type="application/rss+xml" title="Uutistenlukija – Kulttuuri" href="/categories/kulttuuri/rss.xml">',
            cat_html,
        )
        self.assertIn('href="/categories/kulttuuri/rss.xml">RSS: Kulttuuri</a>', cat_html)

        # Kela guide advertises Kela 2027 .ics feed
        kela_guide = (root / "oppaat/kelan-maksupaivat-2026-2027/index.html").read_text(encoding="utf-8")
        self.assertIn("/kalenteri/kelan-maksupaivat-2027.ics", kela_guide)

        # llms.txt lists Oma kunta, Tänään, and Kela .ics
        llms = (root / "llms.txt").read_text(encoding="utf-8")
        self.assertIn("https://uutistenlukija.fi/oma-kunta/", llms)
        self.assertIn("https://uutistenlukija.fi/tanaan/", llms)
        self.assertIn("https://uutistenlukija.fi/kalenteri/kelan-maksupaivat-2027.ics", llms)

    def test_verify_access_accepts_capped_rss_with_over_100_archive_stories(self):
        # Verify production scale (>100 stories) passes archives.verify_access with 100-item RSS cap.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            stories = [f"/uutiset/story-{i:012d}/" for i in range(105)]
            # Write rss.xml with newest 100 stories
            feed_items = "".join(f"<item><link>{index_policy.ORIGIN + s}</link></item>" for s in stories[:100])
            (root / "rss.xml").write_text(f"<rss><channel>{feed_items}</channel></rss>", encoding="utf-8")
            # Write 4 /tuoreimmat/ pages covering all 105 stories
            pages = site.archive_pages(stories)
            for num, chunk in enumerate(pages, 1):
                path = site.paginated_listing_path(site.LATEST_PATH, num)
                items = [(None, {"title": s}, s) for s in chunk]
                ld = site.jsonld_script(site.home_item_list_jsonld(items, (num - 1) * site.PAGE_SIZE + 1))
                cards = "".join(f'<article><h2><a href="{s}">Story</a></h2></article>' for s in chunk)
                pager = site.pagination_nav(num, len(pages), site.LATEST_PATH)
                file = root / path.strip("/") / "index.html"
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_text(
                    f'<link rel="canonical" href="{index_policy.ORIGIN + path}">{ld}<main>{cards}{pager}</main>',
                    encoding="utf-8",
                )
            archives.verify_access(root, {}, set(stories))

    def test_new_modules_have_no_disclaimers_and_white_light_surfaces(self):
        for rel in ("news_mvp/oma_kunta.py", "news_mvp/tanaan.py", "news_mvp/calendar_feed.py"):
            text = (site.ROOT / rel).read_text(encoding="utf-8")
            for phrase in BANNED_DISCLAIMERS:
                self.assertNotIn(phrase, text, f"{rel} contains banned phrase: {phrase}")
        from news_mvp import styles
        for rule in styles.rules(stylesheet_css('services')):
            if 'dark' in rule.selector or any('prefers-color-scheme: dark' in c for c in rule.context):continue
            for prop,value in styles.declarations(rule.body):
                if prop in ('background','background-color'):
                    value=re.sub(r'\s*!important','',value)
                    self.assertIn(value,{'#fff','var(--portal-bg,#fff)','var(--portal-bg)',
                                         'var(--portal-blue,#082867)','var(--card-bg)'},rule.selector+' '+value)



if __name__ == "__main__":
    unittest.main()
