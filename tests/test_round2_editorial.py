"""Round 2 Workstream K: front-page lead ranking and editorial prompt contracts."""
import hashlib
import json
import unittest

from news_mvp import editions
from news_mvp.editorial import ROOT, digest, timestamp


DEC18 = timestamp("2026-12-18T13:45:00Z")  # Fri 18 Dec 2026 15:45 Europe/Helsinki
PROMPTS = ROOT / "prompts"
AMENDMENT_REVIEWER_SHA256 = "a7d3aa8c04407a746369cabf317142f25eabdc168e12ce88bfc8c311baaac494"


def _norm(text: str) -> str:
    return " ".join(text.casefold().split())


def _edition_article(name, provider, title, body, created, *, url=None, publisher=None,
                     story_key=None, prose=None):
    source_url = url or f"https://example.invalid/{name}"
    pub = publisher or {
        "stat": "Tilastokeskus",
        "valtioneuvosto": "Valtioneuvosto",
        "espoo": "Espoon kaupunki",
        "oulu": "Oulun kaupunki",
        "kuopio": "Kuopion kaupunki",
        "fmi-warnings": "Ilmatieteen laitos",
    }.get(provider, "Viranomainen")
    source = {
        "id": "A",
        "title": title,
        "url": source_url,
        "publisher": pub,
        "published_at": created,
        "text": body,
    }
    key = story_key or ("url:" + source_url)
    packet = {
        "sources": [source],
        "fixture": False,
        "story_key": key,
        "publication_basis": {
            "policy": "official-text-v1",
            "provider": provider,
            "source_sha256": digest(body),
            "source_fields_sha256": digest(source),
            "story_key": key,
        },
    }
    draft = {
        "title": title,
        "category": "Talous" if provider == "stat" else "Kotimaa",
        "summary": "Vahvistettu viranomaisuutinen.",
        "paragraphs": [
            {"text": prose or "Ensimmäinen kappale tuo uutta tietoa.", "source_ids": ["A"]},
            {"text": "Toinen kappale täsmentää vaikutusta.", "source_ids": ["A"]},
        ],
        "image": None,
    }
    review = {"approved": True, "draft_sha256": digest(draft), "reasons": ["Testi"]}
    job = {
        "id": digest(key),
        "created_at": created,
        "packet": json.dumps(packet),
        "draft": json.dumps(draft),
        "review": json.dumps(review),
    }
    return job, packet, draft, review


def _yellow_snow_advisory(created="2026-12-17T13:45:00Z", *, name="fmi-yellow-snow"):
    return _edition_article(
        name,
        "fmi-warnings",
        "Lumisade voi heikentää ajokeliä idässä sunnuntaina 20.12.",
        "Varoitustyyppi: Liikennesää. Vakavuus: Moderate. Väri: yellow. Varmuus: Possible.\n"
        "Alueet: Pohjois-Karjala, Etelä-Savo ja Pohjois-Savo.\n"
        "Keltainen liikennesää: Ajokeli on huono lumisateen vuoksi.\n"
        "Voimassa 20.12.2026 klo 00.00 (Suomen aika)–20.12.2026 klo 23.59 (Suomen aika).",
        created,
        url="https://www.ilmatieteenlaitos.fi/varoitukset",
        story_key=f"fmi-warning:2026-12-20:trafficWeather:Moderate:{name}",
    )


