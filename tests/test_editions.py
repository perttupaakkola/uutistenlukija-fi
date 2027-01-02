"""Static rendering at controlled instants. All publishers and products are fixtures."""
import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

from news_mvp import consequence, editions, junavahti, site
from news_mvp.editorial import digest, timestamp
from news_mvp.store import database


INFLATION = "Inflaatio kiihtyi 3,2 prosenttiin marraskuussa"
SERIES = "Kuluttajahintaindeksi nousi lokakuussa"
CLIMATE = "Espoon ilmasto on lämmennyt noin kaksi astetta"
DEADLINE = "Kuopio kysyy nuorilta kansallisesta kaupunkipuistosta"
TRAIN = "Lähijunien myöhästymiset vähenivät"
MORNING = timestamp("2026-12-15T05:00:00Z")
AFTERNOON = timestamp("2026-12-15T14:30:00Z")


def story(title, created, source_text="", prose="", publisher="Toimitus", status=None):
    url = "https://example.invalid/" + digest(title)
    source = {"id": "A", "title": title, "publisher": publisher, "url": url,
              "published_at": created, "text": source_text}
    packet = {"fixture": False, "story_key": "url:" + url, "sources": [source]}
    if status:
        packet["article_status"] = status
    draft = {"title": title, "category": "Kotimaa", "summary": "Vahvistettu tieto.",
             "paragraphs": [{"text": prose or "Ensimmäinen kappale.", "source_ids": ["A"]},
                            {"text": "Toinen kappale.", "source_ids": ["A"]}], "image": None}
    review = {"approved": True, "draft_sha256": digest(draft), "reasons": ["Testi"]}
    return {"id": digest(packet["story_key"]), "created_at": created, "packet": json.dumps(packet),
            "draft": json.dumps(draft), "review": json.dumps(review)}


def articles():
    return [
        story(CLIMATE, "2026-12-14T10:39:35Z"),
        story(DEADLINE, "2026-12-14T11:02:07+02:00", "Kysely on avoinna 31.12.2026 saakka. Vastaa kyselyyn.",
              "Kysely on auki 31. joulukuuta 2026 asti.", "Kuopion kaupunki"),
        story(INFLATION, "2026-12-14T06:50:59Z",
              "Eurostat julkaisee marraskuun lopulliset yhdenmukaistetut kuluttajahintaindeksit 17. joulukuuta.",
              "Eurostat julkaisee marraskuun lopulliset luvut 17. joulukuuta.", "Tilastokeskus"),
        story(TRAIN, "2026-12-14T06:20:00Z"),
        story("Oulu myöntää noin kaksi miljoonaa työllistymisseteleihin", "2026-12-13T10:00:00Z"),
        story("Espoon liikunta saa noin kaksi miljoonaa euroa", "2026-12-13T09:00:00Z"),
        story("Espoon kouluhanke viivästyi kaksi vuotta", "2026-12-13T08:00:00Z"),
        story(SERIES, "2026-11-14T09:00:00Z"),
    ]


def unpack(jobs):
    return [(job, json.loads(job["packet"]), json.loads(job["draft"]), json.loads(job["review"]))
            for job in jobs]


def paths(jobs):
    return ["/" + site.article_path(job) for job in jobs]


def build(root, jobs, now, day):
    store = Mock()
    store.articles.return_value = jobs
    with patch.object(site, "ClockDateTime", wraps=datetime) as clock, \
            patch.object(site, "build_train_page", return_value=day):
        clock.now.return_value = now
        site.render_site(store, root)
    return (root / "index.html").read_text()


