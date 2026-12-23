/* Homepage only. Enhance the reserved municipality strip after the page loads. */
(function () {
  "use strict";
  var root = document.getElementById("front-municipality");
  var form = document.getElementById("front-municipality-form");
  var select = document.getElementById("front-municipality-select");
  var result = document.getElementById("front-municipality-result");
  var link = document.getElementById("front-municipality-link");
  var dataset, weather, selected;
  var key = "uutistenlukija_oma_kunta";
  var iso = /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)$/;
  function stamp(value) { return typeof value === "string" && iso.test(value) ? Date.parse(value) : NaN; }
  function safePath(path) { return typeof path === "string" && /^\/(?!\/)[a-zA-Z0-9/_#-]*$/.test(path); }
  function displayed(path) {
    return Array.from(document.querySelectorAll("main article a[href]")).some(function (a) {
      return a.getAttribute("href") === path;
    });
  }
  function node(tag, text) {
    var element = document.createElement(tag);
    element.textContent = text;
    return element;
  }
  function saved() {
    try {
      var value = window.localStorage.getItem(key);
      if (value && value.charAt(0) === "{") value = JSON.parse(value).slug;
      else if (typeof value === "string") value = value.trim().toLowerCase();
      return typeof value === "string" && /^[a-z0-9-]+$/.test(value) ? value : null;
    } catch (_) { return null; }
  }
  function forecast(region, now) {
    var data = weather && weather.regions && weather.regions[region];
    if (!data && region === "1" && weather && weather.helsinki) data = weather.helsinki;
    if (!data || !Array.isArray(data.hours) || data.hours.length > 60 ||
        !(now - stamp(data.updated_at) >= 0 && now - stamp(data.updated_at) <= 18 * 3600000)) return null;
    var nearest = null, distance = Infinity;
    data.hours.forEach(function (hour) {
      var delta = Math.abs(stamp(hour.time) - now);
      if (Number.isFinite(hour.temperature) && hour.temperature >= -70 && hour.temperature <= 60 && delta < distance) {
        distance = delta; nearest = hour;
      }
    });
    return nearest && distance <= 5400000 ? {temperature: Math.round(nearest.temperature), city: data.city || "Helsinki"} : null;
  }
  function warningsFor(region, now) {
    var snapshot = weather && weather.warnings;
    var fetched = snapshot && stamp(snapshot.fetched_at);
    var rows = snapshot && snapshot.regions && snapshot.regions[region];
    if (!(now >= fetched && now - fetched <= 7200000) || !Array.isArray(rows) ||
        !rows.every(function (row) {
          return row && typeof row.title === "string" && row.path === "https://www.ilmatieteenlaitos.fi/varoitukset" &&
            Number.isFinite(stamp(row.valid_from)) && Number.isFinite(stamp(row.valid_until)) &&
            stamp(row.valid_until) > stamp(row.valid_from);
        })) return null;
    return rows.filter(function (row) { return stamp(row.valid_until) > now; });
  }
  function time(value) {
    return new Intl.DateTimeFormat("fi-FI", {timeZone: "Europe/Helsinki", day: "numeric", month: "numeric",
      hour: "2-digit", minute: "2-digit"}).format(new Date(value));
  }
  function updateAlerts() {
    document.querySelectorAll("[data-alert-until]").forEach(function (row) {
      row.hidden = !(stamp(row.dataset.alertUntil) > Date.now());
    });
    var alerts = document.querySelector(".portal-alerts");
    if (alerts) alerts.hidden = !alerts.querySelector("[data-alert-until]:not([hidden])");
  }
  function render() {
    if (!selected || !dataset) return;
    var now = Date.now(), region = String(selected.region_code);
    var conditions = forecast(region, now);
    var warnings = warningsFor(region, now);
    result.replaceChildren();
    document.getElementById("front-municipality-title").textContent = "Oma kunta: " + selected.name;
    link.href = "/oma-kunta/#" + selected.slug;
    var temperature = node("p", conditions ? conditions.temperature + " °C · " + conditions.city + " · MET Norway" : "Sääennuste ei ole nyt saatavilla.");
    result.appendChild(temperature);
    var warning = node("p", warnings === null ? "Ajantasaiset säävaroitukset eivät ole saatavilla. " :
      warnings.length ? "Varoitukset (" + warnings.length + "): " : "Ei säävaroituksia alueella FMI:n tuoreessa aineistossa. ");
    if (warnings && warnings.length) {
      var first = warnings[0];
      var warningLink = node("a", first.title + " · " + (stamp(first.valid_from) > now ? time(first.valid_from) + " alkaen – " : "") + time(first.valid_until) + " saakka");
      warningLink.href = warnings[0].path;
      warning.appendChild(warningLink);
    } else if (warnings === null) {
      var official = node("a", "Tarkista FMI:n varoitukset");
      official.href = "https://www.ilmatieteenlaitos.fi/varoitukset";
      warning.appendChild(official);
    }
    result.appendChild(warning);
    var news = Array.isArray(selected.news) ? selected.news.find(function (story) {
      return story && story.category !== "Sää" && story.category !== "Liikenne";
    }) : null;
    var latest = node("p", "Paikalliset uutiset löydät kuntasi sivulta.");
    if (news && safePath(news.path) && typeof news.title === "string") {
      var alreadyShown = displayed(news.path);
      latest.textContent = "Uusin paikallinen uutinen" + (news.date ? " (" + news.date + ")" : "") + ": ";
      var newsLink = node("a", alreadyShown ? "Lue juttu" : news.title);
      newsLink.href = news.path;
      latest.appendChild(newsLink);
    }
    result.appendChild(latest);
  }
  function start() {
    updateAlerts();
    window.setInterval(function () { updateAlerts(); render(); }, 60000);
    window.addEventListener("pageshow", function () { updateAlerts(); render(); });
    if (!root || !form || !window.fetch) return;
    var dataUrl = root.dataset.url, weatherUrl = root.dataset.weatherUrl;
    if (!/^\/(?:mvp-assets|assets)\/oma-kunta\.json$/.test(dataUrl) ||
        !/^\/(?:mvp-assets|assets)\/header-data\.json$/.test(weatherUrl)) return;
    function get(url) {
      return window.fetch(url, {mode: "same-origin", credentials: "omit", cache: "no-cache", redirect: "error", referrerPolicy: "no-referrer"})
        .then(function (response) { return response.ok ? response.json() : null; });
    }
    Promise.all([get(dataUrl), get(weatherUrl).catch(function () { return null; })]).then(function (data) {
      dataset = data[0]; weather = data[1];
      if (!dataset || !Array.isArray(dataset.municipalities)) return;
      select.appendChild(node("option", "Valitse kunta"));
      select.firstChild.value = "";
      dataset.municipalities.forEach(function (municipality) {
        if (!/^[a-z0-9-]+$/.test(municipality.slug) || typeof municipality.name !== "string") return;
        var option = node("option", municipality.name);
        option.value = municipality.slug;
        select.appendChild(option);
      });
      var slug = saved();
      selected = dataset.municipalities.find(function (item) { return item.slug === slug; });
      if (selected) { select.value = selected.slug; render(); }
      form.hidden = false;
      form.addEventListener("submit", function (event) {
        event.preventDefault();
        selected = dataset.municipalities.find(function (item) { return item.slug === select.value; });
        if (!selected) return;
        try { window.localStorage.setItem(key, JSON.stringify({slug: selected.slug, name: selected.name})); } catch (_) {}
        render();
      });
      window.addEventListener("storage", function (event) {
        if (event.key !== key) return;
        selected = dataset.municipalities.find(function (item) { return item.slug === saved(); });
        if (selected) { select.value = selected.slug; render(); }
        else {
          select.value = "";
          document.getElementById("front-municipality-title").textContent = "Oma kunta";
          link.href = "/oma-kunta/";
          result.replaceChildren(node("p", "Valitse kuntasi, niin näet sään, varoitukset ja paikalliset uutiset."));
          quickCities();
        }
      });
    }).catch(function () { /* Keep the /oma-kunta/ fallback and its reserved space. */ });
  }
  function quickCities() {
    var cities = node("div", "");
    cities.className = "portal-municipality__cities";
    ["Helsinki", "Espoo", "Tampere", "Vantaa", "Oulu", "Kuopio"].forEach(function (name) {
      var city = node("a", name);
      city.href = "/oma-kunta/#" + name.toLowerCase();
      cities.appendChild(city);
    });
    result.appendChild(cities);
  }
  if (document.readyState === "complete") start();
  else window.addEventListener("load", start, {once: true});
})();