class Round2EditionLeadRankingTests(unittest.TestCase):
    def test_dec18_replay_public_debt_and_deficit_beat_24h_old_yellow_fmi_snow_advisory(self):
        yellow_snow = _yellow_snow_advisory("2026-12-17T13:45:00Z")
        public_debt = _edition_article(
            "stat-debt",
            "stat",
            "Suomen julkinen velka kasvoi 3,4 miljardia heinä–syyskuussa",
            "Julkisyhteisöjen sulautettu bruttovelka kasvoi 3,4 miljardia euroa kolmannella "
            "neljänneksellä ja oli 82,1 prosenttia suhteessa bruttokansantuotteeseen.",
            "2026-12-18T07:00:00Z",
        )
        deficit = _edition_article(
            "stat-deficit",
            "stat",
            "Julkisen talouden alijäämä 5,4 miljardia heinä–syyskuussa",
            "Julkisyhteisöjen alijäämä oli 5,4 miljardia euroa kolmannella neljänneksellä "
            "ja kasvoi vuodentakaisesta 0,9 miljardia euroa.",
            "2026-12-18T06:50:00Z",
        )

        # Regardless of list order, same-day national economic stories beat the 24h-old yellow advisory.
        self.assertEqual(
            editions.choose([public_debt, deficit, yellow_snow], DEC18, 30).lead,
            public_debt[0]["id"],
        )
        self.assertEqual(
            editions.choose([yellow_snow, deficit, public_debt], DEC18, 30).lead,
            public_debt[0]["id"],
        )
        self.assertEqual(
            editions.choose([yellow_snow, deficit], DEC18, 30).lead,
            deficit[0]["id"],
        )

        # Even a newer same-day routine yellow FMI warning loses to national debt/deficit news.
        newer_yellow = _yellow_snow_advisory("2026-12-18T12:00:00Z", name="fmi-yellow-newer")
        self.assertEqual(
            editions.choose([newer_yellow, public_debt], DEC18, 30).lead,
            public_debt[0]["id"],
        )
        self.assertEqual(
            editions.choose([newer_yellow, deficit], DEC18, 30).lead,
            deficit[0]["id"],
        )

    def test_expanded_national_macro_series_all_beat_newer_routine_yellow_fmi(self):
        newer_yellow = _yellow_snow_advisory("2026-12-18T12:00:00Z", name="fmi-yellow-macro")
        macro_titles = (
            "Suomen julkinen velka kasvoi 3,4 miljardia heinä–syyskuussa",
            "Julkisen velan kasvu jatkui kolmannella neljänneksellä",
            "Valtionvelka nousi 172 miljardiin euroon",
            "Julkisen talouden velkaantumisaste nousi syyskuussa",
            "Julkisen talouden alijäämä 5,4 miljardia heinä–syyskuussa",
            "Työttömyysaste nousi 8,9 prosenttiin marraskuussa",
            "Suomen BKT supistui 0,3 prosenttia kolmannella neljänneksellä",
            "Bruttokansantuote kääntyi loivaan kasvuun lokakuussa",
            "Vanhojen osakeasuntojen hinnat laskivat marraskuussa",
            "Palkkakehitys hidastui kolmannella neljänneksellä",
            "Ansiotasoindeksi nousi 2,8 prosenttia vuodentakaisesta",
            "Suomen kauppatase oli 310 miljoonaa euroa ylijäämäinen",
            "Kuluttajien luottamus pysyi heikkona joulukuussa",
        )
        for idx, title in enumerate(macro_titles):
            with self.subTest(title=title):
                macro = _edition_article(
                    f"macro-{idx}",
                    "stat",
                    title,
                    "Tilastokeskuksen mukaan muutos vuodentakaisesta jatkui.",
                    "2026-12-18T06:00:00Z",
                )
                self.assertEqual(
                    editions.choose([newer_yellow, macro], DEC18, 30).lead,
                    macro[0]["id"],
                )

    def test_severe_orange_and_red_fmi_warnings_still_beat_national_economic_stories(self):
        public_debt = _edition_article(
            "stat-debt-vs-severe",
            "stat",
            "Suomen julkinen velka kasvoi 3,4 miljardia heinä–syyskuussa",
            "Julkinen velka kasvoi 3,4 miljardia euroa kolmannella neljänneksellä.",
            "2026-12-18T07:00:00Z",
        )
        orange_fmi = _edition_article(
            "fmi-orange",
            "fmi-warnings",
            "Erittäin huono ajokeli perjantaina Uudellamaalla ja Pirkanmaalla",
            "Varoitustyyppi: Liikennesää. Vakavuus: Severe. Väri: orange.\n"
            "Oranssi liikennesää: Erittäin huono ajokeli.\n"
            "Voimassa 18.12.2026 klo 12.00 (Suomen aika)–18.12.2026 klo 23.00 (Suomen aika).",
            "2026-12-17T18:00:00Z",
            url="https://www.ilmatieteenlaitos.fi/varoitukset",
            story_key="fmi-warning:2026-12-18:trafficWeather:Severe",
        )
        red_fmi = _edition_article(
            "fmi-red",
            "fmi-warnings",
            "Vaaraa aiheuttava myrskytuuli länsirannikolla perjantaina",
            "Varoitustyyppi: Tuulivaroitus maa-alueille. Vakavuus: Extreme. Väri: red.\n"
            "Punainen tuulivaroitus: Erittäin vaarallinen myrsky.\n"
            "Voimassa 18.12.2026 klo 14.00 (Suomen aika)–18.12.2026 klo 23.00 (Suomen aika).",
            "2026-12-17T18:00:00Z",
            url="https://www.ilmatieteenlaitos.fi/varoitukset",
            story_key="fmi-warning:2026-12-18:wind:Extreme",
        )

        self.assertEqual(
            editions.choose([public_debt, orange_fmi], DEC18, 30).lead,
            orange_fmi[0]["id"],
        )
        self.assertEqual(
            editions.choose([public_debt, red_fmi], DEC18, 30).lead,
            red_fmi[0]["id"],
        )

    def test_ordinary_municipal_story_vs_routine_yellow_fmi_and_gov_decision_is_deterministic(self):
        yellow_snow = _yellow_snow_advisory("2026-12-17T13:45:00Z")
        ordinary_municipal = _edition_article(
            "oulu-kirjastot",
            "oulu",
            "Oulun kirjastojen joulun aukioloajat",
            "Oulun kirjastot palvelevat 23.12.2026 klo 9–16 ja ovat kiinni joulupyhinä.",
            "2026-12-18T08:00:00Z",
        )
        gov_decision = _edition_article(
            "gov-decision",
            "valtioneuvosto",
            "Hallitus päätti vuoden 2027 veromuutosten voimaantulosta",
            "Valtioneuvosto päätti asetuksen voimaantulosta 1.1.2027.",
            "2026-12-17T10:00:00Z",
        )
        local_deadline = _edition_article(
            "kuopio-survey",
            "kuopio",
            "Kuopio kysyy nuorilta kaupunkipuistosta",
            "Kysely on avoinna 31.12.2026 saakka. Vastaa kyselyyn.",
            "2026-12-17T10:00:00Z",
            prose="Kysely on avoinna 31.12.2026 saakka.",
        )

        # Within 36h, routine yellow FMI (2) deterministically outranks an ordinary municipal
        # story (0) regardless of list order...
        self.assertEqual(
            editions.choose([ordinary_municipal, yellow_snow], DEC18, 30).lead,
            yellow_snow[0]["id"],
        )
        self.assertEqual(
            editions.choose([yellow_snow, ordinary_municipal], DEC18, 30).lead,
            yellow_snow[0]["id"],
        )
        # ...but loses to government/EU decisions (4) and active local deadlines (5/7).
        self.assertEqual(
            editions.choose([yellow_snow, gov_decision], DEC18, 30).lead,
            gov_decision[0]["id"],
        )
        self.assertEqual(
            editions.choose([yellow_snow, local_deadline], DEC18, 30).lead,
            local_deadline[0]["id"],
        )
        # Once routine yellow FMI falls outside the 36h window relative to the newest article,
        # the fresh ordinary municipal story leads cleanly.
        stale_yellow = _yellow_snow_advisory("2026-12-16T10:00:00Z", name="fmi-yellow-stale")
        self.assertEqual(
            editions.choose([ordinary_municipal, stale_yellow], DEC18, 30).lead,
            ordinary_municipal[0]["id"],
        )


