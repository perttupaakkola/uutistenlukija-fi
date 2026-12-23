"""Tests for multi-region weather, active FMI warnings, personalized /tanaan/,
article->municipality links, and the popup-free /seuraa/ follow hub.
"""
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

import test_release_v2 as base
from news_mvp import (
    calendar_feed,
    frontpage,
    index_policy,
    junavahti,
    kunnallisvero,
    oma_kunta,
    publish,
    seo,
    seuraa,
    site,
    tanaan,
)
from news_mvp.editorial import digest
from news_mvp.store import database
from test_no_disclaimers import BANNED as BANNED_DISCLAIMERS


NOW_ISO = "2026-12-15T10:00:00+02:00"
NOW_UTC = datetime.fromisoformat(NOW_ISO).astimezone(timezone.utc)


def _met_payload(temp, when_iso):
    return json.dumps({
        "properties": {
            "meta": {"updated_at": when_iso, "units": {"air_temperature": "celsius"}},
            "timeseries": [{
                "time": when_iso,
                "data": {"instant": {"details": {"air_temperature": temp, "wind_speed": 3.5}}},
            }],
        }
    }).encode("utf-8")


def _story(title, created, *, category="Kotimaa", publisher="Toimitus",
           url=None, source_text="", prose="", provider=None, story_key=None):
    actual_url = url or ("https://example.invalid/" + digest(title + created))
    source = {
        "id": "A", "title": title, "publisher": publisher, "url": actual_url,
        "published_at": created, "text": source_text,
    }
    packet = {
        "fixture": True,
        "story_key": story_key or ("url:" + actual_url),
        "sources": [source],
        "image": None,
    }
    if provider:
        packet["publication_basis"] = {"provider": provider}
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
        "id": digest(packet["story_key"] + title),
        "created_at": created,
        "packet": json.dumps(packet),
        "draft": json.dumps(draft),
        "review": json.dumps(review),
    }


def _train_snapshot(day="2026-12-14"):
    stations = [
        {"stationShortCode": "HKI", "stationName": "Helsinki asema"},
        {"stationShortCode": "OL", "stationName": "Oulu asema"},
    ]
    trains = []
    for idx, delay in enumerate((0, 2, 4, 8, 1), 1):
        trains.append({
            "trainCategory": "Long-distance", "trainType": "IC", "trainNumber": idx,
            "departureDate": day, "cancelled": False,
            "timeTableRows": [
                {"stationShortCode": "HKI", "type": "DEPARTURE"},
                {"stationShortCode": "OL", "type": "ARRIVAL",
                 "actualTime": f"{day}T10:00:00Z", "differenceInMinutes": delay},
            ],
        })
    return junavahti.compute(trains, stations, day)


class FakeStore:
    def __init__(self, jobs):
        self.jobs = jobs

    def articles(self):
        return list(self.jobs)

    def mark_rendered(self, _ids):
        pass


