"""Cross-branch contracts: current incidents and verified responsive reading links."""
import json
from datetime import datetime
from unittest import TestCase
from unittest.mock import Mock, patch
from datetime import timedelta
from pathlib import Path
from news_mvp import listing_alerts, site, story_recommendations as recommendations, responsive
from news_mvp.release_contract import check_related_thumbnails
from test_article_reading_lists import row, picks, unpack


class UIIntegration(TestCase):
    def test_legacy_oversized_stock_keeps_its_original_without_invalid_alternatives(self):
        import tempfile
        with tempfile.TemporaryDirectory() as work:
            queue = responsive.Renditions(Path(work), site.atomic_write)
            image = {'sha256': 'a' * 64, 'pixels': {'width': 2280, 'height': 5472}, 'generated': False}
            self.assertEqual(queue.candidates(image, '/mvp-assets/' + 'a' * 64 + '.jpg', 'portal-feed-item__thumb'), [])

    def test_section_feature_uses_large_bound_renditions_in_the_release_consumer(self):
        import tempfile
        original, derivative = 'a' * 64, 'b' * 64
        src = f'/mvp-assets/{original}.jpg'
        candidate = f'/mvp-assets/responsive/{original}-640-{derivative}.jpg'
        target = f'<figure class="article-hero"><img src="{src}" alt="Tarkastettu" width="1536" height="1024"></figure>'
        attrs = (f'src="{src}" alt="Tarkastettu" width="1536" height="1024" '
                 f'srcset="{candidate} 640w, {src} 1536w" sizes="{responsive.SIZES["section-feature"]}" '
                 'data-image-fallback="thumbnail"')
        markup = ('<article class="portal-row-card portal-section-feature"><div class="portal-row-card__thumb">'
                  f'<a href="/uutiset/testi/"><img {attrs}></a></div></article>')
        files = {'index.html': 'c' * 64, 'uutiset/testi/index.html': 'd' * 64,
                 src[1:]: original, candidate[1:]: derivative}
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            (root / 'uutiset/testi').mkdir(parents=True)
            (root / 'uutiset/testi/index.html').write_text(target)
            (root / 'index.html').write_text(markup)
            responsive.check_bundle(root, files)
            (root / 'index.html').write_text(markup.replace('data-image-fallback="thumbnail"', 'data-image-fallback="lead"'))
            with self.assertRaises(ValueError):
                responsive.check_bundle(root, files)

    def test_news_keeps_older_article_bytes_while_the_media_queue_advances(self):
        import tempfile
        import test_generated_integrity as generated
        from news_mvp.editorial import digest
        case = generated.GeneratedIntegrity('test_generated_binding_keeps_text_provenance_and_not_applicable_marker')
        case.setUp(); self.addCleanup(case.doCleanups)
        packet, draft = case.generated()
        from test_mobile_delivery import synthetic_jpeg, sha
        from image_helpers import approved_pixel_review
        from news_mvp import imagery
        raw = synthetic_jpeg(12)
        key = sha(raw)
        image = {**draft['image'], 'sha256': key, 'local_path': f'media/{key}.jpg',
                 'url': f'https://uutistenlukija.fi/media/{key}.jpg', 'pixels': imagery.verify(raw),
                 'license': 'AI-generated image', 'pixel_review': approved_pixel_review(raw, draft, generated=True)}
        (case.state / image['local_path']).write_bytes(raw)
        packet['image'] = draft['image'] = image
        review = {'approved': True, 'draft_sha256': digest(draft), 'reasons': ['Test']}
        older = dict(id='a' * 64, created_at=case.now.isoformat(), packet=json.dumps(packet),
                     draft=json.dumps(draft), review=json.dumps(review))
        newer = dict(older, id='b' * 64, created_at=(case.now + timedelta(hours=1)).isoformat())
        store = Mock(); store.articles.return_value = [older]
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            with patch.object(responsive, 'MAX_NEW_FILES', 1):
                site.render_site(store, root, case.state, public=True, verify_policy_ids=set())
            page = root / site.article_path(older) / 'index.html'
            before = page.read_bytes()
            files = len(list((root / responsive.DIRECTORY).glob('*.jpg')))
            store.articles.return_value = [newer, older]
            site.render_site(store, root, case.state, public=True, verify_policy_ids={newer['id']})
            self.assertEqual(page.read_bytes(), before)
            self.assertGreater(len(list((root / responsive.DIRECTORY).glob('*.jpg'))), files)
            site.render_site(store, root, case.state, public=True, verify_policy_ids=set())
            self.assertNotEqual(page.read_bytes(), before)

    def test_header_stays_below_eighty_kb_without_partially_hiding_warnings(self):
        from news_mvp import frontpage, current_alerts
        forecast = {'updated_at': '2026-12-22T12:00:00Z', 'hours': [
            {'time': (datetime.fromisoformat('2026-12-22T12:00:00+00:00') + timedelta(hours=i)).isoformat(),
             'temperature': -12.3456789, 'symbol_code': 'heavysnowshowersandthunder_night'} for i in range(60)]}
        warnings = {'fetched_at': '2026-12-22T12:00:00Z', 'updated_at': '2026-12-22T12:00:00Z',
                    'regions': {str(code): [] for code in current_alerts.REGIONS}}
        snapshot = {'helsinki': forecast, 'regions': {str(code): forecast for code in frontpage.REGION_CITIES}, 'warnings': warnings}
        payload = frontpage.header_data(snapshot)
        self.assertLess(len(payload.encode()), 80_000)
        self.assertEqual(json.loads(payload)['warnings'], current_alerts.public(warnings))
        warning = dict(id='warning', title='Varoitus ' + 'x' * 990, path=current_alerts.SOURCE,
                       valid_from='2026-12-23T12:00:00Z', valid_until='2026-12-24T12:00:00Z')
        warnings['regions'] = {str(code): [warning] * 100 for code in current_alerts.REGIONS}
        payload = frontpage.header_data(snapshot)
        self.assertLess(len(payload.encode()), 80_000)
        self.assertNotIn('warnings', json.loads(payload))

    def test_newest_publication_keeps_closed_archive_pages_and_chronological_walk(self):
        import tempfile, re
        from test_reader_depth import story
        self.assertEqual(site.pagination_nav(3, 3, '/tuoreimmat/'),
                         site.pagination_nav(3, 4, '/tuoreimmat/'))
        existing = [story(i) for i in range(1, 66)]
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            args = (root, '/tuoreimmat/')
            site.render_paginated_archive(*args, existing, 'Tuoreimmat', 'Tuoreimmat', 'Uutiset', '', True)
            closed = {p: p.read_bytes() for p in root.glob('tuoreimmat/sivu/*/index.html')}
            site.render_paginated_archive(*args, [story(0), *existing], 'Tuoreimmat', 'Tuoreimmat', 'Uutiset', '', True)
            self.assertTrue(all(p.read_bytes() == value for p, value in closed.items()))
            href = '/tuoreimmat/'
            seen = []
            pages = []
            while href:
                self.assertNotIn(href, pages)
                pages.append(href)
                markup = (root / href.strip('/') / 'index.html').read_text()
                seen.extend(re.findall(r'<h2><a href="([^"]+)"', markup))
                next_page = re.search(r'<a class="page-next" rel="next" href="([^"]+)"', markup)
                href = next_page[1] if next_page else None
            self.assertEqual(seen, [item[2] for item in [story(0), *existing]])
            self.assertEqual(len(seen), len(set(seen)))
            self.assertEqual(pages, ['/tuoreimmat/', '/tuoreimmat/sivu/3/', '/tuoreimmat/sivu/2/'])

    def test_resolved_image_free_road_retains_the_original_signed_packet(self):
        from test_alert_text_only import AlertTextOnly, Reviewer
        from news_mvp import current_facts, data_sources, road_status, text_only
        from news_mvp.editorial import digest
        from news_mvp.release_contract import check_article
        case = AlertTextOnly('test_public_article_listing_feed_jsonld_and_default_social_preview')
        case.setUp()
        self.addCleanup(case.doCleanups)
        packet, draft, published = case.collect(data_sources.FINTRAFFIC)
        draft['publication_variant'] = text_only.variant(packet)
        reviewed = Reviewer(draft).call('reviewer', packet, draft)
        job = dict(id=digest(packet['story_key']), created_at=published.isoformat(), status='rendered',
                   packet=json.dumps(packet), draft=json.dumps(draft), review=json.dumps(reviewed))
        observed = published + timedelta(hours=1)
        situation = packet['story_key'].split(':', 1)[1]
        snapshot = {'traffic': {situation: dict(ended_at=observed.isoformat(), checked_at=observed.isoformat(),
                    basis='ENDED', source=road_status.PREFIX + situation, sha256='a' * 64)}}
        store = Mock(); store.articles.return_value = [job]
        root = case.root / 'integrated'
        with patch.object(site, 'ClockDateTime', wraps=datetime) as clock:
            clock.now.return_value = observed
            site.render_site(store, root, case.state, public=True, snapshot=snapshot)
        markup = (root / site.article_path(job) / 'index.html').read_text()
        facts = json.loads((root / current_facts.FILE).read_text())
        projected = current_facts.article_packet(packet, markup, facts, observed)
        check_article(markup, packet, draft, status_projection=projected['article_status'])
        self.assertIn('Tilanne ohi', markup)
        self.assertEqual(json.loads(job['packet']), packet)
        with self.assertRaises(ValueError):
            check_article(markup, projected, draft)
        with self.assertRaises(ValueError):
            current_facts.article_packet(packet, markup.replace('Tilanne ohi', 'Tie on suljettu'), facts, observed)

    def test_resolved_incident_leaves_new_reading_links_and_latest_but_not_older_links(self):
        incident = row('Tie on suljettu Helsingissä', 17,
                       source={'url': 'https://tie.digitraffic.fi/api/test'})
        packet = json.loads(incident['packet'])
        packet['article_status'] = {'kind': 'updated', 'at': '2026-12-19T12:00:00+02:00',
                                    'note': 'Tilanne ohi 18.12.2026 klo 14.00, Fintraffic.'}
        incident['packet'] = json.dumps(packet)
        earlier = row('Liikenne Helsingissä', 18, source={'url': 'https://tie.digitraffic.fi/api/test'})
        newer = row('Liikenne Helsingissä muuttuu', 20, source={'url': 'https://tie.digitraffic.fi/api/test'})
        self.assertIn(incident['id'], picks(earlier, [earlier, incident]))
        self.assertNotIn(incident['id'], picks(newer, [newer, incident]))
        rows = recommendations.latest_data(unpack([incident, newer]), site.article_path,
                    site.category_display, site.story_title_key, datetime.fromisoformat('2026-12-20T13:00:00+02:00'))
        self.assertNotIn('/' + site.article_path(incident), [r['url'] for r in json.loads(rows)])
        self.assertTrue(listing_alerts.resolved(packet))

    def test_shared_provider_labels_do_not_guess_from_headlines(self):
        self.assertEqual(recommendations.alert_kind({}, {'title': 'Liikennetiedote ja säävaroitus'}), '')
        for provider, expected in [('fintraffic', 'traffic'), ('fintraffic-traffic', 'traffic'), ('fmi-warnings', 'weather')]:
            self.assertEqual(recommendations.alert_kind({'publication_basis': {'provider': provider}}, {}), expected)

    def test_related_alternatives_stay_bound_to_destination_and_same_original(self):
        original = 'a' * 64
        derivative = 'b' * 64
        src = f'/mvp-assets/{original}.jpg'
        alternate = f'/mvp-assets/responsive/{original}-160-{derivative}.jpg'
        target = f'<figure class="article-hero"><img src="{src}" alt="Tarkastettu" width="800" height="600"></figure>'
        related = ('<section class="related"><ul><li class="related-story"><a href="/uutiset/testi/">'
                   f'<span class="related-story__thumb"><img src="{src}" alt="Tarkastettu" width="800" height="600" '
                   f'srcset="{alternate} 160w, {src} 800w" sizes="{responsive.SIZES["related-story__thumb"]}" '
                   'data-image-fallback="thumbnail"></span></a></li></ul></section>')
        check_related_thumbnails(related, lambda href: target)
        self.assertNotIn('srcset', responsive.canonical_article(related, None))
        with self.assertRaises(ValueError):
            check_related_thumbnails(related.replace(alternate, alternate.replace(original, 'c' * 64)), lambda href: target)
        with self.assertRaises(ValueError):
            check_related_thumbnails(related, lambda href: target.replace('Tarkastettu', 'Eri kuva'))
