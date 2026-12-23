/* Print every disclosed table. Shop hours print for the chosen town only: the whole list is over 200 pages.
   Restore the reader's screen state when the print dialog closes. */
(function () {
  'use strict';
  var guide = document.querySelector('.guide-page');
  if (!guide) return;
  var closed = null;
  function preparePrint() {
    if (closed) return;
    closed = Array.from(guide.querySelectorAll('details:not([open])'));
    closed.forEach(function (details) { details.open = true; });
    var id;
    try { id = decodeURIComponent(window.location.hash.slice(1)); } catch (_) { id = ''; }
    var target = document.getElementById(id);
    var towns = guide.querySelectorAll('.guide-shop-hours>section');
    var selected = target && target.closest('.guide-shop-hours>section');
    guide.classList.toggle('guide-print-selected', !!selected);
    if (towns.length && !selected) {
      var note = document.createElement('p');
      note.className = 'guide-print-note';
      note.textContent = 'Valitse sivulla paikkakunta ennen tulostamista, niin sen kauppojen aukioloajat tulostuvat.';
      towns[0].parentNode.insertBefore(note, towns[0]);
    }
    towns.forEach(function (town) {
      town.classList.toggle('guide-print-omit', town !== selected);
      town.classList.toggle('guide-print-town', town === selected);
    });
  }
  function restorePrint() {
    if (!closed) return;
    closed.forEach(function (details) { details.open = false; });
    closed = null;
    guide.classList.remove('guide-print-selected');
    guide.querySelectorAll('.guide-print-note').forEach(function (note) { note.remove(); });
    guide.querySelectorAll('.guide-print-omit,.guide-print-town').forEach(function (town) {
      town.classList.remove('guide-print-omit', 'guide-print-town');
    });
  }
  window.addEventListener('beforeprint', preparePrint);
  window.addEventListener('afterprint', restorePrint);
  var print = window.matchMedia('print');
  print.addEventListener('change', function (event) {
    if (event.matches) preparePrint(); else restorePrint();
  });
  if (print.matches) preparePrint();
})();