OMA_KUNTA_WEATHER_DRIVER = r"""
"use strict";
const assert = require("assert");
const fs = require("fs");
const vm = require("vm");

const scriptPath = process.argv[2];
const dataPath = process.argv[3];
const weatherPath = process.argv[4];
const dataUrl = process.argv[5];
const weatherUrl = process.argv[6];
const nowMs = Date.parse(process.argv[7]);

const source = fs.readFileSync(scriptPath, "utf8");
const kuntaPayload = JSON.parse(fs.readFileSync(dataPath, "utf8"));
const weatherPayload = JSON.parse(fs.readFileSync(weatherPath, "utf8"));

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
    Object.defineProperty(this, "innerHTML", {
      set() { throw new Error("oma-kunta.js must not use innerHTML"); },
    });
  }
  setAttribute(name, value) { this.attrs[name] = String(value); if (name === "id") this.id = String(value); }
  getAttribute(name) { return Object.prototype.hasOwnProperty.call(this.attrs, name) ? this.attrs[name] : null; }
  addEventListener(type, fn) { (this.handlers[type] = this.handlers[type] || []).push(fn); }
  appendChild(child) { this.children.push(child); return child; }
  removeChild(child) { const i = this.children.indexOf(child); if (i !== -1) this.children.splice(i, 1); return child; }
  get firstChild() { return this.children[0] || null; }
  focus() {}
  scrollIntoView() {}
}

function textTree(node) {
  return (node.textContent || "") + (node.children || []).map(textTree).join("");
}

function findLinks(node) {
  const out = [];
  if (node.tagName === "A") out.push({ href: node.getAttribute("href"), text: textTree(node) });
  for (const child of node.children || []) out.push(...findLinks(child));
  return out;
}

async function runForHash(hash, customWeather) {
  const elements = {};
  const reg = (tag, id) => { const e = new Element(tag, id); elements[id] = e; return e; };
  const app = reg("div", "oma-kunta-app");
  app.setAttribute("data-url", dataUrl);
  app.setAttribute("data-weather-url", weatherUrl);
  reg("input", "oma-kunta-search");
  reg("select", "oma-kunta-select");
  reg("button", "oma-kunta-go");
  reg("p", "oma-kunta-status");
  const card = reg("section", "oma-kunta-card");
  card.hidden = true;

  const fetches = [];
  const win = {
    location: { hash },
    localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
    addEventListener() {},
    fetch(url, init) {
      fetches.push({ url, init });
      if (url === dataUrl) return Promise.resolve({ ok: true, json: () => Promise.resolve(kuntaPayload) });
      if (url === weatherUrl) return Promise.resolve({ ok: true, json: () => Promise.resolve(customWeather) });
      throw new Error("Unexpected external fetch: " + url);
    },
  };
  const doc = {
    getElementById(id) { return elements[id] || null; },
    createElement(tag) { return new Element(tag); },
    createTextNode(val) { const n = new Element("#text"); n.textContent = String(val); return n; },
  };
  const FixedDate = class extends Date {
    constructor(...args) { super(...(args.length ? args : [nowMs])); }
    static now() { return nowMs; }
    static parse(v) { return Date.parse(v); }
  };
  vm.runInNewContext(source, {
    window: win, document: doc, Date: FixedDate, Intl, Promise,
    Number, String, Array, Object, Math, JSON, decodeURIComponent, Error,
  });
  for (let i = 0; i < 4; i++) await new Promise((r) => setImmediate(r));
  return { card, fetches, text: textTree(card), links: findLinks(card) };
}

(async () => {
  // 1. Oulu: regional weather + active FMI warning + local news
  const oulu = await runForHash("#oulu", weatherPayload);
  assert.strictEqual(oulu.fetches.length, 2);
  assert(oulu.text.includes("Sää ja varoitukset"), oulu.text);
  assert(oulu.text.includes("Lämpötila (Oulu): -6 °C"), oulu.text);
  assert(oulu.text.includes("MET Norway, CC BY 4.0"), oulu.text);
  assert(oulu.text.includes("Kova tuulivaroitus Pohjois-Pohjanmaalla"), oulu.text);
  assert(oulu.text.includes("Voimassa 15.12.2026 klo 22.00 saakka"), oulu.text);
  assert(!oulu.text.includes("Vanhentunut myrskyvaroitus"), oulu.text);
  assert(oulu.links.some((l) => l.href === "https://www.ilmatieteenlaitos.fi/varoitukset"));

  // 2. Helsinki: falls back to helsinki weather even when regions['1'] absent; honest empty warnings
  const helsinkiOnly = { helsinki: weatherPayload.helsinki };
  const hki = await runForHash("#helsinki", helsinkiOnly);
  assert(hki.text.includes("Lämpötila (Helsinki): -2 °C"), hki.text);
  assert(hki.text.includes("Ajantasaiset säävaroitukset eivät ole saatavilla."), hki.text);

  // 3. Inari: no regional weather, no active warnings, no local news -> honest empty states
  const inari = await runForHash("#inari", weatherPayload);
  assert(inari.text.includes("Alueen säätieto ei ole juuri nyt saatavilla."), inari.text);
  assert(inari.text.includes("Ei säävaroituksia alueella (Lappi) FMI:n tuoreessa aineistossa."), inari.text);
  assert(inari.text.includes("Ei viimeaikaisia paikallisuutisia tästä kunnasta."), inari.text);

  const future = JSON.parse(JSON.stringify(weatherPayload));
  future.warnings.regions["17"][0].valid_from = "2026-12-16T06:00:00+02:00";
  future.warnings.regions["17"][0].valid_until = "2026-12-16T22:00:00+02:00";
  const futureCard = await runForHash("#oulu", future);
  assert(futureCard.text.includes("16.12.2026 klo 06.00 alkaen"), futureCard.text);
  assert(!futureCard.text.includes("Voimassa 16.12."), futureCard.text);
  const stale = JSON.parse(JSON.stringify(weatherPayload));
  stale.warnings.fetched_at = new Date(nowMs - 7200001).toISOString();
  const staleCard = await runForHash("#oulu", stale);
  assert(staleCard.text.includes("Ajantasaiset säävaroitukset eivät ole saatavilla."), staleCard.text);
  assert(!staleCard.text.includes("Kova tuulivaroitus"), staleCard.text);
  const missing = await runForHash("#oulu", {});
  assert(missing.text.includes("Ajantasaiset säävaroitukset eivät ole saatavilla."), missing.text);
  process.stdout.write("OK\n");
})().catch((err) => { process.stderr.write(err.stack + "\n"); process.exitCode = 1; });
"""


