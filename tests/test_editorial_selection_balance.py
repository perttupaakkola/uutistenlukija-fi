"""Editorial selection balance: transport expiry, scoring hierarchy, leads and brief traffic."""
import json
import unittest
from datetime import timedelta

from news_mvp import consequence, data_sources, editions
from news_mvp.editorial import digest, timestamp


NOW = timestamp("2026-12-17T05:00:00Z")  # Thu 17 Dec 2026 07:00 Europe/Helsinki


def official_packet(name, provider, title, body, published=NOW, *, url=None, publisher=None, story_key=None):
    source_url = url or f"https://example.invalid/{name}"
    pub = publisher or {
        "stat": "Tilastokeskus",
        "espoo": "Espoon kaupunki",
        "oulu": "Oulun kaupunki",
        "helsinki": "Helsingin kaupunki",
        "kuopio": "Kuopion kaupunki",
        "fmi-warnings": "Ilmatieteen laitos",
        "fintraffic-traffic": "Fintraffic / Digitraffic",
    }.get(provider, "Toimisto")
    source = {
        "id": "A",
        "title": title,
        "url": source_url,
        "publisher": pub,
        "published_at": published.isoformat(),
        "text": body,
    }
    key = story_key or ("url:" + source_url)
    return {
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


def edition_row(name, provider, title, body, created, *, url=None, publisher=None, story_key=None, prose=None):
    pkt = official_packet(
        name, provider, title, body, timestamp(created),
        url=url, publisher=publisher, story_key=story_key,
    )
    draft = {
        "title": title,
        "category": "Kotimaa",
        "summary": "Vahvistettu tieto.",
        "paragraphs": [
            {"text": prose or "Ensimmäinen kappale.", "source_ids": ["A"]},
            {"text": "Toinen kappale.", "source_ids": ["A"]},
        ],
        "image": None,
    }
    review = {"approved": True, "draft_sha256": digest(draft), "reasons": ["Testi"]}
    job = {
        "id": digest(pkt["story_key"]),
        "created_at": created,
        "packet": json.dumps(pkt),
        "draft": json.dumps(draft),
        "review": json.dumps(review),
    }
    return job, pkt, draft, review


def fintraffic_accident_text(started_fi, version_fi=None, *, kind="ACCIDENT_REPORT",
                             effects="Yksi ajokaista suljettu", comment="Liikenneonnettomuus.",
                             end_fi=None):
    version_fi = version_fi or started_fi
    lines = [
        "Tie 3, Hämeenkyrö. Liikennetiedote.",
        "Sijainti: Tie 3 välillä Tampere - Vaasa, Hämeenkyrö.",
        f"Tiedotteen versio: 1. Tiedotetyyppi: {kind}. Lähettäjä: Fintraffic Tieliikennekeskus.",
        f"Julkaistu {started_fi} (Suomen aika); viimeisin versio {version_fi} (Suomen aika).",
        f"Tilanne alkaa {started_fi} (Suomen aika).",
    ]
    if end_fi:
        lines.append(f"Ilmoitettu päättymisaika: {end_fi} (Suomen aika).")
    lines.append(f"Liikennevaikutukset: {effects}.")
    if comment:
        lines.append(f"Kuvaus: {comment}")
    return "\n".join(lines)


class TransportExpiryTests(unittest.TestCase):
    def test_open_ended_fintraffic_accident_expires_after_four_hours(self):
        published = timestamp("2026-12-16T15:24:00Z")  # 17:24 Helsinki
        body = fintraffic_accident_text("16.12.2026 klo 17.24")
        pkt = official_packet(
            "hameenkyro", "fintraffic-traffic",
            "Tie 3, Hämeenkyrö. Liikennetiedote.", body, published,
            url="https://tie.digitraffic.fi/api/traffic-message/v1/messages/GUID50474999",
            story_key="fintraffic-traffic:GUID50474999",
        )
        source = pkt["sources"][0]

        self.assertFalse(consequence.expired_transport(source, published + timedelta(hours=2)))
        self.assertFalse(consequence.expired_transport(source, published + timedelta(hours=4)))
        self.assertTrue(consequence.expired_transport(source, published + timedelta(hours=4, minutes=1)))
        self.assertTrue(consequence.expired_transport(source, NOW))  # Thu 07:00 Helsinki (+13h36m)

        morning_decision = consequence.assess(pkt, NOW)
        self.assertFalse(morning_decision.eligible)
        self.assertEqual(morning_decision.rejection, "expired-disruption")

    def test_open_ended_accident_cannot_become_morning_edition_lead(self):
        accident = edition_row(
            "hameenkyro", "fintraffic-traffic",
            "Tie 3, Hämeenkyrö: yksi ajokaista suljettu",
            fintraffic_accident_text("16.12.2026 klo 17.24"),
            "2026-12-16T15:24:00Z",
            url="https://tie.digitraffic.fi/api/traffic-message/v1/messages/GUID50474999",
            story_key="fintraffic-traffic:GUID50474999",
        )
        civic = edition_row(
            "oulu-kirjastot", "oulu",
            "Oulun kirjastojen joulun aukioloajat",
            "Oulun kirjastot palvelevat 23.12.2026 klo 9–16 ja ovat suljettuina 24.–26.12.2026.",
            "2026-12-16T10:00:00Z",
        )
        edition = editions.choose([accident, civic], NOW, 30)
        self.assertEqual(edition.lead, civic[0]["id"])
        self.assertNotEqual(edition.lead, accident[0]["id"])

    def test_explicit_end_time_and_multiday_closures_and_non_traffic_articles(self):
        published = timestamp("2026-12-16T08:00:00Z")
        with_end = {
            "title": "Tie 4, Jyväskylä. Liikennetiedote.",
            "published_at": published.isoformat(),
            "text": fintraffic_accident_text("16.12.2026 klo 10.00", end_fi="16.12.2026 klo 18.00"),
        }
        # Explicit end time takes precedence over the 4h open-ended rule.
        self.assertFalse(consequence.expired_transport(with_end, published + timedelta(hours=6)))
        self.assertTrue(consequence.expired_transport(with_end, timestamp("2026-12-16T16:00:00Z")))

        multiday = {
            "title": "Tie 51, Kirkkonummi. Liikennetiedote.",
            "published_at": published.isoformat(),
            "text": fintraffic_accident_text(
                "16.12.2026 klo 10.00", kind="GENERAL",
                effects="Tie on suljettu liikenteeltä",
                comment="Silta korjataan ja tie on suljettu 16.–20.12.2026.",
            ),
        }
        self.assertFalse(consequence.expired_transport(multiday, NOW))

        train_story = {
            "title": "Lähijunien täsmällisyys parani marraskuussa",
            "published_at": published.isoformat(),
            "publisher": "Tilastokeskus",
            "text": "Tiedot perustuvat Fintrafficin avoimeen rautatiedataan.",
        }
        self.assertFalse(consequence.expired_transport(train_story, NOW))

        # Scheduled future start uses the latest of published_at and Tilanne alkaa.
        scheduled = {
            "title": "Tie 3, Hämeenkyrö. Liikennetiedote.",
            "published_at": timestamp("2026-12-16T08:00:00Z").isoformat(),
            "text": fintraffic_accident_text("16.12.2026 klo 18.00", version_fi="16.12.2026 klo 10.00"),
        }
        # 2h after start (18:00Z = 20:00 Helsinki) -> still active; 4h01m after start -> expired.
        self.assertFalse(consequence.expired_transport(scheduled, timestamp("2026-12-16T18:00:00Z")))
        self.assertTrue(consequence.expired_transport(scheduled, timestamp("2026-12-16T20:01:00Z")))


class PreviewAndScoringBalanceTests(unittest.TestCase):
    def test_preview_prioritizes_civic_deadlines_and_stats_above_routine_traffic(self):
        inflation = {"provider": "stat", "url": "https://stat.fi/fi/julkaisu/a",
                     "_headline": "Inflaatio kiihtyi 2,4 prosenttiin marraskuussa"}
        enrollment = {"provider": "espoo", "url": "https://www.espoo.fi/fi/uutiset/2026/12/esiopetus",
                      "_headline": "Ilmoittautuminen esiopetukseen ja 1. luokalle alkaa tammikuussa"}
        severe_fmi = {"provider": "fmi-warnings", "url": "https://www.ilmatieteenlaitos.fi/varoitukset",
                      "story_key": "fmi-warning:2026-12-17:wind:Severe"}
        yellow_fmi = {"provider": "fmi-warnings", "url": "https://www.ilmatieteenlaitos.fi/varoitukset",
                      "story_key": "fmi-warning:2026-12-17:trafficWeather:Moderate"}
        stat_general = {"provider": "stat", "url": "https://stat.fi/fi/julkaisu/b",
                        "_headline": "Teollisuuden uudet tilaukset kasvoivat lokakuussa"}
        oulu_hours = {"provider": "oulu", "url": "https://www.ouka.fi/uutiset/kirjastojen-joulun-aukioloajat",
                      "_headline": "Oulun kirjastojen joulun aukioloajat"}
        traffic = {"provider": "fintraffic-traffic",
                   "url": "https://tie.digitraffic.fi/api/traffic-message/v1/messages/GUID50475000",
                   "story_key": "fintraffic-traffic:GUID50475000"}
        modis = {"family": "nasa-modis", "url": "https://modis.gsfc.nasa.gov/gallery/individual.php?db_date=2026-12-17"}

        self.assertEqual(consequence.preview(inflation), 4)
        self.assertEqual(consequence.preview(enrollment), 4)
        self.assertEqual(consequence.preview(severe_fmi), 4)
        self.assertEqual(consequence.preview(yellow_fmi), 3)
        self.assertEqual(consequence.preview(stat_general), 3)
        self.assertEqual(consequence.preview(oulu_hours), 3)
        self.assertEqual(consequence.preview(traffic), 2)
        self.assertEqual(consequence.preview(modis), 0)
        self.assertGreater(consequence.preview(enrollment), consequence.preview(traffic))
        self.assertGreater(consequence.preview(stat_general), consequence.preview(traffic))
        self.assertGreater(consequence.preview(oulu_hours), consequence.preview(traffic))

    def test_single_lane_accident_scores_below_inflation_enrollment_and_orange_warning(self):
        single_lane = official_packet(
            "lane", "fintraffic-traffic",
            "Tie 3, Hämeenkyrö. Liikennetiedote.",
            fintraffic_accident_text("17.12.2026 klo 06.30"),
            NOW - timedelta(minutes=30),
            url="https://tie.digitraffic.fi/api/traffic-message/v1/messages/GUID50475001",
            story_key="fintraffic-traffic:GUID50475001",
        )
        whole_road = official_packet(
            "closed", "fintraffic-traffic",
            "Tie 16, Lapua. Liikennetiedote.",
            fintraffic_accident_text(
                "17.12.2026 klo 06.30", kind="GENERAL",
                effects="Tie on suljettu liikenteeltä; Tapahtumapaikalla on käytössä kiertotie",
                comment="Kiertotie käytössä.",
            ),
            NOW - timedelta(minutes=30),
            url="https://tie.digitraffic.fi/api/traffic-message/v1/messages/GUID50475002",
            story_key="fintraffic-traffic:GUID50475002",
        )
        inflation = official_packet(
            "stat-cpi", "stat",
            "Inflaatio oli 2,1 prosenttia marraskuussa 2026",
            "Kuluttajahintojen vuosimuutos oli 2,1 prosenttia marraskuussa. "
            "Edellisvuodesta asumisen kustannukset nousivat 3,4 prosenttia.",
            NOW,
        )
        enrollment = official_packet(
            "espoo-edu", "espoo",
            "Ilmoittautuminen esiopetukseen ja ensimmäiselle luokalle alkaa tammikuussa",
            "Espoossa esiopetukseen ja perusopetuksen 1. luokalle ilmoittaudutaan 13.–26.1.2027 "
            "sähköisessä asiointipalvelussa. Iltapäivätoimintaan haetaan 1.–15.2.2027.",
            NOW,
        )
        orange_fmi = official_packet(
            "fmi-orange", "fmi-warnings",
            "Liikennesää torstaina: Uusimaa ja Varsinais-Suomi",
            "Varoitustyyppi: Liikennesää. Vakavuus: Severe. Väri: orange. "
            "Alueet: Uusimaa ja Varsinais-Suomi.\n"
            "Oranssi liikennesää: Erittäin huono ajokeli. "
            "Voimassa 17.12.2026 klo 06.00 (Suomen aika)–17.12.2026 klo 18.00 (Suomen aika).",
            NOW,
            url="https://www.ilmatieteenlaitos.fi/varoitukset",
            story_key="fmi-warning:2026-12-17:trafficWeather:Severe",
        )
        yellow_fmi = official_packet(
            "fmi-yellow", "fmi-warnings",
            "Liikennesää torstaina: Uusimaa, Pirkanmaa sekä 2 muuta aluetta",
            "Varoitustyyppi: Liikennesää. Vakavuus: Moderate. Väri: yellow. "
            "Alueet: Uusimaa, Pirkanmaa, Kanta-Häme ja Päijät-Häme.\n"
            "Keltainen liikennesää: Ajokeli on huono. "
            "Voimassa 17.12.2026 klo 06.00 (Suomen aika)–17.12.2026 klo 18.00 (Suomen aika). "
            "Varoituksessa ilmoitettu tyypillinen vaikutus: Vaarallinen liikenteelle.",
            NOW,
            url="https://www.ilmatieteenlaitos.fi/varoitukset",
            story_key="fmi-warning:2026-12-17:trafficWeather:Moderate",
        )

        d_lane = consequence.assess(single_lane, NOW)
        d_closed = consequence.assess(whole_road, NOW)
        d_cpi = consequence.assess(inflation, NOW)
        d_edu = consequence.assess(enrollment, NOW)
        d_orange = consequence.assess(orange_fmi, NOW)
        d_yellow = consequence.assess(yellow_fmi, NOW)

        self.assertTrue(d_lane.eligible)
        self.assertEqual(d_lane.total, 5)
        self.assertEqual(d_closed.total, 7)
        self.assertEqual(d_orange.total, 7)
        self.assertEqual(d_yellow.total, 5)
        self.assertTrue(d_cpi.eligible)
        self.assertTrue(d_edu.eligible)
        self.assertGreater(d_cpi.total, d_lane.total)
        self.assertGreater(d_edu.total, d_lane.total)
        self.assertGreater(d_orange.total, d_lane.total)
        self.assertGreater(d_orange.total, d_yellow.total)

    def test_municipal_service_and_enrollment_stories_admitted_while_fluff_stays_held(self):
        espoo_multi = official_packet(
            "espoo-multi", "espoo",
            "Ilmoittautuminen esiopetukseen ja ensimmäiselle luokalle",
            "Huoltajat ilmoittavat lapsen esiopetukseen 13.–26.1.2027 Wilmassa. "
            "Ensimmäiselle luokalle ilmoittaudutaan samana aikana ja koulukuljetusta haetaan 28.2.2027 mennessä.",
            NOW,
        )
        # milestone() stays strict on multi-date text, while assess() admits it.
        self.assertIsNone(consequence.milestone(espoo_multi["sources"][0]))
        d_espoo = consequence.assess(espoo_multi, NOW)
        self.assertTrue(d_espoo.eligible)
        self.assertGreaterEqual(d_espoo.total, 6)

        espoo_short_dates = official_packet(
            "espoo-short", "espoo",
            "Ilmoittautuminen esiopetukseen alkaa tammikuussa",
            "Esiopetukseen ilmoittaudutaan 13.–26.1. sähköisessä asiointipalvelussa.",
            NOW,
        )
        self.assertTrue(consequence.assess(espoo_short_dates, NOW).eligible)

        oulu_library = official_packet(
            "oulu-lib", "oulu",
            "Oulun kirjastojen joulun ja vuodenvaihteen aukioloajat",
            "Oulun kaupunginkirjaston toimipisteet palvelevat 23.12.2026 klo 9–16 "
            "ja ovat suljettuina 24.–26.12.2026. Omatoimikirjastot ovat käytössä kirjastokortilla.",
            NOW,
        )
        d_lib = consequence.assess(oulu_library, NOW)
        self.assertTrue(d_lib.eligible)
        self.assertGreaterEqual(d_lib.total, 5)

        oulu_library_schedule_only = official_packet(
            "oulu-lib-hours", "oulu",
            "Oulun kirjastojen joulun poikkeusaukioloajat",
            "Kirjastot ovat avoinna 23.12.2026 klo 9–16 ja suljettuina 24.–26.12.2026.",
            NOW,
        )
        d_lib_sched = consequence.assess(oulu_library_schedule_only, NOW)
        self.assertTrue(d_lib_sched.eligible)
        self.assertGreaterEqual(d_lib_sched.total, 5)

        stat_prose = official_packet(
            "stat-orders", "stat",
            "Teollisuuden uudet tilaukset kasvoivat lokakuussa",
            "Tilaukset kasvoivat 2,5 prosenttia vuoden takaisesta ja 1,1 prosenttia edelliskuukaudesta.",
            NOW,
        )
        d_stat = consequence.assess(stat_prose, NOW)
        self.assertTrue(d_stat.eligible)
        self.assertGreaterEqual(d_stat.total, 5)

        oulu_restore = official_packet(
            "oulu-restore", "oulu",
            "Oulun sähköisiä palveluja palautettu käyttöön",
            "Oulun kaupungin kirjastopalvelu on jälleen käytössä ja asukkaat voivat asioida "
            "verkkopalvelussa. Osa sähköisistä palveluista on yhä poissa käytöstä, ja palauttaminen jatkuu.",
            NOW,
        )
        d_restore = consequence.assess(oulu_restore, NOW)
        self.assertEqual(d_restore.rejection, "")
        self.assertTrue(d_restore.eligible)
        self.assertGreaterEqual(d_restore.total, 5)

        kruunuvuorenranta = official_packet(
            "helsinki-kvr", "helsinki",
            "Kruunuvuorenrannan rakentaminen ja uusia asuntoja vuonna 2027",
            "Helsinki rakentaa Kruunuvuorenrantaan 1 200 uutta asuntoa vuonna 2027. "
            "Alueen katutyöt alkavat 15.1.2027, ja rakentamiseen investoidaan 45 miljoonaa euroa.",
            NOW,
        )
        d_kvr = consequence.assess(kruunuvuorenranta, NOW)
        self.assertTrue(d_kvr.eligible)
        self.assertGreaterEqual(d_kvr.total, 5)

        budget = official_packet(
            "espoo-budget", "espoo",
            "Espoon kaupunginvaltuusto hyväksyi vuoden 2027 talousarvion",
            "Kaupunginvaltuusto hyväksyi 14.12.2026 vuoden 2027 talousarvion. "
            "Investointeihin varataan 240 miljoonaa euroa ja päätös tulee voimaan 1.1.2027.",
            NOW,
        )
        d_budget = consequence.assess(budget, NOW)
        self.assertTrue(d_budget.eligible)
        self.assertGreaterEqual(d_budget.total, 5)

        # Negative cases: fluff, speeches, ceremonies, vague future plans, ended glitches.
        negatives = [
            official_packet(
                "speech", "helsinki",
                "Pormestari piti joulupuheen kaupungintalolla",
                "Pormestari kiitti kaupunkilaisia ja henkilöstöä kuluneesta vuodesta 16.12.2026.",
                NOW,
            ),
            official_packet(
                "ceremony", "kuopio",
                "Vuoden kulttuuripalkinto luovutettiin juhlatilaisuudessa",
                "Palkinto jaettiin perinteisessä gaalassa 16.12.2026.",
                NOW,
            ),
            official_packet(
                "vague-lib", "espoo",
                "Kalajärven kirjastoa uudistetaan vuonna 2027",
                "Kaupunki kertoo aikataulusta myöhemmin.",
                NOW,
            ),
            official_packet(
                "stub-edu", "espoo",
                "Ilmoittautuminen esiopetukseen",
                "",
                NOW,
            ),
            official_packet(
                "ended-road", "vantaa",
                "Liikennehaitta on ohi ja tie on jälleen avoinna",
                "Liikenne sujuu jälleen normaalisti.",
                NOW,
            ),
        ]
        for pkt in negatives:
            with self.subTest(story=pkt["story_key"]):
                self.assertFalse(consequence.assess(pkt, NOW).eligible)


class EditionLeadPromotionTests(unittest.TestCase):
    def test_yellow_fmi_does_not_beat_inflation_while_orange_fmi_still_wins(self):
        inflation = edition_row(
            "inflation", "stat",
            "Inflaatio kiihtyi 3,2 prosenttiin marraskuussa",
            "Kuluttajahintojen vuosimuutos oli 3,2 prosenttia.",
            "2026-12-16T08:00:00Z",
        )
        yellow_fmi = edition_row(
            "yellow", "fmi-warnings",
            "Liikennesää torstaina: Uusimaa ja Pirkanmaa",
            "Varoitustyyppi: Liikennesää. Vakavuus: Moderate. Väri: yellow.\n"
            "Keltainen liikennesää: Ajokeli on huono. "
            "Voimassa 17.12.2026 klo 06.00 (Suomen aika)–17.12.2026 klo 18.00 (Suomen aika). "
            "Varoituksessa ilmoitettu tyypillinen vaikutus: Vaarallinen liikenteelle.",
            "2026-12-17T04:00:00Z",
            url="https://www.ilmatieteenlaitos.fi/varoitukset",
            story_key="fmi-warning:2026-12-17:trafficWeather:Moderate",
        )
        orange_fmi = edition_row(
            "orange", "fmi-warnings",
            "Oranssi myrskyvaroitus torstaina: Uusimaa ja Varsinais-Suomi",
            "Varoitustyyppi: Tuulivaroitus maa-alueille. Vakavuus: Severe. Väri: orange.\n"
            "Oranssi tuulivaroitus: Vaarallinen myrsky. "
            "Voimassa 17.12.2026 klo 06.00 (Suomen aika)–17.12.2026 klo 18.00 (Suomen aika).",
            "2026-12-17T04:00:00Z",
            url="https://www.ilmatieteenlaitos.fi/varoitukset",
            story_key="fmi-warning:2026-12-17:wind:Severe",
        )

        self.assertEqual(editions.choose([yellow_fmi, inflation], NOW, 30).lead, inflation[0]["id"])
        self.assertEqual(editions.choose([orange_fmi, inflation], NOW, 30).lead, orange_fmi[0]["id"])

    def test_single_lane_and_major_traffic_lead_weights(self):
        fresh_lane = edition_row(
            "fresh-lane", "fintraffic-traffic",
            "Tie 3, Hämeenkyrö: yksi ajokaista suljettu",
            fintraffic_accident_text("17.12.2026 klo 06.30"),
            "2026-12-17T04:30:00Z",
            url="https://tie.digitraffic.fi/api/traffic-message/v1/messages/GUID50475010",
            story_key="fintraffic-traffic:GUID50475010",
        )
        fresh_closed = edition_row(
            "fresh-closed", "fintraffic-traffic",
            "Tie 4, Jyväskylä: tie suljettu liikenteeltä",
            fintraffic_accident_text(
                "17.12.2026 klo 06.30", kind="GENERAL",
                effects="Tie on suljettu liikenteeltä",
                comment="Kiertotie käytössä.",
            ),
            "2026-12-17T04:30:00Z",
            url="https://tie.digitraffic.fi/api/traffic-message/v1/messages/GUID50475011",
            story_key="fintraffic-traffic:GUID50475011",
        )
        aging_closed = edition_row(
            "aging-closed", "fintraffic-traffic",
            "Tie 4, Jyväskylä: tie suljettu liikenteeltä",
            fintraffic_accident_text(
                "17.12.2026 klo 03.30", kind="GENERAL",
                effects="Tie on suljettu liikenteeltä",
                comment="Kiertotie käytössä.",
            ),
            "2026-12-17T01:30:00Z",
            url="https://tie.digitraffic.fi/api/traffic-message/v1/messages/GUID50475012",
            story_key="fintraffic-traffic:GUID50475012",
        )
        yellow_fmi = edition_row(
            "yellow", "fmi-warnings",
            "Liikennesää torstaina: Uusimaa",
            "Varoitustyyppi: Liikennesää. Vakavuus: Moderate. Väri: yellow.\n"
            "Voimassa 17.12.2026 klo 06.00 (Suomen aika)–17.12.2026 klo 18.00 (Suomen aika).",
            "2026-12-17T04:00:00Z",
            url="https://www.ilmatieteenlaitos.fi/varoitukset",
            story_key="fmi-warning:2026-12-17:trafficWeather:Moderate",
        )
        inflation = edition_row(
            "inflation", "stat",
            "Inflaatio kiihtyi 3,2 prosenttiin marraskuussa",
            "Kuluttajahintojen vuosimuutos oli 3,2 prosenttia.",
            "2026-12-16T08:00:00Z",
        )
        budget = edition_row(
            "budget", "espoo",
            "Espoon talousarvio 2027 hyväksyttiin",
            "Talousarvio tulee voimaan 1.1.2027.",
            "2026-12-16T12:00:00Z",
        )

        # Fresh single-lane traffic (importance 2) and routine yellow FMI (2) tie on weight
        # (newer wins), and both lose to municipal budget (5).
        self.assertEqual(editions.choose([fresh_lane, yellow_fmi], NOW, 30).lead, fresh_lane[0]["id"])
        self.assertEqual(editions.choose([fresh_lane, budget], NOW, 30).lead, budget[0]["id"])
        self.assertEqual(editions.choose([yellow_fmi, budget], NOW, 30).lead, budget[0]["id"])
        # Fresh (<3h) whole-road closure gets importance 5: beats yellow FMI (2) but not inflation (6).
        self.assertEqual(editions.choose([fresh_closed, yellow_fmi], NOW, 30).lead, fresh_closed[0]["id"])
        self.assertEqual(editions.choose([fresh_closed, inflation], NOW, 30).lead, inflation[0]["id"])
        # Whole-road closure older than 3h (3.5h old, not yet expired) drops to importance 2:
        # loses to older budget (5) and to newer yellow FMI (2).
        self.assertEqual(editions.choose([aging_closed, budget], NOW, 30).lead, budget[0]["id"])
        self.assertEqual(editions.choose([aging_closed, yellow_fmi], NOW, 30).lead, yellow_fmi[0]["id"])


class SignificantTrafficFilterTests(unittest.TestCase):
    def _row(self, *, duration_minutes=30, road=1, kind="GENERAL",
             features=("Ajokaista suljettu",), comment="Nostotyö rampilla.",
             severity=()):
        start = timestamp("2026-12-16T10:00:00Z")
        end = start + timedelta(minutes=duration_minutes) if duration_minutes is not None else None
        return {
            "situation_id": "GUID50474923",
            "kind": kind,
            "version": 1,
            "release": start,
            "published": start,
            "title": f"Tie {road}, Espoo. Liikennetiedote.",
            "sender": "Fintraffic Tieliikennekeskus",
            "location": f"Tie {road}, Espoo.",
            "road": road,
            "features": list(features),
            "comment": comment,
            "additional": "",
            "start": start,
            "end": end,
            "duration": None,
            "severity": set(severity),
        }

    def test_brief_ramp_or_lane_closures_are_filtered_out(self):
        self.assertFalse(data_sources._significant_traffic(self._row(duration_minutes=15)))
        self.assertFalse(data_sources._significant_traffic(self._row(duration_minutes=30)))
        self.assertFalse(data_sources._significant_traffic(self._row(duration_minutes=60)))
        self.assertTrue(data_sources._significant_traffic(self._row(duration_minutes=61)))
        self.assertTrue(data_sources._significant_traffic(self._row(duration_minutes=None)))

    def test_brief_disruption_still_admitted_for_severe_multi_or_whole_road_closure(self):
        self.assertTrue(data_sources._significant_traffic(
            self._row(duration_minutes=30, severity={"HIGHEST"})))
        self.assertTrue(data_sources._significant_traffic(
            self._row(duration_minutes=30, comment="Usean ajoneuvon ketjukolari.")))
        self.assertTrue(data_sources._significant_traffic(
            self._row(duration_minutes=30, features=("Tie on suljettu liikenteeltä",))))
        self.assertTrue(data_sources._significant_traffic(
            self._row(duration_minutes=30, features=("Liikenne on pysähtynyt",))))


if __name__ == "__main__":
    unittest.main()
