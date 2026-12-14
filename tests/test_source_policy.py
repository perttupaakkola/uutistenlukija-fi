"""Network-free source, disclosure and public-link regression tests."""
from copy import deepcopy
from datetime import datetime, timezone
from html import escape
import unittest
from unittest.mock import patch

from news_mvp import guide_evidence, related, site, source_policy as policy, utility_guides
from news_mvp.editorial import digest, validate_packet
from news_mvp.image_wording import AI_ALT_PREFIX, AI_CAPTION, AI_CREDIT, AI_TERMS_URL
from news_mvp.release_contract import check_article, media

NOW = datetime(2026, 12, 14, 8, tzinfo=timezone.utc)


def evidence():
    a = {"id": "A", "title": "Kaupunki avaa kirjaston", "publisher": "Kaupunki",
         "published_at": NOW.isoformat(), "url": "https://kaupunki.fi/kirjasto",
         "text": "Kaupunki avaa kirjaston torstaina keskustassa. Kirjasto palvelee kaikkia lukijoita. " * 3}
    b = {"id": "B", "publisher": "yle.fi", "related": True, "published_at": NOW.isoformat(),
         "title": "Toimittajan oma otsikko", "url": "https://yle.fi/a/74-10012345",
         "text": ("Kaupungin kirjasto houkutteli satoja uteliaita jo ennen kuin ovet avattiin torstaina. "
                  "Toritapahtuma keräsi ennätysyleisön paikalle. Lähikaupan varasto tyhjeni kokonaan ennen iltaa. "
                  "Kahvilan yrittäjää odotti puolestaan aamun ensimmäinen pettymys. Tilaus toi 500 euroa.")}
    return {"story_key": "url:" + a["url"], "sources": [a, b], "fixture": False,
            "publication_basis": {"policy": "official-text-v1", "source_fields_sha256": digest(a),
                                  "related_sources": 1, "secondary_sha256": digest([b]),
                                  "source_policy_sha256": policy.decision_digest()}}


def story():
    return {"category": "Kotimaa", "title": "Kaupunki avaa kirjaston",
            "summary": "Kirjasto palvelee lukijoita keskustassa.",
            "paragraphs": [{"text": "Kaupungin mukaan kirjasto avaa ovensa torstaina keskustassa.",
                            "source_ids": ["A"]},
                           {"text": "Kirjasto palvelee kaikkia lukijoita.", "source_ids": ["A"]},
                           {"text": "Ylen mukaan paikalle saapui satoja ihmisiä.", "source_ids": ["B"]}]}


