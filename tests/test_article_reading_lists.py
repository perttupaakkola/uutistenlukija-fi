"""Publication-cost regression and bounded first-party reading lists."""
import json
import subprocess
import shutil
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch

from news_mvp import continuations, site, story_recommendations as recommendations
from tests.test_current_services import article


def row(title, day, category="Kotimaa", withdrawn=False, source=None):
    job = article(title, withdrawn=withdrawn, created=f"2026-12-{day:02d}T12:00:00+02:00")
    draft, packet = json.loads(job["draft"]), json.loads(job["packet"])
    draft["category"] = category
    if source:
        packet["sources"][0].update(source)
    job["packet"], job["draft"] = json.dumps(packet), json.dumps(draft)
    job["review"] = json.dumps({"approved": True, "draft_sha256": site.digest(draft), "reasons": ["test"]})
    return job


def unpack(jobs):
    return [(job, json.loads(job["packet"]), json.loads(job["draft"]), {}) for job in jobs]


def picks(current, jobs):
    rows = unpack(jobs)
    subjects = {j["id"]: continuations.subject(p, d) for j, p, d, _ in rows}
    job, packet, draft, _ = unpack([current])[0]
    return [entry[2]["id"] for entry in recommendations.rank(job, packet, draft, rows, subjects, site.story_title_key)]


