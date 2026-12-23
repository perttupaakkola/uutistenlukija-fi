"""AI citation surfaces (/llms.txt, /llms-full.txt, guide Markdown, FAQPage JSON-LD) and IndexNow coverage."""
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

from cutover.check_release import check
from news_mvp import indexing, llms_exports, publish, services, site, utility_guides as guides
from news_mvp.editorial import digest
from news_mvp.store import database
from tests.test_no_disclaimers import BANNED as BANNED_DISCLAIMERS
import test_release_v2 as release_v2

DEC_18 = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)
HTML_TAG_RE = re.compile(
    r'</?(?:p|div|span|a|table|tr|td|th|thead|tbody|ul|ol|li|h[1-6]|section|nav|script|style|select|option|button|strong|em|br|time|dl|dt|dd)\b[^>]*>',
    re.I,
)


class EmptyStore:
    def articles(self):
        return []

    def mark_rendered(self, ids):
        pass


class FixedClock(datetime):
    @classmethod
    def now(cls, tz=None):
        return DEC_18.astimezone(tz) if tz else DEC_18.replace(tzinfo=None)


class AICitationExportsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.guides_list = guides.guides(DEC_18)
        cls.guides_by_path = {g['path']: g for g in cls.guides_list}
        cls.events = {g['path']: guides.guide_events(g) for g in cls.guides_list}
        for g in cls.guides_list:
            llms_exports.remember_legacy_events(g, cls.events[g['path']])
        cls.catalogue = services.catalogue(DEC_18, cls.guides_list, cls.events)
        cls.llms = llms_exports.llms_txt(
            DEC_18,
            technology_populated=False,
            services_catalogue=cls.catalogue,
            guides_list=cls.guides_list,
        )
        cls.llms_full = llms_exports.llms_full_txt(
            DEC_18,
            guides_list=cls.guides_list,
            services_catalogue=cls.catalogue,
        )
        cls.tmpdir = tempfile.TemporaryDirectory(prefix='ai-citation-render-')
        cls.addClassCleanup(cls.tmpdir.cleanup)
        cls.rendered_dir = Path(cls.tmpdir.name)
        with patch.object(site, 'ClockDateTime', FixedClock):
            site.render_site(EmptyStore(), cls.rendered_dir, public=True)

    def test_llms_txt_prioritizes_active_guides_and_includes_markdown_and_csv(self):
        text = self.llms
        self.assertIn('## Ajankohtaiset oppaat nyt', text)
        self.assertIn('## Palvelut ja syötteet', text)
        self.assertIn('## Muut oppaat', text)
        self.assertIn('## Osastot', text)

        active_idx = text.index('## Ajankohtaiset oppaat nyt')
        services_idx = text.index('## Palvelut ja syötteet')
        other_idx = text.index('## Muut oppaat')
        sections_idx = text.index('## Osastot')
        self.assertLess(active_idx, services_idx)
        self.assertLess(services_idx, other_idx)
        self.assertLess(other_idx, sections_idx)

        active_block = text[active_idx:services_idx]
        other_block = text[other_idx:sections_idx]

        for active_path in (
            '/oppaat/joulumarkkinat-2026/',
            '/oppaat/joulu-2026/',
            '/oppaat/uudenvuoden-ilotulitukset-2026/',
            '/oppaat/kunnallisvero-2027/',
            '/oppaat/verokortti-2027/',
            '/oppaat/kelan-maksupaivat-2026-2027/',
            '/oppaat/pyhapaivat-2027/',
            '/oppaat/elakkeet-2027/',
        ):
            self.assertIn(f'https://uutistenlukija.fi{active_path}', active_block)
            self.assertIn(f'[Markdown](https://uutistenlukija.fi{active_path}index.md)', active_block)

        # CSV download links appear on CSV-bearing guides
        self.assertIn('[CSV](https://uutistenlukija.fi/oppaat/kunnallisvero-2027/kunnallisvero-2027.csv)', active_block)
        self.assertIn('[CSV](https://uutistenlukija.fi/oppaat/verokortti-2027/verokortti-2027.csv)', active_block)
        self.assertIn('[CSV](https://uutistenlukija.fi/oppaat/koulujen-loma-ajat-2026-2027/hiihtoloma-2027.csv)', text)

        # Expired autumn guides live under Muut oppaat, behind current Dec guides
        for expired_path in (
            '/oppaat/halloween-tapahtumat-2026/',
            '/oppaat/isanpaiva-2026/',
            '/oppaat/kellojen-siirto-2026/',
        ):
            self.assertNotIn(expired_path, active_block)
            self.assertIn(f'https://uutistenlukija.fi{expired_path}', other_block)

        # Every single guide in GUIDE_PATHS stays discoverable exactly once
        for path in guides.GUIDE_PATHS:
            self.assertEqual(text.count(f'](https://uutistenlukija.fi{path})'), 1, path)
            self.assertIn(f'[Markdown](https://uutistenlukija.fi{path}index.md)', text)

        # Services & feeds section links
        for expected_url in (
            'https://uutistenlukija.fi/tanaan/',
            'https://uutistenlukija.fi/oma-kunta/',
            'https://uutistenlukija.fi/junavahti/',
            'https://uutistenlukija.fi/llms-full.txt',
            'https://uutistenlukija.fi/rss.xml',
            'https://uutistenlukija.fi/kalenteri/suomen-pyhapaivat.ics',
            'https://uutistenlukija.fi/kalenteri/kelan-maksupaivat-2027.ics',
        ):
            self.assertIn(expected_url, text)

        # Optional /seuraa/ and /categories/teknologia/ gating
        self.assertNotIn('/seuraa/', text)
        self.assertNotIn('/categories/teknologia/', text)
        with_extras = llms_exports.llms_txt(
            DEC_18,
            technology_populated=True,
            services_catalogue=self.catalogue,
            guides_list=self.guides_list,
            include_seuraa=True,
        )
        self.assertIn('https://uutistenlukija.fi/seuraa/', with_extras)
        self.assertIn('https://uutistenlukija.fi/categories/teknologia/', with_extras)

    def test_llms_full_txt_contains_current_and_upcoming_answers_sources_and_no_html(self):
        full = self.llms_full
        size = len(full.encode('utf-8'))
        self.assertGreaterEqual(size, 20_000)
        self.assertLessEqual(size, 60_000)
        self.assertIsNone(HTML_TAG_RE.search(full))

        for required in (
            'https://uutistenlukija.fi/',
            'https://uutistenlukija.fi/llms.txt',
            'https://uutistenlukija.fi/tanaan/',
            'https://uutistenlukija.fi/oma-kunta/',
            'https://uutistenlukija.fi/lahteet/',
            'https://uutistenlukija.fi/korjaukset/',
        ):
            self.assertIn(required, full)

        # Current guides + upcoming Jan 2027 guides within 30 days (Hiihtoloma 2027, Eduskuntavaalit 2027)
        for path in (
            '/oppaat/joulu-2026/',
            '/oppaat/uudenvuoden-ilotulitukset-2026/',
            '/oppaat/kunnallisvero-2027/',
            '/oppaat/verokortti-2027/',
            '/oppaat/kelan-maksupaivat-2026-2027/',
            '/oppaat/pyhapaivat-2027/',
            '/oppaat/elakkeet-2027/',
            '/oppaat/koulujen-loma-ajat-2026-2027/',
            '/oppaat/eduskuntavaalit-2027/',
        ):
            g = self.guides_by_path[path]
            self.assertIn(f'https://uutistenlukija.fi{path}', full)
            self.assertIn(f'https://uutistenlukija.fi{path}index.md', full)
            self.assertIn(g['source'], full)
            self.assertIn(g['updated'], full)
            self.assertIn(' '.join(g['answer'].split()), full)

        # Optional tanaan_summary is included cleanly without HTML tags
        with_summary = llms_exports.llms_full_txt(
            DEC_18,
            guides_list=self.guides_list,
            services_catalogue=self.catalogue,
            tanaan_summary='<p>Päivän pääuutinen: <strong>Verokortti 2027</strong> voimaan.</p>',
        )
        self.assertIn('Päivän pääuutinen: Verokortti 2027 voimaan.', with_summary)
        self.assertIsNone(HTML_TAG_RE.search(with_summary))

        for banned in BANNED_DISCLAIMERS:
            self.assertNotIn(banned, full)

    def test_guide_markdown_mirrors_rendered_linked_and_clean(self):
        # Every guide in GUIDE_PATHS gets an index.md file and <link rel="alternate" type="text/markdown">
        self.assertTrue((self.rendered_dir / 'llms-full.txt').is_file())
        for path in guides.GUIDE_PATHS:
            with self.subTest(path=path):
                md_file = self.rendered_dir / path.strip('/') / 'index.md'
                html_file = self.rendered_dir / path.strip('/') / 'index.html'
                self.assertTrue(md_file.is_file(), f'Missing {md_file}')
                html_text = html_file.read_text(encoding='utf-8')
                self.assertIn(
                    f'<link rel="alternate" type="text/markdown" href="https://uutistenlukija.fi{path}index.md">',
                    html_text,
                )
                md = md_file.read_text(encoding='utf-8')
                g = self.guides_by_path[path]
                self.assertTrue(md.startswith('# ' + ' '.join(g['title'].split())))
                self.assertIn(f'https://uutistenlukija.fi{path}', md)
                self.assertIn(f'Päivitetty: {g["updated"]}', md)
                self.assertIn(g['source'], md)
                self.assertIn(' '.join(g['answer'].split()), md)
                self.assertIsNone(HTML_TAG_RE.search(md))
                self.assertNotIn('<script', md.lower())
                self.assertNotIn('wa.me', md)
                for banned in BANNED_DISCLAIMERS:
                    self.assertNotIn(banned, md)

        # Spot-check Markdown pipe tables and download links on tabular guides
        verokortti_md = (self.rendered_dir / 'oppaat/verokortti-2027/index.md').read_text(encoding='utf-8')
        self.assertIn('| --- |', verokortti_md)
        self.assertIn('https://uutistenlukija.fi/oppaat/verokortti-2027/verokortti-2027.csv', verokortti_md)

        kunta_md = (self.rendered_dir / 'oppaat/kunnallisvero-2027/index.md').read_text(encoding='utf-8')
        self.assertIn('| Kunta | 2027 (%) | Muutos (pp) | 2026 (%) |', kunta_md)
        self.assertIn('https://uutistenlukija.fi/oppaat/kunnallisvero-2027/kunnallisvero-2027.csv', kunta_md)

        nye_md = (self.rendered_dir / 'oppaat/uudenvuoden-ilotulitukset-2026/index.md').read_text(encoding='utf-8')
        self.assertIn('| Kunta | Aika ja ohjelma | Paikka |', nye_md)
        self.assertIn('https://uutistenlukija.fi/oppaat/uudenvuoden-ilotulitukset-2026/muutokset.xml', nye_md)

        kela_md = (self.rendered_dir / 'oppaat/kelan-maksupaivat-2026-2027/index.md').read_text(encoding='utf-8')
        self.assertIn('https://uutistenlukija.fi/kalenteri/kelan-maksupaivat-2027.ics', kela_md)

        hiihto_md = (self.rendered_dir / 'oppaat/koulujen-loma-ajat-2026-2027/index.md').read_text(encoding='utf-8')
        self.assertIn('| Lomaviikko | Ajankohta | Kunnat | Asukkaat ja osuus |', hiihto_md)
        self.assertIn('https://uutistenlukija.fi/oppaat/koulujen-loma-ajat-2026-2027/hiihtoloma-2027.csv', hiihto_md)

        # /syysloma-2026/ is outside GUIDE_PATHS and must not emit a broken markdown alternate link
        holiday_html = (self.rendered_dir / 'syysloma-2026/index.html').read_text(encoding='utf-8')
        self.assertNotIn('type="text/markdown"', holiday_html)

        # Private preview omits markdown mirrors and alternate link
        with tempfile.TemporaryDirectory() as priv_dir:
            priv_root = Path(priv_dir)
            with patch.object(site, 'ClockDateTime', FixedClock):
                site.render_site(EmptyStore(), priv_root, public=False)
            self.assertFalse((priv_root / 'llms-full.txt').exists())
            self.assertFalse((priv_root / 'oppaat/verokortti-2027/index.md').exists())
            priv_html = (priv_root / 'oppaat/verokortti-2027/index.html').read_text(encoding='utf-8')
            self.assertNotIn('type="text/markdown"', priv_html)
            self.assertNotIn('application/ld+json', priv_html)

    def test_faq_jsonld_is_honest_visible_only_and_preserves_webpage_first(self):
        # Guides with >=2 genuine visible '?' sections get FAQPage
        expected_with_faq = (
            '/oppaat/verokortti-2027/',
            '/oppaat/elakkeet-2027/',
            '/oppaat/koulujen-loma-ajat-2026-2027/',
            '/oppaat/kelan-maksupaivat-2026-2027/',
            '/oppaat/pyhapaivat-2027/',
            '/oppaat/talvirenkaat-2026/',
            '/oppaat/eduskuntavaalit-2027/',
        )
        for path in expected_with_faq:
            with self.subTest(path=path):
                html_text = (self.rendered_dir / path.strip('/') / 'index.html').read_text(encoding='utf-8')
                schemas = [json.loads(raw) for raw in re.findall(
                    r'<script type="application/ld\+json">(.*?)</script>', html_text)]
                self.assertEqual(schemas[0]['@type'], 'WebPage')
                faqs = [s for s in schemas if s.get('@type') == 'FAQPage']
                self.assertEqual(len(faqs), 1)
                entities = faqs[0]['mainEntity']
                self.assertGreaterEqual(len(entities), 2)

                g = self.guides_by_path[path]
                sections_by_title = {
                    ' '.join(title.split()): fragment
                    for idx, (title, fragment) in enumerate(g['sections'])
                    if idx not in g.get('event_sections', ())
                }
                for item in entities:
                    q_name = item['name']
                    a_text = item['acceptedAnswer']['text']
                    self.assertNotEqual(q_name, 'Mitä tästä ei voi päätellä?')
                    self.assertTrue(q_name.endswith('?'))
                    self.assertIn(q_name, sections_by_title)
                    self.assertIn(f'<h2>{q_name}</h2>', html_text.replace('\u00ad', '').replace('&shy;', ''))
                    visible_plain = guides._faq_plain_text(sections_by_title[q_name], limit=100_000)
                    self.assertLessEqual(len(a_text), 1200)
                    self.assertTrue(visible_plain.startswith(a_text))
                    # Must never truncate mid-word
                    if len(a_text) < len(visible_plain):
                        self.assertEqual(visible_plain[len(a_text)], ' ')

        # Guides with <2 genuine visible '?' sections do NOT get FAQPage
        expected_without_faq = (
            '/oppaat/uudenvuoden-ilotulitukset-2026/',
            '/oppaat/kunnallisvero-2027/',
            '/oppaat/joulumarkkinat-2026/',
            '/oppaat/joulupaketit-2026/',
        )
        for path in expected_without_faq:
            with self.subTest(path=path):
                html_text = (self.rendered_dir / path.strip('/') / 'index.html').read_text(encoding='utf-8')
                schemas = [json.loads(raw) for raw in re.findall(
                    r'<script type="application/ld\+json">(.*?)</script>', html_text)]
                self.assertEqual(schemas[0]['@type'], 'WebPage')
                self.assertFalse(any(s.get('@type') == 'FAQPage' for s in schemas))

        # Every guide obeys the >=2 genuine visible '?' rule and never emits 'Mitä tästä ei voi päätellä?'
        for path in guides.GUIDE_PATHS:
            g = self.guides_by_path[path]
            genuine_qs = [
                ' '.join(title.split())
                for idx, (title, _) in enumerate(g['sections'])
                if idx not in g.get('event_sections', ())
                and title.strip().endswith('?')
                and title.strip() != 'Mitä tästä ei voi päätellä?'
            ]
            html_text = (self.rendered_dir / path.strip('/') / 'index.html').read_text(encoding='utf-8')
            schemas = [json.loads(raw) for raw in re.findall(
                r'<script type="application/ld\+json">(.*?)</script>', html_text)]
            self.assertEqual(schemas[0]['@type'], 'WebPage', path)
            faqs = [s for s in schemas if s.get('@type') == 'FAQPage']
            self.assertEqual(len(faqs), 1 if len(genuine_qs) >= 2 else 0, path)
            if faqs:
                names = [q['name'] for q in faqs[0]['mainEntity']]
                self.assertEqual(names, genuine_qs, path)
                self.assertNotIn('Mitä tästä ei voi päätellä?', names, path)

    def test_indexnow_guide_hashes_include_existing_public_hubs_and_skip_absent(self):
        hashes = publish.guide_content_hashes(self.rendered_dir)
        for hub_path in ('/tanaan/', '/oma-kunta/', '/oppaat/', '/syysloma-2026/', '/seuraa/'):
            url = 'https://uutistenlukija.fi' + hub_path
            self.assertIn(url, hashes)
            expected_sha = hashlib.sha256(
                (self.rendered_dir / hub_path.strip('/') / 'index.html').read_bytes()
            ).hexdigest()
            self.assertEqual(hashes[url], expected_sha)
        # /junavahti/ was not built in EmptyStore render -> cleanly absent
        self.assertNotIn('https://uutistenlukija.fi/junavahti/', hashes)

        # If /junavahti/ and /seuraa/ exist on disk, they are hashed automatically; absent hubs are skipped
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for rel in ('tanaan/index.html', 'oma-kunta/index.html', 'junavahti/index.html',
                        'oppaat/index.html', 'syysloma-2026/index.html', 'seuraa/index.html',
                        'oppaat/verokortti-2027/index.html'):
                p = root / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(f'<html>{rel}</html>', encoding='utf-8')
            subset_hashes = publish.guide_content_hashes(root)
            self.assertEqual(set(subset_hashes), {
                'https://uutistenlukija.fi/tanaan/',
                'https://uutistenlukija.fi/oma-kunta/',
                'https://uutistenlukija.fi/junavahti/',
                'https://uutistenlukija.fi/oppaat/',
                'https://uutistenlukija.fi/syysloma-2026/',
                'https://uutistenlukija.fi/seuraa/',
                'https://uutistenlukija.fi/oppaat/verokortti-2027/',
            })
            (root / 'seuraa/index.html').unlink()
            self.assertNotIn('https://uutistenlukija.fi/seuraa/', publish.guide_content_hashes(root))

    def test_article_indexnow_urls_and_publish_deployment_ping(self):
        article_url = 'https://uutistenlukija.fi/uutiset/esimerkki-abcdef123456/'
        self.assertEqual(
            indexing.article_urls(article_url, {'category': 'Kotimaa'}),
            [
                article_url,
                'https://uutistenlukija.fi/',
                'https://uutistenlukija.fi/tanaan/',
                'https://uutistenlukija.fi/tuoreimmat/',
                'https://uutistenlukija.fi/categories/kotimaa/',
            ],
        )
        # Stored category 'Maailma' resolves to its actual public route /categories/ulkomaat/
        self.assertEqual(
            indexing.article_urls(article_url, {'category': 'Maailma'})[-1],
            'https://uutistenlukija.fi/categories/ulkomaat/',
        )
        # Unknown/missing category omits category URL rather than emitting a 404 path
        self.assertEqual(
            indexing.article_urls(article_url, {'category': 'Tuntematon'}),
            [
                article_url,
                'https://uutistenlukija.fi/',
                'https://uutistenlukija.fi/tanaan/',
                'https://uutistenlukija.fi/tuoreimmat/',
            ],
        )
        # Deduplication preserves order
        self.assertEqual(
            indexing.article_urls('https://uutistenlukija.fi/', {'category': 'Talous'}),
            [
                'https://uutistenlukija.fi/',
                'https://uutistenlukija.fi/tanaan/',
                'https://uutistenlukija.fi/tuoreimmat/',
                'https://uutistenlukija.fi/categories/talous/',
            ],
        )

        # Verify actual publish.publish() deployment path pings the expanded URL list
        case = release_v2.ReleaseV2('source_fetch')
        case.setUp()
        self.addCleanup(case.doCleanups)
        job, image_sha = case.image_job()
        packet, draft = json.loads(job['packet']), json.loads(job['draft'])
        canonical = 'https://uutistenlukija.fi/' + publish.article_path(job)
        image_bytes = (case.state / draft['image']['local_path']).read_bytes()
        required = [
            draft['title'], draft['summary'],
            *(p['text'] for p in draft['paragraphs']),
            packet['sources'][0]['url'], draft['image']['license_url'], draft['image']['license'],
        ]
        html_bytes = (
            f'<link rel="canonical" href="{canonical}">'
            + ''.join(f'<p>{x}</p>' for x in required)
        ).encode('utf-8')
        live_record = {
            'remote_commit': 'd' * 40,
            'packet_sha256': digest(packet),
            'draft_sha256': digest(draft),
            'image_sha256': image_sha,
            'deployment_id': 'synthetic-indexnow',
        }
        receipt_dir = case.state / 'deployments' / '456'
        receipt_dir.mkdir(parents=True)
        (receipt_dir / 'live-deployment.json').write_text(json.dumps(live_record), encoding='utf-8')
        with database(case.state) as store:
            publish.ensure_table(store)
            store.db.execute(
                "INSERT INTO publications(job_id,packet_sha,draft_sha,image_sha,source_commit,"
                "remote_commit,run_id,status) VALUES(?,?,?,?,?,?,?,'dispatched')",
                (job['id'], digest(packet), digest(draft), image_sha, 'c' * 40, 'd' * 40, 456),
            )
            store.db.commit()
            with patch.object(publish, 'guard'), \
                    patch.object(publish, 'cmd', return_value='c' * 40), \
                    patch.object(publish, 'api', side_effect=AssertionError('No provider API')), \
                    patch.object(publish, 'matching_runs', return_value=[{'databaseId': 456, 'status': 'completed', 'conclusion': 'success'}]), \
                    patch.object(publish.urllib.request, 'urlopen', side_effect=lambda req, timeout: io.BytesIO(image_bytes if req.full_url.endswith('.jpg') else html_bytes)), \
                    patch('news_mvp.backfill.release_records', return_value=[]), \
                    patch('news_mvp.backfill.complete'), \
                    patch('news_mvp.indexing.ping', return_value=True) as mock_ping:
                result = publish.publish(store, job, case.state, 'unused')
        self.assertEqual(result['status'], 'deployed')
        mock_ping.assert_called_once()
        submitted = mock_ping.call_args.args[0]
        expected_cat = site.category_page_slug(draft.get('category'))
        self.assertEqual(submitted, [
            canonical,
            'https://uutistenlukija.fi/',
            'https://uutistenlukija.fi/tanaan/',
            'https://uutistenlukija.fi/tuoreimmat/',
            f'https://uutistenlukija.fi/categories/{expected_cat}/',
        ])

    def test_full_public_bundle_includes_llms_full_and_guide_markdown_and_passes_release_check(self):
        case = release_v2.ReleaseV2('source_fetch')
        case.setUp()
        self.addCleanup(case.doCleanups)
        job = case.ready()
        with database(case.state) as store, patch.object(publish, 'cmd', return_value=release_v2.COMMIT):
            root, receipt = publish.public_bundle(store, job, case.state)
        self.assertEqual(check(root, receipt), len(receipt['files']))
        self.assertIn('llms.txt', receipt['files'])
        self.assertIn('llms-full.txt', receipt['files'])
        for path in guides.GUIDE_PATHS:
            rel_md = path.strip('/') + '/index.md'
            self.assertIn(rel_md, receipt['files'], rel_md)
            self.assertTrue((root / rel_md).is_file(), rel_md)
        llms_text = (root / 'llms.txt').read_text(encoding='utf-8')
        full_text = (root / 'llms-full.txt').read_text(encoding='utf-8')
        self.assertIn('## Ajankohtaiset oppaat nyt', llms_text)
        self.assertIn('https://uutistenlukija.fi/llms-full.txt', llms_text)
        self.assertIsNone(HTML_TAG_RE.search(full_text))

    def test_new_module_has_no_banned_disclaimers(self):
        src = Path(llms_exports.__file__).read_text(encoding='utf-8')
        for banned in BANNED_DISCLAIMERS:
            self.assertNotIn(banned, src)


if __name__ == '__main__':
    unittest.main()
