"""Every guide and representation must survive clocks beyond editorial review."""
from datetime import datetime, timedelta
import copy
import unittest

from news_mvp import calendar_feed, guide_dates, holiday_reference, llms_exports, site, utility_guides
from ops.guide_date_check import check


class DatedGuides(unittest.TestCase):
    def test_every_guide_at_offsets_and_all_near_expiries(self):
        now = datetime.now(guide_dates.FI)
        originals = utility_guides.guides(now)
        # A list whose newest rows were checked today may show today's date from the hour they appear.
        # What may never happen: a date that follows the reader's clock.
        latest = datetime(2028, 1, 10, 12, tzinfo=guide_dates.FI)
        reviewed = {g['path']: {g['updated'], *(n['updated'] for n in utility_guides.guides(latest) if n['path'] == g['path'])}
                    for g in originals}
        for path, days in reviewed.items():
            self.assertLessEqual(max(days)[:10], (now + timedelta(days=1)).date().isoformat(), path)
        # A fixed horizon: the passing of time alone must never turn the suite red and stop an unrelated release.
        # Every day up to it was swept on 23 Dec 2026. Move it when the 2028 editions are written.
        horizon = datetime(2028, 1, 10, 12, tzinfo=guide_dates.FI)
        moments = {min(now + timedelta(days=days), max(now, horizon)) for days in (0, 1, 7, 16, 30, 60, 90, 365)}
        for expiry in [*guide_dates.expiries(originals), holiday_reference.EXPIRES]:
            if now <= expiry <= now + timedelta(days=60):
                moments.update((expiry - timedelta(minutes=1), expiry, expiry + timedelta(minutes=1)))
        csv = utility_guides.kela_payments_csv()
        event_lines = lambda ics: [line for line in ics.splitlines() if not line.startswith('DTSTAMP:')]
        calendar = event_lines(calendar_feed.ics(now))
        for moment in sorted(moments):
            guides = utility_guides.guides(moment)
            for guide in guides:
                with self.subTest(path=guide['path'], clock=moment.isoformat()):
                    markup = utility_guides.render_guide(guide, site.page, True)
                    self.assertEqual(check(markup, guide, moment), [])
                    self.assertIn(guide['updated'], reviewed[guide['path']])
                    # Text exports derive their copy from the projected guide.
                    markdown = llms_exports.guide_markdown(guide)
                    self.assertIn(guide['answer'].strip(), markdown)
            reference = holiday_reference.render(moment, site.page, True)
            self.assertEqual(check(reference, {'path': holiday_reference.PATH}, moment), [])
            if moment >= holiday_reference.EXPIRES:
                self.assertIn('maksuttoman tekemisen arkisto', reference)
            moon = next(g for g in guides if 'taysikuu-' in g['path'])
            next_moon = next((dt for dt, phase in guide_dates.phase_rows()
                              if phase == 'Full Moon' and dt > moment), None)
            if next_moon:
                self.assertIn(f'{guide_dates.label(next_moon)} klo {next_moon:%H.%M}', moon['answer'])
            full = llms_exports.llms_full_txt(moment, guides_list=guides)
            self.assertTrue(full)
            # Calendar/CSV dates are fixed historical rows, not rolling promises.
            self.assertEqual(utility_guides.kela_payments_csv(), csv)
            self.assertEqual(event_lines(calendar_feed.ics(moment)), calendar)
            self.assertIn('BEGIN:VCALENDAR', calendar_feed.ics(moment))

    def test_three_new_undeclared_promises_are_caught_in_real_render(self):
        now = datetime.fromisoformat('2026-12-23T12:00+02:00')
        original = utility_guides.guides(now)[2]
        for field, text, rule in (
                ('answer', 'Seuraava tapaaminen on 7.12.2026.', 'expired-promise'),
                ('description', 'Tänään 22.12.2026 avataan kirjasto.', 'wrong-date'),
                ('sections', (('Milloin haku päättyy?', '<p>Haku päättyy 7.1.2027.</p>'),
                              ('Kuka voi hakea?', '<p>Kunnan asukkaat.</p>')), 'undeclared-dated-promise')):
            planted = copy.deepcopy(original)
            planted['path'] = '/oppaat/uusi-istutettu-opas/'
            planted[field] = text
            markup = utility_guides.render_guide(planted, site.page, True)
            if field == 'sections':
                self.assertIn('FAQPage', markup)
            findings = check(markup, planted, now)
            self.assertIn(rule, [f['rule'] for f in findings])

    def test_present_tense_about_a_passed_day_is_caught_however_it_is_worded(self):
        now = datetime.fromisoformat('2027-02-20T12:00+02:00')
        original = next(g for g in utility_guides.guides(now) if 'elakkeet-2027' in g['path'])
        for text in ('Ilmoittautuminen on auki 5.1.2027 asti.', 'Hakuaika jatkuu 10.1.2027 saakka.',
                     'Näyttely avautuu 28.12.2026.', 'Tuki maksetaan 4.1.2027.', 'Konsertti järjestetään 2.1.2027 Oulussa.',
                     'Haku alkaa maanantaina 11.1.2027.', 'Ensi viikolla koulut ovat kiinni.'):
            for field in ('answer', 'sections'):
                with self.subTest(text=text, field=field):
                    planted = dict(original, path='/oppaat/uusi-istutettu-opas/')
                    planted[field] = text if field == 'answer' else (('Milloin?', '<p>' + text + '</p>'),)
                    self.assertTrue(check(utility_guides.render_guide(planted, site.page, True), planted, now))
        for text in ('Haku päättyi 10.1.2027.', 'Tiedot on tarkistettu 5.1.2027.', 'Sääntö on ollut voimassa 1.12.2024 alkaen.',
                     'Tuki maksetaan 1.3.2027.'):
            with self.subTest(true=text):
                planted = dict(original, path='/oppaat/uusi-istutettu-opas/', answer=text)
                self.assertEqual(check(utility_guides.render_guide(planted, site.page, True), planted, now), [])

    def test_a_passed_day_is_caught_beside_a_coming_one(self):
        # 1 Jan 2027: the New Year guide would have said "Loppiainen on 6.1." until 12 January.
        now = datetime.fromisoformat('2027-01-08T12:00+02:00')
        original = next(g for g in utility_guides.guides(now) if 'elakkeet-2027' in g['path'])
        for text, stale in (('Loppiainen on keskiviikkona 6.1.2027, ja koulut alkavat kunnasta riippuen 4.–11.1.2027.', True),
                            ('Loppiainen oli keskiviikkona 6.1.2027, ja koulut alkavat kunnasta riippuen 4.–11.1.2027.', False),
                            ('Eläke maksetaan 4.1.2027, 1.2.2027 ja 1.3.2027.', False)):
            with self.subTest(text=text):
                planted = dict(original, path='/oppaat/uusi-istutettu-opas/', answer=text)
                found = check(utility_guides.render_guide(planted, site.page, True), planted, now)
                self.assertEqual('stale-present' in {row['rule'] for row in found}, stale)

    def test_every_declared_fact_is_still_on_its_page(self):
        # Editing a sentence without its dated fact would silently switch the ending off.
        for slug, facts in guide_dates.FACTS.items():
            for fact in facts:
                with self.subTest(slug=slug, fact=fact.value[:60]):
                    guide = next(g for g in utility_guides.guides(fact.expires - timedelta(minutes=1))
                                 if g['path'].strip('/').endswith(slug))
                    self.assertIn(fact.value, '\n'.join(map(str, [guide['answer'], guide['description'], guide.get('title'),
                                  *(part for section in guide['sections'] for part in section)])))

    def test_shared_projection_reaches_faq_metadata_schema_and_downloads(self):
        before = datetime.fromisoformat('2027-01-07T23:59+02:00')
        expiry = datetime.fromisoformat('2027-01-08T00:00+02:00')
        fact = guide_dates.DatedFact('Haku päättyy 7.1.2027.', expiry, 'Haku päättyi 7.1.2027.')
        guide = dict(utility_guides.guides(before)[2], path='/oppaat/uusi-opas/',
                     answer=fact.value, description=fact.value,
                     sections=(('Milloin haku päättyy?', '<p>' + fact.value + '</p>'),
                               ('Kuka voi hakea?', '<p>Kunnan asukkaat.</p>')),
                     dated_facts=(fact,), downloads={'ajat.txt': fact.value})
        guide_dates.apply_dates(guide, before)
        self.assertIn(fact.value, utility_guides.render_guide(guide, site.page, True))
        guide_dates.apply_dates(guide, expiry)
        markup = utility_guides.render_guide(guide, site.page, True)
        self.assertNotIn(fact.value, markup)
        self.assertIn(fact.afterwards, markup)
        self.assertIn('FAQPage', markup)
        self.assertEqual(guide['downloads']['ajat.txt'], fact.afterwards)
        self.assertEqual(check(markup, guide, expiry), [])
        self.assertIn(fact.afterwards, llms_exports.guide_markdown(guide))

    def test_known_helsinki_instant_and_year_boundaries(self):
        for when in ('2026-12-24T03:27+02:00', '2026-12-24T03:29+02:00',
                     '2026-12-31T23:59+02:00', '2027-01-01T00:01+02:00',
                     '2027-04-18T19:59+03:00', '2027-04-18T20:01+03:00',
                     '2028-01-01T12:00+02:00'):
            moment = datetime.fromisoformat(when)
            for guide in utility_guides.guides(moment):
                with self.subTest(clock=when, path=guide['path']):
                    markup = utility_guides.render_guide(guide, site.page, True)
                    self.assertEqual(check(markup, guide, moment), [])
                    if moment.year >= 2027:
                        self.assertNotIn('tänäkään vuonna', markup)

    def test_cyber_monday_does_not_expire_with_black_friday(self):
        for when, verb in (('2026-11-28T12:00+02:00', 'on'),
                           ('2026-11-30T23:59+02:00', 'on'),
                           ('2026-12-01T00:00+02:00', 'oli')):
            guide = next(g for g in utility_guides.guides(datetime.fromisoformat(when))
                         if 'black-friday-' in g['path'])
            self.assertIn('Black Friday oli', guide['answer'])
            self.assertIn(f'Cyber Monday {verb} maanantaina 30.11.2026.', guide['answer'])

    def test_naive_fact_clock_is_refused(self):
        with self.assertRaises(ValueError):
            guide_dates.DatedFact('Today', datetime(2026, 12, 23))


if __name__ == '__main__':
    unittest.main()
