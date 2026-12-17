/* One same-origin forecast per page. The dated market panel also works offline. */
(function () {
  'use strict';
  var slot = document.getElementById('header-forecast');
  var value = document.getElementById('weather-value');
  var market = document.getElementById('market-time');
  var marketLabel = market && market.textContent;
  var forecast;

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