class Editions(unittest.TestCase):
    def test_correcting_an_old_missing_child_report_cannot_promote_it(self):
        j = story("Mellunmäessä kadonnut lapsi löytyi", "2026-10-10T07:15:00Z",
                  status={"kind": "corrected", "at": "2026-12-15T04:30:00Z",
                          "note": "Vanhentunut havaintopyyntö poistettiin."})
        paper = editions.choose(unpack([j]), MORNING, 30)
        self.assertIsNone(paper.lead)
        self.assertIsNone(paper.change)

    def test_check_consumes_only_deployed_projection_without_touching_original(self):
        job = articles()[0]
        with tempfile.TemporaryDirectory() as tmp, database(tmp) as store:
            ident, _ = store.admit(json.loads(job["packet"]), job["created_at"])
            with store.db:
                store.db.execute("CREATE TABLE publications(job_id TEXT PRIMARY KEY, status TEXT)")
                store.db.execute("UPDATE jobs SET status='rendered',draft=?,review=? WHERE id=?",
                                 (job["draft"], job["review"], ident))
                store.db.execute("INSERT INTO publications VALUES (?,'deployed')", (ident,))
            update = json.loads(job["packet"])
            update["article_status"] = {"kind": "corrected", "at": "2026-12-15T04:30:00Z",
                                        "note": "Ajankohta korjattiin."}
            store.published_corrections = Mock(return_value={ident: (update, json.loads(job["draft"]))})
            editions.check(store, MORNING, None, state=tmp)
            editions.check(store, MORNING + timedelta(minutes=20), None, state=tmp)
            store.published_corrections.assert_called_once_with(tmp)
            check = json.loads(store.db.execute("SELECT evidence FROM edition_checks").fetchone()[0])
            self.assertEqual(check["change"], ident)
            self.assertNotIn("article_status", json.loads(store.get(ident)["packet"]))

    def test_helsinki_slot_transitions_winter_summer_and_dst(self):
        for day, utc in (("2026-12-15", 5), ("2026-06-17", 4),
                         ("2026-03-29", 4), ("2026-10-25", 5)):
            morning = timestamp(day + f"T{utc:02d}:00Z")
            afternoon = morning + timedelta(hours=9, minutes=30)
            self.assertIsNone(editions.slot(morning - timedelta(microseconds=1)))
            self.assertEqual(editions.slot(morning), morning)
            self.assertEqual(editions.slot(afternoon - timedelta(seconds=1)), morning)
            self.assertEqual(editions.slot(afternoon), afternoon)
        with self.assertRaises(ValueError):
            editions.slot(datetime(2026, 12, 14))

    def test_rendered_lead_only_moves_on_home_and_next_dates_need_two_sided_evidence(self):
        jobs = articles()
        links = paths(jobs)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = build(root, jobs, MORNING, MORNING.date() - timedelta(days=1))
            self.assertEqual(home.count('class="portal-lead lead-story'), 1)
            self.assertIn(f'id="front-lead-title"><a href="{links[2]}">', home)
            self.assertIn('portal-front-grid--image-free-lead', home)
            self.assertNotIn("Uusin juttu", home)
            self.assertIn("Määräpäivä&nbsp;<time datetime=\"2026-12-31\">31.12.2026", home)
            self.assertIn('href="/junavahti/">Junavahti: junien täsmällisyys 14.12.2026', home)
            latest = (root / "tuoreimmat/index.html").read_text()
            feed = (root / "rss.xml").read_text()
            for page in (latest, feed):
                self.assertEqual(sorted(links, key=page.index), links)
            def article(index):
                return (root / links[index].strip("/") / "index.html").read_text()
            climate = article(0)
            self.assertIn("Lue seuraavaksi", climate)
            self.assertGreaterEqual(climate.count('class="related-story'), 2)
            self.assertIn('href="/tuoreimmat/">Kaikki tuoreimmat uutiset</a>', climate)
            self.assertNotIn("ilmoittama julkaisupäivä", climate)
            inflation = article(2)
            self.assertIn(links[-1], inflation)
            self.assertIn('datetime="2026-12-17">17.12.2026', inflation)
            self.assertIn("Lähteen ilmoittama julkaisupäivä", inflation)
            self.assertNotIn("Seuraava tarkistus", inflation)
            self.assertIn('Sivulla kohta ”Vastaa kyselyyn”', article(1))
            train_context = article(3).split('<aside class="article-context"', 1)[1].split('</aside>')[0]
            self.assertIn('href="/junavahti/"', train_context)
            self.assertNotIn("14.12.2026", train_context)
            self.assertEqual(train_context.count("article-context__block--guides"), 1)
            same = build(root, jobs, AFTERNOON, MORNING.date() - timedelta(days=1))
            self.assertEqual(home, same)
            self.assertEqual(inflation, article(2))
            self.assertEqual(climate, article(0))

    def test_correction_is_a_real_change_and_does_not_replace_original_dates(self):
        jobs = articles()
        ident = jobs[2]["id"]
        links = paths(jobs)
        status = {"kind": "corrected", "at": "2026-12-15T14:17:00Z",
                  "note": "Kuukausimuutoksen vertailusarja on korjattu."}
        packet = json.loads(jobs[2]["packet"])
        jobs[2]["packet"] = json.dumps(dict(packet, article_status=status))
        self.assertIsNone(editions.choose(unpack(jobs), MORNING, 30).change)
        self.assertEqual(editions.choose(unpack(jobs), AFTERNOON, 30).change, (ident, status))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = build(root, jobs, AFTERNOON, None)
            self.assertIn('Korjattu <time datetime="2026-12-15T14:17:00Z">15.12. klo 16.17', home)
            self.assertIn(status["note"], home)
            self.assertNotIn(junavahti.PATH, home.split('id="front-guides-title">')[1].split("</ol>")[0])
            html = (root / links[2].strip("/") / "index.html").read_text()
            self.assertIn('datetime="2026-12-14T06:50:59Z"', html)
            self.assertIn("15.12.2026 klo 16.17", html)
            latest = (root / "tuoreimmat/index.html").read_text()
            self.assertLess(latest.index(links[0]), latest.index(links[2]))
            self.assertEqual((root / "rss.xml").read_text().count("<item>"), len(jobs))

    def test_due_date_must_be_clear_and_primary_cited_and_a_deadline_can_expire(self):
        jobs = articles()
        _, packet, draft, _ = unpack(jobs)[2]
        primary = packet["sources"][0]
        self.assertIsNone(consequence.milestone(primary, {"paragraphs": []}))
        draft["paragraphs"][0]["source_ids"] = ["B"]
        self.assertIsNone(consequence.milestone(primary, draft))
        for bad in ("Luku oli 17. joulukuuta.", "Julkaistaan 17. joulukuuta.",
                    "Lopulliset luvut julkaistaan 17. tammikuuta.",
                    "Lopulliset luvut julkaistaan 33.12.2026.",
                    "Lopulliset luvut julkaistaan 17.12.2026 tai 18.12.2026."):
            with self.subTest(bad=bad):
                self.assertIsNone(consequence.milestone(dict(primary, text=bad)))
        self.assertIsNone(editions.choose(unpack(jobs), timestamp("2026-12-31T22:00Z"), 30).deadline)

    def test_fourteen_checks_in_seven_days_preserve_evidence_and_surface_unresolved_revisions(self):
        jobs = articles()
        with tempfile.TemporaryDirectory() as tmp, database(tmp) as store:
            store.db.execute("CREATE TABLE publications(job_id TEXT PRIMARY KEY, status TEXT)")
            for job in jobs:
                ident, _ = store.admit(json.loads(job["packet"]), job["created_at"])
                with store.db:
                    store.db.execute("UPDATE jobs SET status='rendered',draft=?,review=? WHERE id=?",
                                     (job["draft"], job["review"], ident))
                    store.db.execute("INSERT INTO publications VALUES (?,'deployed')", (ident,))
            for day in range(7):
                for anchor in (MORNING, AFTERNOON):
                    now = anchor + timedelta(days=day)
                    stale = {"date": "2026-12-14"}
                    editions.check(store, now, stale)
                    editions.check(store, now + timedelta(minutes=15), stale)
            facts = [json.loads(row[0]) for row in store.db.execute("SELECT evidence FROM edition_checks ORDER BY slot")]
            self.assertEqual(len(facts), 14)
            self.assertEqual(facts[0], facts[1])
            self.assertEqual(facts[0]["lead"], jobs[2]["id"])
            self.assertEqual(facts[0]["deadline"], [jobs[1]["id"], "2026-12-31"])
            self.assertEqual(facts[0]["train_date"], "2026-12-14")
            self.assertIsNone(facts[2]["train_date"])
            self.assertEqual(facts[4]["due_revisions"], [[jobs[2]["id"], "2026-12-17"]])
            self.assertEqual(facts[6]["unresolved_revisions"], facts[4]["due_revisions"])
            self.assertTrue(all(row["change"] is None for row in facts))
            # A later typo correction cannot stand in for the Eurostat result.
            p = json.loads(jobs[2]["packet"])
            p["article_status"] = {"kind": "corrected", "at": "2026-12-22T04:30:00Z",
                                   "note": "Korjattu kirjoitusvirhe."}
            with store.db:
                store.db.execute("UPDATE jobs SET packet=? WHERE id=?", (json.dumps(p), jobs[2]["id"]))
            editions.check(store, MORNING + timedelta(days=7), None)
            last = json.loads(store.db.execute(
                "SELECT evidence FROM edition_checks ORDER BY slot DESC LIMIT 1").fetchone()[0])
            self.assertEqual(last["change"], jobs[2]["id"])
            self.assertEqual(last["unresolved_revisions"], facts[4]["due_revisions"])
