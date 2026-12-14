"""A current date by itself does not make an article a good match."""
import unittest
from datetime import datetime

from news_mvp import continuations, services, site, utility_guides


class TimelyGuidesContext(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        now = datetime.fromisoformat("2026-12-14T12:00+02:00")
        cls.guides = utility_guides.guides(now)
        cls.events = {guide["path"]: utility_guides.guide_events(guide) for guide in cls.guides}

    def render(self, title, when="2026-12-14T12:00+02:00"):
        now = datetime.fromisoformat(when)
        catalogue = services.catalogue(now, self.guides, self.events)
        draft = {"category": "Kulttuuri", "title": title}
        subject = continuations.subject({}, draft)
        service = continuations.match_service(subject, services.current(catalogue))
        return site.article_context_html({"id": "x"}, draft, [], service=service, now=now)

    def test_only_one_specific_service_even_without_other_articles(self):
        body = self.render("Vihdin uudenvuoden ilotulitukset vahvistuivat")
        self.assertIn('href="/oppaat/uudenvuoden-ilotulitukset-2026/"', body)
        self.assertEqual(body.count('href="/oppaat/'), 1)
        self.assertIn('href="/oppaat/kunnallisvero-2027/"', self.render("Vihti nostaa kunnallisveroa 2027"))

    def test_expired_place_or_year_never_promoted(self):
        title = "Raaseporin Lucia vierailee museossa"
        self.assertIn("lucian-paiva", self.render(title, "2026-12-22T21:59+00:00"))
        self.assertEqual(self.render(title, "2026-12-22T22:00+00:00"), "")
        self.assertEqual(self.render("Vihdin uudenvuoden ilotulitukset 2025"), "")
        self.assertEqual(self.render("Helsingin Lucia-kulkue päättyi", "2026-12-22T12:00+02:00"), "")

    def test_no_promotion_for_a_weak_match(self):
        for title in ("Espoon ilmasto on lämmennyt kaksi astetta", "Vihdin kirjasto uudistuu",
                      "Tampereen jouluvalot syttyivät", "Helsingin junat vaihtavat väriä"):
            with self.subTest(title=title):
                self.assertEqual(self.render(title), "")

    def test_clock_stops_at_helsinki_midnight(self):
        title = "Kellojen siirto vaikuttaa junaliikenteeseen"
        self.assertIn("kellojen-siirto", self.render(title, "2026-10-25T21:59:59+00:00"))
        self.assertEqual(self.render(title, "2026-10-25T22:00:00+00:00"), "")


if __name__ == "__main__":
    unittest.main()
