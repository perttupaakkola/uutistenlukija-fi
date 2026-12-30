"""One isolated static build exercises the Python producer and the JS consumer."""
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch

from news_mvp import holiday_reference, junavahti, services, site, utility_guides
from news_mvp.editorial import digest

MARKETS = "/oppaat/joulumarkkinat-2026/"
LUCIA = "/oppaat/lucian-paiva-2026/"
HOURS = "/oppaat/joulu-2026/"
NEW_YEAR = "/oppaat/uudenvuoden-ilotulitukset-2026/"
TAX = "/oppaat/kunnallisvero-2027/"
TRAIN = "/junavahti/"
ALL_GUIDES = set(utility_guides.GUIDE_PATHS) | {holiday_reference.PATH}
DATE = "2026-12-14T12:00:00+02:00"


def article(title, withdrawn=False, created="2026-12-13T10:00:00+02:00"):
    ident = hashlib.sha256(title.encode()).hexdigest()
    image = {"url": "https://example.invalid/image.jpg", "alt": "Testikuva", "credit": "Testi",
             "license": "Testi", "license_url": "https://example.invalid/terms",
             "source_url": "https://example.invalid/original", "width": 640, "height": 480}
    packet = {"fixture": True, "image": image, "sources": [
        {"id": "A", "title": title, "publisher": "Toimitus", "published_at": created,
         "url": "https://example.invalid/" + ident}]}
    if withdrawn:
        packet["article_status"] = {"kind": "withdrawn", "at": created, "note": "Poistettu."}
    draft = {"title": title, "category": "Kotimaa", "summary": "Synteettinen testi.", "image": image,
             "paragraphs": [{"text": text, "source_ids": ["A"]} for text in
                            ("Ensimmäinen kappale.", "Toinen kappale.")]}
    review = {"approved": True, "draft_sha256": digest(draft), "reasons": ["Testi"]}
    return {"id": ident, "created_at": created, "packet": json.dumps(packet),
            "draft": json.dumps(draft), "review": json.dumps(review)}


def train_fixture(day):
    def build(out, state, page, public, snapshot):
        if not day:
            return False
        head = '<script type="application/ld+json">' + json.dumps(
            {"@type": "Dataset", "temporalCoverage": day}) + '</script>'
        page_html = page("Junavahti", "<article>Junat</article>", TRAIN if public else None,
                         snapshot=snapshot, head_meta=head)
        site.atomic_write(out / "junavahti/index.html", page_html)
        return True
    return build


def render(root, jobs, now=DATE, day="2026-12-13"):
    store = Mock()
    store.articles.return_value = jobs
    with patch.object(site, "ClockDateTime", wraps=datetime) as clock, \
            patch("news_mvp.release_contract.media"), \
            patch.object(junavahti, "build", side_effect=train_fixture(day)) as build:
        clock.now.return_value = datetime.fromisoformat(now)
        site.render_site(store, root, public=True)
        build.assert_called_once()


def contents(root, route):
    return (root / route.strip("/") / "index.html").read_text()


def rail_paths(root):
    rail = contents(root, "/").split('id="front-guides-title">', 1)[1].split('</ol>', 1)[0]
    return re.findall(r'<li><a href="([^"]+)"', rail)