class ArticleReadingLists(unittest.TestCase):
    @unittest.skipUnless(shutil.which("node"), "Node required for the first-party client")
    def test_latest_client(self):
        result = subprocess.run(["node", "tests/test_article_news.cjs"], cwd=site.ROOT,
                                text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_locality_topic_category_priority_and_minimum(self):
        current = row("Helsingin inflaatio kiihtyy", 20, "Talous")
        local = row("Helsingin uimahalli avataan", 1)
        topic = row("Inflaatio hidastuu", 19, "Talous")
        desk = row("Vienti kasvaa", 18, "Talous")
        unrelated = row("Tiede löytää hiukkasen", 17, "Tiede")
        jobs = [current, unrelated, desk, topic, local]
        self.assertEqual(picks(current, jobs), [j["id"] for j in (local, topic, desk)])
        self.assertEqual(picks(current, [current, unrelated]), [unrelated["id"]])
        other = row("Avaruusluotain saapuu perille", 16, "Tiede")
        self.assertEqual(len(picks(current, [current, unrelated, other])), 2)

    def test_strictly_earlier_distinct_nonwithdrawn_and_deterministic(self):
        current = row("Kirjasto avataan Helsingissä", 20)
        old = row("Koulu avataan Helsingissä", 18)
        duplicate = dict(old, id="f" * 64, created_at="2026-12-17T12:00:00+02:00")
        jobs = [current, old, duplicate, row("Puisto avataan Helsingissä", 21),
                row("Ranta avataan Helsingissä", 20), row("Katu avataan Helsingissä", 19, withdrawn=True)]
        self.assertEqual(picks(current, jobs), [old["id"]])
        self.assertEqual(picks(current, list(reversed(jobs))), picks(current, jobs))

    def test_recent_month_preferred_within_relevance_tier(self):
        current = row("Inflaatio kiihtyy", 20, "Talous")
        recent = row("Inflaatio hidastuu", 15, "Talous")
        old = row("Inflaatio nousi syyskuussa", 1, "Talous")
        old["created_at"] = "2026-09-01T10:00:00+02:00"
        self.assertEqual(picks(current, [old, recent, current]), [recent["id"], old["id"]])

    def test_units_and_months_do_not_manufacture_relevance(self):
        self.assertEqual(recommendations.terms({"title": "Inflaatio nousi prosenttiin marraskuussa"}), {"inflaatio"})
        self.assertEqual(recommendations.terms({"title": "Nuorten uutiset marraskuussa"}), set())
        self.assertEqual(recommendations.terms({"title": "EKP ja EU sekä Kela"}), {"ekp", "eu", "kela"})

    def test_reviewed_edges_are_ineligible_before_selecting_the_minimum(self):
        current = row("Helsingin uimahalli valmistuu", 20)
        earlier = [row(title, day) for title, day in (("Helsingin koulu avataan", 19),
                   ("Helsingin kirjasto valmistuu", 18), ("Vienti kasvaa", 17), ("Tiede etenee", 16))]
        rows = unpack([current, *earlier])
        subjects = {j["id"]: continuations.subject(p, d) for j, p, d, _ in rows}
        job, packet, draft, _ = rows[0]
        ranked = recommendations.rank(job, packet, draft, rows, subjects, site.story_title_key,
                                      {j["id"] for j in earlier[:2]})
        self.assertEqual([entry[2]["id"] for entry in ranked], [j["id"] for j in earlier[2:]])

    def test_expired_alerts_use_publication_anchor_and_kind(self):
        alert = row("Liikennetiedote Helsingissä", 18, source={
            "url": "https://tie.digitraffic.fi/api/test", "text": "Ilmoitettu päättymisaika: 18.12.2026 klo 14.00 (Suomen aika)."})
        warning = row("Säävaroitus Helsingissä", 18, source={
            "url": "https://www.ilmatieteenlaitos.fi/varoitukset", "text": "Voimassa 18.12.2026 klo 12.00 (Suomen aika)–18.12.2026 klo 14.00 (Suomen aika)."})
        regular = row("Helsingin kirjasto avautuu", 20)
        self.assertEqual(picks(regular, [regular, alert, warning]), [])
        traffic = row("Liikennetiedote: uusi katko Helsingissä", 20, source={"url": "https://tie.digitraffic.fi/api/test"})
        self.assertEqual(picks(traffic, [traffic, alert, warning]), [alert["id"]])

    def test_new_publication_changes_zero_older_article_bytes(self):
        jobs = [row(title, day) for day, title in enumerate((
            "Helsingin puisto kunnostetaan", "Helsingin koulu avataan", "Helsingin kirjasto laajenee",
            "Helsingin uimahalli valmistuu", "Helsingin satama kasvaa", "Helsingin liikenne muuttuu"), 10)]
        store = Mock()
        store.articles.return_value = jobs
        with tempfile.TemporaryDirectory() as work, patch.object(site, "ClockDateTime", wraps=datetime) as clock, \
                patch("news_mvp.release_contract.media"):
            clock.now.return_value = datetime.fromisoformat("2026-12-22T12:00:00+02:00")
            root = Path(work)
            site.render_site(store, root, public=True)
            before = {site.article_path(job): (root / site.article_path(job) / "index.html").read_bytes() for job in jobs}
            feed = (root / "mvp-assets/latest-stories.json").read_bytes()
            for path, content in before.items():
                text = content.decode()
                self.assertIn("Tuoreimmat uutiset", text)
                self.assertIn('href="/tuoreimmat/"', text)
                self.assertNotIn("Samasta osastosta", text)
                self.assertNotIn(f'href="/{path}"', text)
                self.assertEqual(text.count('data-latest-url='), 1)
                self.assertLessEqual(text.count('class="related-story"'), 3)
            newest = row("Helsingin museon peruskorjaus alkaa", 21)
            store.articles.return_value = [newest, *jobs]
            site.render_site(store, root, public=True)
            self.assertEqual([path for path, data in before.items() if (root / path / "index.html").read_bytes() != data], [])
            self.assertNotEqual((root / "mvp-assets/latest-stories.json").read_bytes(), feed)
            rows = json.loads((root / "mvp-assets/latest-stories.json").read_text())
            self.assertEqual(rows[0]["url"], "/" + site.article_path(newest))
            self.assertTrue(all({"title", "url", "date", "category"} <= set(r) <= {"title", "url", "date", "category", "thumbnail"} for r in rows))
            self.assertIn("max-age=0, must-revalidate", (root / "_headers").read_text())
            self.assertTrue((root / "mvp-assets/article-news.js").is_file())
            # Every thumbnail remains bound to its destination's actual hero.
            from news_mvp.release_contract import check_related_thumbnails
            for job in jobs:
                check_related_thumbnails((root / site.article_path(job) / "index.html").read_text(),
                    lambda href: (root / href.strip("/") / "index.html").read_text())


if __name__ == "__main__":
    unittest.main()
