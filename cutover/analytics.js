/* Template for reviewed PUBLIC pages only; never linked by private previews. */
(() => {
  'use strict';
  const id = 'G-35XERS8V6J', key = 'cookie_consent_v2';
  window['ga-disable-' + id] = true;
  let loaded = false;
  function hasConsent() {
    let prefs = null;
    try { prefs = JSON.parse(localStorage.getItem(key)); } catch (_) {}
    // The www address serves the same pages, and ChatGPT lists it first for many questions (30 Dec 2026:
    // no visit there had ever been counted).
    return /^https:\/\/(?:www\.)?uutistenlukija\.fi$/.test(location.origin) &&
      prefs !== null && prefs.v === 2 && prefs.analytics === true;
  }
  // Only low-cardinality categories. Never send text, town, search or target URL.
  function product(path) {
    if (path === '/') return 'home';
    if (path === '/junavahti/') return 'trains';
    if (path === '/oppaat/') return 'guide_index';
    if (path.startsWith('/oppaat/')) return 'guide';
    if (path.startsWith('/uutiset/')) return 'story';
    return 'other';
  }
  function record(event) {
    if (!event.isTrusted || window['ga-disable-' + id] || !hasConsent()) return;
    const target = event.target;
    if (!target || !target.closest) return;
    // Clicks describe reader intent. A subsequent page load is measured by GA4.
    let name, surface;
    if (event.type === 'change') {
      if (!target.matches('select[data-town-select]') || !target.value) return;
      name = 'town_select';
      surface = 'selector';
    } else {
      const link = target.closest('a[href], button[data-rss-copy-url], #guide-picker #guide-go');
      if (!link) return;
      const href = link.getAttribute('href') || '';
      if (link.id === 'guide-go') {
        // The seasonal picker requires confirmation. Count only the jump.
        name = 'town_select';
        surface = 'selector';
      } else if (link.matches('[data-rss-copy-url]') || href === '/rss.xml') {
        name = 'follow_action';
        surface = 'rss';
      } else if (link.closest('.calendar-subscribe')) {
        name = 'follow_action';
        surface = 'calendar';
      } else if (href.startsWith('#') && link.closest('.guide-town-jump, .guide-summary-table')) {
        name = 'town_select';
        surface = 'anchor';
      } else if (/^\/(?:oppaat|junavahti|uutiset)\//.test(href) &&
                 link.pathname !== location.pathname && link.origin === location.origin &&
                 link.closest('.related, .article-context__block, .portal-guides-rail, main nav, main .article-body')) {
        name = 'related_click';
        surface = product(link.pathname);
      } else return;
    }
    window.gtag('event', name, {product: product(location.pathname), surface});
  }
  function apply() {
    const allowed = hasConsent();
    window['ga-disable-' + id] = !allowed;
    if (!allowed || loaded) return;
    loaded = true;
    window.dataLayer = window.dataLayer || [];
    window.gtag = function () { window.dataLayer.push(arguments); };
    window.gtag('js', new Date());
    window.gtag('config', id, {anonymize_ip: true});
    document.addEventListener('click', record);
    document.addEventListener('change', record);
    const s = document.createElement('script');
    s.async = true;
    s.src = 'https://www.googletagmanager.com/gtag/js?id=' + id;
    document.head.appendChild(s);
  }
  window.newsAnalyticsConsent = function (allowed) {
    // Preserve the existing preference schema. Advertising remains off.
    try { localStorage.setItem(key, JSON.stringify({v:2, necessary:true, analytics:allowed===true, advertising:false})); }
    catch (_) { window['ga-disable-' + id] = true; return; }
    if (!allowed) { window['ga-disable-' + id] = true; location.reload(); return; }
    apply();
  };
  apply();
})();
