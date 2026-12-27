"""Editorial prompt contract tests for Workstream B story quality safeguards."""
import hashlib
import unittest
from pathlib import Path

from news_mvp.editorial import ROOT

PROMPTS = ROOT / "prompts"
FMI_ATTRIBUTION = "Lähde: Ilmatieteen laitos, CC BY 4.0"
FINTRAFFIC_ATTRIBUTION = "Liikennetietojen lähde Fintraffic / digitraffic.fi, lisenssi CC 4.0 BY"
AMENDMENT_REVIEWER_SHA256 = "a7d3aa8c04407a746369cabf317142f25eabdc168e12ce88bfc8c311baaac494"


def _read(name: str) -> str:
    return (PROMPTS / name).read_text(encoding="utf-8")


def _norm(text: str) -> str:
    return " ".join(text.casefold().split())


class StoryQualityPromptContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.writer = _read("writer.md")
        cls.reviewer = _read("reviewer.md")
        cls.titler = _read("titler.md")
        cls.reviser = _read("reviser.md")

    def test_1_forbids_robotic_api_and_feed_version_narration(self):
        writer_cf = _norm(self.writer)
        reviewer_cf = _norm(self.reviewer)
        reviser_cf = _norm(self.reviser)

        for phrase in ("cap-varoituspäivityksen julkaisuaika", "vakavuusluokka kohtalainen",
                       "seitsemäs versio", "ensimmäinen tiedote julkaistiin minuuttia myöhemmin"):
            self.assertIn(phrase, writer_cf)
        self.assertIn("teknisiä metatietoja", writer_cf)

        self.assertIn("fixable: true", reviewer_cf)
        for phrase in ("seitsemäs versio", "ensimmäinen tiedote julkaistiin minuuttia myöhemmin",
                       "cap-päivitysaika", "teknisen metadatan selostaminen"):
            self.assertIn(phrase, reviewer_cf)

        self.assertIn("versionumeroiden", reviser_cf)
        self.assertIn("cap-metadatan", reviser_cf)

    def test_2_forbids_redundant_source_lines_and_raw_urls_while_keeping_fmi_fintraffic(self):
        # Required FMI and Fintraffic license attributions remain verbatim in writer & reviewer.
        for name, text in (("writer.md", self.writer), ("reviewer.md", self.reviewer)):
            with self.subTest(prompt=name):
                self.assertIn(FMI_ATTRIBUTION, text)
                self.assertIn(FINTRAFFIC_ATTRIBUTION, text)

        writer_cf = _norm(self.writer)
        reviewer_cf = _norm(self.reviewer)
        reviser_cf = _norm(self.reviser)

        self.assertIn('erillistä "lähde: ..." -riviä', writer_cf)
        self.assertIn("ainoat poikkeukset ovat ilmatieteen laitoksen ja fintrafficin", writer_cf)
        self.assertIn("https://", writer_cf)

        self.assertIn('erillinen "lähde: ..." -loppurivi', reviewer_cf)
        self.assertIn("muussa kuin ilmatieteen laitoksen tai fintrafficin jutussa", reviewer_cf)
        self.assertIn("https://", reviewer_cf)

        self.assertIn('erilliset "lähde: ..." -loppurivit', reviser_cf)
        self.assertIn("säilytä niiden pakolliset attribuutiot", reviser_cf)
        self.assertIn("https://", reviser_cf)

    def test_3_forbids_summary_to_first_paragraph_duplication(self):
        writer_cf = _norm(self.writer)
        reviewer_cf = _norm(self.reviewer)
        reviser_cf = _norm(self.reviser)

        self.assertIn("ensimmäinen kappale vie uutista eteenpäin", writer_cf)
        self.assertIn("älä toista summary-ingressin lauseita", writer_cf)

        self.assertIn("summary-ingressin ja ensimmäisen kappaleen", reviewer_cf)
        self.assertIn("toisto", reviewer_cf)

        self.assertIn("summary-ingressin ja ensimmäisen kappaleen toisto", reviser_cf)

    def test_4_forbids_multi_item_negative_fact_padding(self):
        writer_cf = _norm(self.writer)
        reviewer_cf = _norm(self.reviewer)
        reviser_cf = _norm(self.reviser)

        self.assertIn("tiedotteessa ei kerrota syytä, osallisia eikä arviota", writer_cf)
        self.assertIn("yksittäinen käytännön tieto on lukijalle välttämätön", writer_cf)

        self.assertIn('tiedotteessa ei kerrota x, y eikä z', reviewer_cf)
        self.assertIn("yksittäinen lukijalle olennainen käytännön puute", reviewer_cf)

        self.assertIn('"tiedotteessa ei kerrota" -täyteluettelot', reviser_cf)

    def test_5_forbids_brochure_copy_navigation_dumps_and_refines_reviewer_gate(self):
        writer_cf = _norm(self.writer)
        reviewer_cf = _norm(self.reviewer)
        reviser_cf = _norm(self.reviser)

        for phrase in ("kehittää omaa ilmaisuaan", "geopoliittisessa toimintaympäristössä",
                       "verkkosivuston valikko- tai aihealuerakenteita"):
            self.assertIn(phrase, writer_cf)

        # Minor stylistic clumsiness stays non-blocking, while clear contract violations block as fixable.
        self.assertIn("pelkkä lievästi kömpelö tyyli", reviewer_cf)
        self.assertNotIn("pelkkä kömpelö tyyli, virkakieli", reviewer_cf)
        self.assertIn('"approved": false, "fixable": true', reviewer_cf)
        self.assertIn("esite- tai mainoskieli", reviewer_cf)
        self.assertIn("valikkorakenteen luettelointi", reviewer_cf)

        self.assertIn("esite- ja mainoskieli", reviser_cf)
        self.assertIn("verkkosivuston valikkolistat", reviser_cf)

    def test_6_enforces_impact_first_concrete_headlines_and_finnish_inflection(self):
        for name, text in (("writer.md", self.writer), ("reviewer.md", self.reviewer),
                           ("titler.md", self.titler), ("reviser.md", self.reviser)):
            cf = _norm(text)
            with self.subTest(prompt=name):
                self.assertIn("konkreettinen paikka, toimija tai lukijavaikutus", cf)
                self.assertIn("keltainen liikennesäävaroitus", cf)
                self.assertIn("torniota", cf)
                self.assertIn("tornioa", cf)

        for name, text in (("writer.md", self.writer), ("titler.md", self.titler)):
            cf = _norm(text)
            with self.subTest(prompt=name):
                self.assertIn("huono ajokeli torstaina 16 alueella", cf)
                self.assertIn("1.–10.1.", cf)
                self.assertIn("tammikuussa", cf)

    def test_7_a_grave_event_is_news_after_the_disruption_is_over(self):
        # 26-27 Dec 2026: the writer declined a fatal crash and a hospital fire as "ended disruptions".
        for name, text in (("writer.md", self.writer), ("reviewer.md", self.reviewer)):
            cf = _norm(text)
            with self.subTest(prompt=name):
                self.assertIn("ks. vakavat tapahtumat", cf)
                self.assertIn("kuolemaan tai vakavaan loukkaantumiseen johtanut onnettomuus", cf)
                self.assertIn("arvail", cf)
                self.assertIn("tahallisuutta", cf)
                self.assertIn("kotipaik", cf)

    def test_preserves_existing_editorial_source_title_and_no_disclaimer_contracts(self):
        # Title budgets & output shape
        for name, text in (("writer.md", self.writer), ("reviewer.md", self.reviewer),
                           ("titler.md", self.titler), ("reviser.md", self.reviser)):
            with self.subTest(prompt=name):
                self.assertIn("60", text)
                self.assertLess(len(text.encode("utf-8")), 20_000)
        self.assertIn('"title"', self.titler)

        # No-disclaimer & uncertainty preservation
        writer_cf = self.writer.casefold()
        self.assertIn("älä lisää otsikkoon tai summary-ingressiin tekoälyä", writer_cf)
        self.assertIn("säilytä lähteiden epävarmuudet", writer_cf)

        # Source-policy & ePressi/STT Info rules preserved
        for name, text in (("writer.md", self.writer), ("reviewer.md", self.reviewer)):
            with self.subTest(prompt=name):
                self.assertIn("STT Info- tai ePressi-tiedote", text)
                self.assertIn("related-lähteitä", text)
                self.assertIn("STT:n aineisto", text)
        self.assertIn("related-lähteitä", self.reviser)
        self.assertIn("STT:n aineistoa", self.reviser)

        # Pinned amendment reviewer prompt is untouched
        actual_sha = hashlib.sha256((PROMPTS / "amendment_reviewer.md").read_bytes()).hexdigest()
        self.assertEqual(actual_sha, AMENDMENT_REVIEWER_SHA256)


if __name__ == "__main__":
    unittest.main()
