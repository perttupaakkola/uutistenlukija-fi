"use strict";
const fs = require('fs');
const assert = require('assert');
const {run, descendants} = require('./test_reader_search.cjs');
(async function () {
  const root = process.argv[2];
  const rows = JSON.parse(fs.readFileSync(root + '/assets/search-index.json', 'utf8'));
  const html = fs.readFileSync(root + '/haku/index.html', 'utf8');
  const paths = html.match(/data-service-paths="([^"]+)"/)[1];
  const cases = fs.readFileSync('tests/fixtures/search_queries.tsv', 'utf8').trim().split('\n').slice(1);
  let failures = [];
  for (const line of cases) {
    const [query, expected] = line.split('\t');
    const result = await run('?q=' + encodeURIComponent(query), rows, {servicePaths: paths});
    const actual = descendants(result.list, 'a')[0]?.getAttribute('href');
    if (actual !== expected) failures.push({query, expected, actual});
  }
  assert.deepStrictEqual(failures, []);
  // Article fixture includes real municipal news and unrelated compound words.
  for (const query of ['kela', 'sää', 'Oulun']) {
    const result = await run('?q=' + encodeURIComponent(query), rows, {servicePaths: paths});
    const text = JSON.stringify(result.list);
    if (query === 'kela') assert(!text.includes('Mäkelänkadun'));
    if (query === 'sää') assert(!text.includes('palkansaajan'));
    if (query === 'Oulun') {
      const matching = descendants(result.list, 'a').slice(1).map(a => a.getAttribute('href'));
      for (const path of matching) {
        const row = rows.find(row => row.path === path);
        if (row.published) assert(/\boulu/i.test(row.title + ' ' + row.summary), path);
      }
    }
  }
  const accents = await run('?q=saa', [{title:'Sää', summary:'Sää', published:'2026-12-22T00:00:00Z', path:'/uutiset/saa/'}]);
  assert.strictEqual(accents.count.textContent, 'Ei tuloksia.');
  process.stdout.write('PASS: ' + cases.length + ' real-index query expectations and unrelated-word exclusions\n');
})().catch(error => { console.error(error); process.exitCode = 1; });
