/* Progressive first-party search. The HTML forms remain site-scoped Google
   searches when this script is unavailable. */
(function () {
  "use strict";

  if (!document.querySelectorAll || !window.URL || !window.URLSearchParams) return;

  var SEARCH_PATH = "/haku/";
  var INDEX_PATH = "/assets/search-index.json";
  var MAX_QUERY_LENGTH = 200;
  var MAX_TERMS = 12;
  var MAX_RESULTS = 20;
  var MAX_INDEX_ITEMS = 5000;
  var ARTICLE_PATH = /^\/uutiset\/[a-z0-9][a-z0-9-]*\/$/;
  var SERVICE_PATH = /^\/(?:oppaat\/[a-z0-9][a-z0-9-]*|syysloma-2026|junavahti)\/$/;
  var PUBLISHED = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/;

  function boundedQuery(value) {
    return String(value || "").slice(0, MAX_QUERY_LENGTH).trim();
  }

  function normalize(value) {
    var text = String(value || "").toLowerCase();
    if (text.normalize) text = text.normalize("NFD");
    return text.replace(/[\u0300-\u036f]/g, "").replace(/[^a-z0-9]+/g, " ").trim();
  }

  function queryTerms(query) {
    var seen = {};
    return normalize(query).split(/\s+/).filter(function (term) {
      if (!term || seen[term]) return false;
      seen[term] = true;
      return true;
    }).slice(0, MAX_TERMS);
  }

  function validEntry(item, servicePaths) {
    if (!item || typeof item !== "object" || Array.isArray(item)) return null;
    var keys = Object.keys(item).sort().join(",");
    var service = keys === "current,path,places,summary,title";
    if (!service && keys !== "path,published,summary,title") return null;
    if (typeof item.title !== "string" || !item.title.trim() || item.title.length > 500) return null;
    if (typeof item.summary !== "string" || item.summary.length > 2000) return null;
    if (typeof item.path !== "string" || item.path.length > 300) return null;
    var publishedTime = 0;
    if (service) {
      if (!SERVICE_PATH.test(item.path) || servicePaths.indexOf(item.path) === -1) return null;
      if (typeof item.current !== "boolean" || !Array.isArray(item.places) || item.places.length > 400) return null;
      if (!item.places.every(function (place) {
        return typeof place === "string" && place.length > 0 && place.length <= 80;
      })) return null;
    } else {
      if (!ARTICLE_PATH.test(item.path)) return null;
      if (typeof item.published !== "string" || !PUBLISHED.test(item.published)) return null;
      publishedTime = Date.parse(item.published);
      if (!Number.isFinite(publishedTime)) return null;
    }
    var url;
    try { url = new window.URL(item.path, window.location.origin); } catch (error) { return null; }
    if (url.origin !== window.location.origin || url.pathname !== item.path || url.search || url.hash) return null;
    return {
      title: item.title,
      summary: item.summary,
      path: item.path,
      service: service,
      current: service && item.current,
      places: service ? item.places.map(normalize) : [],
      published: item.published,
      publishedTime: publishedTime,
    };
  }

  function relevance(entry, phrase, terms) {
    var title = normalize(entry.title);
    var haystack = title + " " + normalize(entry.summary);
    var missing = terms.filter(function (term) { return haystack.indexOf(term) === -1; });
    // Match a whole municipality, never words from two different towns.
    if (missing.length && entry.places.indexOf(missing.join(" ")) === -1) return 0;
    if (!entry.service) return title === phrase ? 60 : 20;
    var rank = entry.current ? 40 : 1;
    if (title === phrase) return rank + 32;
    if (title.indexOf(phrase + " ") === 0) return rank + 16;
    if (entry.places.indexOf(phrase) !== -1) return rank + 8;
    return rank + (title.indexOf(phrase) !== -1 ? 4 : 0);
  }

  function enhanceForms() {
    Array.prototype.forEach.call(document.querySelectorAll("form[data-first-party-action]"), function (form) {
      if (form.getAttribute("data-first-party-action") !== SEARCH_PATH) return;
      form.addEventListener("submit", function (event) {
        var input = form.querySelector('input[name="q"]');
        if (!input) return;
        event.preventDefault();
        window.location.assign(SEARCH_PATH + "?q=" + encodeURIComponent(boundedQuery(input.value)));
      });
    });
  }

  function clearResults(list) {
    while (list.firstChild) list.removeChild(list.firstChild);
  }

  function emptyMessage(list, message, query) {
    var item = document.createElement("li");
    item.className = "search-dropdown__empty";
    var text = document.createElement("span");
    text.textContent = message;
    item.appendChild(text);
    if (query) {
      var strong = document.createElement("strong");
      strong.textContent = query;
      item.appendChild(document.createTextNode(" "));
      item.appendChild(strong);
    }
    list.appendChild(item);
  }

  var dateFormatter = new Intl.DateTimeFormat("fi-FI", {
    timeZone: "Europe/Helsinki",
    day: "numeric",
    month: "numeric",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });

  function resultNode(entry) {
    var item = document.createElement("li");
    var link = document.createElement("a");
    var body = document.createElement("span");
    var title = document.createElement("span");
    var meta = document.createElement("span");
    var summary = document.createElement("span");
    item.className = "search-result";
    link.className = "search-result-item";
    link.setAttribute("href", entry.path);
    body.className = "search-result-item__body";
    title.className = "search-result-item__title";
    title.textContent = entry.title;
    meta.className = "search-result-item__meta";
    if (entry.service) {
      meta.textContent = entry.path === "/junavahti/" ? "Tietopalvelu" : "Opas";
    } else {
      var time = document.createElement("time");
      time.setAttribute("datetime", entry.published);
      time.textContent = "Julkaistu " + dateFormatter.format(new Date(entry.publishedTime));
      meta.appendChild(time);
    }
    summary.className = "search-result-item__summary";
    summary.textContent = entry.summary;
    body.appendChild(title);
    body.appendChild(meta);
    body.appendChild(summary);
    link.appendChild(body);
    item.appendChild(link);
    return item;
  }

  function renderSearchPage() {
    var input = document.getElementById("search-input");
    var count = document.getElementById("search-count");
    var list = document.getElementById("search-results");
    if (!input || !count || !list) return;

    var query = boundedQuery(new window.URLSearchParams(window.location.search).get("q"));
    input.value = query;
    clearResults(list);
    var terms = queryTerms(query);
    if (!query || !terms.length) {
      count.textContent = "Kirjoita hakusana.";
      return;
    }
    count.textContent = "Haetaan tuloksia…";
    if (typeof window.fetch !== "function") {
      count.textContent = "Hakua ei voida käyttää tässä selaimessa.";
      return;
    }

    window.fetch(INDEX_PATH, { credentials: "same-origin" }).then(function (response) {
      if (!response.ok) throw new Error("search index unavailable");
      return response.json();
    }).then(function (data) {
      if (!Array.isArray(data)) throw new Error("invalid search index");
      var servicePaths = (list.getAttribute("data-service-paths") || "").split(/\s+/);
      var phrase = normalize(query);
      var matches = data.slice(0, MAX_INDEX_ITEMS).map(function (item) {
        return validEntry(item, servicePaths);
      }).filter(function (entry) {
        if (!entry) return false;
        entry.rank = relevance(entry, phrase, terms);
        return entry.rank > 0;
      }).sort(function (left, right) {
        if (right.rank !== left.rank) return right.rank - left.rank;
        if (left.service && right.service) return servicePaths.indexOf(left.path) - servicePaths.indexOf(right.path);
        if (right.publishedTime !== left.publishedTime) return right.publishedTime - left.publishedTime;
        return left.path < right.path ? -1 : (left.path > right.path ? 1 : 0);
      }).slice(0, MAX_RESULTS);

      clearResults(list);
      if (!matches.length) {
        count.textContent = "Ei tuloksia.";
        emptyMessage(list, "Hakusanalla ei löytynyt tuloksia:", query);
        var guideItem = document.createElement("li");
        guideItem.className = "search-dropdown__empty";
        var guideLink = document.createElement("a");
        guideLink.setAttribute("href", "/oppaat/");
        guideLink.textContent = "Katso myös arjen oppaat ja viranomaisohjeet.";
        guideItem.appendChild(guideLink);
        list.appendChild(guideItem);
        return;
      }
      count.textContent = matches.length === 1 ? "1 tulos." : matches.length + " tulosta.";
      matches.forEach(function (entry) { list.appendChild(resultNode(entry)); });
    }).catch(function () {
      clearResults(list);
      count.textContent = "Haku ei ole juuri nyt käytettävissä.";
      emptyMessage(list, "Yritä hetken kuluttua uudelleen.", "");
    });
  }

  enhanceForms();
  renderSearchPage();
})();
