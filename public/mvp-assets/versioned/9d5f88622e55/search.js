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
  var SERVICE_PATH = /^\/(?:oppaat\/[a-z0-9][a-z0-9-]*|syysloma-2026|junavahti|tanaan|oma-kunta)\/(?:#[a-z0-9-]+)?$/;
  var PUBLISHED = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/;

  function boundedQuery(value) {
    return String(value || "").slice(0, MAX_QUERY_LENGTH).trim();
  }

  function normalize(value) {
    var text = String(value || "").toLowerCase();
    if (text.normalize) text = text.normalize("NFC");
    return text.replace(/[^a-zåäö0-9]+/g, " ").trim();
  }

  // Small Finnish word families keep gradation and common inflections together.
  // Accents remain significant; matching never searches inside arbitrary words.
  function stem(word) {
    var families = [[/^joulupake(?:tti|ti|te)/, "joulupaket"], [/^palovaroit/, "palovaroit"], [/^verokort(?:ti|in|it|te|tia|tien)/, "verokort"],
      [/^ilotulit(?:us|uks)/, "ilotulit"], [/^eläk(?:e|ke)/, "eläk"],
      [/^helsin(?:ki|gi)/, "helsin"], [/^tur(?:ku|un|us|ul)/, "turku"],
      [/^tampere(?:en|el|es|e)?/, "tampere"], [/^jun(?:a|ien)/, "juna"],
      [/^myöhä(?:ssä|sty|ste|inen)/, "myöhä"], [/^kunnallisvero/, "kunnallisvero"]];
    for (var i = 0; i < families.length; i++) {
      if (families[i][0].test(word)) return families[i][1];
    }
    if (word.length <= 3) return word;
    var base = word.replace(/(?:issaan|istaan|ssaan|staan|ssa|ssä|sta|stä|lla|llä|lta|ltä|lle|ksi|ineen|jen|ien|ten|n|t)$/, "");
    return base.length >= 3 ? base : word;
  }

  function words(value) { return normalize(value).split(/\s+/).filter(Boolean); }
  function queryTerms(query) {
    return words(query).map(stem).filter(function (word, i, all) {
      return all.indexOf(word) === i;
    }).slice(0, MAX_TERMS);
  }
  var compoundStarts = /^(?:sähkö|koulu|talvi|kesä|syys|hiihto|joulu|uudenvuoden|kunnan|kunnallis|valtion|tulo|työ|kansan|taku(u)?|rauta|lähi|kauko|palkan|maksu)/;
  function contains(tokens, term) {
    return tokens.some(function (word) {
      if (stem(word).indexOf(term) === 0) return true;
      // Only remove a known compound prefix, never an arbitrary substring.
      var part = word.replace(compoundStarts, "");
      return part !== word && stem(part).indexOf(term) === 0;
    });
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
    if (url.origin !== window.location.origin || (url.pathname + url.hash) !== item.path || url.search || (!service && url.hash)) return null;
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
    var title = words(entry.title);
    var body = title.concat(words(entry.summary));
    var places = entry.places.map(function (place) { return words(place).map(stem).join(" "); });
    var missing = terms.filter(function (term) { return !contains(body, term); });
    if (missing.length && places.indexOf(missing.join(" ")) === -1) return 0;
    var titleTerms = terms.filter(function (term) { return contains(title, term); }).length;
    if (entry.path.indexOf("/oma-kunta/#") === 0) {
      return places.indexOf(terms.join(" ")) !== -1 ? 1000 : 0;
    }
    if (entry.service && titleTerms === terms.length) {
      return 500 + (stem(title[0] || "") === terms[0] ? 100 : 0) + (normalize(entry.title) === phrase ? 20 : 0) + (entry.current ? 30 : 0);
    }
    if (entry.service && titleTerms) return 300 + titleTerms;
    if (!entry.service) return 50 + titleTerms * 100;
    return 40;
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
      meta.textContent = entry.path === "/junavahti/" ? "Tietopalvelu" :
        (entry.path.indexOf("/oma-kunta/") === 0 || entry.path === "/tanaan/" ? "Palvelu" : "Opas");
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
    var moreButton = document.getElementById("search-more");
    if (moreButton) moreButton.hidden = true;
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
      });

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
      var shown = 0;
      var more = document.getElementById("search-more");
      function showMore() {
        matches.slice(shown, shown + MAX_RESULTS).forEach(function (entry) { list.appendChild(resultNode(entry)); });
        shown += MAX_RESULTS;
        if (more) more.hidden = shown >= matches.length;
      }
      if (more) more.onclick = showMore;
      showMore();
    }).catch(function () {
      clearResults(list);
      count.textContent = "Haku ei ole juuri nyt käytettävissä.";
      emptyMessage(list, "Yritä hetken kuluttua uudelleen.", "");
    });
  }

  var missingLatest = document.getElementById("missing-latest");
  if (missingLatest && typeof window.fetch === "function") {
    window.fetch("/mvp-assets/latest-stories.json", { credentials: "omit", cache: "no-cache", redirect: "error" }).then(function (response) {
      if (!response.ok) throw new Error("offline");
      return response.json();
    }).then(function (rows) {
      if (!Array.isArray(rows) || rows.length > 10) return;
      rows.slice(0, 5).forEach(function (row) {
        var date = new Date(row.date);
        if (!Number.isFinite(date.getTime())) return;
        var entry = validEntry({path: row.url, title: row.title, summary: "", published: date.toISOString().replace(/\.\d{3}Z$/, "Z")}, []);
        if (!entry) return;
        var item = resultNode(entry);
        var thumbnail = row.thumbnail;
        function safeImage(url) {
          return typeof url === "string" && (/^\/mvp-assets\/(?:[a-f0-9]{64}\.jpg|responsive\/[a-f0-9]{64}-(160|320)-[a-f0-9]{64}\.jpg)$/.test(url) ||
            /^https:\/\/images\.unsplash\.com\/photo-[a-zA-Z0-9-]+\?[^\s"<>]*$/.test(url));
        }
        if (thumbnail && safeImage(thumbnail.src) && typeof thumbnail.alt === "string" && thumbnail.alt.length <= 2000 &&
            Number.isInteger(thumbnail.width) && thumbnail.width > 0 && thumbnail.width <= 4096 &&
            Number.isInteger(thumbnail.height) && thumbnail.height > 0 && thumbnail.height <= 4096 &&
            Array.isArray(thumbnail.candidates) && thumbnail.candidates.length <= 3 && thumbnail.candidates.every(function (part) {
              var pieces = part.split(" ");
              return pieces.length === 2 && safeImage(pieces[0]) && /^(?:160|320|[1-4][0-9]{2,3})w$/.test(pieces[1]);
            })) {
          var image = document.createElement("img");
          image.src = thumbnail.src; image.alt = thumbnail.alt;
          image.width = thumbnail.width; image.height = thumbnail.height;
          image.loading = "lazy"; image.decoding = "async"; image.referrerPolicy = "no-referrer";
          image.className = "missing-story-thumb" + (thumbnail.chart ? " missing-story-thumb--chart" : "");
          if (thumbnail.candidates.length) {
            image.srcset = thumbnail.candidates.join(", "); image.sizes = "(max-width: 600px) 88px, 112px";
          }
          image.addEventListener("error", function () {
            if (image.hasAttribute("srcset")) { image.removeAttribute("srcset"); image.removeAttribute("sizes"); }
            else image.hidden = true;
          });
          item.querySelector("a").appendChild(image);
        }
        missingLatest.appendChild(item);
      });
    }).catch(function () { /* The HTML latest-news link remains usable. */ });
  }
  enhanceForms();
  renderSearchPage();
  if (window.addEventListener) window.addEventListener("pageshow", function () {
    // Keep the restored result batches and scroll position; only the browser's
    // remembered form field can disagree with this document's original URL.
    var input = document.getElementById("search-input");
    if (input) input.value = boundedQuery(new window.URLSearchParams(window.location.search).get("q"));
  });
})();
