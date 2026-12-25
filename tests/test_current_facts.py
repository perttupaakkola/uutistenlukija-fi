"""Current official data must replace stale claims without rewriting provenance."""
import copy
import csv
import hashlib
import io
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import Mock, patch
import xml.etree.ElementTree as ET

from news_mvp import (calendar_feed, current_alerts, current_facts, frontpage, guide_dates,
                      junavahti_release, new_year, road_status, services, site, tanaan, utility_guides)
from news_mvp.editorial import digest
from test_current_services import article

FIX = Path(__file__).parent / 'fixtures/current_facts'
NOW = datetime(2026, 12, 22, 20, 40, tzinfo=timezone.utc)


class CurrentAlerts(unittest.TestCase):
    def test_complete_live_cap_snapshot_has_paijat_hame_and_not_old_lappeenranta(self):
        data = current_alerts.parse((FIX / 'fmi_20261222.xml').read_bytes(), NOW)
        self.assertEqual(set(data['regions']), {str(c) for c in frontpage.REGION_CITIES})
        warning, = data['regions']['7']
        self.assertIn('Päijät-Häme', warning['title'])
        self.assertEqual(warning['valid_from'], '2026-12-23T22:00:00+00:00')
        self.assertEqual(data['regions']['9'], [])
        public = json.loads(frontpage.header_data({'warnings': data, 'private': 'secret'}))
        self.assertEqual(public, {'warnings': data})
        self.assertNotIn('secret', json.dumps(public))

    def test_cancel_supersede_expiry_and_all_iso_regions(self):
        root = ET.parse(FIX / 'fmi_20261222.xml').getroot()
        for entry in list(root.findall(current_alerts.ATOM + 'entry'))[1:]:root.remove(entry)
        entry = root.find(current_alerts.ATOM + 'entry')
        alert = entry.find('.//' + current_alerts.CAP + 'alert')
        ident = alert.findtext(current_alerts.CAP + 'identifier')
        info = next(i for i in alert.findall(current_alerts.CAP + 'info')
                    if i.findtext(current_alerts.CAP + 'language') == 'fi-FI')
        for area in info.findall(current_alerts.CAP + 'area'):info.remove(area)
        for iso in current_alerts.ISO:
            area = ET.SubElement(info, current_alerts.CAP + 'area')
            ET.SubElement(area, current_alerts.CAP + 'areaDesc').text = 'CAP region'
            code = ET.SubElement(area, current_alerts.CAP + 'geocode')
            ET.SubElement(code, current_alerts.CAP + 'valueName').text = 'ISO 3166-2'
            ET.SubElement(code, current_alerts.CAP + 'value').text = 'FI-' + iso
        data = current_alerts.parse(ET.tostring(root), NOW)
        self.assertTrue(all(len(rows) == 1 for rows in data['regions'].values()))
        update = copy.deepcopy(entry)
        upd = update.find('.//' + current_alerts.CAP + 'alert')
        upd.find(current_alerts.CAP + 'identifier').text = 'replacement'
        upd.find(current_alerts.CAP + 'references').text = 'sender,' + ident + ',2026-12-22T18:14:47Z'
        root.append(update)
        data = current_alerts.parse(ET.tostring(root), NOW)
        self.assertTrue(all([r['id'] for r in rows] == ['replacement'] for rows in data['regions'].values()))
        upd.find(current_alerts.CAP + 'msgType').text = 'Cancel'
        self.assertTrue(all(not rows for rows in current_alerts.parse(ET.tostring(root), NOW)['regions'].values()))
        root.remove(update)
        self.assertTrue(all(not rows for rows in current_alerts.parse(
            ET.tostring(root), NOW + timedelta(days=4))['regions'].values()))

    def test_every_sea_warning_type_leaves_land_warnings_readable(self):
        # The list had "seaWaterLevel", a name FMI does not use: one sea-level warning
        # made the reader refuse every warning in the country.
        original = (FIX / 'fmi_20261222.xml').read_bytes()
        land = current_alerts.parse(original, NOW)['regions']
        for event in ('seaIcing', 'seaThunderstorm', 'seaWaterHeight', 'seaWaveHeight', 'seaWind', 'rain'):
            with self.subTest(event=event):
                root = ET.fromstring(original)
                entry = copy.deepcopy(root.find(current_alerts.ATOM + 'entry'))
                alert = entry.find('.//' + current_alerts.CAP + 'alert')
                alert.find(current_alerts.CAP + 'identifier').text = 'sea-' + event
                reference = alert.find(current_alerts.CAP + 'references')
                if reference is not None:
                    alert.remove(reference)
                for info in alert.findall(current_alerts.CAP + 'info'):
                    info.find(current_alerts.CAP + 'eventCode/' + current_alerts.CAP + 'value').text = event
                    for area in info.findall(current_alerts.CAP + 'area')[1:]:
                        info.remove(area)
                    area = info.find(current_alerts.CAP + 'area')
                    area.find(current_alerts.CAP + 'areaDesc').text = 'Perämeren pohjoisosa'
                    for code in area.findall(current_alerts.CAP + 'geocode'):
                        area.remove(code)
                root.append(entry)
                if event == 'rain':  # A land warning without a known area: no all-clear anywhere, known ones stay.
                    self.assertEqual(current_alerts.parse(ET.tostring(root), NOW)['regions'],
                                     {code: rows or None for code, rows in land.items()})
                else:
                    self.assertEqual(current_alerts.parse(ET.tostring(root), NOW)['regions'], land)

    def test_invalid_or_partial_feed_cannot_certify_empty_regions(self):
        for raw in (b'<feed/>', b'{}', b''):
            with self.assertRaises((ValueError, ET.ParseError)):current_alerts.parse(raw, NOW)
        data = current_alerts.parse((FIX / 'fmi_20261222.xml').read_bytes(), NOW)
        del data['regions']['7']
        self.assertNotIn('warnings', json.loads(frontpage.header_data({'warnings': data})))

    def test_each_tick_fetches_cap_and_keeps_real_fetch_time_on_outage(self):
        raw = (FIX / 'fmi_20261222.xml').read_bytes()
        reader = Mock(side_effect=lambda url: raw if url == current_alerts.URL else (_ for _ in ()).throw(OSError()))
        with tempfile.TemporaryDirectory() as work:
            first = frontpage.refresh(work, NOW, reader)
            second = frontpage.refresh(work, NOW + timedelta(minutes=15), reader)
            self.assertNotEqual(first['warnings']['fetched_at'], second['warnings']['fetched_at'])
            failed = frontpage.refresh(work, NOW + timedelta(hours=3), Mock(side_effect=OSError()))
            self.assertEqual(failed['warnings']['fetched_at'], second['warnings']['fetched_at'])
            self.assertEqual(sum(call.args == (current_alerts.URL,) for call in reader.call_args_list), 2)


