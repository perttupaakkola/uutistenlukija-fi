"""Offline gate and clock replay. No feeds, models, real settings or publisher."""
import json
import subprocess
import tempfile
import unittest
from contextlib import ExitStack, nullcontext
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

from news_mvp import consequence, explainers, live, selection
from news_mvp.editorial import ModelUnavailable, digest, timestamp
from news_mvp.store import database


REPLAY = json.loads((Path(__file__).parent / "fixtures/edition_december.json").read_text())
CONFIG = {"backend": "hermes", "enabled": True, "max_new_per_day": 5, "max_attempts": 3,
          "discovery": {"family": "news-reviewed-v2", "max_candidates": 5},
          "max_source_age_hours": 48, "illustrations": False, "authorization_mode": "steady_state"}
BASE = timestamp("2026-12-14T10:00:00Z")
INFLATION = ("Inflaatio 3,2 % marraskuussa 2026",
             "Kuluttajahintojen vuosimuutos oli 3,2 %. Kuukausimuutos oli -0,1 %. "
             "Eurostat julkaisee marraskuun lopulliset yhdenmukaistetut kuluttajahintaindeksit 17. joulukuuta.")
KUOPIO = ("Kansallisen kaupunkipuiston kysely nuorille avoinna",
          "Kysely on avoinna 31.12.2026 saakka. Vastaaminen vie 3–5 minuuttia. Vastaa kyselyyn.")


def packet(name, provider, title, body, published=BASE):
    url = "https://example.invalid/" + name
    publisher = {"kuopio": "Kuopion kaupunki", "vantaa": "Vantaan kaupunki"}.get(provider, "Toimisto")
    source = {"id": "A", "title": title, "url": url, "publisher": publisher,
              "published_at": published.isoformat(), "text": body}
    return {"sources": [source], "fixture": False, "story_key": "url:" + url,
            "publication_basis": {"policy": "official-text-v1", "provider": provider,
                                  "source_sha256": digest(body), "source_fields_sha256": digest(source)}}


def replay_packet(row):
    when, ident, provider, title, body, *published = row
    return packet(ident, provider, title, body, timestamp(published[0] if published else when))