TANAAN_JS_DRIVER = r"""
"use strict";
const assert = require("assert");
const fs = require("fs");
const vm = require("vm");

const scriptPath = process.argv[2];
const dataPath = process.argv[3];
const weatherPath = process.argv[4];
const dataUrl = process.argv[5];
const weatherUrl = process.argv[6];
const nowMs = Date.parse(process.argv[7]);

const source = fs.readFileSync(scriptPath, "utf8");
const kuntaPayload = JSON.parse(fs.readFileSync(dataPath, "utf8"));
const weatherPayload = JSON.parse(fs.readFileSync(weatherPath, "utf8"));

class Element {
  constructor(tag, id) {
    this.tagName = tag.toUpperCase();
    this.id = id || "";
    this.attrs = {};
    this.children = [];
    this.className = "";
    this.textContent = "";
    Object.defineProperty(this, "innerHTML", {
      set() { throw new Error("tanaan.js must not use innerHTML"); },
    });
  }
  setAttribute(name, value) { this.attrs[name] = String(value); if (name === "id") this.id = String(value); }
  getAttribute(name) { return Object.prototype.hasOwnProperty.call(this.attrs, name) ? this.attrs[name] : null; }
  appendChild(child) { this.children.push(child); return child; }
  removeChild(child) { const i = this.children.indexOf(child); if (i !== -1) this.children.splice(i, 1); return child; }
  get firstChild() { return this.children[0] || null; }
}

function textTree(node) {
  return (node.textContent || "") + (node.children || []).map(textTree).join("");
}

function findLinks(node) {
  const out = [];
  if (node.tagName === "A") out.push({ href: node.getAttribute("href"), text: textTree(node) });
  for (const child of node.children || []) out.push(...findLinks(child));
  return out;
}

async function runSession(storedValue, customWeather = weatherPayload) {
  const container = new Element("section", "tanaan-oma-kunta");
  container.setAttribute("data-url", dataUrl);
  container.setAttribute("data-weather-url", weatherUrl);
  const prompt = new Element("p");
  prompt.textContent = "Tallenna oma kuntasi nähdäksesi paikallisen sään, varoitukset, junat ja uutiset joka aamu -> Valitse oma kunta.";
  container.appendChild(prompt);

  const fetches = [];
  const win = {
    localStorage: {
      getItem(k) { return k === "uutistenlukija_oma_kunta" ? storedValue : null; },
    },
    fetch(url, init) {
      fetches.push({ url, init });
      if (url === dataUrl) return Promise.resolve({ ok: true, json: () => Promise.resolve(kuntaPayload) });
      if (url === weatherUrl) return Promise.resolve({ ok: true, json: () => Promise.resolve(customWeather) });
      throw new Error("Unexpected external fetch: " + url);
    },
  };
  const doc = {
    getElementById(id) { return id === "tanaan-oma-kunta" ? container : null; },
    createElement(tag) { return new Element(tag); },
    createTextNode(val) { const n = new Element("#text"); n.textContent = String(val); return n; },
  };
  const FixedDate = class extends Date {
    constructor(...args) { super(...(args.length ? args : [nowMs])); }
    static now() { return nowMs; }
    static parse(v) { return Date.parse(v); }
  };
  vm.runInNewContext(source, {
    window: win, document: doc, Date: FixedDate, Intl, Promise,
    Number, String, Array, Object, Math, JSON, Error,
  });
  for (let i = 0; i < 4; i++) await new Promise((r) => setImmediate(r));
  return { container, fetches, text: textTree(container), links: findLinks(container) };
}

(async () => {
  // 1. No saved municipality -> zero fetches, prompt stays intact
  const unsaved = await runSession(null);
  assert.strictEqual(unsaved.fetches.length, 0);
  assert(unsaved.text.includes("Tallenna oma kuntasi"), unsaved.text);

  // 2. Malicious storage value -> zero fetches, prompt stays intact
  const bad = await runSession("javascript:alert(1)");
  assert.strictEqual(bad.fetches.length, 0);
  assert(bad.text.includes("Tallenna oma kuntasi"), bad.text);

  // 3. Saved Oulu -> weather + active FMI warning + Junavahti + 3 local stories + up to 2 guides
  const oulu = await runSession(JSON.stringify({ slug: "oulu", name: "Oulu" }));
  assert.strictEqual(oulu.fetches.length, 2);
  assert(oulu.text.includes("Oma kunta: Oulu"), oulu.text);
  assert(oulu.text.includes("Pohjois-Pohjanmaa"), oulu.text);
  assert(oulu.links.some((l) => l.href === "/oma-kunta/#oulu"), "missing direct oma-kunta link");
  assert(oulu.links.some((l) => l.href === "/oma-kunta/" && l.text === "Vaihda kunta"), "missing Vaihda kunta");
  assert(oulu.text.includes("Lämpötila (Oulu): -6 °C"), oulu.text);
  assert(oulu.text.includes("MET Norway, CC BY 4.0"), oulu.text);
  assert(oulu.text.includes("Kova tuulivaroitus Pohjois-Pohjanmaalla"), oulu.text);
  assert(oulu.text.includes("14.12.2026"), oulu.text);
  assert(oulu.text.includes("80,0 %"), oulu.text);
  assert(oulu.text.includes("Oulun uutinen 5"), oulu.text);
  assert(oulu.text.includes("Oulun uutinen 4"), oulu.text);
  assert(oulu.text.includes("Oulun uutinen 3"), oulu.text);
  assert(!oulu.text.includes("Oulun uutinen 2"), "local stories must be capped at 3 on /tanaan/");
  const guideLinks = oulu.links.filter((l) => l.href.startsWith("/oppaat/"));
  assert(guideLinks.length >= 1 && guideLinks.length <= 2, "guides must be capped at 2: " + guideLinks.length);

  // 4. Saved Inari -> no rail, no warning, no news -> honest empty states
  const inari = await runSession(JSON.stringify({ slug: "inari", name: "Inari" }));
  assert(inari.text.includes("Oma kunta: Inari"), inari.text);
  assert(inari.text.includes("Ei säävaroituksia alueella (Lappi) FMI:n tuoreessa aineistossa."), inari.text);
  assert(inari.text.includes("Ei uusia paikallisuutisia viime päiviltä."), inari.text);
  assert(!inari.text.includes("Junaliikenne"), "Inari has no measured rail station");

  const future = JSON.parse(JSON.stringify(weatherPayload));
  future.warnings.regions["17"][0].valid_from = "2026-12-16T06:00:00+02:00";
  future.warnings.regions["17"][0].valid_until = "2026-12-16T22:00:00+02:00";
  const futureCard = await runSession(JSON.stringify({slug: "oulu"}), future);
  assert(futureCard.text.includes("16.12.2026 klo 06.00 alkaen"), futureCard.text);
  const stale = JSON.parse(JSON.stringify(weatherPayload));
  stale.warnings.fetched_at = new Date(nowMs - 7200001).toISOString();
  const staleCard = await runSession(JSON.stringify({slug: "oulu"}), stale);
  assert(staleCard.text.includes("Ajantasaiset säävaroitukset eivät ole saatavilla."), staleCard.text);
  assert(!staleCard.text.includes("Kova tuulivaroitus"), staleCard.text);
  const missing = await runSession(JSON.stringify({slug: "oulu"}), {});
  assert(missing.text.includes("Ajantasaiset säävaroitukset eivät ole saatavilla."), missing.text);
  process.stdout.write("OK\n");
})().catch((err) => { process.stderr.write(err.stack + "\n"); process.exitCode = 1; });
"""


