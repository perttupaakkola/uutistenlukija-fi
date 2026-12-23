/* One same-origin forecast per page. The dated market panel also works offline. */
(function () {
  'use strict';
  var slot = document.getElementById('header-forecast');
  var value = document.getElementById('weather-value');
  var market = document.getElementById('market-time');
  var marketLabel = market && market.textContent;
  var forecast;
  var icon = document.getElementById('weather-icon');
  function drawIcon(symbol) {
    if (!icon) return;
    var code = typeof symbol === 'string' ? symbol : '';
    var type = code.replace(/_(day|night|polartwilight)$/, '');
    var sun = 'M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.4 1.4m11.2 11.2L19 19M5 19l1.4-1.4M17.6 6.4 19 5M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0';
    var moon = 'M20 14A8 8 0 1 1 10 4a6.5 6.5 0 0 0 10 10Z';
    var cloud = 'M6 16a4 4 0 0 1-.2-8 6 6 0 0 1 11.4 0A4 4 0 0 1 18 16H6Z';
    var path = '';
    if (/^(clearsky|fair)$/.test(type)) path = /_night$/.test(code) ? moon : sun;
    else if (/^(cloudy|partlycloudy)$/.test(type)) path = cloud + (/_night$/.test(code) ? 'M20 3a3 3 0 0 0 2 4' : '');
    else if (/^(light|heavy)?(rain|sleet|snow)(showers)?(andthunder)?$/.test(type) || /^(light|heavy)?(rain|sleet|snow)showersandthunder$/.test(type)) {
      path = cloud;
      if (/snow/.test(type)) path += 'M7 19h.01M12 21h.01M17 19h.01';
      else if (/sleet/.test(type)) path += 'M7 18l-1 3m6-2h.01m6-1-1 3';
      else path += 'M7 18l-1 3m6-3-1 3m6-3-1 3';
      if (/thunder/.test(type)) path += 'M13 10l-3 5h4l-3 5';
    } else if (type === 'fog') path = 'M3 8h18M5 12h14M3 16h18';
    icon.replaceChildren();
    icon.hidden = !path;
    if (path) {
      var shape = document.createElementNS('http://www.w3.org/2000/svg', 'path');
      shape.setAttribute('d', path);
      icon.appendChild(shape);
    }
  }

  function stamp(text) {
    if (typeof text !== 'string' || !/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)$/.test(text)) return NaN;
    return Date.parse(text);
  }

  function update() {
    var now = Date.now();
    if (market) {
      document.querySelectorAll('[data-rate-until]').forEach(function (row) {
        row.hidden = !(stamp(row.dataset.rateFrom) <= now && now < stamp(row.dataset.rateUntil));
        market.textContent = row.hidden ? 'Valuuttakurssit eivät ole nyt saatavilla.' : marketLabel;
      });
      document.querySelectorAll('[data-cpi-until]').forEach(function (row) {
        row.hidden = !(stamp(row.dataset.cpiFrom) <= now && now <= stamp(row.dataset.cpiUntil));
      });
    }
    if (!forecast) return;
    var age = now - stamp(forecast.updated_at);
    var nearest = null, distance = Infinity;
    if (age >= 0 && age <= 18 * 3600000 && Array.isArray(forecast.hours) && forecast.hours.length <= 60) {
      for (var hour of forecast.hours) {
        var delta = Math.abs(stamp(hour && hour.time) - now);
        if (!Number.isFinite(delta) || !Number.isFinite(hour.temperature) ||
            hour.temperature < -70 || hour.temperature > 60) {
          nearest = null;
          break;
        }
        if (delta < distance) {
          distance = delta;
          nearest = hour;
        }
      }
    }
    var show = nearest && distance <= 5400000;
    value.textContent = show ? Math.round(nearest.temperature) + ' °C' : '';
    drawIcon(show ? nearest.symbol_code : null);
    slot.classList.toggle('portal-weather', Boolean(show));
    slot.hidden = !show;
    var tanaanBox = document.getElementById('tanaan-weather');
    var tanaanVal = document.getElementById('tanaan-weather-value');
    var tanaanEmpty = document.getElementById('tanaan-weather-empty');
    if (tanaanBox && tanaanVal) {
      tanaanVal.textContent = show ? Math.round(nearest.temperature) + ' °C' : '';
      tanaanBox.hidden = !show;
      if (tanaanEmpty) tanaanEmpty.hidden = Boolean(show);
    }
  }

  if (market) update();
  if (market || slot) {
    setInterval(update, 60000);
    window.addEventListener('pageshow', update);
  }
  if (!slot || !value || !window.fetch) return;
  var url = slot.dataset.url;
  if (url !== '/mvp-assets/header-data.json' && url !== '/assets/header-data.json') return;
  window.fetch(url, {mode: 'same-origin', credentials: 'omit', cache: 'no-cache', redirect: 'error', referrerPolicy: 'no-referrer'})
    .then(function (response) { return response.ok ? response.json() : null; })
    .then(function (data) {
      forecast = data && data.helsinki;
      update();
    })
    .catch(function () { /* Missing or malformed data leaves the slot hidden. */ });
})();