class FactualGuides(unittest.TestCase):
    def test_every_payment_date_in_guide_csv_and_calendar_against_official_fixture(self):
        evidence = json.loads((FIX / 'kela_2026_2027.json').read_text())
        expected = [(datetime(y, m, d).date(), index) for y, m, *days in evidence['monthly_rule_checked']
                    for index, d in enumerate(days)]
        actual = list(calendar_feed.KELA_2026_EVENTS) + list(calendar_feed.KELA_EVENTS)
        self.assertEqual([r[0] for r in actual], [r[0] for r in expected])
        child = evidence['earlier_2026_lapsilisa_rule_checked'] + evidence['published_lapsilisa']
        g = utility_guides._kela_payments_guide()
        full = '\n'.join(body for _, body in g['sections'])
        for value in child:
            day = datetime.fromisoformat(value).date()
            self.assertIn(f'{day.day}.{day.month}.', full)
        # Every monthly benefit, not only child benefit or the June exception.
        for y, m, *days in evidence['monthly_rule_checked']:
            month = next(body for _, body in g['sections'] if 'Marraskuu 2026' in body)
            names = ('Marraskuu', 'Joulukuu') if y == 2026 else (
                'Tammikuu', 'Helmikuu', 'Maaliskuu', 'Huhtikuu', 'Toukokuu', 'Kesäkuu',
                'Heinäkuu', 'Elokuu', 'Syyskuu', 'Lokakuu', 'Marraskuu', 'Joulukuu')
            name = names[m - 11] if y == 2026 else names[m - 1]
            row = re.search(r'<strong>' + name + ' ' + str(y) + r'</strong>(.*?)</li>', month)[1]
            self.assertEqual([int(d) for d in re.findall(r'\b(\d{1,2})\.' + str(m) + r'\.', row)], days)
        rows = list(csv.DictReader(io.StringIO(utility_guides.kela_payments_csv()), delimiter=';'))
        self.assertEqual([r['paivamaara'] for r in rows], [r[0].isoformat() for r in expected if r[0].year == 2027])
        ics = calendar_feed.kela_ics(NOW).replace('\r\n ', '')
        self.assertEqual(re.findall(r'DTSTART;VALUE=DATE:(\d+)', ics),
                         [day.strftime('%Y%m%d') for day, _ in expected if day.year == 2027])
        self.assertIn('DTSTART;VALUE=DATE:20270625', ics)
        self.assertNotIn('20270624', ics)

    def test_today_keeps_remaining_2026_payments_and_rolls_over(self):
        # Exercise the actual daily page rather than repeating its date filter.
        store = Mock(); store.articles.return_value = []
        with tempfile.TemporaryDirectory() as work, patch.object(site, 'ClockDateTime', wraps=datetime) as clock:
            clock.now.return_value = NOW
            site.render_site(store, Path(work))
            html = (Path(work) / 'tanaan/index.html').read_text()
            self.assertIn('Tänään', html)
            self.assertIn('2026-12-22', html)
            self.assertIn('2026-12-23', html)
            self.assertIn('Takuueläke', html)
            self.assertIn('Lapsilisä', html)
            index = (Path(work) / 'oppaat/index.html').read_text()
            self.assertNotIn('Junamatka syyslomalla', index)
            self.assertNotIn('13.–15. lokakuuta', index)

    def test_full_moon_rolls_at_exact_helsinki_instant_and_stops_claiming_next_after_edition(self):
        def moon(at):return next(g for g in utility_guides.guides(datetime.fromisoformat(at)) if '/taysikuu-' in g['path'])
        before = moon('2026-12-24T01:27:59+00:00')
        after = moon('2026-12-24T01:28:01+00:00')
        self.assertIn('24.12.2026 klo 03.28', before['answer'])
        self.assertIn('22.1.2027 klo 14.17', after['answer'])
        self.assertIn('24.12.2026', before['description'])
        self.assertEqual(before['updated'], after['updated'])
        self.assertIn('13.12.2027', str(before['sections']))
        self.assertNotIn('Seuraava täysikuu on', moon('2028-01-01T00:00:00+02:00')['answer'])

    def test_past_notice_comes_before_lead_and_does_not_fake_modified_date(self):
        gs = utility_guides.guides(NOW)
        guide = next(g for g in gs if '/itsenaisyyspaiva-' in g['path'])
        rendered = utility_guides.render_guide(guide, lambda _title, body, *_args, **_kw: body, False)
        self.assertLess(rendered.index('Tapahtuma oli 6.12.2026.'), rendered.index('class="lead"'))
        self.assertEqual(guide['updated'], '2026-11-19')
        easter = next(g for g in gs if '/paasiainen-' in g['path'])
        self.assertIn('kahdeksan päivää', easter['answer'])
        parcels = next(g for g in gs if '/joulupaketit-' in g['path'])
        self.assertIn('lähetysaika päättyi 18.12.2026', parcels['answer'])
        self.assertNotIn('käytä nyt Priority', str(parcels))

    def test_new_year_verified_replacements_withheld_decisions_and_all_picker_towns(self):
        guide = next(g for g in utility_guides.guides(NOW) if '/uudenvuoden-' in g['path'])
        text = utility_guides.render_guide(guide, lambda _title, body, *_args, **_kw: body, False)
        for town in ('Lahti','Vantaa','Porvoo','Hyvinkää','Riihimäki','Salo','Hamina','Tuusula','Nokia'):
            anchor = utility_guides._anchor(town)
            self.assertIn(f'<option value="{anchor}">{town}</option>', text)
            self.assertIn(f'id="{anchor}"', text)
        self.assertNotIn('2026262123.PDF', text)
        self.assertNotIn('Kaihun sillalta', text)
        self.assertNotIn('nyarsfyrverkeri-0', text)
        self.assertIn('kalender/nyarsfyrverkeri"', text)
        self.assertIn('uudenvuodenaattona-liikuntaa-musiikkia-ja-ilotulitus-ylojarvella', text)


