"""Frozen release parity and offline, data-only programme edits."""
from copy import deepcopy
from datetime import datetime
import html
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import Mock, patch
from xml.etree import ElementTree as ET

from news_mvp import guide_evidence, new_year, services, site, utility_guides as guides
from news_mvp.editorial import digest

PATH = '/oppaat/uudenvuoden-ilotulitukset-2026/'
NOW = datetime.fromisoformat('2026-12-14T12:00+02:00')
FEED = PATH + 'muutokset.xml'


def entry(guide, when=NOW):
    return services.catalogue(when, [guide], {PATH: guides.guide_events(guide)})[PATH]


def items(guide):
    schema = guides._item_list(guide, guides.guide_events(guide))
    return {element['item']['identifier']: element['item'] for element in schema['itemListElement']}


def feed(guide):
    return ET.fromstring(guide['downloads'][new_year.FEED]).findall('channel/item')


def approve(row):
    # Synthetic editorial review in this test's private file only.
    row.update(checked_at='2026-12-13T21:59Z', revised_at='2026-12-13T22:05Z',
               permission_evidence={'basis': 'reviewed-attribution', 'reference': 'offline fixture'})
    row['permission_evidence']['review_sha256'] = new_year.review_digest(row)


class NewYear(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original = json.loads(new_year.DATA_PATH.read_text(encoding='utf-8'))
        cls.guide = guides.guides(NOW)[31]
        cls.events = guides.guide_events(cls.guide)
        cls.by_id = {event['id']: event for event in cls.events}

    def setUp(self):
        self.data = deepcopy(self.original)
        self.rows = {row['id']: row for row in self.data['events']}

    def build(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'programme.json'
            path.write_text(json.dumps(self.data), encoding='utf-8')
            with patch.object(new_year, 'DATA_PATH', path):
                return guides.guides(NOW)[31]

    def test_frozen_release_rows_anchors_and_article(self):
        # Every admitted row must reach the article, anchors, metadata and
        # source links. Editorial additions need no hand-maintained totals/hashes.
        released = json.loads(new_year.RELEASE_PATH.read_text())['facts_sha256']
        self.assertTrue(set(released) <= set(self.by_id))
        self.assertEqual(len(self.events), len(self.by_id))
        self.assertEqual(sum(len(e['sources']) for e in self.events),
                         sum(len(self.rows[e['id']]['sources']) for e in self.events))
        self.assertEqual(sum(len(e['sessions']) for e in self.events),
                         sum(len(self.rows[e['id']]['sessions']) for e in self.events))
        body = guides.render_guide(self.guide, lambda title, body, path, **kw: body, True)
        anchors = re.findall(r'<section id="([^"]+)">', body)
        self.assertEqual(len(anchors), len(set(anchors)))
        self.assertTrue({e['anchor'] for e in self.events} <= set(anchors))
        search = entry(self.guide).search_row()
        self.assertEqual(search['path'], PATH)
        self.assertTrue(self.guide['title'].startswith(search['title']))
        self.assertCountEqual(entry(self.guide).places, {e['town'] for e in self.events})
        schema = items(self.guide)
        self.assertEqual(list(schema), list(self.by_id))
        for event in self.events:
            with self.subTest(event=event['id']):
                item = schema[event['id']]
                self.assertEqual(item['name'], event['name'])
                self.assertEqual(item['description'], event['programme'])
                self.assertEqual(item['url'], guides.ORIGIN + PATH + '#' + event['anchor'])
                self.assertIn(event['anchor'], anchors)
                self.assertIn('<li>' + event['html'] + '</li>', body)
                for source in event['sources']:
                    self.assertIn('href="' + html.escape(source['url']) + '"', event['html'])
                    self.assertIn('>' + html.escape(source['credit']) + '</a>', event['html'])

    def test_no_html_adapter_or_town_dictionary_for_the_pilot(self):
        with patch.object(guides, '_plain', side_effect=AssertionError), \
                patch.object(guides, '_town_for_item', side_effect=AssertionError), \
                patch.object(guides, '_event_dates', side_effect=AssertionError), \
                patch.object(guides, '_TOWN_LOCATIVES', {}):
            guide = self.build()
            self.assertEqual(guide['event_sections'], ())
            self.assertEqual(len(guides.guide_events(guide)), len(self.events))
            self.assertEqual(list(guide_evidence.reviewed_links(guide)), list(guide_evidence.reviewed_links(self.guide)))
            self.assertIn('id="vihti"', guides.render_guide(guide, site.page, True))

    def test_permit_pending_programme_unknown_venue_and_alternatives(self):
        schema = items(self.guide)
        permit = schema['uv26-laitila-puhdistamo']
        self.assertEqual(permit['@type'], 'Thing')
        self.assertNotIn('startDate', permit)
        self.assertIn('käyttölupa', permit['description'])
        self.assertEqual(schema['uv26-raahe-harkatori']['startDate'], '2026-12-31')
        self.assertEqual(self.by_id['uv26-raahe-harkatori']['sessions'], [])
        rova = schema['uv26-rovaniemi-kaupunki']
        self.assertNotIn('name', rova['location'])
        self.assertEqual(rova['location']['address']['addressLocality'], 'Rovaniemi')
        self.assertEqual(rova['startDate'], '2026-12-31T23:59+02:00')
        self.assertEqual(self.by_id['uv26-raisio-hahdenniemi']['status'], 'fireworks-unannounced')
        self.assertEqual(self.by_id['uv26-joensuu-keskusta']['status'], 'no-fireworks')
        self.assertEqual(schema['uv26-kolari-yllas']['startDate'], '2027-01-01')
        self.assertIn('noin', schema['uv26-kolari-yllas']['description'])

    def test_midnight_and_multiple_sessions_do_not_become_a_continuous_range(self):
        schema = items(self.guide)
        for key, times in (('uv26-tornio-victoriantori', ['2027-01-01T00:00', '2027-01-01T01:00']),
                           ('uv26-lappeenranta-satamatori', ['2026-12-31T20:00', '2027-01-01T00:00']),
                           ('uv26-vihti-kirkonkyla', ['2026-12-31T23:30', '2027-01-01T00:00'])):
            self.assertEqual([s['startDate'] for s in schema[key]['subEvent']], [t + '+02:00' for t in times])
            self.assertNotIn('endDate', schema[key])
        self.assertEqual(schema['uv26-vihti-nummela']['startDate'], '2026-12-31T19:00+02:00')
        self.assertEqual(schema['uv26-loppi-layliainen']['endDate'], '2027-01-01T00:00+02:00')
        self.assertEqual(schema['uv26-joensuu-keskusta']['subEvent'][0]['endDate'], '2027-01-01T01:00+02:00')
        self.assertEqual(len(schema['uv26-vaasa-kaupungintalo']['subEvent']), 8)
        self.assertEqual(schema['uv26-naantali-kylpyla']['startDate'], '2027-01-01T00:00+02:00')

    def test_helsinki_discovery_cutoffs_keep_the_dated_archive_intact(self):
        for when, places in [('2026-12-31T22:00Z', ('Helsinki', 'Joensuu', 'Tornio')),
                             ('2026-12-31T22:15Z', ('Joensuu', 'Tornio')),
                             ('2026-12-31T22:59:59Z', ('Joensuu', 'Tornio'))]:
            current = entry(self.guide, datetime.fromisoformat(when))
            self.assertTrue(current.current)
            self.assertEqual(current.places, places)
        for when in ('2026-12-06T21:59Z', '2026-12-31T23:00Z', '2027-01-02T00:00Z'):
            archive = entry(self.guide, datetime.fromisoformat(when))
            self.assertFalse(archive.current)
            self.assertCountEqual(archive.places, {e['town'] for e in self.events})
            self.assertEqual(archive.updated, self.guide['updated'])

    def test_recheck_is_not_an_edit_or_an_rss_item(self):
        released = json.loads(new_year.RELEASE_PATH.read_text())['facts_sha256']
        self.assertTrue(all(row['checked_at'] is None and row['revised_at'] is None
                            for key, row in self.rows.items() if key in released))
        self.assertFalse(feed(self.guide))
        self.rows['uv26-vaasa-kaupungintalo']['checked_at'] = '2026-12-16T08:30:00+02:00'
        self.assertEqual(self.build(), self.guide)
        self.rows['uv26-vaasa-kaupungintalo']['revised_at'] = '2026-12-16T08:30:00+02:00'
        with self.assertRaisesRegex(ValueError, 'artificial revision'):
            self.build()

    def test_a_review_cannot_distribute_a_future_change(self):
        row = self.rows['uv26-tampere-ratina']
        row['sessions'][0]['start'] = '2026-12-31T21:45+02:00'
        approve(row)
        row['revised_at'] = '2026-12-14T12:01+02:00'
        row['permission_evidence']['review_sha256'] = new_year.review_digest(row)
        with self.assertRaisesRegex(ValueError, 'Future factual revision'):
            self.build()

    def test_new_row_reviewed_later_is_absent_from_earlier_renders(self):
        # Real case 18.12.2026: three rows added after the frozen 14.12 test clock made
        # every fixed-clock render raise 'Future factual revision'.
        row = deepcopy(self.rows['uv26-tampere-ratina'])
        row.update(id='uv26-koekyla-tori', town='Koekylä', locative='Koekylässä', venue='Tori',
                   issuer='Koekylä', sources=[{'url': 'https://example.invalid/fixture', 'credit': 'Koe'}])
        approve(row)
        row['revised_at'] = '2026-12-18T08:55+02:00'
        row['permission_evidence']['review_sha256'] = new_year.review_digest(row)
        self.data['events'].append(row)
        self.assertEqual(self.build(), self.guide)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'programme.json'
            path.write_text(json.dumps(self.data), encoding='utf-8')
            with patch.object(new_year, 'DATA_PATH', path):
                later = guides.guides(datetime.fromisoformat('2026-12-18T09:00+02:00'))[31]
        self.assertIn('uv26-koekyla-tori', {e['id'] for e in later['events']})
        self.assertEqual(entry(later).updated, '2026-12-18')

    def test_reviewed_row_supersedes_released_row_only_from_its_revision(self):
        # Real case 18.12.2026: Raahe's released 'time still open' row got its programme
        # (Härkätori 18-20); editing the released row raised 'Future factual revision'
        # for every earlier-clock render, so the new facts go in a superseding row.
        old = self.rows['uv26-raahe-harkatori']
        row = deepcopy(old)
        row.update(id='uv26-raahe-harkatori-koe', supersedes=old['id'], status='announced',
                   sessions=[{'label': 'Juhla', 'start': '2026-12-31T18:00+02:00',
                              'end': '2026-12-31T20:00+02:00'}],
                   programme='Juhla klo ${s1}–${e1}', detail='– juhla klo ${s1}–${e1}.')
        approve(row)
        row['revised_at'] = '2026-12-18T20:40+02:00'
        row['permission_evidence']['review_sha256'] = new_year.review_digest(row)
        self.data['events'].append(row)
        self.assertEqual(self.build(), self.guide)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'programme.json'
            path.write_text(json.dumps(self.data), encoding='utf-8')
            with patch.object(new_year, 'DATA_PATH', path):
                later = guides.guides(datetime.fromisoformat('2026-12-18T21:00+02:00'))[31]
        ids = {e['id'] for e in later['events']}
        self.assertIn('uv26-raahe-harkatori-koe', ids)
        self.assertNotIn('uv26-raahe-harkatori', ids)
        row['permission_evidence'] = {'basis': 'released-attribution'}
        with self.assertRaisesRegex(ValueError, 'Only a reviewed row may supersede'):
            self.build()

    def test_live_programme_builds_now(self):
        live = guides.guides(datetime.fromisoformat('2026-12-24T12:00+02:00'))[31]
        self.assertTrue(live['events'])
        self.assertEqual(len({e['id'] for e in live['events']}), len(live['events']))

    def test_rewritten_lead_applies_only_from_its_revision_time(self):
        self.data['answer_revision'] = {'revised_at': '2026-12-31T10:00+02:00', 'text': 'Uusi johdanto.'}
        self.assertEqual(self.build()['answer'], self.guide['answer'])
        self.data['answer_revision']['revised_at'] = '2026-12-01T10:00+02:00'
        self.assertEqual(self.build()['answer'], 'Uusi johdanto.')

    def test_description_never_cites_a_row_superseded_at_that_time(self):
        """23.12.: replacing (not adding) a revision made renders between two revisions fail."""
        moments = {r['revised_at'] for r in self.data['events'] if r.get('supersedes')}
        moments |= {r['revised_at'] for r in self.data['description_revision']}
        for moment in sorted(moments):
            with self.subTest(moment):
                new_year.guide(self.guide['path'], 'https://uutistenlukija.fi',
                               lambda town: town.lower(), new_year.timestamp(moment))

    def test_primary_link_must_be_an_independent_source(self):
        self.data['source'] = 'https://yle.fi/a/1234'
        with self.assertRaisesRegex(ValueError, 'independent primary'):
            self.build()

    def test_one_reviewed_data_edit_reaches_copy_index_schema_and_real_guide_download(self):
        row = self.rows['uv26-tampere-ratina']
        row['sessions'][0]['start'] = '2026-12-31T21:45+02:00'
        approve(row)
        guide = self.build()
        self.assertEqual(entry(guide).updated, '2026-12-14')  # Finnish date of the UTC revision
        self.assertIn('klo 21.45', guide['answer'])
        self.assertIn('Tampere Ratina klo 21.45', guide['description'])
        self.assertEqual(items(guide)[row['id']]['startDate'], row['sessions'][0]['start'])
        item, = feed(guide)
        self.assertEqual(item.findtext('link'), guides.ORIGIN + PATH + '#tampere')
        self.assertIn('Klo 21.45 ilotulitus', item.findtext('description'))
        self.assertIn(row['sources'][0]['url'], item.findtext('description'))
        self.assertEqual(item.findtext('{http://purl.org/dc/terms/}modified'), row['revised_at'])
        self.assertIsNone(item.find('pubDate'))
        row['checked_at'] = '2026-12-17T10:00+02:00'
        self.assertEqual(self.build(), guide)
        store = Mock()
        store.articles.return_value = []
        with tempfile.TemporaryDirectory() as tmp, patch.object(guides, 'guides', return_value=(guide,)), \
                patch.object(site, 'ClockDateTime', wraps=datetime) as clock:
            clock.now.return_value = NOW
            root = Path(tmp)
            site.render_site(store, root, public=True)
            page = (root / PATH.strip('/') / 'index.html').read_text()
            self.assertIn('href="' + FEED + '"', page)
            self.assertIn('<td role="cell">Klo 21.45 ilotulitus</td>', page)
            self.assertIn('ilotulitus klo 21.45, maksuton', page)
            self.assertIn('<time datetime="2026-12-14">14.12.2026</time>', page)
            self.assertIn('"dateModified": "2026-12-14"', page)
            self.assertEqual((root / FEED.lstrip('/')).read_text(), guide['downloads'][new_year.FEED])
            self.assertNotIn(PATH, (root / 'rss.xml').read_text())
            index = json.loads((root / 'assets/search-index.json').read_text())
            self.assertEqual(next(row for row in index if row['path'] == PATH),
                             json.loads(json.dumps(entry(guide).search_row())))
        self.assertNotIn(FEED, guides.render_guide(guide, site.page, False))
        row['revised_at'] = row['checked_at']
        with self.assertRaisesRegex(ValueError, 'Missing factual review'):
            self.build()

    def test_reviewed_cancellation_survives_as_an_attributed_correction(self):
        row = self.rows['uv26-tampere-ratina']
        row['status'] = 'cancelled'
        approve(row)
        guide = self.build()
        self.assertNotIn('Tampere', entry(guide).places)
        self.assertNotIn('Tampereen ilotulitus on', guide['answer'])
        self.assertEqual(items(guide)[row['id']]['eventStatus'], 'https://schema.org/EventCancelled')
        self.assertIn('Peruttu.', feed(guide)[0].findtext('description'))
        body = guides.render_guide(guide, site.page, True)
        self.assertIn('<td role="cell">Peruttu. ', body)
        self.assertIn('id="tampere"', body)
        self.assertIn('href="' + row['sources'][0]['url'] + '"', body)

    def test_a_small_towns_cancellation_keeps_the_lead_for_everyone_else(self):
        # 28.12.2026: Posio and Kalpalinna called their displays off; the lead names neither as an event to attend.
        from datetime import datetime
        guide = new_year.guide(guides.GUIDE_PATHS[31], guides.ORIGIN, guides._anchor,
                               datetime.fromisoformat('2026-12-29T12:00:00+02:00'))
        status = {event['id']: event['status'] for event in guide['events']}
        self.assertEqual([status['uv26-posio-kirikeskus'], status['uv26-hameenlinna-kalpalinna-peruttu']], ['cancelled'] * 2)
        self.assertNotIn('uv26-hameenlinna-kalpalinna', status)
        self.assertIn('Tampereen ilotulitus on Ratinan suvannossa klo 22', guide['answer'])
        self.assertIn('Posion ilotulitukset on peruttu', guide['answer'])
        self.assertIn('Tampere Ratina klo 22', guide['description'])
        body = dict(guide['sections'])
        for heading in (new_year.EARLY_HEADING, new_year.REGION_HEADING):
            self.assertNotIn('Posio', body[heading])
            self.assertNotIn('Kalpalinna', body[heading])
        self.assertIn('Taipalsaari (kirkonkylän venesatama', body[new_year.EARLY_HEADING].split('Klo 21.00')[1])
        for name in ('answer_revision', 'description_revision'):
            data = json.loads(new_year.DATA_PATH.read_text(encoding='utf-8'))
            then = new_year._revision_at(data[name], datetime.fromisoformat('2026-12-29T12:00:00+02:00'))
            self.assertLessEqual(set(then['cites']), set(status))
            events = [{**event, 'status': 'cancelled'} if event['id'] == 'uv26-tampere-ratina' else event
                      for event in guide['events']]
            self.assertTrue(new_year._advertises_cancelled(data[name], datetime.fromisoformat('2026-12-29T12:00:00+02:00'), events))

    def test_a_withheld_show_returns_when_the_organiser_announces_it(self):
        # Kuopio Rahusenkangas was left out 22.12. because the permit page went offline; the organisers had posted 10.12.
        from datetime import datetime
        def ids(value):
            return {event['id'] for event in new_year.guide(guides.GUIDE_PATHS[31], guides.ORIGIN, guides._anchor,
                                                            datetime.fromisoformat(value))['events']}
        new = 'uv26-kuopio-rahusenkangas-vahvistettu'
        self.assertNotIn(new, ids('2026-12-29T13:00:00+02:00'))
        self.assertIn(new, ids('2026-12-29T14:00:00+02:00'))
        self.assertNotIn('uv26-kuopio-rahusenkangas', ids('2026-12-29T14:00:00+02:00'))

    def test_a_show_moved_forward_ten_minutes_changes_everywhere(self):
        # 29.12.2026: Kirkkonummi moved a ten-minute show from 18 to 17.50; Vantaa's first public display came the same day.
        from datetime import datetime
        guide = new_year.guide(guides.GUIDE_PATHS[31], guides.ORIGIN, guides._anchor,
                               datetime.fromisoformat('2026-12-29T18:00:00+02:00'))
        towns = {event['town']: event for event in guide['events'] if event['town'] in ('Kirkkonummi', 'Vantaa')}
        self.assertEqual({town: event['sessions'][0]['start'][11:16] for town, event in towns.items()}, {'Kirkkonummi': '17:50', 'Vantaa': '19:00'})
        self.assertIn('Kirkkonummi klo 17.50', guide['description'])
        body = dict(guide['sections'])
        self.assertNotIn('Kirkkonummi', body[new_year.EARLY_HEADING].split('Klo 18.00')[1].split('Klo 18.30')[0])
        self.assertIn('Vantaa (Nikinmäki, Vihervimma)', body[new_year.EARLY_HEADING].split('Klo 19.00')[1])

    def test_an_event_window_is_not_the_time_of_the_fireworks(self):
        # Haarajoki, 31.12.2026: the calendar window is 17-19, the timetable in its text says fireworks at 19.00. We said 17.
        from datetime import datetime
        guide = new_year.guide(guides.GUIDE_PATHS[31], guides.ORIGIN, guides._anchor,
                               datetime.fromisoformat('2026-12-31T06:30:00+02:00'))
        body = dict(guide['sections'])[new_year.EARLY_HEADING]
        self.assertIn('Järvenpää (Haarajoki)', body.split('Klo 19.00')[1].split('</li>')[0])
        self.assertNotIn('Järvenpää', body.split('Klo 17.00')[1].split('</li>')[0])
        self.assertIn('Hanko (Kappelisatama)', body.split('Klo 18.00')[1].split('</li>')[0])
        note = next(note['text'] for note in json.loads(new_year.DATA_PATH.read_text(encoding='utf-8'))['notes']
                    if note['heading'].startswith('Kaupungit, jotka eivät') and 'superseded_at' not in note)
        self.assertIn('Haarajoki klo 19', note)

    def test_new_years_day_leads_the_page_when_the_fireworks_are_over(self):
        # From 01:00 on 1.1.2027 the page would have said that all events are over, above that day's concerts.
        from datetime import datetime
        from news_mvp import new_year_events as events, utility_guides
        path = '/oppaat/uudenvuoden-ilotulitukset-2026/'
        def page(value):
            guide = next(g for g in utility_guides.guides(datetime.fromisoformat(value)) if g['path'] == path)
            return guide, utility_guides.render_guide(guide, lambda _title, body, *_args, **_kw: body, False)
        mark, table = f'<section id="{events.DAY_ANCHOR}">', 'id="tapahtumat-lyhyesti"'
        self.assertNotIn(mark, page('2026-12-31T12:00:00+02:00')[1])
        eve = page('2026-12-31T20:00:00+02:00')[1]
        self.assertLess(eve.index(table), eve.index(mark))
        self.assertIn(f'href="#{events.DAY_ANCHOR}"', eve)
        for value in ('2027-01-01T01:05:00+02:00', '2027-01-01T15:00:00+02:00'):
            guide, day = page(value)
            self.assertLess(day.index(mark), day.index(table))
            self.assertNotIn('ovat päättyneet', guide['answer'] + guide['description'])
            self.assertIn('1.1.2027', guide['answer'])
        section = day.split(mark)[1].split('</section>')[0]
        self.assertEqual(section.count('<li>'), len(events.day_rows()))
        self.assertTrue(all('klo' in row[3] or 'arkista kellonaika' in row[3] for row in events.day_rows()))
        self.assertNotIn('<strong>pe 1.1.', section)
        guide, later = page('2027-01-02T09:00:00+02:00')
        self.assertNotIn(mark, later)
        self.assertTrue(guide['answer'].startswith('Uudenvuoden 2026–2027 tapahtumat ovat päättyneet. Loppiainen on'))
        self.assertEqual(page('2027-01-12T09:00:00+02:00')[0]['answer'], 'Uudenvuoden 2026–2027 tapahtumat ovat päättyneet.')
        self.assertIn('id="aukioloajat"', utility_guides.render_guide(next(
            g for g in utility_guides.guides(datetime.fromisoformat('2027-01-01T12:00:00+02:00')) if g['path'] == '/oppaat/joulu-2026/'),
            lambda _title, body, *_args, **_kw: body, False))

    def test_fireworks_inside_a_party_have_their_own_time(self):
        # Rukan Salonki, 31.12.2026: a children's party 17-18 whose display is at 18. The evening list sent families there for 17.
        from datetime import datetime
        guide = new_year.guide(guides.GUIDE_PATHS[31], guides.ORIGIN, guides._anchor,
                               datetime.fromisoformat('2026-12-31T13:30:00+02:00'))
        sections = dict(guide['sections'])
        body = sections[new_year.EARLY_HEADING]
        self.assertNotIn('Kuusamo', body.split('Klo 17.00')[1].split('</li>')[0])
        self.assertIn('Kuusamo (Ruka, Rukan Salonki)', body.split('Klo 18.00')[1].split('</li>')[0])
        self.assertIn('Perho (kirjasto)', body.split('Tarkkaa kellonaikaa')[1])
        english = next(text for heading, text in guide['sections'] if heading.startswith('New Year’s Eve fireworks'))
        self.assertIn('children’s party from 17:00 with fireworks at 18:00', english)

    def test_held_new_rows_and_new_town_require_no_python_town_mapping(self):
        row = deepcopy(self.rows['uv26-tampere-ratina'])
        row.update(id='uv26-koekyla-tori', town='Koekylä', locative='Koekylässä', venue='Tori',
                   issuer='Koekylä', sources=[{'url': 'https://example.invalid/fixture', 'credit': 'A & B'}],
                   status='held', permission_evidence=None, detail='– Koe <testi> klo ${s1}.')
        self.data['events'].insert(0, row)
        self.assertEqual(self.build(), self.guide)
        row['status'] = 'announced'
        self.assertEqual(self.build(), self.guide)
        approve(row)
        guide = self.build()
        self.assertIn('Koekylä', entry(guide).places)
        self.assertEqual(len(guide['events']), len(self.events) + 1)
        self.assertEqual(guide['events'][1]['id'], self.events[0]['id'])
        page = guides.render_guide(guide, site.page, True)
        self.assertIn('id="koekyla"', page)
        self.assertIn('Koekylässä', page)
        self.assertIn('Koe &lt;testi&gt;', page)
        self.assertIn('A &amp; B', page)
        self.assertNotIn('<testi>', page)

    def test_legacy_evidence_cannot_cover_new_or_reworded_claims(self):
        row = self.rows['uv26-iisalmi-kirkkoaukio']
        row['detail'] += ' Muutettu väite.'
        with self.assertRaisesRegex(ValueError, 'Missing factual review'):
            self.build()
        approve(row)
        with self.assertRaisesRegex(ValueError, 'unreviewed guide evidence'):
            self.build()
        row['sources'].pop()
        approve(row)
        with self.assertRaisesRegex(ValueError, 'unreviewed guide evidence'):
            self.build()

    def test_invalid_times_evidence_and_sources_fail_closed(self):
        for updates in [
                {'start': '2026-12-31T20:00'}, {'start': '2026-12-31T20:00+03:00'},
                {'start': '2026-12-30T20:00+02:00'}, {'start': '2027-01-01T00:10+02:00'},
                {'end': '2026-12-31T20:00+02:00'}, {'end': '2026-12-31T19:59+02:00'}]:
            with self.subTest(updates=updates), self.assertRaises(ValueError):
                row = self.rows['uv26-kaarina-keskusta']
                row['sessions'] = [{'label': 'Koe', 'start': '2026-12-31T20:00+02:00',
                                    'end': '2026-12-31T20:10+02:00', **updates}]
                approve(row)
                self.build()
        self.data = deepcopy(self.original)
        row = self.data['events'][0]
        for url in ('http://example.invalid/', 'https://stt.fi/uutinen', 'https://www.yle.fi/a/123'):
            with self.subTest(url=url), self.assertRaises(ValueError):
                row['sources'][0]['url'] = url
                approve(row)
                self.build()
        self.data = deepcopy(self.original)
        row = self.data['events'][0]
        row['issuer'] = 'STT'
        approve(row)
        with self.assertRaises(ValueError):
            self.build()

    def test_missing_duplicate_ids_stolen_review_and_anchor_collisions_are_rejected(self):
        for kind in ('removed', 'duplicate', 'borrowed', 'collision', 'unchecked', 'undated'):
            self.data = deepcopy(self.original)
            row = self.data['events'][0]
            if kind == 'removed':  # a released row; later reviewed additions may follow it
                self.data['events'].pop(0)
            elif kind == 'duplicate':
                self.data['events'].append(row)
            elif kind == 'borrowed':
                self.data['events'].append(dict(row, id='uv26-fake'))
            elif kind == 'collision':
                row['town'] = 'Éspoo'
                approve(row)
            else:
                row['detail'] += ' Muutos.'
                approve(row)
                row['checked_at' if kind == 'unchecked' else 'revised_at'] = None
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                self.build()

    def test_later_note_is_hidden_before_its_revision(self):
        self.data['notes'].insert(0, {'heading': 'Myöhempi huomio', 'text': 'Uusi tieto.',
                                      'revised_at': '2099-01-01T00:00:00+02:00'})
        headings = [h for h, _ in self.build()['sections']]
        self.assertNotIn('Myöhempi huomio', headings)
        self.data['notes'][0]['revised_at'] = '2026-12-01T00:00:00+02:00'
        headings = [h for h, _ in self.build()['sections']]
        self.assertIn('Myöhempi huomio', headings)

class EarlyDisplays(unittest.TestCase):
    def test_region_list_holds_each_approved_display_once(self):
        from datetime import datetime
        from news_mvp import new_year, utility_guides
        path = '/oppaat/uudenvuoden-ilotulitukset-2026/'
        def built(value):
            return new_year.guide(path, 'https://uutistenlukija.fi', utility_guides._anchor, datetime.fromisoformat(value))
        self.assertNotIn(new_year.REGION_HEADING, dict(built('2026-12-23T12:59:00+02:00')['sections']))
        guide = built('2026-12-24T09:00:00+02:00')
        body = dict(guide['sections'])[new_year.REGION_HEADING]
        shown = [e for e in guide['events'] if e['status'] in ('announced', 'decision', 'permit', 'programme-pending')]
        self.assertEqual(body.count('<li>'), len(shown))
        self.assertIn('Turku', body.split('<h3>Varsinais-Suomi</h3>')[1].split('<h3>')[0])
        self.assertIn('Ratinan suvanto', body.split('<h3>Pirkanmaa</h3>')[1].split('<h3>')[0])
        self.assertNotIn('Vaasa', body)  # light shows only, no fireworks

    def test_other_events_come_before_the_town_details_and_name_their_sources(self):
        from datetime import datetime
        from news_mvp import new_year, new_year_events, utility_guides
        path = '/oppaat/uudenvuoden-ilotulitukset-2026/'
        def built(value):
            return new_year.guide(path, 'https://uutistenlukija.fi', utility_guides._anchor, datetime.fromisoformat(value))
        self.assertNotIn(new_year_events.TITLE, dict(built('2026-12-24T00:29:00+02:00')['sections']))
        guide = built('2026-12-24T09:00:00+02:00')
        listed = dict(guide['sections'])[new_year_events.TITLE]
        self.assertEqual(listed.count('<li>'), len(new_year_events.ROWS))
        self.assertTrue(all(row[4] and all(url.startswith('http') and credit for url, credit in row[4])
                            for row in new_year_events.ROWS))
        self.assertTrue(all('klo' in row[3] or 'arkista kellonaika' in row[3] or 'koko perheen ulkoilupäivä' in row[3]
                            for row in new_year_events.ROWS), 'a row without a clock must say so')
        full = next(g for g in utility_guides.guides(datetime.fromisoformat('2026-12-24T09:00:00+02:00')) if g['path'] == path)
        rendered = utility_guides.render_guide(full, lambda _title, body, *_args, **_kw: body, False)
        self.assertEqual(rendered.count(f'id="{new_year_events.ANCHOR}"'), 1)
        self.assertLess(rendered.index(f'href="#{new_year_events.ANCHOR}"'), rendered.index(f'id="{new_year_events.ANCHOR}"'))
        self.assertLess(rendered.index(f'id="{new_year_events.ANCHOR}"'), rendered.index('<section id="helsinki">'))

    def test_firework_bans_are_one_table_near_the_top_with_an_authority_behind_each(self):
        from datetime import datetime
        from news_mvp import firework_bans, new_year, new_year_events, utility_guides
        path = '/oppaat/uudenvuoden-ilotulitukset-2026/'
        def built(value):
            return new_year.guide(path, 'https://uutistenlukija.fi', utility_guides._anchor, datetime.fromisoformat(value))
        before = dict(built('2026-12-24T00:59:00+02:00')['sections'])
        self.assertNotIn(firework_bans.TITLE, before)
        self.assertIn('Kieltoalue Helsingissä', before)
        after = dict(built('2026-12-24T09:00:00+02:00')['sections'])
        # The separate notes are gone, and every town they named is in the table.
        self.assertFalse([title for title in after if title.startswith('Kieltoalue')])
        table = after[firework_bans.TITLE].split('</table>')[0].replace('&shy;', '')
        for town in ('Helsinki', 'Vantaa', 'Tampere', 'Hämeenlinna', 'Lappeenranta', 'Kuopio', 'Varkaus', 'Turku', 'Naantali',
                     'Raisio', 'Parainen', 'Salo', 'Uusikaupunki', 'Kajaani', 'Kittilä, Levi', 'Kemi', 'Tornio', 'Lahti', 'Laihia', 'Porvoo',
                     'Loviisa', 'Uusikaarlepyy', 'Vaasa', 'Närpiö', 'Kaskinen', 'Kristiinankaupunki', 'Seinäjoki', 'Joensuu', 'Pori', 'Rauma'):
            self.assertIn(f'<th scope="row">{town}</th>', table)
        # 28.-29.12. the last three confirmed: no empty 'earlier years' list may stay behind.
        self.assertNotIn('aiempina vuosina', after[firework_bans.TITLE])
        self.assertNotIn('<ul></ul>', after[firework_bans.TITLE])
        towns = [row[0] for row in firework_bans.ROWS]
        self.assertEqual(len(set(towns)), len(towns))
        self.assertEqual(table.count('<tr>'), len(towns) + 1)
        self.assertFalse(set(towns) & {row[0] for row in firework_bans.LAST_YEAR})
        full = next(g for g in utility_guides.guides(datetime.fromisoformat('2026-12-24T09:00:00+02:00')) if g['path'] == path)
        rendered = utility_guides.render_guide(full, lambda _title, body, *_args, **_kw: body, False)
        self.assertEqual(rendered.count(f'id="{firework_bans.ANCHOR}"'), 1)
        self.assertLess(rendered.index(f'id="{firework_bans.ANCHOR}"'), rendered.index(f'id="{new_year_events.ANCHOR}"'))

    def test_a_show_told_by_a_newsroom_is_attributed_registered_and_absent_from_earlier_editions(self):
        # 22.12. Mikkeli's midnight show was dropped because the city's permit went offline; the organisers had told Yle.
        from datetime import datetime
        from news_mvp import utility_guides
        path = '/oppaat/uudenvuoden-ilotulitukset-2026/'
        def built(value):
            return next(g for g in utility_guides.guides(datetime.fromisoformat(value)) if g['path'] == path)
        yle = 'https://yle.fi/a/74-20258548'
        def rows(guide):
            return {row['id'] for row in guide['events'] if any(s['url'] == yle for s in row['sources'])}
        self.assertEqual(rows(built('2026-12-27T05:00:00+02:00')), set())
        guide = built('2026-12-27T09:00:00+02:00')
        self.assertEqual(rows(guide), {'uv26-mikkeli-mikkelipuisto', 'uv26-mikkeli-ristiina'})
        now = datetime.fromisoformat('2026-12-27T09:00:00+02:00')
        lost = {**guide, 'events': [row for row in guide['events'] if row['id'] != 'uv26-mikkeli-ristiina']}
        changed = {**guide, 'events': [{**row, 'html': row['html'].replace('klo 18', 'klo 19')} for row in guide['events']]}
        for bad in (lost, changed):
            with self.assertRaises(ValueError):
                guide_evidence.validate_guide(bad, now)

    def test_night_transport_stands_above_the_town_details_with_the_operator_behind_each_row(self):
        from datetime import datetime
        from news_mvp import firework_bans, new_year, new_year_events, new_year_transport as rides, utility_guides
        path = '/oppaat/uudenvuoden-ilotulitukset-2026/'
        def built(value):
            return next(g for g in utility_guides.guides(datetime.fromisoformat(value)) if g['path'] == path)
        self.assertNotIn(rides.TITLE, dict(built('2026-12-27T00:59:00+02:00')['sections']))
        guide = built('2026-12-27T09:00:00+02:00')
        places = [row[0] for row in rides.ROWS]
        self.assertEqual(len(set(places)), len(places))
        self.assertEqual(rides.section().count('<tr>'), len(places) + 1)
        rendered = utility_guides.render_guide(guide, lambda _title, body, *_args, **_kw: body, False)
        self.assertEqual(rendered.count(f'id="{rides.ANCHOR}"'), 1)
        order = [rendered.index(f'id="{anchor}"') for anchor in (firework_bans.ANCHOR, rides.ANCHOR, new_year_events.ANCHOR, 'in-english')]
        self.assertEqual(order, sorted(order))
        self.assertLess(order[-1], rendered.index('<section id="helsinki">'))
        # The English and Swedish copies give the same last metro and extra trains as the Finnish table.
        times = ('36', '38', '46')
        for language, mark in (('en', ':'), ('sv', '.')):
            body = rides.abroad(language)
            self.assertEqual(rendered.count(html.escape(rides.ABROAD[language][0])), 1)
            for minute in times:
                self.assertIn(f'1{mark}{minute}', body)
            for clock in ('0.36', '1.06', '2.06', '2.18', '2.48', '3.18', '3.48'):
                self.assertIn(clock.replace('.', mark), body)
                self.assertIn(clock, rides.section())

    def test_the_forecast_covers_every_listed_town_and_leaves_the_page_when_it_is_old(self):
        from datetime import datetime, timedelta
        from news_mvp import firework_bans, new_year, new_year_weather as weather, utility_guides
        path = '/oppaat/uudenvuoden-ilotulitukset-2026/'
        issued = datetime.fromisoformat(json.loads(weather.DATA_PATH.read_text())['issued'].replace('Z', '+00:00'))
        def built(now):
            return new_year.guide(path, 'https://uutistenlukija.fi', utility_guides._anchor, now)
        self.assertNotIn(weather.TITLE, dict(built(issued - timedelta(minutes=1))['sections']))
        self.assertNotIn(weather.TITLE, dict(built(issued + weather.MAX_AGE)['sections']), 'an old forecast must not stay')
        self.assertIsNone(weather.load(datetime.fromisoformat(weather.UNTIL)))
        now = issued + timedelta(hours=1)
        data = weather.load(now)
        rows = {row['town']: row for row in data['rows']}
        self.assertFalse({event['town'] for event in built(now)['events']} - set(rows), 'a listed town has no forecast')
        for row in data['rows']:
            for point in (row['klo18'], row['klo24']):
                self.assertTrue(-45 <= point['temperature'] <= 12 and point['wind'] <= point['gust'] <= 45, row)
        # "Mustasaari" is also an island in Helsinki: the forecast must be for the municipality next to Vaasa.
        self.assertLessEqual(abs(rows['Mustasaari']['klo18']['temperature'] - rows['Vaasa']['klo18']['temperature']), 2)
        guide = next(g for g in utility_guides.guides(now) if g['path'] == path)
        rendered = utility_guides.render_guide(guide, lambda _title, body, *_args, **_kw: body, False)
        self.assertEqual(rendered.count(f'id="{weather.ANCHOR}"'), 1)
        self.assertLess(rendered.index(f'href="#{weather.ANCHOR}"'), rendered.index(f'id="{weather.ANCHOR}"'))
        self.assertLess(rendered.index(f'id="{weather.ANCHOR}"'), rendered.index(f'id="{firework_bans.ANCHOR}"'))
        for code in ('en', 'sv'):
            self.assertEqual(rendered.count(weather.ABROAD[code][0]), 1)
        self.assertIn('avoin data, CC BY 4.0', rendered)

    def test_english_and_swedish_lists_hold_every_display_and_follow_the_approved_clocks(self):
        import copy
        from datetime import datetime
        from news_mvp import new_year, new_year_events, new_year_languages as languages, utility_guides
        path = '/oppaat/uudenvuoden-ilotulitukset-2026/'
        def built(value):
            return new_year.guide(path, 'https://uutistenlukija.fi', utility_guides._anchor, datetime.fromisoformat(value))
        self.assertFalse(set(languages.TITLES.values()) & set(dict(built('2026-12-24T23:59:00+02:00')['sections'])))
        guide = built('2026-12-25T09:00:00+02:00')
        live = {event['id'].removeprefix('uv26-'): event for event in guide['events']}
        named = [ident for row in languages.MAIN for ident in row[0]]
        self.assertEqual(len(named), len(set(named)))
        self.assertFalse(set(named) - set(live), 'a translated row names an event that is no longer listed')
        for code in ('en', 'sv'):
            body = languages.section(guide['events'], code)
            self.assertEqual(body.count('<tr>'), len(languages.MAIN) + 1)
            self.assertNotIn('$', body)
            for ident, event in live.items():
                if event['status'] in ('announced', 'decision', 'permit', 'programme-pending'):
                    self.assertIn(f'href="#{event["anchor"]}"', body, ident)
        # A corrected clock changes the sentence; a cancelled display leaves the list at once.
        events = copy.deepcopy(list(guide['events']))
        tampere = next(event for event in events if event['id'] == 'uv26-tampere-ratina')
        tampere['sessions'][0]['start'] = '2026-12-31T21:30+02:00'
        self.assertIn('Fireworks at 21:30 over the Ratina', languages.section(events, 'en'))
        tampere['status'] = 'cancelled'
        self.assertNotIn('Ratina', languages.section(events, 'en'))
        self.assertNotIn('Tammerfors</a>', languages.section(events, 'sv'))
        # A replacement under a new ID still appears without any translation work.
        tampere.update(id='uv26-tampere-uusi', status='announced')
        self.assertIn('Tampere</a>: 21:30 (Ratinan suvanto)', languages.section(events, 'en'))
        full = next(g for g in utility_guides.guides(datetime.fromisoformat('2026-12-25T09:00:00+02:00')) if g['path'] == path)
        rendered = utility_guides.render_guide(full, lambda _title, body, *_args, **_kw: body, False)
        for code, anchor in languages.ANCHORS.items():
            self.assertEqual(rendered.count(f'<section id="{anchor}" lang="{code}">'), 1)
            self.assertLess(rendered.index(f'href="#{anchor}"'), rendered.index(f'id="{anchor}"'))
            self.assertLess(rendered.index(f'id="{new_year_events.ANCHOR}"'), rendered.index(f'id="{anchor}"'))
            self.assertLess(rendered.index(f'id="{anchor}"'), rendered.index('<section id="helsinki">'))

    def test_early_list_uses_confirmed_eve_times_only_from_its_release(self):
        from datetime import datetime
        from news_mvp import new_year, utility_guides
        path = '/oppaat/uudenvuoden-ilotulitukset-2026/'
        def sections(value):
            now = datetime.fromisoformat(value)
            return dict(new_year.guide(path, 'https://uutistenlukija.fi', utility_guides._anchor, now)['sections'])
        self.assertNotIn(new_year.EARLY_HEADING, sections('2026-12-23T05:00:00+02:00'))
        body = sections('2026-12-24T09:00:00+02:00')[new_year.EARLY_HEADING]
        self.assertIn('Kerava (Aurinkomäki)', body.split('Klo 18.00')[1].split('</li>')[0])
        self.assertNotIn('Tampere (Ratinan suvanto)', body)  # klo 22
        self.assertIn('Oulu (Rotuaari, tuli- ja pyroshow)', body)
        # A programme announced later (Perho, 31.12.) is not on the page of 24.12.; on New Year's Eve every line is.
        self.assertEqual(body.split('Tarkkaa kellonaikaa')[1].count('<li>'), len(new_year.EARLY_UNTIMED) - 1)
        eve = sections('2026-12-31T13:30:00+02:00')[new_year.EARLY_HEADING]
        self.assertEqual(eve.split('Tarkkaa kellonaikaa')[1].count('<li>'), len(new_year.EARLY_UNTIMED))
        clocks = [part[:5] for part in body.split('<strong>Klo ')[1:]]
        self.assertEqual(clocks, sorted(clocks))
        self.assertTrue(all('17.00' <= clock <= '21.00' for clock in clocks))
