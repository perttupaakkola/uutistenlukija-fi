"""Fresh inventory, alert expiry and shared discovery contracts for the new front."""
import json
import re
import unittest
from datetime import datetime, timedelta, timezone

from news_mvp import editions, frontpage, services, site, utility_guides
from test_reader_depth import story

NOW = datetime(2026, 12, 22, 12, tzinfo=timezone.utc)


def item(index, category="Kotimaa", hours=1, provider=None, expiry=None):
    row = list(story(index, category))
    row[0]["created_at"] = (NOW - timedelta(hours=hours)).isoformat()
    if provider:
        row[0]["packet"] = json.dumps({"publication_basis": {"provider": provider},
                                       "sources": [{"expires": expiry}]})
    row[5] = {"alt": "Tarkastettu kuva", "pixels": {"width": 600, "height": 400}}
    row[6] = "/mvp-assets/reviewed.jpg"
    return tuple(row)


class FrontSections(unittest.TestCase):
    def test_inventory_order_caps_freshness_and_no_repetition(self):
        top = [item(n) for n in range(5)]
        archive = top[:]
        for n, category in enumerate(["Kotimaa", "Talous", "Maailma", "Kulttuuri", "Tiede", "Urheilu"]):
            archive.extend(item(10 + n * 10 + k, category, hours=12+k) for k in range(7))
        archive.extend([item(100, "Kulttuuri", hours=169), item(101, "Tiede", hours=-1)])
        lead, latest, alerts, sections = site.homepage_inventory(top, archive, now=NOW)
        self.assertEqual([slug for slug, _ in sections], ["kotimaa", "talous", "ulkomaat", "kulttuuri", "tiede", "urheilu"])
        self.assertTrue(all(len(rows) == 5 for _, rows in sections))
        ids = [row[0]["id"] for row in [lead, *latest, *alerts, *(r for _, rows in sections for r in rows)]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertNotIn(archive[-1][0]["id"], ids)
        self.assertNotIn(archive[-2][0]["id"], ids)
        markup = site.listing_page_html(top, 1, 1, archive, now=NOW)
        self.assertEqual(markup.count(' portal-section-feature'), 6)
        # Only one reviewed image per section, all other section rows are compact text.
        for section in re.findall(r'<section class="portal-news-section".*?</section>', markup):
            self.assertEqual(section.count('<img '), 1)
            self.assertEqual(section.count(' portal-section-row'), 4)

    def test_sparse_stale_and_sport_desks_leave_no_empty_bands(self):
        top = [item(n) for n in range(5)]
        archive = top + [item(10, "Kulttuuri"), item(11, "Kulttuuri"),
                         *[item(n, "Urheilu", hours=49) for n in range(20, 24)],
                         *[item(n, "Tiede", hours=169) for n in range(30, 34)]]
        self.assertEqual(site.homepage_inventory(top, archive, now=NOW)[3], [])
        markup = site.listing_page_html(top, 1, 1, archive, now=NOW)
        self.assertNotIn('class="portal-news-section"', markup)
        self.assertNotIn('class="portal-alerts"', markup)
        self.assertIn('href="/tuoreimmat/"', markup)
        imageless = [(*row[:5], None, None) for row in [item(n, "Talous") for n in range(50, 54)]]
        self.assertEqual(site.homepage_inventory(top, top+imageless, now=NOW)[3], [])

    def test_alerts_are_text_only_labelled_valid_capped_and_not_repeated(self):
        end = (NOW + timedelta(hours=2)).isoformat()
        active = [item(20+n, provider="fmi-warnings", expiry=end) for n in range(6)]
        expired = item(40, provider="fintraffic-traffic", expiry=NOW.isoformat())
        unknown = item(41, provider="fmi-warnings")
        normal = [item(n) for n in range(5)]
        lead, latest, alerts, sections = site.homepage_inventory(normal, normal+active+[expired, unknown], now=NOW)
        self.assertEqual(alerts, active[:4])
        self.assertEqual(latest, normal[1:])
        markup = site.listing_page_html(normal, 1, 1, normal+active+[expired, unknown], now=NOW)
        box = markup.split('class="portal-alerts"', 1)[1].split('</section>', 1)[0]
        self.assertNotIn('<img ', box)
        self.assertEqual(box.count('>Sää</span>'), 4)
        self.assertEqual(box.count('data-alert-until='), 4)
        for provider, label in [("fmi-warnings", "Sää"), ("fintraffic-traffic", "Liikenne")]:
            row = item(50, provider=provider, expiry=end)
            for listing in (site.listing_feed_html([row], ""), site.listing_page_html([row], 2, 2),
                            site.related_story_html(row[0], row[1], None, None, "mvp-assets")):
                self.assertNotIn('<img ', listing)
                self.assertIn(label, listing)

    def test_severe_lead_stays_selected_and_has_no_photo_or_duplicate_alert(self):
        lead = item(0, provider="fmi-warnings", expiry=(NOW+timedelta(hours=1)).isoformat())
        others = [item(n) for n in range(1, 5)]
        edition = editions.Edition(lead[0]['id'], None, None)
        markup = site.listing_page_html([lead, *others], 1, 1, edition=edition, now=NOW)
        block = markup.split('<article class="portal-lead', 1)[1].split('</article>', 1)[0]
        self.assertIn(lead[1]['title'], block)
        self.assertNotIn('<img ', block)
        self.assertNotIn('class="portal-alerts"', markup)

    def test_current_dated_guides_expire_at_helsinki_midnight_without_editing_dates(self):
        for path, window in services.WINDOWS.items():
            if not window.event_day:
                continue
            event = datetime.fromisoformat(window.event_day).replace(tzinfo=services.HELSINKI)
            self.assertTrue(window.includes(event + timedelta(hours=23, minutes=59)), path)
            self.assertFalse(window.includes(event + timedelta(days=1)), path)
        now = datetime.fromisoformat('2026-12-14T00:00:00+02:00')
        guides = utility_guides.guides(now)
        original_dates = [guide['updated'] for guide in guides]
        events = {guide['path']: utility_guides.guide_events(guide) for guide in guides}
        catalogue = services.catalogue(now, guides, events)
        self.assertFalse(catalogue['/oppaat/lucian-paiva-2026/'].current)
        self.assertNotIn('lucian-paiva', site.guide_rail_html(services.current(catalogue)))
        self.assertEqual([guide['updated'] for guide in guides], original_dates)

    def test_weather_symbol_survives_parsing_and_public_allowlist(self):
        from test_frontpage_data import WEATHER
        data = json.loads(json.dumps(WEATHER))
        data['properties']['timeseries'][0]['data']['next_1_hours'] = {'summary': {'symbol_code': 'snowshowers_night'}}
        parsed = frontpage.parse_weather(json.dumps(data))
        self.assertEqual(parsed['hours'][0]['symbol_code'], 'snowshowers_night')
        public = json.loads(frontpage.header_data({'helsinki': parsed}))
        self.assertEqual(public['helsinki']['hours'][0]['symbol_code'], 'snowshowers_night')
        parsed['hours'][0]['symbol_code'] = '<script>alert(1)</script>'
        self.assertNotIn('symbol_code', frontpage.header_data({'helsinki': parsed}))

    def test_service_navigation_marks_exactly_one_primary_and_one_menu_link(self):
        for path in ['/oppaat/', '/oppaat/joulu-2026/', '/tanaan/', '/oma-kunta/', '/seuraa/']:
            markup = site.page('Testi', '<p>Sisältö</p>', path)
            primary = markup.split('<ul class="main-nav__primary">', 1)[1].split('</ul>', 1)[0]
            menu = markup.split('<div class="menu-directory"', 1)[1].split('</nav>', 1)[0]
            self.assertEqual(primary.count('aria-current="page"'), 0 if path == '/seuraa/' else 1)
            self.assertEqual(menu.count('aria-current="page"'), 1)
        self.assertNotIn('frontpage.js', site.page('Article', '<p>Stable content</p>', '/uutiset/one/', article_page=True))