class RoadsAndRelease(unittest.TestCase):
    def test_all_eight_audited_incidents_use_newest_ended_version(self):
        for path in FIX.glob('GUID*.json'):
            with self.subTest(path=path):
                raw = path.read_bytes(); row = road_status.parse(raw, path.stem, NOW)
                self.assertEqual(row['basis'], 'ENDED')
                packet = {'story_key': 'fintraffic-traffic:' + path.stem}
                notice = road_status.notice(packet, {'traffic': {path.stem: row}}, '2026-12-01T00:00:00Z', NOW)
                self.assertIn('Fintraffic', notice['note'])
                self.assertEqual(notice['kind'], 'updated')
        raw = (FIX / 'GUID50475090.json').read_bytes()
        self.assertIn('21.12.2026 klo 23.47', road_status.notice(
            {'story_key':'fintraffic-traffic:GUID50475090'}, {'traffic': {'GUID50475090': road_status.parse(raw, 'GUID50475090', NOW)}},
            '2026-12-21T17:41:21Z', NOW)['note'])

    def test_disappearance_requires_observed_end_not_just_missing_data(self):
        raw = json.dumps({'type':'FeatureCollection','dataUpdatedTime':NOW.isoformat(),'features':[]}).encode()
        self.assertNotIn('ended_at', road_status.parse(raw, 'GUID1', NOW))
        self.assertNotIn('ended_at', road_status.parse(raw, 'GUID1', NOW, {'end': (NOW + timedelta(hours=1)).isoformat()}))
        ended = road_status.parse(raw, 'GUID1', NOW, {'end': (NOW - timedelta(minutes=1)).isoformat()})
        self.assertEqual(ended['basis'], 'absent-after-end')

    def test_resolved_story_keeps_text_and_provenance_but_leaves_current_lists(self):
        job = article('Tie 16 on suljettu Alajärvellä', created='2026-12-21T17:41:21+00:00')
        original = json.loads(job['packet']); original['story_key'] = 'fintraffic-traffic:GUID50475090'
        original['sources'][0]['url'] = road_status.PREFIX + 'GUID50475090'
        job['packet'] = json.dumps(original)
        other = article('Kirjaston remontti alkoi', created='2026-12-22T10:00:00Z')
        store = Mock();store.articles.return_value = [job, other]
        row = road_status.parse((FIX / 'GUID50475090.json').read_bytes(), 'GUID50475090', NOW)
        with tempfile.TemporaryDirectory() as work, patch.object(site, 'ClockDateTime', wraps=datetime) as clock, patch('news_mvp.release_contract.media'):
            clock.now.return_value = NOW
            root = Path(work)
            site.render_site(store, root, public=True, snapshot={'traffic':{}})
            other_page = (root / site.article_path(other) / 'index.html').read_bytes()
            site.render_site(store, root, public=True, snapshot={'traffic':{'GUID50475090':row}})
            html = (root / site.article_path(job) / 'index.html').read_text()
            self.assertIn('<h1>Tie 16 on suljettu Alajärvellä</h1>', html)
            self.assertIn('Tilanne ohi 21.12.2026 klo 23.47, Fintraffic.', html)
            self.assertIn('disorderId=GUID50475090', html)
            self.assertIn(original['sources'][0]['url'], html)
            facts = json.loads((root / current_facts.FILE).read_text())
            projected = current_facts.article_packet(original, html, facts, NOW)
            self.assertEqual(projected['article_status']['at'], row['checked_at'])
            self.assertNotEqual(projected['article_status']['at'], row['ended_at'])
            with self.assertRaises(ValueError):
                current_facts.article_packet(original, html.replace('Tilanne ohi 21.12.', 'Tie suljettu 21.12.'), facts, NOW)
            self.assertNotIn('<a href="' + original['sources'][0]['url'] + '"', html)
            for path in ('index.html','tuoreimmat/index.html','tanaan/index.html','rss.xml'):
                self.assertNotIn('/' + site.article_path(job), (root / path).read_text())
            self.assertEqual((root / site.article_path(other) / 'index.html').read_bytes(), other_page)
            self.assertEqual(json.loads(job['packet']), original)

    def test_manifest_binds_idle_refresh_and_readback_to_exact_header_bytes(self):
        snapshot = {'warnings':current_alerts.parse((FIX / 'fmi_20261222.xml').read_bytes(), NOW), 'traffic':{}}
        text = current_facts.content(snapshot, NOW); sha = hashlib.sha256(text.encode()).hexdigest()
        self.assertNotEqual(junavahti_release.refresh_id('a'*40, 'b'*64, None),
                            junavahti_release.refresh_id('a'*40, 'b'*64, None, sha))
        live = {'current_facts_sha256':sha}
        read = lambda url: text.encode() if url.endswith(current_facts.FILE) else frontpage.header_data(snapshot).encode()
        current_facts.verify_live(live, read)
        self.assertEqual(live['live_current_facts_sha256'], sha)
        with self.assertRaises(ValueError):
            current_facts.verify_live({'current_facts_sha256':sha}, lambda _url:b'{}')
        with self.assertRaises(ValueError):
            current_facts.verify_live({'current_facts_sha256':sha}, lambda url:text.encode() if url.endswith(current_facts.FILE) else b'{}')

    def test_idle_tick_uses_the_existing_publisher_only_when_facts_are_due(self):
        from news_mvp import live
        store = Mock()
        config = {'state_dir': '/tmp/not-used', 'illustrations': False}
        with patch.object(current_facts, 'due', return_value='roads'), patch('news_mvp.publish.site_refresh', return_value={'status':'dispatched'}) as publish:
            result = live._finish(store, None, config, 'config.json', [])
        self.assertEqual(result, {'status':'current_facts_refresh','reason':'roads','result':{'status':'dispatched'}})
        publish.assert_called_once_with(config, 'config.json')

    def test_lookup_budget_rotates_failures_and_404_requires_captured_end(self):
        import sqlite3
        from urllib.error import HTTPError
        with tempfile.TemporaryDirectory() as work:
            # Minimal private replica of the read-only query's input schema.
            db = sqlite3.connect(Path(work) / 'jobs.sqlite')
            db.executescript('CREATE TABLE jobs (id TEXT,story_key TEXT,packet TEXT,created_at TEXT); CREATE TABLE publications (job_id TEXT,status TEXT);')
            for i in range(12):
                ident = 'GUID' + str(i)
                packet = {'sources':[{'url':road_status.PREFIX+ident,'text':'Ilmoitettu päättymisaika: 22.12.2026 klo 12.00 (Suomen aika).'}]}
                db.execute('INSERT INTO jobs VALUES (?,?,?,?)',(ident,'fintraffic-traffic:'+ident,json.dumps(packet),f'2026-12-22T{i:02}:00:00Z'))
                db.execute('INSERT INTO publications VALUES (?,?)',(ident,'deployed'))
            db.commit();db.close()
            failed = Mock(side_effect=OSError())
            first = road_status.refresh(work, {}, NOW, failed)
            self.assertEqual(failed.call_count, 8)
            first_urls = {call.args[0] for call in failed.call_args_list}
            failed.reset_mock()
            second = road_status.refresh(work, first, NOW+timedelta(minutes=15), failed)
            self.assertEqual(failed.call_count, 8)
            self.assertEqual(len(first_urls | {call.args[0] for call in failed.call_args_list}), 12)
            def absent(url):raise HTTPError(url,404,'gone',{},io.BytesIO(b'not found'))
            third = road_status.refresh(work, second, NOW+timedelta(minutes=30), absent)
            self.assertEqual(sum(row.get('basis') == 'absent-after-end' for row in third.values()), 8)
            unchanged = road_status.refresh(work, third, NOW+timedelta(minutes=45), failed)
            self.assertTrue(all(unchanged[key]['ended_at'] == row['ended_at'] for key,row in third.items() if row.get('ended_at')))

    def test_warning_refresh_changes_two_small_assets_and_no_article_html(self):
        jobs = [article('Kirjaston remontti alkoi'), article('Uimahalli avataan joulukuussa')]
        store = Mock(); store.articles.return_value = jobs
        raw = (FIX / 'fmi_20261222.xml').read_bytes()
        first = {'warnings':current_alerts.parse(raw, NOW-timedelta(minutes=15)), 'traffic':{}}
        second = {'warnings':current_alerts.parse(raw, NOW), 'traffic':{}}
        with tempfile.TemporaryDirectory() as work, patch.object(site, 'ClockDateTime', wraps=datetime) as clock, patch('news_mvp.release_contract.media'):
            clock.now.return_value = NOW
            root = Path(work)
            site.render_site(store, root, public=True, snapshot=first)
            before = {p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
                      for p in root.rglob('*') if p.is_file()}
            site.render_site(store, root, public=True, snapshot=second)
            after = {p.relative_to(root).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
                     for p in root.rglob('*') if p.is_file()}
            self.assertEqual(set(before), set(after))
            self.assertEqual({name for name in after if after[name] != before[name]},
                             {'mvp-assets/header-data.json',current_facts.FILE})
