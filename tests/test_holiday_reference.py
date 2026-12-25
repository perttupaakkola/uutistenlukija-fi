import ast
import json
import re
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from news_mvp import site, publish, holiday_reference as reference, utility_guides

NOW = datetime.fromisoformat('2026-10-09T12:00:00+03:00')

class FixedClock(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW.astimezone(tz) if tz else NOW.replace(tzinfo=None)

class EmptyStore:
    def articles(self): return []
    def mark_rendered(self, ids): assert not ids

class HolidayReference(unittest.TestCase):
    def test_actual_render_metadata_discovery_primary_links_and_facts(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            with patch.object(site, 'ClockDateTime', FixedClock):
                site.render_site(EmptyStore(), output, public=True)
            text = (output / 'syysloma-2026/index.html').read_text().replace('\u00ad', '').replace('&shy;', '')
            self.assertIn('rel="canonical" href="https://uutistenlukija.fi/syysloma-2026/"', text)
            self.assertIn('href="/syysloma-2026/"', (output / 'oppaat/index.html').read_text())
            structured = [json.loads(raw) for raw in re.findall(r'<script type="application/ld\+json">(.*?)</script>', text)]
            self.assertEqual(structured[0]['@type'], 'WebPage')
            self.assertNotIn('NewsArticle', text)
            self.assertNotIn('datePublished', text)
            self.assertIn('<meta name="description"', text)
            for source in reference.SOURCES: self.assertIn('href="' + source + '"', text)
            for row in reference.ACTIVITIES: self.assertIn('<h2>' + row[0] + '</h2>', text)
            self.assertEqual(text.count('<dl>'), len(reference.ACTIVITIES))
            self.assertNotIn('<table', text)
            for fact in ('13.–15.10.2026 klo 13–15', 'alle kouluikäiset aikuisen seurassa',
                         'myyjäiset klo 11–15, konsertit klo 15.30 ja 17, lyhtyopastus klo 18',
                         '12.–18.10.2026 joka päivä', '12.–16.10.2026', '12.10.2026 klo 10–12.40',
                         'enintään 25 henkilöä yhteen esittelyyn', 'Ei ennakkoilmoittautumista',
                         '16/8 euroa', 'Tiedot tarkistettu 9.10.2026'):
                self.assertIn(fact, text)
            self.assertNotIn('syysloma-2026', (output / 'rss.xml').read_text())
            # Reuse the normal publisher's actual finite sitemap block, not a substitute.
            tree = ast.parse(Path(publish.__file__).read_text())
            bundle = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'public_bundle')
            start = next(i for i,n in enumerate(bundle.body) if isinstance(n, ast.Assign) and any(isinstance(t,ast.Name) and t.id=='listing_paths' for t in n.targets))
            end = next(i for i in range(start,len(bundle.body)) if isinstance(bundle.body[i],ast.Expr) and isinstance(bundle.body[i].value,ast.Call) and any(isinstance(a,ast.Constant) and a.value=='sitemap.xml' for a in ast.walk(bundle.body[i].value)))
            code = compile(ast.Module(body=bundle.body[start:end+1],type_ignores=[]),publish.__file__,'exec')
            scope = dict(vars(publish), site=output, entries=[])
            exec(code,scope)
            sitemap = (output/'sitemap.xml').read_text()
            self.assertIn('<loc>https://uutistenlukija.fi/syysloma-2026/</loc>',sitemap)
            self.assertNotIn('<news:news>',sitemap)
            self.assertNotIn('/syysloma-2026/</loc><lastmod>',sitemap)
            (output/'syysloma-2026/index.html').write_text('<link rel="canonical" href="https://wrong.invalid/">')
            scope['entries'] = []
            exec(code,scope)
            self.assertNotIn('https://uutistenlukija.fi/syysloma-2026/',(output/'sitemap.xml').read_text())

    def test_exact_expiry_and_honest_dated_archive(self):
        before = datetime.fromisoformat('2026-10-25T15:59:59+00:00')
        after = datetime.fromisoformat('2026-10-25T16:00:00+00:00')
        self.assertFalse(reference.archived(before))
        self.assertTrue(reference.archived(after))
        active = reference.render(before,site.page,True)
        archive = reference.render(after,site.page,True)
        self.assertIn('vertaile maksutonta tekemistä</h1>',active)
        self.assertIn('Vuoden 2026 ohjelma on päättynyt',archive)
        self.assertIn('maksuttoman tekemisen arkisto</h1>',archive)
        self.assertIn('Tiedot tarkistettu 9.10.2026',archive)
        for text in (active,archive): self.assertIn('https://uutistenlukija.fi/syysloma-2026/',text)
        self.assertIn('arkisto',reference.discovery_html(after))
        with self.assertRaises(ValueError): reference.archived(datetime(2026,10,9))

    def test_private_noindex_and_existing_guide_contract_unchanged(self):
        text = reference.render(NOW,site.page,False)
        self.assertIn('noindex,nofollow',text)
        self.assertNotIn('rel="canonical"',text)
        self.assertNotIn('application/ld+json',text)
        core_paths = {
            '/oppaat/kellojen-siirto-2026/', '/oppaat/talvirenkaat-2026/',
            '/oppaat/palovaroittimen-tarkistus/', '/oppaat/liputuspaivat-2026/',
            '/oppaat/influenssarokotus-2026/', '/oppaat/koronarokotus-2026/',
            '/oppaat/sahkokatko/', '/oppaat/pyhainpaiva-halloween-2026/',
            '/oppaat/isanpaiva-2026/', '/oppaat/pikkujoulut-2026/',
            '/oppaat/koulujen-loma-ajat-2026-2027/', '/oppaat/veronpalautus-2026/',
            '/oppaat/eduskuntavaalit-2027/', '/oppaat/pyhapaivat-2027/',
            '/oppaat/adventti-2026/', '/oppaat/black-friday-2026/',
            '/oppaat/elakkeet-2027/', '/oppaat/kaamos-2026/',
            '/oppaat/taysikuu-2026-2027/', '/oppaat/kelan-maksupaivat-2026-2027/',
            '/oppaat/paasiainen-2027/', '/oppaat/joulu-2026/',
            '/oppaat/itsenaisyyspaiva-2026/', '/oppaat/joulumarkkinat-2026/',
            '/oppaat/halloween-tapahtumat-2026/', '/oppaat/laskettelukausi-2026-2027/',
            '/oppaat/joulupaketit-2026/', '/oppaat/kauneimmat-joululaulut-2026/',
            '/oppaat/isanpaiva-tervehdykset-2026/', '/oppaat/lucian-paiva-2026/',
            '/oppaat/valityspalkkiot-2026/', '/oppaat/uudenvuoden-ilotulitukset-2026/',
            '/oppaat/kunnallisvero-2027/', '/oppaat/verokortti-2027/',
        }
        paths = utility_guides.GUIDE_PATHS
        self.assertEqual(len(paths), len(set(paths)))
        self.assertEqual(len(paths), len(utility_guides.GUIDE_UPDATED))
        for path in paths:
            self.assertIsNotNone(re.fullmatch(r'/oppaat/[a-z0-9-]+/', path), path)
        self.assertTrue(set(paths).issuperset(core_paths))
        self.assertNotIn(reference.PATH, paths)

    def test_holiday_travel_links_discover_existing_guides_without_new_claims(self):
        for now in (NOW, datetime.fromisoformat('2026-10-20T12:00:00+03:00')):
            text = reference.render(now, site.page, True)
            self.assertIn('href="/oppaat/talvirenkaat-2026/"', text)
            self.assertIn('href="/oppaat/#oppaat-ajokeli-title"', text)
            self.assertIn('href="/oppaat/">Kaikki oppaat', text)
            self.assertEqual(text.count('<dl>'), len(reference.ACTIVITIES))
            self.assertIn('Tiedot tarkistettu 9.10.2026', text)

    def test_oulu_offer_preserves_local_eligibility_and_exact_dates(self):
        text = reference.render(NOW,site.page,True)
        for fact in ('Oulu: Biitsiareena', '19.–22.10.2026 klo 9–15', 'Äimäkuja 6', 'oululaisille lapsiperheille', 'Oulun tiedot tarkistettu 10.10.2026', 'https://www.ouka.fi/fiilis', 'Päivämäärät ratkaisevat'):
            self.assertIn(fact,text)
        self.assertFalse(reference.archived(datetime.fromisoformat('2026-10-19T12:00:00+03:00')))
        self.assertIn('12 maksutonta',reference.discovery_html(NOW))


class HolidayCityExpansion(unittest.TestCase):
    def test_espoo_tampere_turku_offers_keep_conditions(self):
        text = reference.render(NOW, site.page, True).replace('\u00ad', '').replace('&shy;', '')
        for fact in ('Espoo: kaupungin uimahallit 7–17-vuotiaille', 'alle 10-vuotiaalla', 'Tampere: Tallin Taideperjantai Haiharan kartanolla',
                     '16.10.2026 klo 14–17', 'K7', 'Turku: jättikasvisnäyttely', '3,50 €', 'Espoon, Tampereen ja Turun tiedot tarkistettu 11.10.2026',
                     'https://www.espoo.fi/fi/tapahtumat/espooevents:agqljabk5m'):
            self.assertIn(fact, text)


class HolidayWeek43(unittest.TestCase):
    def test_week43_cities_keep_conditions_and_sources(self):
        text = reference.render(datetime.fromisoformat('2026-10-18T12:00:00+03:00'), site.page, True)
        for fact in ('Viikko 43: syysloma 19.–25.10.', 'RTK areenalla', 'Harjula-salissa', 'normaalilla uimahallimaksulla',
                     'Pihkassa', 'Vellamon', 'ti–to 20.–22.10. klo 12–14', 'Ouluhallissa ke 21.10. klo 18–22',
                     'tarkistettu 18.10.2026'):
            self.assertIn(fact, text)
        for url, _ in reference.WEEK43_SOURCES:
            self.assertIn('href="' + url + '"', text)
        self.assertEqual(text.count('<dl>'), len(reference.ACTIVITIES))