class ServiceDiscovery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        cls.jobs = [article(title) for title in (
            "Espoon ilmasto on lämmennyt noin kaksi astetta 1960-luvulta",
            "Oulu myöntää noin kaksi miljoonaa työllistymisseteleihin",
            "Espoon liikunta saa noin kaksi miljoonaa euroa",
            "Espoon kouluhanke on viivästynyt noin kaksi vuotta",
            "Inflaatio kiihtyi 3,2 prosenttiin marraskuussa",
            "Kuluttajahintaindeksi nousi lokakuussa",
            "Vihdin kunnallisvero muuttuu vuonna 2027",
            "Junien myöhästymiset lisääntyivät",
            "Helsingin joulumarkkinat avattiin",
        )] + [article("Inflaatio laski syyskuussa", withdrawn=True),
              article("Kunnallisvero nousi viime vuonna", created="2026-01-01T10:00:00+02:00")]
        # Reading links now require strictly earlier publication, rather than
        # relying on an artificial collection of simultaneous timestamps.
        for i, job in enumerate(cls.jobs[:9]):
            job['created_at'] = f'2026-12-13T{18-i:02d}:00:00+02:00'
        render(cls.root, cls.jobs)

    def test_one_registry_across_rail_hub_metadata_and_search(self):
        hub = contents(self.root, "/oppaat/")
        directory = hub.split('<h1>Oppaat</h1>', 1)[1].split('aria-label="Oppaiden sisältö"', 1)[0]
        paths = re.findall(r'<li><a href="([^"]+)"', directory)
        self.assertCountEqual(paths, ALL_GUIDES | {TRAIN})
        self.assertIn(f"Oppaita ja palveluita yhteensä {len(paths)}", hub)
        self.assertNotIn("2 juttua", hub)
        self.assertNotIn("eilen", directory)
        self.assertIn("13.12.2026", directory)
        self.assertEqual(paths[:5], [MARKETS, HOURS, NEW_YEAR, TAX, TRAIN])
        self.assertEqual(rail_paths(self.root), paths[:8])
        for route in paths:
            self.assertTrue((self.root / route.strip("/") / "index.html").is_file(), route)
        schemas = [json.loads(block) for block in re.findall(r'application/ld\+json">(.*?)</script>', hub)]
        listing, = [item for item in schemas if item["@type"] == "ItemList"]
        self.assertEqual(listing["numberOfItems"], len(paths))
        self.assertEqual([(e["position"], e["url"]) for e in listing["itemListElement"]],
                         [(i, site.SITE_URL.rstrip("/") + route) for i, route in enumerate(paths, 1)])
        index = json.loads((self.root / "assets/search-index.json").read_text())
        self.assertEqual([row["path"] for row in index[:len(paths)]], paths)
        for row in index[:len(paths)]:
            self.assertEqual(set(row), {"path", "current", "title", "summary", "places"})
            self.assertLessEqual(len(row["summary"]), 320)
            self.assertNotIn("<li>", row["summary"])
        search_services = index[len(paths):len(paths) + 310]
        self.assertEqual(len(search_services), 310)
        self.assertEqual([row["path"] for row in search_services[:2]], ["/oma-kunta/", "/tanaan/"])
        self.assertEqual(sum(row["path"].startswith("/oma-kunta/#") for row in search_services), 308)
        for row in search_services:
            self.assertEqual(set(row), {"path", "current", "title", "summary", "places"})
        for row in index[len(paths) + 310:]:
            self.assertEqual(set(row), {"path", "published", "title", "summary"})
        self.assertNotIn("/" + site.article_path(self.jobs[9]), [row["path"] for row in index])
        self.assertNotIn("/oppaat/", (self.root / "rss.xml").read_text())

    @unittest.skipUnless(shutil.which("node"), "Reader search client requires Node")
    def test_search_client_with_real_index(self):
        command = ["node", str(site.ROOT / "tests/test_reader_search.cjs"),
                   str(self.root / "mvp-assets/search.js"), str(self.root)]
        run = subprocess.run(command, cwd=self.root, capture_output=True, text=True, timeout=15)
        self.assertEqual(run.returncode, 0, run.stderr)

    def test_no_filler_and_service_links_in_both_directions(self):
        routes = ["/" + site.article_path(job) for job in self.jobs]
        espoo = contents(self.root, routes[0])
        self.assertIn("Lue seuraavaksi", espoo)
        self.assertNotIn("article-context__block--guides", espoo)
        self.assertIn('href="/tuoreimmat/"', espoo)
        self.assertIn(routes[2], espoo)  # Same municipality has first priority.
        self.assertIn(routes[3], espoo)
        inflation = contents(self.root, routes[4])
        self.assertIn("Lue seuraavaksi", inflation)
        self.assertIn(routes[5], inflation)
        self.assertNotIn(routes[9], inflation)
        for index, service in ((6, TAX), (7, TRAIN), (8, MARKETS)):
            self.assertIn(f'href="{service}"', contents(self.root, routes[index]))
            self.assertIn(f'href="{routes[index]}"', contents(self.root, service))
        self.assertNotIn(routes[10], contents(self.root, TAX))
        self.assertNotIn(routes[0], contents(self.root, TAX))

    def test_helsinki_dates_late_sessions_and_expiry(self):
        cases = [
            ("2026-12-24T12:00+02:00", {HOURS, MARKETS, NEW_YEAR, TAX}, {LUCIA}),
            ("2026-12-31T12:00+02:00", {MARKETS, NEW_YEAR, TAX, HOURS}, {LUCIA}),
            ("2026-12-31T22:30+00:00", {NEW_YEAR, TAX, HOURS}, {LUCIA}),
            ("2026-12-31T23:00+00:00", {MARKETS, TAX, HOURS}, {LUCIA, NEW_YEAR}),
            ("2027-01-01T12:00+02:00", {MARKETS, TAX, HOURS}, {LUCIA, NEW_YEAR}),
            ("2027-01-01T23:30+02:00", {MARKETS, TAX}, {LUCIA, HOURS, NEW_YEAR}),
            ("2027-01-11T00:00+02:00", {TAX}, {MARKETS, NEW_YEAR, HOURS, LUCIA}),
        ]
        for when, includes, excludes in cases:
            with self.subTest(when=when), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                render(root, [], now=when, day=None)
                paths = rail_paths(root)
                self.assertTrue(includes.issubset(paths), paths)
                self.assertTrue(excludes.isdisjoint(paths), paths)
                # Shop hours lead before Christmas; from 27.12. the fireworks list does, then the New Year hours.
                leader = HOURS if when < "2026-12-27" or NEW_YEAR not in includes else NEW_YEAR
                if leader in includes:
                    self.assertEqual(paths[0], leader)
                rows = json.loads((root / "assets/search-index.json").read_text())
                self.assertEqual([r["path"] for r in rows if r["path"] in ALL_GUIDES and r["current"]][:8], paths)
                self.assertCountEqual([row["path"] for row in rows if row["path"] in ALL_GUIDES], ALL_GUIDES)
                self.assertEqual(len(rows), len(ALL_GUIDES) + 310)
                self.assertNotIn(TRAIN, contents(root, "/oppaat/"))
                self.assertNotIn(TRAIN, contents(root, "/haku/"))
                self.assertNotIn(LUCIA, contents(root, NEW_YEAR).split("Jatka lukemista</h2>")[-1])

    def test_every_guide_links_the_lists_in_season(self):
        """26 Dec 2026: the tree list was live for two days with no link from any other guide."""
        tree = "/oppaat/joulukuusen-kerays-2027/"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            render(root, [], now="2026-12-27T12:00+02:00", day=None)
            for route in utility_guides.GUIDE_PATHS:
                links = contents(root, route).split("Jatka lukemista</h2>")[-1].split("</ul>")[0]
                paths = re.findall(r'<li><a href="([^"]+)"', links)
                self.assertEqual(len(paths), len(set(paths)), route)
                self.assertNotIn(route, paths)
                self.assertNotIn(LUCIA, paths)
                if route != tree:
                    self.assertIn(tree, paths, route)
                if route != NEW_YEAR:
                    self.assertIn(NEW_YEAR, paths, route)

    def test_a_town_leads_on_to_its_own_place_in_the_other_lists(self):
        """30 Dec 2026: on a phone the New Year list's first link to another page came 175 screens down."""
        expected = {
            "2026-12-31T12:00+02:00": ("/oppaat/joulu-2026/", "/oppaat/koulujen-loma-ajat-2026-2027/", "/oppaat/avoimet-ovet-2027/"),
            "2027-01-03T12:00+02:00": ("/oppaat/joulu-2026/", "/oppaat/koulujen-loma-ajat-2026-2027/", "/oppaat/avoimet-ovet-2027/"),
            "2027-01-20T12:00+02:00": ("/oppaat/koulujen-loma-ajat-2026-2027/", "/oppaat/avoimet-ovet-2027/"),
        }
        for now, targets in expected.items():
            with self.subTest(now=now), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                render(root, [], now=now, day=None)
                page = contents(root, NEW_YEAR)
                blocks = re.findall(r'<div class="guide-more">.*?</div>', page, re.S)
                self.assertIn("Ajankohtaista nyt:", blocks[0])
                self.assertNotIn(MARKETS, blocks[0])  # over since Christmas, except one in Helsinki
                self.assertLess(page.index(blocks[0]), page.index('id="tapahtumat-lyhyesti"'))
                self.assertNotIn(f'href="{NEW_YEAR}', "".join(blocks))
                links = set(re.findall(r'href="(/[^"#]+)#([^"]+)"', "".join(blocks[1:])))
                self.assertEqual({path for path, _ in links}, set(targets))
                self.assertGreater(len(links), 100)
                anchors = {path: set(re.findall(r'id="([^"]+)"', contents(root, path))) for path in targets}
                self.assertEqual([link for link in links if link[1] not in anchors[link[0]]], [])
                town = page.split('<section id="tampere">')[1].split("</section>")[0]
                self.assertIn("Tampere myös:", town)

    def test_lists_in_season_lead_on_to_the_newest_stories(self):
        """27 Dec 2026: most readers land on the New Year list, and no guide had one link to a story."""
        jobs = [article(f"Kaupunki {n} avaa uuden kirjaston", created=f"2026-12-{20 + n}T10:00:00+02:00") for n in range(8)]
        jobs.append(article("Kaupunki 9 perui kirjaston", withdrawn=True, created="2026-12-27T11:00:00+02:00"))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            render(root, jobs, now="2026-12-27T12:00+02:00", day=None)
            page = contents(root, NEW_YEAR)
            block = page.split('<nav aria-label="Tuoreimmat uutiset">')[1].split("</nav>")[0]
            titles = re.findall(r'<li><a href="/uutiset/[^"]+/">([^<]+)</a>', block)
            self.assertEqual(titles, [f"Kaupunki {n} avaa uuden kirjaston" for n in (7, 6, 5, 4, 3)])
            self.assertNotIn("Tuoreimmat uutiset</h2>", contents(root, LUCIA))
            self.assertNotIn("Tuoreimmat uutiset</h2>", contents(root, TAX))
            # A new headline alone is not a changed guide for the search-engine notice.
            self.assertNotIn(b"Kaupunki 7", utility_guides.without_news(page.encode()))
            render(root, [], now="2026-12-27T12:00+02:00", day=None)
            self.assertNotIn("Tuoreimmat uutiset</h2>", contents(root, NEW_YEAR))

    def test_issue_or_verified_place_and_service_required(self):
        def score(left, right, packet=None, other=None):
            return site.related_story_score(packet or {}, {"title": left}, other or {}, {"title": right})

        packet = {"issue_id": "annual-report:2026:education"}
        self.assertGreater(score("Raportti julkaistiin", "Koulutuksen kulut selvisivät", packet, packet), 0)
        self.assertEqual(score("Raportti julkaistiin", "Koulutuksen kulut selvisivät",
                               packet, {"issue_id": "annual-report:2026:housing"}), 0)
        self.assertEqual(score("Helsingin joulumarkkinat alkavat", "Turun joulumarkkinat päättyvät"), 0)
        self.assertEqual(score("Helsingin joulumarkkinat 2025", "Helsingin joulumarkkinat 2026"), 0)
        self.assertGreater(score("Helsingin joulumarkkinat alkavat", "Helsingissä avataan joulutori"), 0)
        self.assertEqual(score("Inflaatio kiihtyi marraskuussa", "Ruotsin inflaatio kiihtyi lokakuussa"), 0)
        self.assertEqual(score("Koulun rakentamiseen kaksi miljoonaa", "Uimahalliin kaksi miljoonaa"), 0)

    def test_unwritten_train_page_is_never_linked(self):
        def skipped_write(out, state, page, public, snapshot):
            page("Junavahti", "<article>Junat</article>", TRAIN,
                 head_meta='<script type="application/ld+json">{"temporalCoverage":"2026-12-13"}</script>')
            return True
        with tempfile.TemporaryDirectory() as tmp, patch.object(junavahti, "build", side_effect=skipped_write):
            self.assertIsNone(site.build_train_page(Path(tmp), None, True, None, []))

    def test_stale_data_is_dated_and_a_failed_build_does_not_inherit_the_link(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            render(root, [], day="2026-12-08")
            self.assertNotIn(TRAIN, rail_paths(root))
            hub = contents(root, "/oppaat/")
            self.assertIn(f'href="{TRAIN}"', hub)
            self.assertIn("8.12.2026", hub)
            self.assertNotIn("eilen", hub)
            rows = json.loads((root / "assets/search-index.json").read_text())
            rail, = [item for item in rows if item["path"] == TRAIN]
            self.assertFalse(rail["current"])
            self.assertIn("8.12.2026", rail["summary"])
            render(root, [], day=None)
            for path in ("/", "/haku/", "/oppaat/"):
                self.assertNotIn(TRAIN, contents(root, path))
            self.assertNotIn(TRAIN, (root / "assets/search-index.json").read_text())

    def test_unknown_or_duplicate_routes_and_naive_time_rejected(self):
        now = datetime.fromisoformat(DATE)
        guide = next(g for g in utility_guides.guides(now) if g["path"] == HOURS)
        for guides in ([guide, guide], [{**guide, "path": "/oppaat/debug/"}]):
            with self.assertRaises(ValueError):
                services.catalogue(now, guides, {})
        with self.assertRaises(ValueError):
            services.catalogue(datetime(2026, 12, 14), [guide], {})