class LocalState(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.store = stack.enter_context(database(self.root))
        self.config = dict(CONFIG, state_dir=self.root)
        self.store.db.execute("CREATE TABLE publications(job_id TEXT PRIMARY KEY, status TEXT)")
        self.store.db.commit()
        self.stack = stack

    def add(self, name, when, fixture=False, status="rejected"):
        record = packet(str(name), "stat", *INFLATION)
        record["fixture"] = fixture
        ident, _ = self.store.admit(record, when.isoformat())
        with self.store.db:
            self.store.db.execute("UPDATE jobs SET status=? WHERE id=?", (status, ident))
        return ident

    def stub_tick(self, now=BASE):
        def replace(path, **kw):
            return self.stack.enter_context(patch(path, **kw))
        replace("news_mvp.live.load_config", return_value=self.config)
        replace("news_mvp.live.time.time", return_value=now.timestamp())
        replace("news_mvp.live.single_tick", return_value=nullcontext(True))
        replace("news_mvp.live.guard")
        replace("news_mvp.live.ensure_table")
        replace("news_mvp.live.database", return_value=nullcontext(self.store))
        replace("news_mvp.live.unresolved_site_refreshes", return_value=[])
        replace("news_mvp.live.publish", side_effect=AssertionError("publisher"))
        replace("news_mvp.live.tick", side_effect=AssertionError("writer"))
        replace("news_mvp.live._related_searcher", side_effect=AssertionError("web search"))
        replace("news_mvp.live.hermes_model", side_effect=AssertionError("model"))
        return replace


class Admission(LocalState):
    def test_calendar_reserve_and_utc_rolling_across_dst(self):
        for cutoff in ("2026-03-29T12:00Z", "2026-10-25T13:00Z", "2026-12-10T13:00Z"):
            with self.subTest(cutoff=cutoff):
                self.store.db.execute("DELETE FROM jobs")
                now = timestamp(cutoff)
                for i in range(3):
                    self.add(i, (now - timedelta(hours=i+1)).astimezone(consequence.HELSINKI))
                self.add("fixture", now - timedelta(minutes=45), fixture=True)
                self.assertFalse(selection.available(self.store, CONFIG, now.timestamp() - 0.001))
                self.assertFalse(live.daily_cap_reached(self.store, CONFIG, now.timestamp() - 0.001))
                self.assertTrue(selection.available(self.store, CONFIG, now.timestamp()))
                self.add(4, now - timedelta(hours=17), status="failed")
                self.add(5, now - timedelta(hours=24) + timedelta(microseconds=1))
                self.assertTrue(live.daily_cap_reached(self.store, CONFIG, now.timestamp()))
                self.assertFalse(live.daily_cap_reached(self.store, CONFIG, now.timestamp() + 1))

    def test_four_day_replay_and_late_contenders(self):
        self.assertEqual(len(REPLAY), 20)
        sequence = [(timestamp(row[0]), row[1], replay_packet(row)) for row in REPLAY]
        # All 20 observed admissions preceded 15.00. Stress the same dates with
        # extra viable releases on both sides of the cutoff, including midnight.
        for day in range(10, 14):
            for hour in (0, 3, 5, 12, 13, 14, 16, 20, 22):
                now = datetime(2026, 12, day, hour, tzinfo=timezone.utc)
                ident = "synthetic-" + now.isoformat()
                p = packet(ident, "stat", *INFLATION, now)
                p.update(issue_id=ident, effective_date=now.date().isoformat(), place="Suomi")
                sequence.append((now, ident, p))
        originals = {row[1] for row in REPLAY}
        decisions = {ident: consequence.assess(p, now) for now, ident, p in sequence if ident in originals}
        self.assertEqual(decisions["c4436a12e9f4"].rejection, "ended-disruption")
        self.assertEqual(decisions["f534d62d263d"].rejection, "sensitive-or-unverified")
        self.assertEqual(decisions["f73cfb7f9988"].rejection, "sensitive-or-unverified")
        # Since 25 Dec 2026 a police operation in a public place (Oodi, 10 Dec) is news again.
        self.assertTrue(decisions["b153771ef671"].eligible)
        self.assertEqual(sum(d.eligible for d in decisions.values()), 5)
        self.assertTrue(decisions["0cd7076314ca"].eligible)
        self.assertTrue(decisions["be5cb41ec613"].eligible)
        self.assertTrue(decisions["3ae2f57e8f33"].eligible)
        admitted, events = [], set()
        for when, ident, p in sorted(sequence):
            decision = consequence.assess(p, when, events)
            if not decision.eligible or not selection.available(self.store, CONFIG, when.timestamp()):
                continue
            self.store.admit(p, when.isoformat())
            if decision.event:
                events.add(decision.event)
            admitted.append(when)
            self.assertLessEqual(sum(t > when - timedelta(hours=24) for t in admitted), 5)
            self.assertGreaterEqual(decision.total, 5)
            self.assertTrue(decision.consequence and decision.addition[0] and decision.follow_up)
        local = [t.astimezone(consequence.HELSINKI) for t in admitted]
        self.assertGreaterEqual(len(admitted), 16)
        self.assertTrue(any(t.hour >= 15 for t in local))
        for day in set(t.date() for t in local):
            self.assertLessEqual(sum(t.date() == day and t.hour < 15 for t in local), 3)

    def test_event_identity_is_independent_of_issuer_or_ingest_day(self):
        first = replay_packet(REPLAY[16])
        second = replay_packet(REPLAY[19])
        key = ("vantaa", "bus-worksite-pit", "2026-12-12")
        self.assertEqual(consequence.event_key(first), key)
        self.assertEqual(consequence.event_key(second), key)
        self.store.admit(first, REPLAY[16][0])
        _, events = selection.inventory(self.store)
        self.assertEqual(consequence.assess(second, BASE, events).rejection, "duplicate-event")
        self.assertNotEqual(consequence.event_key(dict(second, place="Espoo")), key)
        self.assertNotEqual(consequence.event_key(dict(second, effective_date="2026-12-12T22:00Z")), key)
        self.assertIsNone(consequence.event_key(packet("unknown", "stat", second["sources"][0]["title"], "")))
        for place, title in (("Espoo", "Vesikatko Espoossa 17.12.2026"),
                             ("Espoo", "Espoon vedenjakelu keskeytyy 17.12.2026")):
            p = packet(title, "stat", title, "")
            self.assertEqual(consequence.event_key(p), (place.casefold(), "water-outage", "2026-12-17"))

    def test_no_candidate_gets_through_without_a_primary_comparison(self):
        p = packet("one", "stat", *INFLATION)
        good = consequence.assess(p, BASE)
        self.assertTrue(good.eligible)
        self.assertEqual(good.follow_up, "revision 2026-12-17")
        for score, reason in (good.audience, good.pressure, good.addition, good.action):
            self.assertIn(score, (0, 1, 2))
            self.assertTrue(reason)
        p["sources"][0]["url"] = "https://yle.fi/a/unverified"
        self.assertEqual(consequence.assess(p, BASE).rejection, "unverified-primary")
        p = packet("notice", "stat", INFLATION[0], "Tiedot julkaistiin.")
        self.assertFalse(consequence.assess(p, BASE).eligible)
        self.assertFalse(consequence.assess(packet("no", "kuopio", *KUOPIO),
                                           timestamp("2026-12-31T22:00Z")).eligible)
        self.assertFalse(consequence.assess(replay_packet(REPLAY[1]), timestamp("2026-12-11T22:00Z")).eligible)

    def test_national_decision_needs_a_material_applicable_change_even_without_personal_action(self):
        title = "Eduskunta hyväksyi lain"
        proposal = packet("act", "valtioneuvosto", title, "Laki tulee voimaan 1.1.2027.")
        decision = consequence.assess(proposal, BASE)
        self.assertTrue(decision.eligible)
        self.assertEqual(decision.total, 5)
        self.assertEqual(decision.action[0], 0)
        self.assertIn("public-interest", decision.consequence)
        self.assertFalse(consequence.assess(packet("speech", "valtioneuvosto", title,
                                                  "Asiasta keskusteltiin."), BASE).eligible)

    def test_held_explainer_signals_stop_before_search(self):
        headlines = [{"title": row[3], "url": "https://example.invalid/" + row[1]}
                     for row in REPLAY if row[2] == "explainer"]
        self.assertEqual(explainers.pick_topics(headlines, lambda *args: self.fail("unexpected search")), [])

    def test_full_and_reserved_ticks_skip_search_collect_and_discovery(self):
        self.config["explainers"] = {"enabled": True}
        replace = self.stub_tick()
        def watched(config, **options):
            # Only the press-wire watch may read a feed here: it fetches no release page.
            if options != {"watch_only": True}:
                raise AssertionError("feed")
            return []
        replace("news_mvp.live.discover", side_effect=watched)
        replace("news_mvp.live.collect", side_effect=AssertionError("collector"))
        for i in range(3):
            self.add(i, BASE - timedelta(hours=i + 1))
        self.assertEqual(live._live_tick("unused")["status"], "idle")
        for i in (3, 4):
            self.add(i, BASE - timedelta(hours=i + 1))
        self.assertEqual(live._live_tick("unused")["status"], "idle")
        self.assertEqual(self.store.db.execute("SELECT COUNT(*) FROM edition_checks").fetchone()[0], 1)
        self.assertEqual(self.store.db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 5)

    def test_recovery_and_due_service_precede_any_new_work_even_at_five(self):
        self.config["frontpage_snapshots"] = True
        replace = self.stub_tick()
        replace("news_mvp.frontpage.refresh")
        replace("news_mvp.junavahti.refresh", return_value={"date": "2026-12-13"})
        replace("news_mvp.junavahti_release.due", return_value=True)
        refresh = replace("news_mvp.publish.site_refresh", return_value={"status": "dispatched"})
        replace("news_mvp.live.discover", side_effect=AssertionError("feed"))
        for i in range(5):
            ident = self.add(i, BASE - timedelta(minutes=i+1))
        with patch("news_mvp.backfill.pending", return_value=[{"job_id": ident}]), \
                patch.object(live, "publish", return_value={"status": "reconciling"}):
            self.assertEqual(live._live_tick("unused")["status"], "reconciling")
            refresh.assert_not_called()
        self.assertEqual(live._live_tick("unused")["status"], "junavahti_refresh")
        refresh.assert_called_once()
        with patch("news_mvp.junavahti_release.due", return_value=False), \
                patch.object(live, "_advance_job", return_value={"status": "resuming"}) as resume:
            for status in ("approved", "rendered"):
                with self.store.db:
                    self.store.db.execute("UPDATE jobs SET status=?, draft=?, review=? WHERE id=?",
                                          (status, '{"title":"Testi"}', '{"approved":true}', ident))
                self.assertEqual(live._live_tick("unused")["status"], "resuming")
                self.assertEqual(resume.call_args.args[1]["id"], ident)

    def test_rank_then_ingest_only_one_with_persistent_reasons_and_holds(self):
        replace = self.stub_tick()
        by_key = {p["story_key"]: p for p in (packet("thin", "stat", INFLATION[0], "Ei vertailua."),
                    packet("local", "helsinki", "Kirjasto avataan", "Kirjastossa voi lainata kirjoja."),
                    packet("winner", "kuopio", *KUOPIO), replay_packet(REPLAY[12]))}
        recipes = [{"family": "finnish-official", "url": p["sources"][0]["url"],
                    "_headline": p["sources"][0]["title"], "story_key": key} for key, p in by_key.items()]
        replace("news_mvp.live.discover", return_value=recipes)
        collect = replace("news_mvp.live.collect", side_effect=lambda r, state: (by_key[r["story_key"]], {}))
        def admit(config, p, now):
            self.assertEqual(now, BASE)
            ident, added = self.store.admit(p, now.isoformat())
            return {"id": ident, "admitted": added}
        ingest = replace("news_mvp.live.ingest", side_effect=admit)
        replace("news_mvp.live._advance_job", return_value={"status": "one"})
        self.assertEqual(live._live_tick("unused")["status"], "one")
        self.assertEqual(collect.call_count, 3)
        ingest.assert_called_once()
        self.assertTrue(ingest.call_args.args[1]["story_key"].endswith("winner"))
        choices = self.store.db.execute("SELECT url,outcome,detail FROM editorial_selection").fetchall()
        self.assertEqual(sorted(r["outcome"] for r in choices), ["admitted", "candidate", "held", "held"])
        decision = json.loads(next(r["detail"] for r in choices if r["outcome"] == "admitted"))
        self.assertEqual(decision["follow_up"], "deadline 2026-12-31")
        self.assertEqual(decision["score"], 6)
        self.assertTrue(decision["consequence"])
        self.assertEqual(self.store.db.execute("SELECT count(*) FROM collection_failures").fetchone()[0], 0)

    def read_round(self, model_call, *others):
        """One round in which no word rule finds a story."""
        self.config['story_reader'] = {'enabled': True}
        replace = self.stub_tick()
        radar = packet("radar", "valtioneuvosto", "Suomi hankkii droonintorjuntatutkia",
                       "Puolustusministeri on valtuuttanut Puolustusvoimat hankkimaan uuden tutkajärjestelmän.")
        replace("news_mvp.live.discover", return_value=[
            {"family": "finnish-official", "url": p["sources"][0]["url"], "provider": "valtioneuvosto",
             "_headline": p["sources"][0]["title"], "story_key": p["story_key"]} for p in (*others, radar)])
        by_key = {p["story_key"]: p for p in (*others, radar)}
        replace("news_mvp.live.collect", side_effect=lambda r, state: (by_key[r["story_key"]], {}))
        def admit(config, p, now):
            ident, added = self.store.admit(p, now.isoformat())
            return {"id": ident, "admitted": added}
        ingest = replace("news_mvp.live.ingest", side_effect=admit)
        replace("news_mvp.live._advance_job", return_value={"status": "one"})
        finish = replace("news_mvp.live._finish", side_effect=lambda *a: {"status": "idle", "errors": list(a[4])})
        model = Mock(timeout=480)
        model.call.side_effect = model_call
        live.hermes_model.side_effect = None
        live.hermes_model.return_value = model
        return live._live_tick("unused"), ingest, model

    def test_a_release_no_rule_understands_is_read_in_the_same_round(self):
        result, ingest, model = self.read_round(lambda role, request: {"readings": [
            {"n": 1, "verdict": "news", "reach": 2, "urgency": 1, "usefulness": 1, "status": "new", "sensitive": [],
             "language": "fi", "already_told": False, "quote": "valtuuttanut Puolustusvoimat hankkimaan uuden",
             "why": "Defence purchase"}]})
        self.assertEqual(result["status"], "one")
        ingest.assert_called_once()
        self.assertEqual(model.timeout, 150)
        detail = json.loads(self.store.db.execute(
            "SELECT detail FROM editorial_selection WHERE outcome='admitted'").fetchone()[0])
        self.assertEqual(detail["consequence"], "Story reader: Defence purchase")

    def test_a_strong_story_its_daily_limit_refuses_does_not_silence_the_reader(self):
        # 1 Jan 2027, 06:47 UTC: Kela's breach kept the reader out, then lost to the breach limit itself.
        kela = packet("kela", "valtioneuvosto",
                      "Kelan sisäiseen tietojärjestelmään tehty tietomurto – henkilöstön tietoja vaarantunut",
                      "Kelan sisäiseen tietojärjestelmään on kohdistunut tietomurto, jonka seurauksena henkilökunnan "
                      "tietoja on vaarantunut ja tietoja on voinut vuotaa ulkopuoliselle taholle. Murto koskee noin "
                      "8 000 kelalaista. Kela on tehnyt asiasta rikosilmoituksen ja ilmoituksen tietosuojavaltuutetulle.")
        decision = consequence.assess(kela, BASE)
        self.assertGreaterEqual(decision.total, 7)
        reading = lambda role, request: {"readings": [
            {"n": 1, "verdict": "news", "reach": 2, "urgency": 1, "usefulness": 1, "status": "new", "sensitive": [],
             "language": "fi", "already_told": False, "quote": "valtuuttanut Puolustusvoimat hankkimaan uuden",
             "why": "Defence purchase"}]}
        _, ingest, model = self.read_round(reading, kela)
        # The strong story wins, and the other one has still been read: it may take the day's next place.
        self.assertTrue(ingest.call_args.args[1]["story_key"].endswith("kela"))
        model.call.assert_called_once()
        radar = "https://example.invalid/radar"
        self.assertEqual(self.store.db.execute(
            "SELECT outcome FROM editorial_selection WHERE url=?", (radar,)).fetchone()[0], "candidate")
        self.assertNotIn(radar, selection.recent_holds(self.store, BASE.timestamp() + 1))
        self.setUp()
        with patch.object(selection, "BREACH_PER_DAY", 0):
            _, ingest, model = self.read_round(reading, kela)
        model.call.assert_called_once()
        self.assertTrue(ingest.call_args.args[1]["story_key"].endswith("radar"))

    def test_a_release_refused_by_a_daily_limit_returns_when_the_limit_has_room(self):
        # 1 Jan 2027: two breach stories of 31 Dec 09:28 and 12:08 UTC refused Kela's at 06:48; the next place
        # opened at 09:28, but the hold of 6 h would have kept Kela out of it.
        for name, hours in (("first", 20), ("second", 18)):
            self.store.admit(packet(name, "sttinfo", "Kelan sisäiseen tietojärjestelmään tehty tietomurto – henkilöstön "
                                    "tietoja vaarantunut", "Kelan sisäiseen tietojärjestelmään on kohdistunut tietomurto, "
                                    "jonka seurauksena henkilökunnan tietoja on vaarantunut ja tietoja on voinut vuotaa "
                                    "ulkopuoliselle taholle."), (BASE - timedelta(hours=hours)).isoformat())
        now = BASE.timestamp()
        self.assertTrue(selection.limit_full(self.store, "breach", now))
        selection.recent_holds(self.store, now)  # makes the table
        selection.record(self.store, "kela", "https://example.invalid/kela", now, "held", reason="breach-daily-limit")
        selection.record(self.store, "x", "https://example.invalid/new-limit", now, "held", reason="unknown-daily-limit")
        selection.record(self.store, "y", "https://example.invalid/judged", now, "held", reason="below-threshold")
        everything = {"https://example.invalid/" + n for n in ("kela", "new-limit", "judged")}
        self.assertEqual(selection.recent_holds(self.store, now + 3.9 * 3600), everything)
        self.assertEqual(selection.recent_holds(self.store, now + 4 * 3600 + 1),
                         everything - {"https://example.invalid/kela"})

    def test_a_silent_reader_never_stops_the_round(self):
        for error in (ModelUnavailable("login"), subprocess.TimeoutExpired("hermes", 150), ValueError("bad JSON"),
                      KeyError("readings")):
            with self.subTest(type(error).__name__):
                self.setUp()
                result, ingest, _ = self.read_round(error)
                self.assertEqual(result["status"], "idle")
                self.assertEqual([e["provider"] for e in result["errors"]], ["story-reader"])
                ingest.assert_not_called()

    def test_a_release_the_reader_failed_on_comes_back_but_not_for_ever(self):
        # 1 Jan 2027: the reader was cut off and the release was held 6 h as if it had been judged.
        late = subprocess.TimeoutExpired("hermes", 150)
        url = "https://example.invalid/radar"
        for tries in (1, 2, 3):
            self.read_round(late)
            detail, checked = self.store.db.execute("SELECT detail,checked FROM editorial_selection").fetchone()
            self.assertEqual((json.loads(detail)["reason"], json.loads(detail)["unread_tries"]), ("unread", tries))
            self.assertIn(url, selection.recent_holds(self.store, checked + 1700))
            self.assertEqual(url in selection.recent_holds(self.store, checked + 1900), tries == 3)
            self.assertNotIn(url, selection.recent_holds(self.store, checked + 6 * 3600 + 1))
            with self.store.db:  # the clock of these rounds stands still: move the row into the past instead
                self.store.db.execute("UPDATE editorial_selection SET checked=checked-?", (1900 if tries < 3 else 21700,))
        result, ingest, _ = self.read_round(lambda role, request: {"readings": [
            {"n": 1, "verdict": "not_news", "reach": 0, "urgency": 0, "usefulness": 0, "status": "new", "sensitive": [],
             "language": "fi", "already_told": False, "quote": "", "why": "Reminder"}]})
        ingest.assert_not_called()
        detail, checked = self.store.db.execute("SELECT detail,checked FROM editorial_selection").fetchone()
        self.assertEqual(json.loads(detail)["reason"], "below-threshold")
        self.assertIn(url, selection.recent_holds(self.store, checked + 1900))

    def test_synthetic_official_collector_filters_before_web_and_preserves_receipt(self):
        from news_mvp import official
        url = "https://www.hel.fi/fi/uutiset/test-library"
        rights = (Path(__file__).parents[1] / "fixtures/official/helsinki-rights.html").read_bytes()
        recipe = {"provider": "helsinki", "family": "finnish-official", "url": url, "_excluded_events": set()}
        collected = []
        def fetch(address, hosts):
            return (raw if address == url else rights, "text/html", address)
        with patch.object(official, "fetch", side_effect=fetch), \
                patch("news_mvp.related.find_related", return_value=[]) as search:
            for title in ("Tilanne ohi", "Kirjasto avataan"):
                raw = (f'<meta property="og:title" content="{title} | Helsingin kaupunki">'
                       f'<meta property="article:published_time" content="{BASE.isoformat()}">'
                       '<div class="component--paragraph-text"><p>Kirjastossa voi lainata kirjoja. '
                       + "Kaupunkilaiset saavat uuden lukutilan. " * 7 + "</p></div>").encode()
                p, receipt = official.collect(recipe, self.root, BASE, search=lambda *args: [])
                self.assertEqual(receipt["packet_sha256"], digest(p))
                self.assertNotIn("_excluded_events", p)
                collected.append(p)
            search.assert_called_once()
            self.assertEqual(search.call_args.args[0], "Kirjasto avataan")
        self.assertFalse(consequence.assess(collected[0], BASE).eligible)
        self.assertTrue(consequence.assess(collected[1], BASE).eligible)
        with patch.object(live, "_related_searcher", return_value=lambda query, limit: [query]) as backend:
            query = live._one_related_search()
            self.assertEqual(query("first", 1), ["first"])
            self.assertEqual(query("second", 1), [])
            backend.assert_called_once()

    def test_hardship_and_duplicate_explainers_cannot_capture_or_ingest(self):
        self.store.admit(replay_packet(REPLAY[16]), timestamp(REPLAY[16][0]).isoformat())
        self.store.db.execute("UPDATE jobs SET status='rejected'")
        self.store.db.commit()
        self.config["explainers"] = {"enabled": True}
        replace = self.stub_tick()
        replace("news_mvp.live.discover", return_value=[])
        replace("news_mvp.live.hermes_model", return_value=None)
        replace("news_mvp.live._related_searcher", return_value=lambda *a: [])
        replace("news_mvp.explainers.can_admit", return_value=True)
        replace("news_mvp.explainers.capture_packet", side_effect=AssertionError("captured"))
        replace("news_mvp.live.ingest", side_effect=AssertionError("ingested"))
        for index in (11, 12, 19):
            proposal = replay_packet(REPLAY[index])
            proposal["kind"] = "explainer"
            with patch("news_mvp.explainers.discover_one", return_value=(
                    {"title": REPLAY[index][3]}, proposal)):
                self.assertEqual(live._live_tick("unused")["status"], "idle")
        self.assertEqual(self.store.db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0], 1)
