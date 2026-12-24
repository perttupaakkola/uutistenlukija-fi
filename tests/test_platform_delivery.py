"""Bounded rendition migration and stable metadata/archive behavior, offline."""
from copy import deepcopy
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from news_mvp import explainers, responsive, seo, site
from news_mvp.editorial import digest


class PlatformDelivery(unittest.TestCase):
    def image(self, color="#082867"):
        data = io.BytesIO()
        Image.new('RGB', (1536, 1024), color).save(data, format='JPEG', quality=95)
        raw = data.getvalue()
        key = hashlib.sha256(raw).hexdigest()
        return raw, {'sha256': key, 'local_path': f'media/{key}.jpg',
                     'pixels': {'width': 1536, 'height': 1024}, 'alt': 'Kuva'}

    def test_budget_resume_original_fallback_and_no_media_writes(self):
        raw, image = self.image()
        url = '/mvp-assets/' + image['sha256'] + '.jpg'
        item = ({'status': 'approved'}, {}, '/uutiset/test/', '', '', image, url)
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            site.atomic_write(root / url[1:], raw)
            queue = responsive.Renditions(root, site.atomic_write)
            self.assertEqual(queue.candidates(image, url, 'hero'), [])
            with patch.object(responsive, 'MAX_NEW_FILES', 1):
                queue.prepare([item])
            self.assertEqual(queue.files, 1)
            self.assertLessEqual(queue.bytes, responsive.MAX_NEW_BYTES)
            # Until hero renditions exist, an article still uses the original.
            self.assertEqual(queue.candidates(image, url, 'hero'), [])
            self.assertEqual(len(queue.candidates(image, url, 'portal-feed-item__thumb')), 1)
            second = responsive.Renditions(root, site.atomic_write)
            second.prepare([item])
            self.assertEqual(second.files, 2)
            candidates = second.candidates(image, url, 'hero')
            self.assertEqual(candidates[-1], url + ' 1536w')
            third = responsive.Renditions(root, site.atomic_write)
            third.prepare([item])
            self.assertEqual(third.files, 0)
            self.assertEqual((root / url[1:]).read_bytes(), raw)
            self.assertFalse((root / 'media').exists())

    def test_rebuilds_share_one_live_tick_allowance(self):
        raw, image = self.image()
        url = '/mvp-assets/' + image['sha256'] + '.jpg'
        item = ({'status': 'approved'}, {}, '/uutiset/test/', '', '', image, url)
        with tempfile.TemporaryDirectory() as work, patch.object(responsive, 'MAX_NEW_FILES', 1):
            root = Path(work)
            site.atomic_write(root / url[1:], raw)
            responsive.tick_budget(123)
            try:
                first = responsive.Renditions(root, site.atomic_write)
                first.prepare([item])
                second = responsive.Renditions(root, site.atomic_write)
                second.prepare([item])
                self.assertEqual((first.files, second.files), (1, 0))
                responsive.tick_budget(456)
                third = responsive.Renditions(root, site.atomic_write)
                third.prepare([item])
                self.assertEqual(third.files, 1)
            finally:
                responsive.tick_budget(None)

    def test_failed_release_retries_cannot_accumulate_more_uploads(self):
        raw, image = self.image()
        url = '/mvp-assets/' + image['sha256'] + '.jpg'
        item = ({'status': 'approved'}, {}, '/uutiset/test/', '', '', image, url)
        with tempfile.TemporaryDirectory() as work, patch.object(responsive, 'MAX_NEW_FILES', 1):
            root = Path(work)
            site.atomic_write(root / url[1:], raw)
            first = responsive.Renditions(root, site.atomic_write, 'deployment-a')
            first.prepare([item])
            # Another tick, but the prior batch has not deployed yet.
            second = responsive.Renditions(root, site.atomic_write, 'deployment-a')
            second.prepare([item])
            self.assertEqual((first.files, second.files), (1, 0))
            # A confirmed next deployment permits the next bounded batch.
            third = responsive.Renditions(root, site.atomic_write, 'deployment-b')
            third.prepare([item])
            self.assertEqual(third.files, 1)

    def test_new_already_rendered_story_precedes_archive_backfill(self):
        with tempfile.TemporaryDirectory() as work, patch.object(responsive, 'MAX_NEW_FILES', 6):
            root = Path(work)
            items = []
            for name, color in [('lead', '#082867'), ('old', '#888888'), ('new', '#ffffff')]:
                raw, image = self.image(color)
                url = '/mvp-assets/' + image['sha256'] + '.jpg'
                site.atomic_write(root / url[1:], raw)
                job = {'status': 'rendered', '_responsive_new': name == 'new'}
                items.append((job, {}, '/uutiset/' + name + '/', '', '', image, url))
            queue = responsive.Renditions(root, site.atomic_write)
            queue.prepare(items)
            new, old = items[2], items[1]
            self.assertEqual(len(queue.candidates(new[5], new[6], 'hero')), 3)
            self.assertEqual(queue.candidates(old[5], old[6], 'portal-feed-item__thumb'), [])
            self.assertEqual(queue.files, 6)

    def test_legacy_dimensions_are_measured_without_changing_the_rights_record(self):
        raw, image = self.image()
        image.pop('pixels')
        before = deepcopy(image)
        self.assertIsNone(site.image_dimensions(image))
        url = '/mvp-assets/' + image['sha256'] + '.jpg'
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            site.atomic_write(root / url[1:], raw)
            projected = site.rendered_image_dimensions(image, url, root)
            self.assertEqual(site.image_dimensions(projected), (1536, 1024))
            self.assertEqual(image, before)
            self.assertIn('width="1536" height="1024"', site.image_size_attributes(projected))

    def test_byte_budget_prevents_references_to_unwritten_assets(self):
        raw, image = self.image()
        url = '/mvp-assets/' + image['sha256'] + '.jpg'
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            site.atomic_write(root / url[1:], raw)
            queue = responsive.Renditions(root, site.atomic_write)
            with patch.object(responsive, 'MAX_NEW_BYTES', 1):
                queue.prepare([({}, {}, '/uutiset/x/', '', '', image, url)])
            self.assertEqual(queue.files, 0)
            self.assertEqual(queue.candidates(image, url, 'lead'), [])

    def test_archive_growth_does_not_change_middle_page_controls_or_counts(self):
        self.assertEqual(site.pagination_nav(8, 47, '/tuoreimmat/'),
                         site.pagination_nav(8, 48, '/tuoreimmat/'))
        first = site.category_page_body('Kotimaa', 'Uutiset', [], '',
            page_number=8, page_count=47, base_path='/categories/kotimaa/', total_count=1400)
        second = site.category_page_body('Kotimaa', 'Uutiset', [], '',
            page_number=8, page_count=48, base_path='/categories/kotimaa/', total_count=1401)
        self.assertEqual(first, second)
        self.assertIn('/categories/kotimaa/viimeinen/', first)
        self.assertIn('Sivu 6', first)
        self.assertIn('Sivu 8', first)
        self.assertNotIn('Sivu 10', first)
        self.assertEqual(site.pagination_nav(8, 8, '/tuoreimmat/'),
                         site.pagination_nav(8, 9, '/tuoreimmat/'))

    def test_social_defaults_and_theme_are_in_head_before_styles(self):
        html = site.page('Tietoja', '<p>Tietoa uutispalvelusta.</p>', '/tietoja/')
        head = html.split('</head>')[0]
        for name in ('og:title', 'og:description', 'og:type', 'og:url', 'og:locale', 'og:image'):
            self.assertIn('property="' + name + '"', head)
        self.assertIn(seo.PUBLISHER_LOGO, head)
        self.assertLess(head.index('localStorage.getItem'), head.index('rel="stylesheet"'))
        self.assertEqual(html.count('/images/logo-compact.webp'), 2)
        self.assertNotIn('logo-dark.png', html)

    def test_guide_snippets_are_short_and_titles_whole(self):
        import html as html_module
        import re
        title = "Pitkä opas " * 10
        description = "Tapahtumien ajat ja paikat kunnittain. " * 10
        page = site.page(title, '<h1>' + title + '</h1>', '/oppaat/testi/',
                         head_meta='<meta name="description" content="' + description + '">')
        self.assertIn('<h1>' + title + '</h1>', page)
        # Search engines shorten a long title for display themselves. Cut here, "Hiihtoloma 2027 kunnittain:
        # Helsinki, ..." lost the towns and the week numbers people search for (22.-25.12.2026).
        self.assertEqual(re.search(r'<title>(.*?)</title>', page)[1], title + ' · Uutistenlukija')
        for name in ('og:title', 'twitter:title'):
            self.assertIn('="' + name + '" content="' + title.strip() + '"', page)
        for content in re.findall(r'(?:name|property)="(?:description|og:description|twitter:description)" content="([^"]*)"', page):
            self.assertLessEqual(len(html_module.unescape(content)), 158)

    def test_two_sources_must_be_cited_and_unused_sources_keep_old_numbers(self):
        packet = {'kind': 'explainer', 'sources': [
            {'id': sid, 'publisher': sid, 'title': sid, 'url': 'https://example.fi/' + sid,
             'published_at': '2026-12-22T12:00:00+00:00'} for sid in ('A', 'B', 'C')]}
        draft = {'paragraphs': [{'text': 'A', 'source_ids': ['A']}]}
        with self.assertRaisesRegex(ValueError, 'two cited'):
            explainers.validate_cited_sources(packet, draft)
        draft['paragraphs'].append({'text': 'C', 'source_ids': ['C']})
        self.assertIs(explainers.validate_cited_sources(packet, draft), draft)
        before = digest(packet), digest(draft)
        used = explainers.cited_sources(packet, draft)
        rendered = site.source_list_html(packet['sources'], draft)
        self.assertNotIn('lahde-2', rendered)
        self.assertIn('lahde-3" value="3', rendered)
        self.assertEqual(before, (digest(packet), digest(draft)))


if __name__ == '__main__':
    unittest.main()