class Round2EditorialPromptContracts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.writer = (PROMPTS / "writer.md").read_text(encoding="utf-8")
        cls.reviewer = (PROMPTS / "reviewer.md").read_text(encoding="utf-8")
        cls.reviser = (PROMPTS / "reviser.md").read_text(encoding="utf-8")

    def test_rule_1_macro_numbers_anchored_with_source_scale_without_invention(self):
        for name, text in (("writer.md", self.writer), ("reviser.md", self.reviser)):
            cf = _norm(text)
            with self.subTest(prompt=name):
                self.assertIn("miljardeja euroja", cf)
                self.assertIn("osuus bkt:sta", cf)
                self.assertIn("muutos vuodentakaisesta", cf)
                self.assertIn("osuus kokonaisuudesta", cf)
                self.assertIn("keksimättä uusia lukuja", cf)

    def test_rule_2_headline_focus_concise_length_and_no_omnibus_or_subsector_dumps(self):
        writer_cf = _norm(self.writer)
        reviewer_cf = _norm(self.reviewer)
        reviser_cf = _norm(self.reviser)

        for name, cf in (("writer.md", writer_cf), ("reviewer.md", reviewer_cf),
                         ("reviser.md", reviser_cf)):
            with self.subTest(prompt=name):
                self.assertIn("4–7 lyhyttä kappaletta", cf)
                self.assertIn("otsikon aiheessa", cf)
                self.assertIn("sivupäätö", cf)
                self.assertIn("kaava-asi", cf)
                self.assertIn("alasektor", cf)

        # Reviewer flags omnibus agenda dumps under the fixable-rejection gate.
        gate_section = reviewer_cf.split('"approved": false, "fixable": true', 1)[1]
        self.assertIn("sivupäätösten", gate_section)
        self.assertIn("kaava-asioiden", gate_section)
        self.assertIn("otsikon ulkopuolisten alasektorien", gate_section)

    def test_rule_3_forbids_body_wide_summary_recycling_and_repeated_self_attribution(self):
        writer_cf = _norm(self.writer)
        reviewer_cf = _norm(self.reviewer)
        reviser_cf = _norm(self.reviser)

        for name, cf in (("writer.md", writer_cf), ("reviewer.md", reviewer_cf),
                         ("reviser.md", reviser_cf)):
            with self.subTest(prompt=name):
                self.assertIn("kappaleissa 2–4 ilman uutta tietoa", cf)
                self.assertIn('"uutistenlukijan laskelman mukaan"', cf)
                self.assertIn("enintään kerran", cf)

        gate_section = reviewer_cf.split('"approved": false, "fixable": true', 1)[1]
        self.assertIn("kappaleissa 2–4 ilman uutta tietoa", gate_section)
        self.assertIn('"uutistenlukijan laskelman mukaan"', gate_section)

    def test_rule_4_surfaces_concrete_reader_impact_without_invention(self):
        for name, text in (("writer.md", self.writer), ("reviser.md", self.reviser)):
            cf = _norm(text)
            with self.subTest(prompt=name):
                self.assertIn("milloin palvelu aukeaa", cf)
                self.assertIn("miten haetaan", cf)
                self.assertIn("mihin päivään mennessä", cf)
                self.assertIn("veronmaksajan tai kotitalouden arkeen", cf)
                self.assertIn("hallinnollise", cf)
                self.assertIn("älä kuitenkaan keksi vaikutusta, jota lähteessä ei ole", cf)

    def test_amendment_reviewer_prompt_sha256_is_untouched_and_prompt_sizes_bounded(self):
        actual_sha = hashlib.sha256((PROMPTS / "amendment_reviewer.md").read_bytes()).hexdigest()
        self.assertEqual(actual_sha, AMENDMENT_REVIEWER_SHA256)
        for name, text in (("writer.md", self.writer), ("reviewer.md", self.reviewer),
                           ("reviser.md", self.reviser)):
            with self.subTest(prompt=name):
                self.assertLess(len(text.encode("utf-8")), 20_000)


if __name__ == "__main__":
    unittest.main()
