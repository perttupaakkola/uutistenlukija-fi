/* Progressive municipal hub for all 308 Finnish municipalities.
   Zero external requests, zero innerHTML, localStorage used only for the reader's own choice. */
(function () {
  "use strict";

  var STORAGE_KEY = "uutistenlukija_oma_kunta";
  var VERO_URL = "https://www.vero.fi/syventavat-vero-ohjeet/paatokset/47465/kuntien-ja-seurakuntien-tuloveroprosentit-vuonna-2027";
  var FINLEX_URL = "https://www.finlex.fi/fi/lainsaadanto/2026/1040";
  var KUNTALIITTO_URL = "https://www.kuntaliitto.fi/talous-ja-elinvoima/verotus/kuntien-veroprosentit";
  var MET_URL = "https://api.met.no/weatherapi/locationforecast/2.0/documentation";
  var CC_BY_40_URL = "https://creativecommons.org/licenses/by/4.0/";
  var FMI_WARNINGS_URL = "https://www.ilmatieteenlaitos.fi/varoitukset";
  var SAFE_RELATIVE = /^\/(?!\/)[a-zA-Z0-9/_#-]*$/;
  var SAFE_SLUG = /^[a-z0-9-]+$/;
  var ISO_STAMP = /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)$/;

  var app = document.getElementById("oma-kunta-app");
  var searchInput = document.getElementById("oma-kunta-search");
  var selectInput = document.getElementById("oma-kunta-select");
  var goButton = document.getElementById("oma-kunta-go");
  var statusEl = document.getElementById("oma-kunta-status");
  var cardEl = document.getElementById("oma-kunta-card");
  if (!app || !cardEl) return;

  var dataUrl = app.getAttribute("data-url");
  if (!dataUrl || !/^\/(?:mvp-assets|assets)\/oma-kunta\.json(?:\?v=[0-9a-f]{12})?$/.test(dataUrl)) return;

  function normalize(value) {
    var text = String(value || "").trim().toLowerCase();
    if (text.normalize) text = text.normalize("NFC");
    return text.replace(/[^a-zåäö0-9]+/g, "-").replace(/^-+|-+$/g, "");
  }

  function safePath(path, fallback) {
    var text = String(path || "");
    return SAFE_RELATIVE.test(text) ? text : fallback;
  }

  function formatInt(value) {
    var num = Math.round(Number(value) || 0);
    var sign = num < 0 ? "\u2212" : "";
    return sign + String(Math.abs(num)).replace(/\B(?=(\d{3})+(?!\d))/g, " ");
  }

  function formatEuroChange(euros) {
    var num = Math.round(Number(euros) || 0);
    if (num === 0) return "0\u00a0\u20ac/vuosi";
    var sign = num > 0 ? "+" : "\u2212";
    return sign + formatInt(Math.abs(num)) + "\u00a0\u20ac/vuosi";
  }

  function formatDateFi(iso) {
    var match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(iso || ""));
    if (!match) return String(iso || "");
    return Number(match[3]) + "." + Number(match[2]) + "." + match[1];
  }

  function formatPct(value) {
    if (value === null || value === undefined || !Number.isFinite(Number(value))) return "\u2013";
    return Number(value).toFixed(1).replace(".", ",") + " %";
  }

  function parseIsoMs(text) {
    if (typeof text !== "string" || !ISO_STAMP.test(text)) return NaN;
    return Date.parse(text);
  }

  function formatFiTimestamp(iso) {
    var ms = parseIsoMs(iso);
    if (!Number.isFinite(ms)) return "";
    try {
      if (typeof Intl === "object" && Intl && typeof Intl.DateTimeFormat === "function") {
        var fmt = new Intl.DateTimeFormat("fi-FI", {
          timeZone: "Europe/Helsinki",
          year: "numeric",
          month: "numeric",
          day: "numeric",
          hour: "2-digit",
          minute: "2-digit",
          hour12: false,
        });
        if (typeof fmt.formatToParts === "function") {
          var parts = {};
          fmt.formatToParts(new Date(ms)).forEach(function (part) { parts[part.type] = part.value; });
          if (parts.day && parts.month && parts.year && parts.hour && parts.minute) {
            return Number(parts.day) + "." + Number(parts.month) + "." + parts.year +
              " klo " + parts.hour + "." + parts.minute;
          }
        }
      }
    } catch (error) { /* fallback below */ }
    var d = new Date(ms);
    return d.getUTCDate() + "." + (d.getUTCMonth() + 1) + "." + d.getUTCFullYear();
  }

  function resolveRegionalWeather(weatherData, regionCode) {
    if (!weatherData || typeof weatherData !== "object") return null;
    var key = String(regionCode || "");
    var entry = weatherData.regions && typeof weatherData.regions === "object" ? weatherData.regions[key] : null;
    if (!entry && key === "1" && weatherData.helsinki && typeof weatherData.helsinki === "object") {
      entry = {
        city: "Helsinki",
        updated_at: weatherData.helsinki.updated_at,
        hours: weatherData.helsinki.hours,
      };
    }
    if (!entry || !Array.isArray(entry.hours) || !entry.hours.length || entry.hours.length > 60) return null;
    var now = Date.now();
    var age = now - parseIsoMs(entry.updated_at);
    if (!Number.isFinite(age) || age < 0 || age > 18 * 3600000) return null;
    var nearest = null;
    var distance = Infinity;
    for (var i = 0; i < entry.hours.length; i += 1) {
      var hour = entry.hours[i];
      if (!hour || typeof hour.temperature !== "number" || !Number.isFinite(hour.temperature) ||
          hour.temperature < -70 || hour.temperature > 60) {
        return null;
      }
      var delta = Math.abs(parseIsoMs(hour.time) - now);
      if (!Number.isFinite(delta)) return null;
      if (delta < distance) {
        distance = delta;
        nearest = hour;
      }
    }
    if (!nearest || distance > 5400000) return null;
    return {
      city: typeof entry.city === "string" && entry.city.trim() ? entry.city.trim() : "",
      temperature: Math.round(nearest.temperature),
    };
  }

  function activeWarningsFor(weatherData, regionCode) {
    var snapshot = weatherData && weatherData.warnings;
    var fetched = snapshot && parseIsoMs(snapshot.fetched_at);
    var now = Date.now();
    if (!Number.isFinite(fetched) || now < fetched || now - fetched > 7200000) return null;
    var items = snapshot.regions && snapshot.regions[String(regionCode || "")];
    if (!Array.isArray(items)) return null;
    if (!items.every(function (item) {
      return item && typeof item.title === "string" && item.path === FMI_WARNINGS_URL &&
        Number.isFinite(parseIsoMs(item.valid_from)) && Number.isFinite(parseIsoMs(item.valid_until));
    })) return null;
    return items.filter(function (item) { return parseIsoMs(item.valid_until) > now; });
  }

  function warningPeriod(warn) {
    var start = formatFiTimestamp(warn.valid_from);
    var end = formatFiTimestamp(warn.valid_until);
    return parseIsoMs(warn.valid_from) > Date.now()
      ? start + " alkaen – " + end + " saakka"
      : "Voimassa " + end + " saakka";
  }

  function readSaved() {
    try {
      var raw = window.localStorage.getItem(STORAGE_KEY);
      if (!raw) return null;
      if (raw.charAt(0) === "{") {
        var parsed = JSON.parse(raw);
        if (parsed && typeof parsed.slug === "string" && SAFE_SLUG.test(parsed.slug)) {
          return parsed.slug;
        }
        return null;
      }
      var slug = String(raw).trim().toLowerCase();
      return SAFE_SLUG.test(slug) ? slug : null;
    } catch (error) {
      return null;
    }
  }

  function writeSaved(muni) {
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify({ slug: muni.slug, name: muni.name }));
      return true;
    } catch (error) {
      return false;
    }
  }

  function clearSaved() {
    try {
      window.localStorage.removeItem(STORAGE_KEY);
      return true;
    } catch (error) {
      return false;
    }
  }

  function clearNode(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function linkEl(href, text, external) {
    var a = document.createElement("a");
    a.setAttribute("href", external ? href : safePath(href, "/oma-kunta/"));
    if (external) a.setAttribute("rel", "noopener noreferrer");
    a.textContent = String(text);
    return a;
  }

  function hashSlug() {
    var raw = String((window.location && window.location.hash) || "").replace(/^#/, "");
    if (!raw) return "";
    try { raw = decodeURIComponent(raw); } catch (error) { /* keep raw */ }
    return normalize(raw);
  }

  function setStatus(message) {
    if (statusEl) statusEl.textContent = message || "";
  }

  function init(dataset, weatherData) {
    if (!dataset || !Array.isArray(dataset.municipalities)) return;
    var bySlug = Object.create(null);
    var byName = Object.create(null);
    var list = dataset.municipalities;
    list.forEach(function (item) {
      if (!item || typeof item.slug !== "string" || !SAFE_SLUG.test(item.slug)) return;
      bySlug[item.slug] = item;
      byName[normalize(item.name)] = item;
      (item.aliases || []).forEach(function (name) { byName[normalize(name)] = item; });
    });

    function findMunicipality(query) {
      var key = normalize(query);
      if (!key) return null;
      if (bySlug[key]) return bySlug[key];
      if (byName[key]) return byName[key];
      var candidates = list.filter(function (item) {
        return normalize(item.name).indexOf(key) === 0 ||
          (item.aliases || []).some(function (name) { return normalize(name).indexOf(key) === 0; });
      });
      if (candidates.length === 1) return candidates[0];
      if (candidates.length > 1) {
        setStatus("Tarkenna kuntaa: " + candidates.map(function (item) { return item.name; }).join(", ") + ".");
        return false;
      }
      return null;
    }

    var currentSlug = null;

    function renderMunicipality(muni, focusCard) {
      currentSlug = muni.slug;
      if (selectInput) selectInput.value = muni.slug;
      if (searchInput) searchInput.value = muni.name;
      clearNode(cardEl);

      var savedSlug = readSaved();
      var isSaved = savedSlug === muni.slug;

      var header = el("header", "oma-kunta-card__head");
      var titleGroup = el("div", "oma-kunta-card__title-group");
      titleGroup.appendChild(el("h2", "oma-kunta-card__title", muni.name));
      titleGroup.appendChild(el("p", "oma-kunta-card__subtitle",
        muni.region + " \u00b7 " + formatInt(muni.population) + " asukasta" +
        (isSaved ? " \u00b7 Tallennettu oma kunta" : "")));
      header.appendChild(titleGroup);

      var actions = el("div", "oma-kunta-card__actions");
      var saveBtn = el("button", "oma-kunta-btn oma-kunta-btn--primary",
        isSaved ? "Tallennettu omaksi kunnaksi" : "Tallenna oma kunta");
      saveBtn.setAttribute("type", "button");
      saveBtn.setAttribute("id", "oma-kunta-save");
      saveBtn.setAttribute("aria-pressed", isSaved ? "true" : "false");
      saveBtn.addEventListener("click", function () {
        if (writeSaved(muni)) {
          setStatus(muni.name + " tallennettu omaksi kunnaksi.");
          renderMunicipality(muni, false);
          document.getElementById("oma-kunta-save").focus();
        } else {
          setStatus("Tallennus selaimeen ei ole k\u00e4ytett\u00e4viss\u00e4.");
        }
      });
      actions.appendChild(saveBtn);

      var changeBtn = el("button", "oma-kunta-btn", "Vaihda kunta");
      changeBtn.setAttribute("type", "button");
      changeBtn.setAttribute("id", "oma-kunta-change");
      changeBtn.addEventListener("click", function () {
        if (searchInput) {
          searchInput.value = "";
          if (searchInput.focus) searchInput.focus();
        } else if (selectInput && selectInput.focus) {
          selectInput.focus();
        }
      });
      actions.appendChild(changeBtn);

      if (savedSlug) {
        var clearBtn = el("button", "oma-kunta-btn", "Poista valinta");
        clearBtn.setAttribute("type", "button");
        clearBtn.setAttribute("id", "oma-kunta-clear");
        clearBtn.addEventListener("click", function () {
          clearSaved();
          setStatus("Tallennettu kunta poistettu.");
          renderMunicipality(muni, false);
          document.getElementById("oma-kunta-save").focus();
        });
        actions.appendChild(clearBtn);
      }

      header.appendChild(actions);
      cardEl.appendChild(header);

      var grid = el("div", "oma-kunta-grid");

      // 0. Regional weather & active FMI warnings
      var weatherBox = el("section", "oma-kunta-panel oma-kunta-panel--wide");
      weatherBox.appendChild(el("h3", null, "S\u00e4\u00e4 ja varoitukset"));
      var reading = resolveRegionalWeather(weatherData, muni.region_code);
      if (reading) {
        var wdl = el("dl", "oma-kunta-facts");
        var wRow = el("div", "oma-kunta-facts__row");
        var label = reading.city ? "L\u00e4mp\u00f6tila (" + reading.city + "): " : "L\u00e4mp\u00f6tila: ";
        wRow.appendChild(el("dt", null, label));
        wRow.appendChild(el("dd", null, reading.temperature + " \u00b0C"));
        wdl.appendChild(wRow);
        weatherBox.appendChild(wdl);
      } else {
        weatherBox.appendChild(el("p", "oma-kunta-panel__empty",
          "Alueen s\u00e4\u00e4tieto ei ole juuri nyt saatavilla."));
      }
      var warnings = activeWarningsFor(weatherData, muni.region_code);
      if (warnings && warnings.length) {
        var warnList = el("ul", "oma-kunta-list oma-kunta-warnings");
        warnings.forEach(function (warn) {
          var li = el("li");
          li.appendChild(linkEl(warn.path, warn.title, true));
          if (warn.valid_until) {
            var untilText = formatFiTimestamp(warn.valid_until);
            if (untilText) {
              li.appendChild(el("span", "oma-kunta-list__meta", warningPeriod(warn)));
            }
          }
          warnList.appendChild(li);
        });
        weatherBox.appendChild(warnList);
      } else {
        weatherBox.appendChild(el("p", "oma-kunta-panel__empty",
          warnings === null ? "Ajantasaiset s\u00e4\u00e4varoitukset eiv\u00e4t ole saatavilla. Tarkista Ilmatieteen laitoksen varoitukset." : "Ei s\u00e4\u00e4varoituksia alueella (" + muni.region + ") FMI:n tuoreessa aineistossa."));
      }
    if (weatherData && weatherData.warnings && weatherData.warnings.fetched_at) {
      weatherBox.appendChild(el("p", "oma-kunta-panel__note",
        "Varoitukset haettu " + formatFiTimestamp(weatherData.warnings.fetched_at) + ", FMI, CC BY 4.0"));
    }
      var weatherNote = el("p", "oma-kunta-panel__note");
      weatherNote.appendChild(document.createTextNode("S\u00e4\u00e4ennuste: "));
      weatherNote.appendChild(linkEl(MET_URL, "MET Norway", true));
      weatherNote.appendChild(document.createTextNode(", "));
      weatherNote.appendChild(linkEl(CC_BY_40_URL, "CC BY 4.0", true));
      weatherNote.appendChild(document.createTextNode(" \u00b7 "));
      weatherNote.appendChild(linkEl(FMI_WARNINGS_URL, "Ilmatieteen laitoksen varoitukset", true));
      weatherBox.appendChild(weatherNote);
      grid.appendChild(weatherBox);

      // 1. Municipal tax 2026 -> 2027
      var taxBox = el("section", "oma-kunta-panel");
      taxBox.appendChild(el("h3", null, "Kunnallisvero 2027"));
      var dl = el("dl", "oma-kunta-facts");
      var taxRows = [
        ["Vero 2026", muni.tax_2026 + " %"],
        ["Vero 2027", muni.tax_2027 + " %"],
        ["Muutos", muni.tax_change + " prosenttiyksikk\u00f6\u00e4"],
        ["Veron vuosimuutos 40 000 \u20ac verotettavalla tulolla", formatEuroChange(muni.euro_change_40k)],
      ];
      taxRows.forEach(function (pair) {
        var row = el("div", "oma-kunta-facts__row");
        row.appendChild(el("dt", null, pair[0]));
        row.appendChild(el("dd", null, pair[1]));
        dl.appendChild(row);
      });
      taxBox.appendChild(dl);
      var taxMeta = el("p", "oma-kunta-panel__note");
      taxMeta.appendChild(document.createTextNode("Tiedot tarkistettu " + formatDateFi(dataset.tax_updated) + ". "));
      taxMeta.appendChild(linkEl(muni.tax_link, "Kunnallisvero 2027 -opas", false));
      taxMeta.appendChild(document.createTextNode(" \u00b7 "));
      taxMeta.appendChild(linkEl(VERO_URL, "Verohallinto", true));
      taxMeta.appendChild(document.createTextNode(" \u00b7 "));
      taxMeta.appendChild(linkEl(FINLEX_URL, "Finlex", true));
      taxMeta.appendChild(document.createTextNode(" \u00b7 "));
      taxMeta.appendChild(linkEl(KUNTALIITTO_URL, "Kuntaliitto", true));
      taxBox.appendChild(taxMeta);
      grid.appendChild(taxBox);

      // 2. Local reviewed news
      var newsBox = el("section", "oma-kunta-panel");
      newsBox.appendChild(el("h3", null, "Paikalliset uutiset"));
      if (Array.isArray(muni.news) && muni.news.length) {
        var newsList = el("ul", "oma-kunta-list");
        muni.news.forEach(function (story) {
          var li = el("li");
          li.appendChild(linkEl(story.path, story.title, false));
          var meta = el("span", "oma-kunta-list__meta");
          meta.appendChild(document.createTextNode(story.category + " \u00b7 "));
          var time = el("time", null, story.date);
          if (story.published) time.setAttribute("datetime", story.published);
          meta.appendChild(time);
          li.appendChild(meta);
          newsList.appendChild(li);
        });
        newsBox.appendChild(newsList);
      } else {
        newsBox.appendChild(el("p", "oma-kunta-panel__empty",
          "Ei viimeaikaisia paikallisuutisia t\u00e4st\u00e4 kunnasta."));
      }
      var newsAll = el("p", "oma-kunta-panel__note");
      newsAll.appendChild(linkEl("/tuoreimmat/", "Kaikki tuoreimmat uutiset", false));
      newsBox.appendChild(newsAll);
      grid.appendChild(newsBox);

      // 3. Current dated local guides & events
      var guideBox = el("section", "oma-kunta-panel");
      guideBox.appendChild(el("h3", null, "Ajankohtaiset oppaat ja tapahtumat"));
      if (Array.isArray(muni.guides) && muni.guides.length) {
        var guideList = el("ul", "oma-kunta-list");
        muni.guides.forEach(function (guide) {
          var li = el("li");
          li.appendChild(linkEl(guide.path, guide.name, false));
          if (guide.summary) {
            li.appendChild(el("span", "oma-kunta-list__meta", guide.summary));
          }
          guideList.appendChild(li);
        });
        guideBox.appendChild(guideList);
      } else {
        guideBox.appendChild(el("p", "oma-kunta-panel__empty",
          "T\u00e4lle kunnalle ei ole erikseen rajattuja ajankohtaisia tapahtumaoppaita."));
      }
      var guideAll = el("p", "oma-kunta-panel__note");
      guideAll.appendChild(linkEl("/oppaat/", "Kaikki oppaat", false));
      guideBox.appendChild(guideAll);
      grid.appendChild(guideBox);

      // 4. Train punctuality (Junavahti)
      var railBox = el("section", "oma-kunta-panel");
      railBox.appendChild(el("h3", null, "Junaliikenteen t\u00e4sm\u00e4llisyys"));
      if (muni.rail) {
        var rail = muni.rail;
        var dateLine = el("p", "oma-kunta-panel__note");
        dateLine.appendChild(document.createTextNode("L\u00e4ht\u00f6p\u00e4iv\u00e4 "));
        var rTime = el("time", null, formatDateFi(rail.date));
        rTime.setAttribute("datetime", rail.date);
        dateLine.appendChild(rTime);
        dateLine.appendChild(document.createTextNode(" (Fintraffic / Digitraffic)."));
        railBox.appendChild(dateLine);

        var rdl = el("dl", "oma-kunta-facts");
        var railRows = [
          ["Ajallaan (alle 5 min)", formatPct(rail.on_time_pct) + " (" + rail.on_time + " / " + rail.arrivals + ")"],
          ["Ajetut junat", formatInt(rail.trains)],
          ["Perutut junat", formatInt(rail.cancelled)],
        ];
        railRows.forEach(function (pair) {
          var row = el("div", "oma-kunta-facts__row");
          row.appendChild(el("dt", null, pair[0]));
          row.appendChild(el("dd", null, pair[1]));
          rdl.appendChild(row);
        });
        railBox.appendChild(rdl);

        if (Array.isArray(rail.routes) && rail.routes.length) {
          var rList = el("ul", "oma-kunta-list");
          rail.routes.forEach(function (rt) {
            var li = el("li", null, rt.label + ": ajallaan " + formatPct(rt.on_time_pct) +
              " (" + rt.on_time + " / " + rt.arrivals + ")");
            rList.appendChild(li);
          });
          railBox.appendChild(rList);
        }
        var railMore = el("p", "oma-kunta-panel__note");
        railMore.appendChild(linkEl(rail.path || "/junavahti/", "Avaa Junavahti", false));
        railBox.appendChild(railMore);
      } else {
        var emptyRail = dataset.rail_date
          ? "Kunnassa ei ole mitattua matkustajajunien p\u00e4\u00e4teasemaa l\u00e4ht\u00f6p\u00e4iv\u00e4n " + formatDateFi(dataset.rail_date) + " aineistossa."
          : "Junavahti-aineistoa ei ole saatavilla.";
        railBox.appendChild(el("p", "oma-kunta-panel__empty", emptyRail));
        if (dataset.rail_date) {
          var railLink = el("p", "oma-kunta-panel__note");
          railLink.appendChild(linkEl("/junavahti/", "Avaa Junavahti", false));
          railBox.appendChild(railLink);
        }
      }
      grid.appendChild(railBox);

      cardEl.appendChild(grid);
      cardEl.hidden = false;

      if (focusCard) {
        cardEl.setAttribute("tabindex", "-1");
        if (cardEl.focus) cardEl.focus({ preventScroll: true });
        if (cardEl.scrollIntoView) cardEl.scrollIntoView({ block: "start" });
      }
    }

    function selectByValue(rawValue, updateHash, focusCard) {
      var muni = findMunicipality(rawValue);
      if (muni === false) return false;
      if (!muni) {
        resetCard();
        setStatus("Kuntaa ei l\u00f6ytynyt. Valitse kunta listasta.");
        return false;
      }
      setStatus("");
      if (updateHash && window.location && hashSlug() !== muni.slug) {
        window.location.hash = "#" + muni.slug;
      }
      renderMunicipality(muni, focusCard);
      return true;
    }

    if (goButton) {
      goButton.addEventListener("click", function () {
        var raw = (selectInput && selectInput.value) || (searchInput && searchInput.value.trim()) || "";
        selectByValue(raw, true, true);
      });
    }

    if (selectInput) {
      selectInput.addEventListener("change", function () {
        if (selectInput.value) selectByValue(selectInput.value, true, false);
      });
    }

    if (searchInput) {
      searchInput.addEventListener("input", function () { if (selectInput) selectInput.value = ""; });
      searchInput.addEventListener("keydown", function (event) {
        if (event.key === "Enter") {
          event.preventDefault();
          selectByValue(searchInput.value, true, true);
        }
      });
      searchInput.addEventListener("change", function () {
        var val = searchInput.value.trim();
        if (val && (byName[normalize(val)] || bySlug[normalize(val)])) {
          selectByValue(val, true, true);
        }
      });
    }

    function resetCard() {
      currentSlug = null;
      cardEl.hidden = true;
      clearNode(cardEl);
      if (searchInput) searchInput.value = "";
      if (selectInput) selectInput.value = "";
    }
    function restoreHash(focus) {
      var slug = hashSlug();
      if (!slug) { resetCard(); setStatus(window.location.hash && window.location.hash !== "#" ? "Kuntaa ei löytynyt. Valitse kunta listasta." : ""); return; }
      if (!bySlug[slug]) {
        resetCard();
        setStatus("Kuntaa ei löytynyt. Valitse kunta listasta.");
      } else {
        setStatus("");
        if (slug !== currentSlug) renderMunicipality(bySlug[slug], focus);
      }
    }
    if (window.addEventListener) window.addEventListener("hashchange", function () { restoreHash(false); });
    var initial = hashSlug();
    if (initial || (window.location.hash && window.location.hash !== "#")) { restoreHash(false); return; }
    var saved = readSaved();
    if (saved && bySlug[saved]) {
      renderMunicipality(bySlug[saved], false);
    }
  }

  if (typeof window.fetch !== "function") return;
  var weatherUrl = app.getAttribute("data-weather-url");
  var validWeatherUrl = weatherUrl && /^\/(?:mvp-assets|assets)\/header-data\.json$/.test(weatherUrl);
  var dataPromise = window.fetch(dataUrl, { credentials: "same-origin" }).then(function (response) {
    if (!response.ok) throw new Error("oma-kunta data unavailable");
    return response.json();
  });
  if (validWeatherUrl) {
    var weatherPromise = window.fetch(weatherUrl, {
      mode: "same-origin",
      credentials: "omit",
      cache: "no-cache",
      redirect: "error",
      referrerPolicy: "no-referrer",
    }).then(function (response) {
      return response.ok ? response.json() : null;
    }).catch(function () {
      return null;
    });
    Promise.all([dataPromise, weatherPromise]).then(function (results) {
      init(results[0], results[1]);
    }).catch(function () {
      setStatus("Kuntatietojen lataaminen ei onnistunut.");
    });
  } else {
    dataPromise.then(function (dataset) {
      init(dataset, null);
    }).catch(function () {
      setStatus("Kuntatietojen lataaminen ei onnistunut.");
    });
  }
})();
