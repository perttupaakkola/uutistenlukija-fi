/* Long Finnish words in headlines, headings and tables get their syllable hyphens here, in the reader's browser.
   The served HTML keeps every word whole: ChatGPT's search stores a soft hyphen as a letter, so a heading
   "Ter-veys-kes-kus-mak-su" was never found with the word itself (29 Dec 2026).
   Same rules as _finnish_syllable_breaks in news_mvp/site.py; tests/test_guide_clean_words.py compares them. */
(function () {
  'use strict';
  var VOWELS = 'aeiouyåäö';
  var DIPHTHONGS = ' ai ei oi ui yi äi öi au eu iu ou ey äy öy ie uo yö ';
  var LOANS = /(?:prosent|prosess|projekt|president|professor|strateg|struktuur|kriis|kriter|kredit|klinik|trakt|traum|plan|grafi)/g;
  function vowel(letter) { return VOWELS.indexOf(letter) >= 0; }
  function hyphenate(word) {
    var low = word.toLowerCase(), breaks = {}, i = 1, end, match;
    if (low.length !== word.length) return word;
    while (i < word.length) {
      if (vowel(low[i - 1]) && vowel(low[i])) {
        if (low[i - 1] !== low[i] && DIPHTHONGS.indexOf(' ' + low[i - 1] + low[i] + ' ') < 0) breaks[i] = true;
        i += 1;
      } else if (vowel(low[i - 1])) {
        end = i;
        while (end < word.length && !vowel(low[end])) end += 1;
        if (end < word.length) breaks[end - 1] = true;
        i = Math.max(i + 1, end);
      } else i += 1;
    }
    LOANS.lastIndex = 0;
    while ((match = LOANS.exec(low))) {
      if (match.index < 2) continue;
      for (end = match.index; !vowel(low[end]); end += 1) delete breaks[end];
      delete breaks[end];
      breaks[match.index] = true;
    }
    return word.split('').map(function (letter, at) { return (breaks[at] ? '\u00ad' : '') + letter; }).join('');
  }
  if (typeof document === 'undefined') { module.exports = hyphenate; return; }
  var walker = document.createTreeWalker(document.querySelector('main') || document.body, NodeFilter.SHOW_TEXT);
  var node, text;
  while ((node = walker.nextNode())) {
    if (!/[A-Za-zÅÄÖåäö]{16}/.test(node.data) || !node.parentNode.closest('h1,h2,h3,th,td')) continue;
    text = node.data.replace(/[A-Za-zÀ-ÖØ-öø-žÅÄÖåäö\u00ad]{16,}/g, function (word) {
      return word.indexOf('\u00ad') < 0 ? hyphenate(word) : word;
    });
    if (text !== node.data) node.data = text;
  }
})();