SEURAA_COPY_DRIVER = r"""
"use strict";
const assert = require("assert");
const fs = require("fs");
const vm = require("vm");

const portalPath = process.argv[2];
const urls = JSON.parse(process.argv[3]);
const source = fs.readFileSync(portalPath, "utf8");

const feedbacks = {};
const buttons = urls.map((url, i) => {
  const fid = "fb-" + i;
  feedbacks[fid] = { textContent: "" };
  const btn = {
    hidden: true,
    handlers: {},
    getAttribute(name) {
      if (name === "data-rss-copy-url") return url;
      if (name === "aria-describedby") return fid;
      return null;
    },
    addEventListener(type, fn) { (btn.handlers[type] = btn.handlers[type] || []).push(fn); },
  };
  return btn;
});

const copied = [];
const sandbox = {
  window: {
    isSecureContext: true,
    navigator: { clipboard: { writeText: async (val) => { copied.push(val); } } },
    localStorage: { getItem: () => null, setItem() {} },
    matchMedia: () => ({ matches: false }),
  },
  document: {
    documentElement: { setAttribute() {}, style: {} },
    addEventListener() {},
    getElementById(id) { return feedbacks[id] || null; },
    querySelectorAll(sel) { return sel === "[data-rss-copy-url]" ? buttons : []; },
  },
};
vm.runInNewContext(source, sandbox);

(async () => {
  assert(buttons.every((b) => b.hidden === false), "every RSS copy button should unhide");
  for (let i = 0; i < buttons.length; i++) {
    await buttons[i].handlers.click[0]();
    assert.strictEqual(copied[i], urls[i]);
    assert.strictEqual(feedbacks["fb-" + i].textContent, "Syötteen osoite kopioitu. Lisää se RSS-lukijaasi.");
  }
  process.stdout.write("OK\n");
})().catch((err) => { process.stderr.write(err.stack + "\n"); process.exitCode = 1; });
"""


