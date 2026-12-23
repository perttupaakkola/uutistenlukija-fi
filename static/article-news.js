/* One shared first-party feed; article HTML never embeds moving headlines. */
(() => {
  'use strict';
  const root = document.documentElement;
  if (!window.fetch || !window.URL) return;
  root.classList.add('article-news-js');
  function fallback() { root.classList.remove('article-news-js'); }
  function load() {
    const section = document.querySelector('[data-latest-url]');
    if (!section) { fallback(); return; }
    const url = section.getAttribute('data-latest-url');
    if (!/^\/(?:mvp-assets|assets)\/latest-stories\.json$/.test(url)) { fallback(); return; }
    const excluded = new Set([location.pathname]);
    document.querySelectorAll('.related-story a[href]').forEach(a => excluded.add(a.pathname));
    const list = section.querySelector('.article-latest__list');
    let timedOut = false;
    const timer = setTimeout(() => { timedOut = true; fallback(); }, 6000);
    fetch(url, {credentials: 'omit', cache: 'no-cache', redirect: 'error'})
      .then(response => {
        if (!response.ok) throw new Error('feed');
        return response.json();
      })
      .then(rows => {
        if (timedOut || !Array.isArray(rows) || rows.length > 10) throw new Error('feed');
        const fragment = document.createDocumentFragment();
        const titles = new Set();
        let count = 0;
        rows.forEach(row => {
          if (!row || typeof row.url !== 'string' || !/^\/uutiset\/[a-z0-9-]+\/$/.test(row.url) ||
              typeof row.title !== 'string' || !row.title.trim() || row.title.length > 500 ||
              typeof row.category !== 'string' || typeof row.date !== 'string' ||
              !Number.isFinite(Date.parse(row.date)) || excluded.has(row.url) ||
              titles.has(row.title.trim().toLocaleLowerCase('fi')) || count >= 5) return;
          excluded.add(row.url);
          titles.add(row.title.trim().toLocaleLowerCase('fi'));
          const item = document.createElement('li');
          const link = document.createElement('a');
          link.href = row.url;
          link.title = row.title;
          const title = document.createElement('span');
          title.className = 'article-latest__title';
          title.textContent = row.title;
          const meta = document.createElement('span');
          meta.className = 'article-latest__meta';
          const time = document.createElement('time');
          time.dateTime = row.date;
          time.textContent = new Intl.DateTimeFormat('fi-FI', {
            timeZone: 'Europe/Helsinki', day: 'numeric', month: 'numeric', year: 'numeric'
          }).format(new Date(row.date));
          meta.appendChild(time);
          meta.appendChild(document.createTextNode(' · ' + row.category));
          link.appendChild(title);
          link.appendChild(meta);
          item.appendChild(link);
          fragment.appendChild(item);
          count++;
        });
        if (!count) throw new Error('empty');
        list.appendChild(fragment);
        list.hidden = false;
        section.querySelector('.article-latest__fallback').hidden = true;
      })
      .catch(fallback)
      .finally(() => { clearTimeout(timer); });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', load, {once: true});
  else load();
})();
