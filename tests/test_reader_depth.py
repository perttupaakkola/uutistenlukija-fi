"""Contracts for the approved portal design and retained reader features."""

import hashlib
import unittest
from datetime import datetime, timedelta, timezone

from news_mvp import site


def story(index, category="Kotimaa"):
    identifier = hashlib.sha256(f"reader-depth:{index}".encode()).hexdigest()
    created = (datetime(2026, 10, 6, 12, tzinfo=timezone.utc)
               - timedelta(minutes=index)).isoformat()
    draft = {
        "title": f"Ajankohtainen uutinen numero {index}",
        "summary": f"Varmennettu tiivistelmä uutisesta {index}.",
        "category": category,
        "paragraphs": [{"text": "Ensimmäinen kappale."}, {"text": "Toinen kappale."}],
    }
    job = {"id": identifier, "created_at": created, "draft": draft}
    link = f"/uutiset/uutinen-{index}-{identifier[:12]}/"
    return job, draft, link, created, "", None, None


class ReaderDepthContracts(unittest.TestCase):
    def test_home_uses_fresh_sections_and_links_to_full_archive(self):
        items = [story(index, "Talous" if index % 2 else "Kotimaa") for index in range(14)]
        items = [(*row[:5], {"alt": "Tarkastettu kuva", "pixels": {"width": 600, "height": 400}},
                  "/mvp-assets/image.jpg") for row in items]
        text = site.listing_page_html(items, 1, 1, items,
                                      now=datetime(2026, 10, 6, 13, tzinfo=timezone.utc))
        self.assertIn("Uusimmat otsikot", text)
        self.assertEqual(text.count('<article class="portal-lead'), 1)
        self.assertEqual(text.count('<article class="portal-teaser'), site.HOMEPAGE_CENTER_ROWS)
        self.assertEqual(text.count('class="portal-news-section"'), 2)
        self.assertEqual(text.count(' portal-section-feature'), 2)
        self.assertNotIn("Kronologinen uutisvirta", text)
        self.assertIn('href="/tuoreimmat/">Kaikki uutiset aikajärjestyksessä', text)
        for item in items:
            self.assertIn(item[2], text)

    def test_category_uses_uniform_approved_archive_rows(self):
        items = [story(index, "Kulttuuri") for index in range(4)]
        text = site.category_page_body(
            "Kulttuuri", "Kulttuurin ajankohtaiset uutiset.", items,
            "Ei uutisia", total_count=4,
        )
        self.assertNotIn("portal-feed-item--featured", text)
        self.assertNotIn("Osaston uusin", text)
        self.assertNotIn("Uutisarkisto", text)
        self.assertEqual(text.count('<article class="portal-feed-item'), 4)
        self.assertIn('<header class="portal-list-header portal-list-header--kulttuuri"><h1>Kulttuuri</h1>', text)
        self.assertIn("4 juttua", text)

    def test_article_continuation_is_truthful_and_excludes_related_items(self):
        current = story(0, "Talous")
        related = story(1, "Talous")
        remaining = [story(index, "Talous" if index < 5 else "Kotimaa")
                     for index in range(2, 9)]
        candidates = [(item[0], {}, item[1], {})
                      for item in [current, related, *remaining]]
        text = site.article_context_html(current[0], current[1], candidates)
        self.assertNotIn("Samasta osastosta", text)
        self.assertNotIn(related[1]["title"], text)
        self.assertNotIn(current[1]["title"], text)
        self.assertNotIn('href="/uutiset/', text)
        self.assertEqual(text, "")  # The redundant category block was removed.
        self.assertEqual(text, site.article_context_html(current[0], current[1], candidates[1:]))

    def test_public_shell_and_article_exclude_removed_saved_story_controls(self):
        shell = site.page("Etusivu", "<p>Uutiset</p>", "/")
        private_shell = site.page("Esikatselu", "<p>Uutiset</p>")
        actions = site.article_actions_html(
            "/uutiset/esimerkki/", "Tiede", True, "Esimerkkiuutinen",
        )
        for text in (shell, private_shell, actions):
            self.assertNotIn("data-saved", text)
            self.assertNotIn("saved-stories", text)
            self.assertNotIn("Tallennetut", text)
            self.assertNotIn("Tallenna", text)
        self.assertIn('class="article-share"', actions)
        self.assertNotIn("Osaston uutiset:", actions)
        self.assertNotIn("Lue seuraavaksi tuoreimmat uutiset", actions)

    def test_phone_continuation_dom_follows_sources_without_duplication(self):
        reading = '<div class="article-reading-main"><div class="content">Body</div></div>'
        actions = '<nav class="article-actions">Actions</nav>'
        context = '<aside class="article-context"><span class="article-context__title">Next</span></aside>'
        afterword = '<div class="article-afterword"><section class="sources"><h2>Lähteet</h2></section></div>'
        text = f'<div class="article-reading-grid">{reading}{actions}{afterword}{context}</div>'
        self.assertLess(text.index('Body'), text.index('Actions'))
        self.assertLess(text.index('Actions'), text.index('<h2>Lähteet</h2>'))
        self.assertLess(text.index('<h2>Lähteet</h2>'), text.index('article-context__title'))
        self.assertEqual(text.count('article-context__title'), 1)

    def test_saved_story_script_is_removed(self):
        source = (site.ROOT / "static/portal.js").read_text()
        self.assertNotIn('uutistenlukija-saved-stories', source)
        self.assertNotIn('data-save-url', source)
        self.assertNotIn('data-saved-toggle', source)
        self.assertNotIn("fetch(", source)
        self.assertNotIn("XMLHttpRequest", source)


if __name__ == "__main__":
    unittest.main()