class SourcePolicy(unittest.TestCase):
    def test_writer_gets_a_single_fact_and_review_retains_original(self):
        packet = evidence()
        before = deepcopy(packet)
        validate_packet(packet, NOW)
        policy.check_copy(packet, story())
        view = policy.writer_view(packet)
        self.assertEqual(view["sources"][0], before["sources"][0])
        b = view["sources"][1]
        self.assertNotIn("title", b)
        self.assertIn(b["text"], before["sources"][1]["text"])
        self.assertEqual(b["text"].count("."), 1)
        self.assertEqual(b["attribution"], "Yle")
        self.assertEqual(before, packet)
        with self.assertRaisesRegex(ValueError, "cannot corroborate itself"):
            policy.check_sources({**packet, "sources": [packet["sources"][0],
                                 {**packet["sources"][1], "publisher": "Kaupunki"}]})
        packet["sources"][1]["text"] = "x" * 300
        self.assertEqual(len(policy.writer_view(packet)["sources"]), 1)

    def test_multiple_newsrooms_can_supply_an_attributed_secondary_fact_only(self):
        for domain, wording in (("yle.fi", "Yle kertoi"), ("hs.fi", "HS:n mukaan"),
                                ("is.fi", "Ilta-Sanomien mukaan"), ("iltalehti.fi", "Iltalehden mukaan"),
                                ("mtvuutiset.fi", "MTV Uutiset kertoo")):
            with self.subTest(domain=domain):
                packet, draft = evidence(), story()
                b = packet["sources"][1]
                b.update(url="https://" + domain + "/news/12345", publisher=domain)
                packet["publication_basis"]["secondary_sha256"] = digest([b])
                draft["paragraphs"][-1]["text"] = wording + " paikalla oli satoja ihmisiä."
                policy.check_copy(packet, draft)
                with self.assertRaises(ValueError):
                    policy.check_sources({"sources": [{**b, "id": "A", "related": False}]})
                draft["paragraphs"][-1]["source_ids"] = ["A"]
                with self.assertRaisesRegex(ValueError, "link:"):
                    policy.check_copy(packet, draft)

    def test_binding_and_first_release_are_fail_closed(self):
        for key in ("policy", "secondary_sha256", "related_sources", "source_fields_sha256", "source_policy_sha256"):
            packet = evidence()
            del packet["publication_basis"][key]
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_packet(packet, NOW)
        packet = evidence()
        packet["sources"][1]["publisher"] = "is.fi"
        with self.assertRaisesRegex(ValueError, "secondary"):
            policy.check_sources(packet)
        draft = story()
        draft["paragraphs"][-1]["text"] = "Paikalla oli satoja ihmisiä."
        with self.assertRaisesRegex(ValueError, "credit:"):
            media(evidence(), draft)

    def test_lead_majority_scope_credit_and_hidden_dependency(self):
        for reason, changes in (
                ("lead", {0: {"source_ids": ["A", "B"]}}),
                ("share", {2: {"text": "Yle kertoi " + "ennätyksestä " * 24}}),
                ("credit", {2: {"text": "Paikalla oli satoja ihmisiä."}}),
                ("scope", {2: {"text": "Yle kertoi avajaisista. Paikalla oli satoja ihmisiä."}}),
                ("repeat", {1: {"source_ids": ["B"], "text": "Yle uutisoi avajaisista."}}),
                ("link", {2: {"source_ids": ["A"]}})):
            draft = story()
            for index, fields in changes.items():
                draft["paragraphs"][index].update(fields)
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                policy.check_copy(evidence(), draft)
        for key in ("title", "summary"):
            draft = {**story(), key: "Kirjasto sai 500 euroa"}
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "core:B"):
                policy.check_copy(evidence(), draft)

    def test_uncited_close_wording_and_source_order(self):
        draft = story()
        draft["paragraphs"][1]["text"] = "Kirjasto houkutteli satoja uteliaita jo ennen kuin ovet avattiin torstaina."
        with self.assertRaisesRegex(ValueError, "close:B"):
            policy.check_copy(evidence(), draft)
        draft["paragraphs"] = [{"text": text, "source_ids": ["A"]} for text in
                               ("Kirjasto houkutteli satoja vieraita.",
                                "Toritapahtuma keräsi ennätysyleisön kaupungissa.",
                                "Myös lähikaupan varasto tyhjeni pian.")]
        with self.assertRaisesRegex(ValueError, "order:B"):
            policy.check_copy(evidence(), draft)

    def test_single_source_cannot_claim_unlinked_reporting_or_wire(self):
        packet, draft = evidence(), story()
        packet["sources"] = packet["sources"][:1]
        with self.assertRaisesRegex(ValueError, "Missing bound"):
            policy.check_sources(packet)
        packet.pop("publication_basis")
        draft["paragraphs"][-1]["source_ids"] = ["A"]
        with self.assertRaisesRegex(ValueError, "missing:yle.fi"):
            policy.check_copy(packet, draft)
        for credit in ("STT", "STT:n", "STT–AFP", "S\u200bTT", "FNB", "Suomen Tietotoimiston"):
            with self.subTest(credit=credit), self.assertRaises(ValueError):
                policy.check_sources({"sources": [{**packet["sources"][0], "byline": credit}]})
        self.assertFalse(policy.agency("Kela/FPA / STT Info"))

    def test_press_distribution_never_enters_as_related_or_as_company_feed(self):
        for url in ("https://stt.fi/uutinen", "https://www.sttinfo.fi/tiedote/1234",
                    "https://uutiset.stt.fi/abc", "https://yle.fi/uutiset/%53TT-uutiset"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                policy.check_search_url(url)
        a = {**evidence()["sources"][0], "url": "https://www.sttinfo.fi/tiedote/123",
             "publisher": "Kela/FPA / STT Info", "sttinfo_publisher_id": "69820426"}
        packet = {"sources": [a], "publication_basis": {"provider": "sttinfo"}}
        policy.check_sources(packet)
        with self.assertRaises(ValueError):
            policy.check_sources({**packet, "sources": [{**a, "url": a["url"] + "?publisherId=100"}]})
        for issuer in ("100", "69817828", "58817177", "69821063", None):
            with self.subTest(issuer=issuer), self.assertRaises(ValueError):
                policy.check_sources({**packet, "sources": [{**a, "sttinfo_publisher_id": issuer}]})

    def test_redirect_and_credit_beyond_excerpt_are_screened_before_extraction(self):
        url = "https://yle.fi/a/74-10012345"
        search = lambda *args: [{"url": url, "title": "Kirjaston avajaiset"}]
        for body, final in ((b"x " * 5000 + b" STT", url),
                            (b'<meta name="author" content="STT">', url),
                            (b"ok", "https://www.sttinfo.fi/tiedote/12345"),
                            (b"ok", "https://example.net/another-source")):
            with self.subTest(final=final), patch.object(related, "_fetch", return_value=(body, final)), \
                    patch.object(related, "extract_article_text", side_effect=AssertionError):
                self.assertEqual(related.find_related("Kirjasto avataan", "https://kaupunki.fi/news", search), [])
        with self.assertRaises(ValueError):
            related._Redirects().redirect_request(None, None, 301, "", {}, "https://wire.stt.fi/a")


class PublicEvidence(unittest.TestCase):
    def test_current_guides_and_changed_or_lost_sources(self):
        guides = utility_guides.guides(NOW)
        lucia = next(g for g in guides if "lucian-paiva" in g["path"])
        links = [row for row in guide_evidence.reviewed_links(lucia) if "yle.fi/" in row["url"]]
        self.assertEqual([row["credit"] for row in links], ["Svenska Ylen"] * 2)
        for changed in ("Svenska Yle", "uusi väite"):
            sections = [(title, part.replace("Svenska Ylen", changed)) for title, part in lucia["sections"]]
            with self.assertRaises(ValueError):
                guide_evidence.validate_guide({**lucia, "sections": sections})
        with self.assertRaises(ValueError):
            guide_evidence.validate_guide({**lucia, "sections": []})
        with self.assertRaises(ValueError):
            guide_evidence.validate_guide({**lucia, "source": "https://yle.fi/a/123"})

    def test_escaped_notice_and_report_route_use_existing_contact(self):
        status = {"kind": "corrected", "at": NOW.isoformat(), "note": "Oikaistu <a> & tieto"}
        page = site.corrections_page_body([({"id": "b" * 64, "draft": story()}, {"article_status": status},
                                            story(), {})])
        self.assertIn('href="/korjaukset/#ilmoita"', site.article_report_html())
        self.assertIn('id="ilmoita"', page)
        self.assertIn('href="/korjaukset/#ilmoita"', site.about_page_body())
        self.assertIn('href="/korjaukset/#ilmoita"', site.sources_page_body())
        self.assertIn(site.seo.BLUESKY_PROFILE, page)
        self.assertNotIn("mailto:", page)
        self.assertIn(escape(status["note"]), page)
        self.assertIn(escape(status["note"]), site.article_status_html(status))

    def test_compact_hero_credit_and_real_citation_destinations_are_bound(self):
        packet, draft = evidence(), story()
        sources = packet["sources"]
        image = {"generated": True, "alt": AI_ALT_PREFIX + "Avoin kirjaston ovi",
                 "caption": AI_CAPTION, "credit": AI_CREDIT, "license_url": AI_TERMS_URL,
                 "source_url": AI_TERMS_URL}
        draft["image"] = image
        hero = site.article_hero_figure(image, "/media/a.jpg")
        self.assertEqual(hero.count(AI_CREDIT), 1)
        self.assertNotIn(AI_CAPTION, hero)
        self.assertEqual(site.image_rights_html(image), "")
        body = "".join('<p>' + site._paragraph_text_html("", p, sources) +
                       ' <span class="citations"><a href="#lahde-' + str(k) + '">[' + str(k) +
                       ']</a></span></p>' for k, p in zip((1, 1, 2), draft["paragraphs"]))
        page = (hero + draft["title"] + draft["summary"] + body +
                "<ol>" + site.source_list_html(sources) + "</ol>")
        check_article(page, packet, draft)
        for changed in (page.replace(AI_CREDIT, "valokuva"), page.replace("#lahde-2", "#lahde-1"),
                        page.replace(AI_TERMS_URL, "/unrelated/") + AI_TERMS_URL,
                        page.replace(sources[1]["url"], sources[0]["url"]) + sources[1]["url"]):
            with self.assertRaises(ValueError):
                check_article(changed, packet, draft)


if __name__ == "__main__":
    unittest.main()