class MorningReturnAndSeuraaTests(unittest.TestCase):
    def _write_train_state(self, state_dir, day="2026-12-14"):
        snap = _train_snapshot(day)
        jdir = Path(state_dir) / "junavahti"
        jdir.mkdir(parents=True, exist_ok=True)
        (jdir / "day.json").write_text(json.dumps(snap, ensure_ascii=False), encoding="utf-8")
        (jdir / "history.json").write_text(
            json.dumps(junavahti.update_history({}, snap), ensure_ascii=False), encoding="utf-8",
        )
        return snap

    def test_regional_weather_schema_helsinki_reuse_and_offline_fallback(self):
        # All 19 official Statistics Finland regions are mapped.
        self.assertEqual(set(frontpage.REGION_CITIES), set(kunnallisvero.REGIONS))
        self.assertEqual(len(frontpage.REGION_CITIES), 19)

        helsinki_item = {
            **frontpage.parse_weather(_met_payload(-2.1, NOW_ISO)),
            "fetched_at": NOW_ISO,
        }
        requested = []

        def fake_fetch(url):
            requested.append(url)
            if "lat=65.0121" in url:  # Oulu
                return _met_payload(-6.4, NOW_ISO)
            if "lat=66.5039" in url:  # Rovaniemi offline failure
                raise OSError("network unreachable")
            return _met_payload(-1.0, NOW_ISO)

        regions = frontpage.build_regional_weather(
            fetcher=fake_fetch, helsinki=helsinki_item, now=NOW_UTC,
        )
        # Region 1 (Helsinki) reused without duplicate fetch -> 18 fetches for other 18 regions.
        self.assertEqual(len(requested), 18)
        self.assertNotIn(frontpage.HELSINKI_URL, requested)
        self.assertIn("1", regions)
        self.assertEqual(regions["1"]["city"], "Helsinki")
        self.assertEqual(regions["17"]["city"], "Oulu")
        self.assertEqual(regions["17"]["hours"][0]["temperature"], -6.4)
        self.assertNotIn("19", regions)  # Rovaniemi failed cleanly without raising

        # header_data keeps exact helsinki compatibility AND allowlists regions cleanly.
        legacy_snap = {"helsinki": helsinki_item, "internal": "</script>"}
        legacy_out = json.loads(frontpage.header_data(legacy_snap))
        self.assertEqual(set(legacy_out), {"helsinki"})
        self.assertEqual(
            legacy_out["helsinki"],
            {"updated_at": NOW_ISO, "hours": [{"time": NOW_ISO, "temperature": -2.1}]},
        )

        regional_snap = {
            "helsinki": helsinki_item,
            "regions": {
                **regions,
                "17": {**regions["17"], "city": "<script>spoof</script>", "fetched_at": "secret"},
                "99": {"city": "Unknown", "updated_at": NOW_ISO, "hours": [{"time": NOW_ISO, "temperature": 5}]},
            },
        }
        regional_out = json.loads(frontpage.header_data(regional_snap))
        self.assertEqual(regional_out["helsinki"], legacy_out["helsinki"])
        self.assertIn("regions", regional_out)
        self.assertNotIn("99", regional_out["regions"])
        # Allowlisted city name overrides spoofed cache text; cache metadata stripped.
        self.assertEqual(regional_out["regions"]["17"]["city"], "Oulu")
        self.assertEqual(set(regional_out["regions"]["17"]), {"city", "updated_at", "hours"})
        self.assertEqual(regional_out["regions"]["17"]["hours"], [{"time": NOW_ISO, "temperature": -6.4}])

        # Single-asset invariant: changing regional weather ONLY changes header-data.json!
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch.object(site, "ClockDateTime", wraps=datetime) as clock, \
                    patch("news_mvp.release_contract.media"):
                clock.now.return_value = datetime.fromisoformat(NOW_ISO)
                site.render_site(FakeStore([]), root, public=True, snapshot=regional_snap)
                before = {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                          for p in root.rglob("*") if p.is_file()}
                warmer = {
                    "helsinki": frontpage.parse_weather(_met_payload(3.0, NOW_ISO)),
                    "regions": {"17": {"city": "Oulu", **frontpage.parse_weather(_met_payload(1.0, NOW_ISO))}},
                }
                site.render_site(FakeStore([]), root, public=True, snapshot=warmer)
                after = {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                         for p in root.rglob("*") if p.is_file()}
                self.assertEqual(
                    [name for name in after if after[name] != before.get(name)],
                    ["mvp-assets/header-data.json"],
                )

    def test_fmi_regional_warning_extraction_compound_regions_and_expiry(self):
        # Finnish compound + inflected region matching
        self.assertEqual(
            oma_kunta.match_warning_regions("Varoitus Pohjois- ja Etelä-Karjalassa sekä Uudellamaalla"),
            [1, 9, 12],
        )
        self.assertEqual(
            oma_kunta.match_warning_regions("Liikennesää Pohjois- ja Etelä-Savossa ja Pirkanmaalla"),
            [6, 10, 11],
        )
        self.assertEqual(
            oma_kunta.match_warning_regions("Tuulivaroitus Etelä-, Keski- ja Pohjois-Pohjanmaalla"),
            [14, 16, 17],
        )
        self.assertEqual(oma_kunta.match_warning_regions("Kova tuuli Pohjanmaalla"), [15])
        self.assertEqual(oma_kunta.match_warning_regions("Lumenluonti lapiolla onnistui"), [])
        self.assertEqual(oma_kunta.match_warning_regions("Kova pakkanen Pohjois-Lapissa"), [19])

        active_warning = _story(
            "Kova tuulivaroitus Pohjois- ja Etelä-Karjalaan sekä Pohjois-Pohjanmaalle",
            "2026-12-15T06:00:00+02:00",
            publisher="Ilmatieteen laitos",
            url="https://www.ilmatieteenlaitos.fi/varoitukset",
            provider="fmi-warnings",
            story_key="fmi-warning:2026-12-15:wind:Severe",
            source_text=(
                "Varoitustyyppi: Tuulivaroitus. Vakavuus: Severe. "
                "Alueet: Pohjois-Karjala, Etelä-Karjala ja Pohjois-Pohjanmaa. "
                "Voimassa 15.12.2026 klo 06.00 (Suomen aika)–15.12.2026 klo 22.00 (Suomen aika)."
            ),
        )
        expired_warning = _story(
            "Vanhentunut myrskyvaroitus Pohjois-Pohjanmaalla",
            "2026-12-14T18:00:00+02:00",
            publisher="Ilmatieteen laitos",
            url="https://www.ilmatieteenlaitos.fi/varoitukset",
            provider="fmi-warnings",
            story_key="fmi-warning:2026-12-14:wind:Severe",
            source_text=(
                "Alueet: Pohjois-Pohjanmaa. "
                "Voimassa 14.12.2026 klo 18.00 (Suomen aika)–15.12.2026 klo 09.00 (Suomen aika)."
            ),
        )
        stale_undated_warning = _story(
            "Vanha säävaroitus Lapissa",
            "2026-12-13T10:00:00+02:00",
            publisher="Ilmatieteen laitos",
            url="https://www.ilmatieteenlaitos.fi/varoitukset",
            provider="fmi-warnings",
            story_key="fmi-warning:2026-12-13:snow:Moderate",
            source_text="Alueet: Lappi.",
        )
        ordinary_story = _story(
            "Matkailu kasvoi Lapissa joulukuussa",
            "2026-12-15T08:00:00+02:00",
            publisher="Tilastokeskus",
        )

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch.object(site, "ClockDateTime", wraps=datetime) as clock, \
                    patch("news_mvp.release_contract.media"):
                clock.now.return_value = datetime.fromisoformat(NOW_ISO)
                site.render_site(
                    FakeStore([active_warning, expired_warning, stale_undated_warning, ordinary_story]),
                    root, public=False,
                )
            data = json.loads((root / "assets/oma-kunta.json").read_text(encoding="utf-8"))
            rw = data["regional_warnings"]
            for code in ("9", "12", "17"):
                self.assertIn(code, rw)
                self.assertEqual(len(rw[code]), 1)
                self.assertEqual(rw[code][0]["title"], "Kova tuulivaroitus Pohjois- ja Etelä-Karjalaan sekä Pohjois-Pohjanmaalle")
                self.assertEqual(rw[code][0]["valid_until"], "2026-12-15T20:00:00Z")
            self.assertNotIn("19", rw)  # Stale >36h warning + ordinary Lapland story both excluded
            self.assertNotIn("1", rw)
            by_slug = {m["slug"]: m for m in data["municipalities"]}
            self.assertEqual(by_slug["oulu"]["region_code"], "17")
            self.assertEqual(by_slug["joensuu"]["region_code"], "12")
            self.assertEqual(by_slug["helsinki"]["region_code"], "1")

    @unittest.skipUnless(shutil.which("node"), "Node required for client JS tests")
    def test_oma_kunta_and_tanaan_js_weather_warnings_and_morning_card_node(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "site"
            state_dir = Path(tmp) / "state"
            self._write_train_state(state_dir, "2026-12-14")

            active_warning = _story(
                "Kova tuulivaroitus Pohjois-Pohjanmaalla",
                "2026-12-15T06:00:00+02:00",
                publisher="Ilmatieteen laitos",
                url="https://www.ilmatieteenlaitos.fi/varoitukset",
                provider="fmi-warnings",
                story_key="fmi-warning:2026-12-15:wind:Severe",
                source_text=(
                    "Alueet: Pohjois-Pohjanmaa. "
                    "Voimassa 15.12.2026 klo 06.00 (Suomen aika)–15.12.2026 klo 22.00 (Suomen aika)."
                ),
            )
            expired_warning = _story(
                "Vanhentunut myrskyvaroitus Pohjois-Pohjanmaalla",
                "2026-12-14T18:00:00+02:00",
                publisher="Ilmatieteen laitos",
                url="https://www.ilmatieteenlaitos.fi/varoitukset",
                provider="fmi-warnings",
                story_key="fmi-warning:2026-12-14:wind:Severe",
                source_text=(
                    "Alueet: Pohjois-Pohjanmaa. "
                    "Voimassa 14.12.2026 klo 18.00 (Suomen aika)–15.12.2026 klo 09.00 (Suomen aika)."
                ),
            )
            oulu_stories = [
                _story(f"Oulun uutinen {i}", f"2026-12-15T0{i}:00:00+02:00", publisher="Oulun kaupunki")
                for i in range(1, 6)
            ]
            snapshot = {
                "helsinki": frontpage.parse_weather(_met_payload(-2.0, NOW_ISO)),
                "regions": {
                    "1": {"city": "Helsinki", **frontpage.parse_weather(_met_payload(-2.0, NOW_ISO))},
                    "17": {"city": "Oulu", **frontpage.parse_weather(_met_payload(-6.0, NOW_ISO))},
                },
            }
            # Current warnings come from the CAP snapshot, independently of
            # which warning articles happened to be published.
            snapshot["warnings"] = {
                "fetched_at": NOW_ISO, "updated_at": NOW_ISO,
                "regions": {str(code): [] for code in frontpage.REGION_CITIES},
            }
            snapshot["warnings"]["regions"]["17"] = [{
                "id": "cap-oulu", "title": "Kova tuulivaroitus Pohjois-Pohjanmaalla",
                "path": "https://www.ilmatieteenlaitos.fi/varoitukset",
                "valid_from": "2026-12-15T06:00:00+02:00",
                "valid_until": "2026-12-15T22:00:00+02:00",
            }]
            with patch.object(site, "ClockDateTime", wraps=datetime) as clock, \
                    patch("news_mvp.release_contract.media"):
                clock.now.return_value = datetime.fromisoformat(NOW_ISO)
                site.render_site(
                    FakeStore([active_warning, expired_warning, *oulu_stories]),
                    root, state_dir=state_dir, public=False, snapshot=snapshot,
                )

            oma_html = (root / "oma-kunta/index.html").read_text(encoding="utf-8")
            tanaan_html = (root / "tanaan/index.html").read_text(encoding="utf-8")
            self.assertIn('data-weather-url="/assets/header-data.json"', oma_html)
            self.assertIn('id="tanaan-oma-kunta"', tanaan_html)
            self.assertIn("Tallenna oma kuntasi nähdäksesi paikallisen sään", tanaan_html)
            self.assertIn('href="/oma-kunta/">Valitse oma kunta</a>', tanaan_html)
            self.assertIn('data-weather-url="/assets/header-data.json"', tanaan_html)
            self.assertIn('/assets/tanaan.js?v=', tanaan_html)
            self.assertTrue((root / "assets/tanaan.js").is_file())

            data_url_match = re.search(r'id="oma-kunta-app"[^>]*data-url="([^"]+)"', oma_html)
            self.assertIsNotNone(data_url_match)
            data_url = data_url_match.group(1)
            tanaan_url_match = re.search(r'id="tanaan-oma-kunta"[^>]*data-url="([^"]+)"', tanaan_html)
            self.assertIsNotNone(tanaan_url_match)
            self.assertEqual(tanaan_url_match.group(1), data_url)

            node = shutil.which("node")
            # 1. Exercise static/oma-kunta.js with weather + warnings + empty states
            oma_driver = Path(tmp) / "oma_weather_driver.cjs"
            oma_driver.write_text(OMA_KUNTA_WEATHER_DRIVER, encoding="utf-8")
            res1 = subprocess.run(
                [node, str(oma_driver), str(site.ROOT / "static/oma-kunta.js"),
                 str(root / "assets/oma-kunta.json"), str(root / "assets/header-data.json"),
                 data_url, "/assets/header-data.json", NOW_ISO],
                capture_output=True, text=True, timeout=20, check=False,
            )
            self.assertEqual(res1.returncode, 0, res1.stderr)
            self.assertEqual(res1.stdout.strip(), "OK")

            # 2. Exercise static/tanaan.js with unsaved, malicious, Oulu, and Inari
            tan_driver = Path(tmp) / "tanaan_driver.cjs"
            tan_driver.write_text(TANAAN_JS_DRIVER, encoding="utf-8")
            res2 = subprocess.run(
                [node, str(tan_driver), str(site.ROOT / "static/tanaan.js"),
                 str(root / "assets/oma-kunta.json"), str(root / "assets/header-data.json"),
                 data_url, "/assets/header-data.json", NOW_ISO],
                capture_output=True, text=True, timeout=20, check=False,
            )
            self.assertEqual(res2.returncode, 0, res2.stderr)
            self.assertEqual(res2.stdout.strip(), "OK")

    def test_article_municipality_internal_links_and_cap_3(self):
        one_muni = _story("Oulu rakentaa uuden uimahallin keskustaan", "2026-12-15T08:00:00+02:00")
        many_muni = _story(
            "Helsinki, Tampere, Turku, Oulu ja Kuopio sopivat yhteishankkeesta",
            "2026-12-15T07:00:00+02:00",
        )
        no_muni = _story("Inflaatio hidastui 1,8 prosenttiin marraskuussa", "2026-12-15T06:00:00+02:00",
                         category="Talous")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch.object(site, "ClockDateTime", wraps=datetime) as clock, \
                    patch("news_mvp.release_contract.media"):
                clock.now.return_value = datetime.fromisoformat(NOW_ISO)
                site.render_site(FakeStore([one_muni, many_muni, no_muni]), root, public=False)

            oulu_html = (root / site.article_path(one_muni) / "index.html").read_text(encoding="utf-8")
            self.assertIn('class="article-context__block article-context__block--municipality"', oulu_html)
            self.assertIn(
                'href="/oma-kunta/#oulu">Oulu: kunnallisvero 2027, paikalliset uutiset, oppaat ja junat</a>',
                oulu_html,
            )
            self.assertNotIn("article-context__block--guides", oulu_html)
            self.assertNotIn("Lue myös", oulu_html)
            self.assertNotIn('Samasta osastosta', oulu_html)
            self.assertIn('data-latest-url="/assets/latest-stories.json"', oulu_html)

            many_html = (root / site.article_path(many_muni) / "index.html").read_text(encoding="utf-8")
            muni_block = many_html.split('article-context__block--municipality">', 1)[1].split("</section>", 1)[0]
            muni_hrefs = re.findall(r'href="(/oma-kunta/#[^"]+)"', muni_block)
            self.assertEqual(len(muni_hrefs), 3)
            self.assertEqual(muni_hrefs, ["/oma-kunta/#helsinki", "/oma-kunta/#tampere", "/oma-kunta/#turku"])

            national_html = (root / site.article_path(no_muni) / "index.html").read_text(encoding="utf-8")
            self.assertNotIn("article-context__block--municipality", national_html)

    def test_seuraa_hub_channels_sitemap_llms_white_surfaces_and_copy_js(self):
        case = base.ReleaseV2("source_fetch")
        case.setUp()
        self.addCleanup(case.doCleanups)
        job = case.ready()
        with database(case.state) as store, patch.object(publish, "cmd", return_value=base.COMMIT):
            root, receipt = publish.public_bundle(store, job, case.state)

        self.assertIn("seuraa/index.html", receipt["files"])
        self.assertIn("mvp-assets/tanaan.js", receipt["files"])
        seuraa_html = (root / "seuraa/index.html").read_text(encoding="utf-8")

        # Canonical, indexable, JSON-LD WebPage + BreadcrumbList
        self.assertIn('<link rel="canonical" href="https://uutistenlukija.fi/seuraa/">', seuraa_html)
        self.assertNotIn("noindex", seuraa_html)
        self.assertIn('"@type": "WebPage"', seuraa_html)
        self.assertIn('"@type": "BreadcrumbList"', seuraa_html)

        # All follow channels
        self.assertIn('href="/tanaan/"', seuraa_html)
        self.assertIn("07.00", seuraa_html)
        self.assertIn("16.30", seuraa_html)
        self.assertIn('href="/oma-kunta/"', seuraa_html)
        self.assertIn('href="/rss.xml"', seuraa_html)
        self.assertIn("100 uusinta", seuraa_html)
        self.assertIn('href="/categories/kulttuuri/rss.xml"', seuraa_html)
        self.assertIn("50 uusinta", seuraa_html)
        self.assertNotIn('href="/categories/urheilu/rss.xml"', seuraa_html)
        self.assertIn(calendar_feed.PATH, seuraa_html)
        self.assertIn(calendar_feed.KELA_PATH, seuraa_html)
        self.assertIn("webcal://uutistenlukija.fi" + calendar_feed.PATH, seuraa_html)
        self.assertIn("webcal://uutistenlukija.fi" + calendar_feed.KELA_PATH, seuraa_html)
        self.assertIn("https://calendar.google.com/calendar/r?cid=webcal://uutistenlukija.fi" + calendar_feed.PATH, seuraa_html)
        self.assertIn("https://calendar.google.com/calendar/r?cid=webcal://uutistenlukija.fi" + calendar_feed.KELA_PATH, seuraa_html)
        self.assertIn(f'href="{seo.BLUESKY_PROFILE}"', seuraa_html)
        self.assertIn("@uutistenlukija.bsky.social", seuraa_html)

        # Popup-free, email-free, disclaimer-free
        main_content = seuraa_html.split('<main ', 1)[1].split('</main>', 1)[0]
        self.assertNotIn("<dialog", main_content)
        self.assertNotIn('type="email"', seuraa_html)
        seuraa_src = (site.ROOT / "news_mvp/seuraa.py").read_text(encoding="utf-8")
        for phrase in BANNED_DISCLAIMERS:
            self.assertNotIn(phrase, seuraa_src)

        # In sitemap.xml, llms.txt, footer, hamburger menu, /tanaan/, /oma-kunta/, /oppaat/
        self.assertIn("/seuraa/", index_policy.sitemap_paths(root))
        llms = (root / "llms.txt").read_text(encoding="utf-8")
        self.assertIn("https://uutistenlukija.fi/seuraa/", llms)
        home_html = (root / "index.html").read_text(encoding="utf-8")
        self.assertEqual(home_html.count('href="/rss.xml">RSS-syöte</a>'), 1)
        self.assertIn('href="/seuraa/"', home_html)
        self.assertIn('href="/seuraa/"', (root / "tanaan/index.html").read_text(encoding="utf-8"))
        self.assertIn('href="/seuraa/"', (root / "oma-kunta/index.html").read_text(encoding="utf-8"))
        self.assertIn('href="/seuraa/"', (root / "oppaat/index.html").read_text(encoding="utf-8"))

        # Test multi-button copy flow in static/portal.js under Node
        node = shutil.which("node")
        if node:
            copy_urls = re.findall(r'data-rss-copy-url="([^"]+)"', seuraa_html)
            self.assertIn("https://uutistenlukija.fi/rss.xml", copy_urls)
            self.assertIn("https://uutistenlukija.fi/categories/kulttuuri/rss.xml", copy_urls)
            with tempfile.TemporaryDirectory() as d:
                driver = Path(d) / "seuraa_copy.cjs"
                driver.write_text(SEURAA_COPY_DRIVER, encoding="utf-8")
                res = subprocess.run(
                    [node, str(driver), str(site.ROOT / "static/portal.js"), json.dumps(copy_urls)],
                    capture_output=True, text=True, timeout=15, check=False,
                )
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertEqual(res.stdout.strip(), "OK")


if __name__ == "__main__":
    unittest.main()
