"""Static guide lookups stay usable by fragment, with no script or reader state."""
from datetime import datetime
import re
import unittest

from news_mvp import guide_evidence, site, utility_guides as guides

HOURS, MARKETS, LUCIA, NEW_YEAR = 21, 23, 29, 31


def edition(when):
    return guides.guides(datetime.fromisoformat(when))


def summary(markup):
    return markup.split('id="tapahtumat-lyhyesti">', 1)[1].split('</section>', 1)[0]


def rows(markup):
    return [guides._plain(row).replace('\xad', '') for row in re.findall('<tr(?: role="row")?>(.*?)</tr>', markup) if 'scope="row"' in row]


class GuideLookups(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.edition = edition('2026-12-14T08:00:00+00:00')
        cls.events = {n: guides.guide_events(cls.edition[n]) for n in (HOURS, MARKETS, LUCIA, NEW_YEAR)}
        cls.pages = {n: guides.render_guide(cls.edition[n], site.page, True, events=cls.events[n])
                     for n in cls.events}
        cls.bodies = {n: page.split('<article class="story', 1)[1].split('</article>', 1)[0]
                      for n, page in cls.pages.items()}

    def test_fragment_fallback_keeps_all_towns_links_and_sources(self):
        for n, min_events, min_towns in ((NEW_YEAR, 57, 52), (MARKETS, 605, 233), (LUCIA, 82, 42), (HOURS, 0, 271)):
            with self.subTest(path=self.edition[n]['path']):
                body = self.bodies[n]
                if n == HOURS:
                    self.assertEqual(len(self.events[n]), 0)
                else:
                    self.assertGreaterEqual(len(self.events[n]), min_events)
                self.assertIn('<label for="guide-town">', body)
                self.assertIn('id="guide-picker" hidden', body)
                self.assertNotIn('onchange=', body)
                self.assertNotIn('<script', body)
                options = re.findall(r'<option value="([^"]+)">', body)
                self.assertGreaterEqual(len(options), min_towns)
                self.assertEqual(len(set(options)), len(options))
                if n == HOURS:
                    # Task J merges two locality splits into their municipalities.
                    # Preserve every shop/source while removing the duplicate town groups.
                    self.assertNotIn('haukipudas', options)
                    self.assertNotIn('nilsia', options)
                    oulu = body.split('<section id="oulu">', 1)[1].split('</section>', 1)[0]
                    kuopio = body.split('<section id="kuopio">', 1)[1].split('</section>', 1)[0]
                    self.assertIn('K-Supermarket Revontori', oulu)
                    self.assertIn('k-supermarket-revontori/aukioloajat', oulu)
                    self.assertIn('K-Supermarket Artomarket', kuopio)
                    self.assertIn('k-supermarket-artomarket/aukioloajat', kuopio)
                if self.events[n]:
                    self.assertEqual(len(options), len({e['town'] for e in self.events[n]}))
                index = body.split('<details><summary>Kaikki paikkakunnat', 1)[1].split('</details>', 1)[0]
                self.assertCountEqual(options, re.findall('href="#([^"]+)"', index))
                ids = re.findall(r' id="([^"]+)"', body)
                self.assertEqual(len(ids), len(set(ids)))
                for fragment in options:
                    self.assertIn(f'<section id="{fragment}">', body)
                for event in self.events[n]:
                    self.assertIn('<li>' + event['html'] + '</li>', body, event['name'])
                for _, section in self.edition[n]['sections']:
                    for url in re.findall('<a href="(https?://[^"]+)"', section):
                        self.assertIn(f'href="{url}"', body, url)
                self.assertIn('tabindex="0" role="region"', body)
                self.assertIn('<th scope="row"', body)

    def test_new_year_programme_and_midnight_are_specific_to_the_venue(self):
        table = summary(self.bodies[NEW_YEAR])
        self.assertEqual(re.findall('<th scope="col" role="columnheader">([^<]+)</th>', table), ['Kunta', 'Aika ja ohjelma', 'Paikka'])
        self.assertEqual(table.count('31.12.2026'), 1)
        self.assertIn('1.1.2027', table)
        entries = rows(table)
        self.assertEqual(len(entries), len(self.events[NEW_YEAR]))
        self.assertGreaterEqual(len(entries), 57)
        self.assertIn('Vihti Klo 19 ilotulitus Nummela', entries)
        self.assertIn('Vihti Klo 23.30 glögitarjoilu, 1.1. klo 00.00 ilotulitus Kirkonkylä, Kyläaukio', entries)
        by_town = lambda town: next(row for row in entries if row.startswith(town + ' '))
        self.assertIn('19.30 tulishow', by_town('Raisio'))
        self.assertIn('Ilotulitusta ei ole ilmoitettu', by_town('Raisio'))
        self.assertIn('valotaidetta', by_town('Joensuu'))
        self.assertIn('1.1. klo 01.00', by_town('Joensuu'))
        self.assertIn('käyttölupa', by_town('Laitila'))
        self.assertIn('Paikkaa ei vielä ilmoitettu', by_town('Rovaniemi'))
        self.assertIn('Aika ja ohjelma vielä avoinna', by_town('Raahe'))
        self.assertIn('00.00 ja 01.00', by_town('Tornio'))
        self.assertNotIn('Omia raketteja saa', self.bodies[NEW_YEAR])
        self.assertNotIn('Ilotulitteita saa ampua uudenvuodenaattona', self.bodies[NEW_YEAR])
        self.assertIn('https://poliisi.fi/', self.bodies[NEW_YEAR])

    def test_christmas_centre_hours_are_separate_from_shop_exceptions(self):
        body = self.bodies[HOURS]
        self.assertLess(body.index('href="#aukioloajat"'), body.index('class="lead"'))
        self.assertLess(body.index('id="aukioloajat"'), body.index('<h2>Koulujen joululoma 2026'))
        self.assertIn('maanantaista perjantaihin ja jouluaatto sekä pyhät ovat vapaita', body)
        # The guide is updated as stores publish hours; the shown date must match dateModified and not predate 15.12.
        shown = re.search(r'Päivitetty <time datetime="(\d{4}-\d{2}-\d{2})">', body).group(1)
        self.assertEqual(shown, self.edition[HOURS]['updated'])
        self.assertGreaterEqual(shown, '2026-12-15')
        self.assertIn(f'"dateModified": "{shown}"', self.pages[HOURS])
        hours_section = body.split('<section id="aukioloajat">', 1)[1].split('</section><section id="ohje-2"><h2>', 1)[0]
        tables = re.findall('<table>.*?</table>', hours_section)
        self.assertGreater(len(tables), 0)
        for table in tables:
            self.assertEqual(re.findall('<th scope="col">(.*?)</th>', table)[1:], ['24.12.', '25.12.', '26.12.'])
            self.assertNotIn(' / ', table)
            for row in re.findall('<tr><th scope="row">(.*?)</tr>', table):
                self.assertEqual(row.count('<td>'), 3)
                self.assertIn('href="https://', row)
        shop_rows = rows(hours_section)
        self.assertGreaterEqual(len(shop_rows), 1364)  # store rows grow as chains publish hours
        self.assertIn('S-market Kehätie 7–15 10–18 8–22', shop_rows)
        self.assertIn('Lidl Ratina (Vuolteenkatu 1) 9–16 suljettu 10–21', shop_rows)
        self.assertIn('Lidl Hallituskatu 14-16 7–17 suljettu 8–21', shop_rows)
        self.assertIn('Rewell 8–15 suljettu 10–21', shop_rows)
        self.assertIn('Duo (Hervanta) 7–18 12–19 9–22', shop_rows)
        self.assertIn('Veturi suljettu suljettu 10–18', shop_rows)
        self.assertIn('K-Citymarket Veturi 8–14 10–18 10–20', shop_rows)
        self.assertIn('K-Citymarket Skanssi 7–23 7–23 7–23', shop_rows)
        self.assertIn('ravintolat voivat olla auki pidempään', body)
        self.assertIn('href="https://www.rewell.fi/aukioloajat/"', body)

    def test_markets_have_individual_weekends_and_no_invented_open_days(self):
        live, earlier = summary(self.bodies[MARKETS]).split('<details id="aiemmat"', 1)
        self.assertIn('Tuomaan Markkinat', live)
        self.assertIn('su–to 11–19, pe–la 11–20', live)
        self.assertNotIn('kolmena viikonloppuna', live + earlier)
        museum = [r for r in rows(live) if 'Korkeavuorenkatu 23' in r]
        self.assertEqual(len(museum), 2)
        self.assertIn('19.12.2026 klo 11–18', museum[0])
        self.assertIn('20.12.2026 klo 11–17', museum[1])
        self.assertEqual(sum('Korkeavuorenkatu 23' in r for r in rows(earlier)), 4)
        self.assertNotIn('28.11.2026–20.12.2026 Vanha Suurtori', live)
        self.assertIn('19.12.2026–20.12.2026 klo 11–17', live)
        self.assertIn('15.12.2026 Kauppatori', ' '.join(rows(live)))
        self.assertNotIn('Verkatehdas', live)
        schema = guides._item_list(self.edition[MARKETS], self.events[MARKETS])
        item = next(row['item'] for row in schema['itemListElement'] if 'Arkkitehtuuri-' in row['item']['name'])
        self.assertNotIn('endDate', item)
        self.assertEqual([x['startDate'] for x in item['subEvent']],
                         [f'2026-12-{day:02d}' for day in (4, 5, 12, 13, 19, 20)])
        self.assertEqual([x['endDate'] for x in item['subEvent']], [x['startDate'] for x in item['subEvent']])

    def test_lucia_promotes_remaining_sessions_without_changing_reviewed_attributions(self):
        live, earlier = summary(self.bodies[LUCIA]).split('<details id="aiemmat"', 1)
        live_rows, earlier_rows = rows(live), rows(earlier)
        self.assertGreaterEqual(len(live_rows), 8)
        self.assertGreaterEqual(len(earlier_rows), 74)
        self.assertEqual(len(live_rows) + len(earlier_rows), len(self.events[LUCIA]))
        self.assertIn('Keski-Porin kirkko', live)
        self.assertIn('22.12.2026 klo 16', live)
        self.assertIn('Senaatintori', earlier)
        self.assertIn('Helsingin Lucia-kulkue 13.12.2026 on päättynyt', self.bodies[LUCIA])
        self.assertEqual([r['credit'] for r in guide_evidence.reviewed_links(self.edition[LUCIA])
                          if 'yle.fi/' in r['url']], ['Svenska Ylen'] * 2)
        self.assertEqual(self.bodies[LUCIA].count('>Svenska Ylen</a>'), 2)
        links = self.bodies[LUCIA].split('<section id="helsinki">', 1)[1].split('</section>', 1)[0]
        self.assertLess(links.index('Riistavuori'), links.index('Senaatintori'))

    def test_helsinki_time_cutoffs_and_archive_never_bump_the_edit_date(self):
        for n, before, after, venue in (
                (LUCIA, '2026-12-13T16:59Z', '2026-12-13T17:00Z', 'Senaatintori'),
                (LUCIA, '2026-12-14T09:29Z', '2026-12-14T09:30Z', 'Kulturhuset Fiini'),
                (MARKETS, '2026-12-19T15:59Z', '2026-12-19T16:00Z', '19.12.2026 klo 11–18 Arkkitehtuuri'),
                (LUCIA, '2026-12-22T21:59Z', '2026-12-22T22:00Z', 'Tammisaari'),
                (MARKETS, '2027-01-10T21:59Z', '2027-01-10T22:00Z', 'Joulutehdas')):
            with self.subTest(venue=venue):
                for timestamp, active in ((before, True), (after, False)):
                    g = edition(timestamp)[n]
                    self.assertEqual(g['updated'], self.edition[n]['updated'])
                    markup, _ = guides._session_summary(g, self.events[n])
                    live = ' '.join(rows(markup.split('<details', 1)[0]))
                    self.assertEqual(venue in live, active)
                    if not active and venue in ('Tammisaari', 'Joulutehdas'):
                        self.assertIn('Listalla ei ole enää tulevia ajankohtia', markup)
                    if venue == 'Senaatintori':
                        self.assertEqual('on päättynyt' in g['answer'], not active)
