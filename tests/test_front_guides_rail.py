from style_support import css as stylesheet_css
import json
import re
import unittest, pathlib
from datetime import datetime

from news_mvp import services, site, utility_guides


ROOT = pathlib.Path(__file__).resolve().parents[1]


class FrontGuidesRail(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        now = datetime.fromisoformat('2026-12-14T12:00+02:00')
        guides = utility_guides.guides(now)
        events = {guide["path"]: utility_guides.guide_events(guide) for guide in guides}
        cls.catalogue = services.catalogue(now, guides, events)

    def test_home_rail_links_seasonal_guides(self):
        current = services.current(self.catalogue)
        rail = site.guide_rail_html(current)
        for href in ('/oppaat/kellojen-siirto-2026/', '/oppaat/halloween-tapahtumat-2026/', '/syysloma-2026/', '/oppaat/lucian-paiva-2026/'):
            self.assertIn(href, self.catalogue)
            self.assertNotIn(href, rail)
        for slug in ('joulumarkkinat-2026', 'joulu-2026',
                     'uudenvuoden-ilotulitukset-2026', 'kunnallisvero-2027'):
            self.assertIn(f'href="/oppaat/{slug}/"', rail)

    def test_home_rail_is_capped_and_links_to_all_guides(self):
        current = services.current(self.catalogue)
        rail = site.guide_rail_html(current)
        self.assertIn('<section class="portal-most-read portal-guides-rail"', rail)
        self.assertEqual(rail.count('<li><a href='), 8)
        self.assertEqual(re.findall(r'<li><a href="([^"]+)"', rail), [item.path for item in current[:8]])
        self.assertIn('href="/oppaat/">Kaikki oppaat</a>', rail)

    def test_three_desktop_rail_modules_stretch_to_one_row_height(self):
        css = stylesheet_css()
        rules = re.findall(r'\.portal-right-rail\s*\{([^}]*)\}', css)
        three_column_rules = [rule for rule in rules if 'repeat(3' in rule]
        self.assertEqual(len(three_column_rules), 2)
        for rule in three_column_rules:
            self.assertRegex(rule, r'align-items:\s*stretch')
            self.assertRegex(rule, r'grid-template-columns:\s*repeat\(3,\s*minmax\(0,\s*1fr\)\)')

    def test_long_finnish_headline_is_served_whole(self):
        title = 'Alueidenkäyttötavoitteisiin ehdotetaan energiatavoitetta & lisää'
        draft = {'title': title, 'summary': 'Tiivistelmä.', 'category': 'Kotimaa'}
        job = {'id': 'a' * 64, 'created_at': '2026-11-02T15:05:03+00:00'}
        item = (job, draft, '/uutiset/testi/', '2.11.2026', '', None, None)

        rendered = site.listing_page_html([item], 1, 1)
        self.assertRegex(rendered, '<h2[^>]*><a[^>]*>Alueidenkäyttötavoitteisiin')
        self.assertNotIn('&shy;', rendered)
        self.assertIn('&amp; lisää', rendered)
        self.assertNotIn('\u00ad', title)

        metadata = site.homepage_head_meta([item])
        self.assertNotIn('&shy;', metadata)
        self.assertNotIn('\u00ad', metadata)
        json_ld = [json.loads(block) for block in
                   re.findall(r'application/ld\+json">(.*?)</script>', metadata)]
        item_list = next(block for block in json_ld if block.get('@type') == 'ItemList')
        self.assertEqual(item_list['itemListElement'][0]['name'], title)
if __name__ == '__main__':
    unittest.main()
