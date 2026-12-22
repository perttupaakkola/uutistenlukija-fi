/* Progressive morning card on /tanaan/ for the reader's saved municipality.
   Zero external requests, zero innerHTML, reads only localStorage + same-origin static JSON. */
(function () {
  "use strict";

  var STORAGE_KEY = "uutistenlukija_oma_kunta";
  var MET_URL = "https://api.met.no/weatherapi/locationforecast/2.0/documentation";
  var CC_BY_40_URL = "https://creativecommons.org/licenses/by/4.0/";
  var FMI_WARNINGS_URL = "https://www.ilmatieteenlaitos.fi/varoitukset";
  var SAFE_RELATIVE = /^\/(?!\/)[a-zA-Z0-9/_#-]*$/;
  var SAFE_SLUG = /^[a-z0-9-]+$/;
  var ISO_STAMP = /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)$/;

  var container = document.getElementById("tanaan-oma-kunta");
  if (!container) return;

  function readSaved() {
    try {
      if (!window.localStorage) return null;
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

  var savedSlug = readSaved();
  if (!savedSlug || typeof window.fetch !== "function") return;

  var dataUrl = container.getAttribute("data-url");
  if (!dataUrl || !/^\/(?:mvp-assets|assets)\/oma-kunta\.json(?:\?v=[0-9a-f]{12})?$/.test(dataUrl)) return;
  var weatherUrl = container.getAttribute("data-weather-url");
  var validWeatherUrl = weatherUrl && /^\/(?:mvp-assets|assets)\/header-data\.json$/.test(weatherUrl);

  function safePath(path, fallback) {
    var text = String(path || "");
    return SAFE_RELATIVE.test(text) ? text : fallback;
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

  function clearNode(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function linkEl(href, text, external, className) {
    var a = document.createElement("a");
    a.setAttribute("href", external ? href : safePath(href, "/oma-kunta/"));
    if (external) a.setAttribute("rel", "noopener noreferrer");
    if (className) a.className = className;
    a.textContent = String(text);
    return a;
  }

  function renderCard(dataset, weatherData) {
    if (!dataset || !Array.isArray(dataset.municipalities)) return;
    var muni = null;
    for (var i = 0; i < dataset.municipalities.length; i += 1) {
      if (dataset.municipalities[i] && dataset.municipalities[i].slug === savedSlug) {
        muni = dataset.municipalities[i];
        break;
      }
    }
    if (!muni) return;

    clearNode(container);

    var head = el("div", "tanaan-oma-kunta__head");
    var titleGroup = el("div", "tanaan-oma-kunta__title-group");
    var heading = el("h2", null, "Oma kunta: " + muni.name);
    heading.setAttribute("id", "tanaan-oma-kunta-title");
    titleGroup.appendChild(heading);
    titleGroup.appendChild(el("p", "tanaan-oma-kunta__subtitle", muni.region));
    head.appendChild(titleGroup);

    var actions = el("div", "tanaan-oma-kunta__actions");
    actions.appendChild(linkEl("/oma-kunta/#" + muni.slug, "Avaa " + muni.name, false, "oma-kunta-btn oma-kunta-btn--primary"));
    actions.appendChild(linkEl("/oma-kunta/", "Vaihda kunta", false, "oma-kunta-btn"));
    head.appendChild(actions);
    container.appendChild(head);

    var grid = el("div", "tanaan-oma-kunta__grid");

    // 1. Regional weather & active FMI warnings
    var weatherCard = el("section", "tanaan-card");
    weatherCard.appendChild(el("h3", null, "S\u00e4\u00e4 ja varoitukset"));
    var reading = resolveRegionalWeather(weatherData, muni.region_code);
    if (reading) {
      var wdl = el("dl", "tanaan-facts");
      var wRow = el("div");
      var wLabel = reading.city ? "L\u00e4mp\u00f6tila (" + reading.city + "): " : "L\u00e4mp\u00f6tila: ";
      wRow.appendChild(el("dt", null, wLabel));
      wRow.appendChild(el("dd", null, reading.temperature + " \u00b0C"));
      wdl.appendChild(wRow);
      weatherCard.appendChild(wdl);
    } else {
      weatherCard.appendChild(el("p", "tanaan-oma-kunta__empty",
        "Alueen s\u00e4\u00e4tieto ei ole juuri nyt saatavilla."));
    }
    var warnings = activeWarningsFor(weatherData, muni.region_code);
    if (warnings && warnings.length) {
      var wList = el("ul", "tanaan-oma-kunta__list");
      warnings.slice(0, 3).forEach(function (warn) {
        var li = el("li");
        li.appendChild(linkEl(warn.path, warn.title, true));
        if (warn.valid_until) {
          var until = formatFiTimestamp(warn.valid_until);
          if (until) li.appendChild(el("span", "oma-kunta-list__meta", warningPeriod(warn)));
        }
        wList.appendChild(li);
      });
      weatherCard.appendChild(wList);
    } else {
      weatherCard.appendChild(el("p", "tanaan-oma-kunta__empty",
        warnings === null ? "Ajantasaiset s\u00e4\u00e4varoitukset eiv\u00e4t ole saatavilla. Tarkista Ilmatieteen laitoksen varoitukset." : "Ei s\u00e4\u00e4varoituksia alueella (" + muni.region + ") FMI:n tuoreessa aineistossa."));
    }
    if (weatherData && weatherData.warnings && weatherData.warnings.fetched_at) {
      weatherCard.appendChild(el("p", "oma-kunta-panel__note",
        "Varoitukset haettu " + formatFiTimestamp(weatherData.warnings.fetched_at) + ", FMI, CC BY 4.0"));
    }
    var wNote = el("p", "tanaan-card__note");
    wNote.appendChild(document.createTextNode("S\u00e4\u00e4ennuste: "));
    wNote.appendChild(linkEl(MET_URL, "MET Norway", true));
    wNote.appendChild(document.createTextNode(", "));
    wNote.appendChild(linkEl(CC_BY_40_URL, "CC BY 4.0", true));
    wNote.appendChild(document.createTextNode(" \u00b7 "));
    wNote.appendChild(linkEl(FMI_WARNINGS_URL, "Ilmatieteen laitoksen varoitukset", true));
    weatherCard.appendChild(wNote);
    grid.appendChild(weatherCard);

    // 2. Local train punctuality (when municipality has a measured Junavahti station)
    if (muni.rail) {
      var rail = muni.rail;
      var railCard = el("section", "tanaan-card");
      railCard.appendChild(el("h3", null, "Junaliikenne (" + muni.name + ")"));
      var rdl = el("dl", "tanaan-facts");
      var dateRow = el("div");
      dateRow.appendChild(el("dt", null, "L\u00e4ht\u00f6p\u00e4iv\u00e4"));
      var dateDd = el("dd");
      var timeEl = el("time", null, formatDateFi(rail.date));
      if (rail.date) timeEl.setAttribute("datetime", rail.date);
      dateDd.appendChild(timeEl);
      dateRow.appendChild(dateDd);
      rdl.appendChild(dateRow);

      var pctRow = el("div");
      pctRow.appendChild(el("dt", null, "Ajallaan"));
      pctRow.appendChild(el("dd", null, formatPct(rail.on_time_pct) + " (" + rail.on_time + " / " + rail.arrivals + ")"));
      rdl.appendChild(pctRow);

      var cancRow = el("div");
      cancRow.appendChild(el("dt", null, "Perutut junat"));
      cancRow.appendChild(el("dd", null, String(rail.cancelled)));
      rdl.appendChild(cancRow);
      railCard.appendChild(rdl);

      var rNote = el("p", "tanaan-card__note");
      rNote.appendChild(linkEl(rail.path || "/junavahti/", "Avaa Junavahti", false));
      railCard.appendChild(rNote);
      grid.appendChild(railCard);
    }

    // 3. Up to 3 recent local stories
    var newsCard = el("section", "tanaan-card");
    newsCard.appendChild(el("h3", null, "Paikalliset uutiset"));
    if (Array.isArray(muni.news) && muni.news.length) {
      var nList = el("ul", "tanaan-oma-kunta__list");
      muni.news.slice(0, 3).forEach(function (story) {
        var li = el("li");
        li.appendChild(linkEl(story.path, story.title, false));
        var meta = el("span", "oma-kunta-list__meta");
        meta.appendChild(document.createTextNode(story.category + " \u00b7 "));
        var t = el("time", null, story.date);
        if (story.published) t.setAttribute("datetime", story.published);
        meta.appendChild(t);
        li.appendChild(meta);
        nList.appendChild(li);
      });
      newsCard.appendChild(nList);
    } else {
      newsCard.appendChild(el("p", "tanaan-oma-kunta__empty",
        "Ei uusia paikallisuutisia viime p\u00e4ivilt\u00e4."));
    }
    grid.appendChild(newsCard);

    // 4. Up to 2 active local guides
    if (Array.isArray(muni.guides) && muni.guides.length) {
      var guideCard = el("section", "tanaan-card");
      guideCard.appendChild(el("h3", null, "Ajankohtaiset oppaat"));
      var gList = el("ul", "tanaan-oma-kunta__list");
      muni.guides.slice(0, 2).forEach(function (guide) {
        var li = el("li");
        li.appendChild(linkEl(guide.path, guide.name, false));
        if (guide.summary) li.appendChild(el("span", "oma-kunta-list__meta", guide.summary));
        gList.appendChild(li);
      });
      guideCard.appendChild(gList);
      grid.appendChild(guideCard);
    }

    container.appendChild(grid);
  }

  var dataPromise = window.fetch(dataUrl, { credentials: "same-origin" }).then(function (response) {
    if (!response.ok) throw new Error("oma-kunta data unavailable");
    return response.json();
  });
  var weatherPromise = validWeatherUrl
    ? window.fetch(weatherUrl, {
        mode: "same-origin",
        credentials: "omit",
        cache: "no-cache",
        redirect: "error",
        referrerPolicy: "no-referrer",
      }).then(function (response) {
        return response.ok ? response.json() : null;
      }).catch(function () {
        return null;
      })
    : Promise.resolve(null);

  Promise.all([dataPromise, weatherPromise]).then(function (results) {
    renderCard(results[0], results[1]);
  }).catch(function () {
    /* Keep the static invitation when local data is unavailable. */
  });
})();
