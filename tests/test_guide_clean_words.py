"""Guides are served with whole words; the reader's browser adds the syllable hyphens.

29 Dec 2026: OpenAI's own find tool had no match for "Terveyskeskusmaksu" on our health-centre fee guide,
because the heading was stored with a soft hyphen in every syllable.
"""
import html
import json
import re
import subprocess
import unittest
from datetime import datetime, timezone

from news_mvp import guide_ui, site, utility_guides

NOW = datetime(2026, 12, 29, 20, tzinfo=timezone.utc)


class GuideCleanWords(unittest.TestCase):
    def test_no_guide_serves_a_long_word_with_soft_hyphens(self):
        for guide in utility_guides.guides(NOW):
            main = re.search('<main.*</main>', utility_guides.render_guide(guide, site.page, True), re.S)[0]
            text = html.unescape(re.sub('<[^>]+>', ' ', main))
            broken = [w for w in re.findall(r'[^\W\d_]+(?:\u00ad[^\W\d_]+)+', text) if len(w.replace('\u00ad', '')) >= 16]
            self.assertEqual(broken, [], guide['path'])

    def test_headings_that_were_not_found_are_whole(self):
        by_path = {g['path']: g for g in utility_guides.guides(NOW)}
        for path, words in (('/oppaat/elakkeet-2027/', 'Terveyskeskusmaksu 2027: paljonko lääkärikäynti maksaa hyvinvointialueittain?'),
                            ('/oppaat/kunnallisvero-2027/', 'tuloveroprosentit')):
            page = utility_guides.render_guide(by_path[path], site.page, True)
            self.assertRegex(page, '<h[12]>[^<]*' + re.escape(words))
            self.assertIn('data-reader-module="guide-hyphens"', page)

    def test_hand_written_break_of_a_short_column_heading_stays(self):
        body = '<table><tr><th>Hinnas&shy;tojen</th><td>Ter&shy;veys&shy;kes&shy;kus&shy;mak&shy;su</td></tr></table>'
        out = guide_ui.readable_tables(body)
        self.assertIn('Hinnas&shy;tojen', out)
        self.assertIn('<td>Terveyskeskusmaksu</td>', out)

    def test_browser_hyphenates_like_the_server_did(self):
        words = ['Terveyskeskusmaksu', 'hyvinvointialueittain', 'tuloveroprosentit', 'Kristiinankaupungissa',
                 'paikkakunnittain', 'Alueidenkäyttötavoitteisiin', 'tasavallanpresidentti', 'kaupunkistrategiasta',
                 'uudenvuodenpäivänä', 'Itsenäisyyspäivän', 'Influenssarokotus', 'Talvipäivänseisaus',
                 'korkeakouluopiskelijat', 'yöaikaistarkastukset', 'Uudessakaarlepyyssä', 'Talousarvioesitys']
        run = subprocess.run(['node', '-e', 'const h=require(process.argv[1]);console.log(JSON.stringify(JSON.parse(process.argv[2]).map(h)))',
                              str(site.ROOT / 'static/guide-hyphens.js'), json.dumps(words)], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(run.stdout), [html.unescape(site.hyphenated_html(w)) for w in words])
