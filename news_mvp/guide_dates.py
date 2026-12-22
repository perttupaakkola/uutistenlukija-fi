"""Dated guide facts and build-time Helsinki projections, never freshness stamps."""
from datetime import date, datetime
import json
from pathlib import Path
import re
from zoneinfo import ZoneInfo

FI = ZoneInfo('Europe/Helsinki')
# Last relevant date in each seasonal edition. Vaccination dates name the
# specific listed campaign, never claim that vaccinations themselves ended.
EVENT_ENDS = {
    'kellojen-siirto-2026': ('2026-10-25', 'Kelloja siirrettiin'),
    'liputuspaivat-2026': ('2026-12-08', 'Oppaan viimeinen liputuspäivä oli'),
    'influenssarokotus-2026': ('2026-11-20', 'Oppaan Helsingin rokotusjakso päättyi'),
    'koronarokotus-2026': ('2026-12-01', 'Oppaan Keski-Suomen rokotusjakso päättyi'),
    'pyhainpaiva-halloween-2026': ('2026-10-31', 'Tapahtuma oli'),
    'isanpaiva-2026': ('2026-11-08', 'Tapahtuma oli'),
    'isanpaiva-tervehdykset-2026': ('2026-11-08', 'Tapahtuma oli'),
    'pikkujoulut-2026': ('2026-12-19', 'Oppaan viimeinen pikkujouluviikonloppu päättyi'),
    'veronpalautus-2026': ('2026-12-03', 'Vuoden viimeinen veronpalautuspäivä oli'),
    'adventti-2026': ('2026-12-20', 'Neljäs adventti oli'),
    'black-friday-2026': ('2026-11-27', 'Tapahtuma oli'),
    'itsenaisyyspaiva-2026': ('2026-12-06', 'Tapahtuma oli'),
    'halloween-tapahtumat-2026': ('2026-11-01', 'Oppaan tapahtumat päättyivät'),
    'lucian-paiva-2026': ('2026-12-13', 'Lucian päivä oli'),
    'joulupaketit-2026': ('2026-12-22', 'Oppaan viimeinen lähetyspäivä oli'),
    'joulu-2026': ('2026-12-26', 'Joulupyhät päättyivät'),
    'joulumarkkinat-2026': ('2027-01-10', 'Oppaan viimeinen markkinapäivä oli'),
    'kauneimmat-joululaulut-2026': ('2027-01-06', 'Oppaan viimeinen laulutilaisuus oli'),
    'uudenvuoden-ilotulitukset-2026': ('2027-01-01', 'Oppaan viimeinen tapahtumapäivä oli'),
    'paasiainen-2027': ('2027-03-29', 'Pääsiäispyhät päättyivät'),
    'eduskuntavaalit-2027': ('2027-04-18', 'Vaalipäivä oli'),
}


def label(day):
    return f'{day.day}.{day.month}.{day.year}'


def phase_rows():
    data = json.loads((Path(__file__).resolve().parents[1] / 'data/moon_phases_2026_2027.json').read_text())
    return [(datetime.fromisoformat(row['at']).astimezone(FI), row['phase']) for row in data['phases']]


def apply_dates(guide, now):
    local = now.astimezone(FI)
    slug = guide['path'].strip('/').split('/')[-1]
    if slug in EVENT_ENDS:
        value, text = EVENT_ENDS[slug]
        end = date.fromisoformat(value)
        guide['event_end'] = value
        if local.date() > end:
            guide['past_notice'] = f'{text} {label(end)}.'
    past_leads = {
        'liputuspaivat-2026': (('liputuspäivät ovat', 'liputuspäivät olivat'),
                              ('liputuspäiviä ovat', 'liputuspäiviä olivat')),
        'pyhainpaiva-halloween-2026': (('Halloween on', 'Halloween oli'),
            ('suosittelevat', 'suosittelivat'), ('pyytävät', 'pyysivät'),
            ('30.10. on', '30.10. oli'), ('ovat pyhäinpäivänä auki', 'olivat pyhäinpäivänä auki')),
        'pikkujoulut-2026': (('sopivia perjantaita ovat', 'sopivia perjantaita olivat'),
                             ('6.12. on', '6.12. oli'), ('on osalle', 'oli osalle')),
        'adventti-2026': (('on vuonna 2026', 'oli vuonna 2026'), ('Toinen adventti on', 'Toinen adventti oli')),
        'black-friday-2026': (('on vuonna 2026', 'oli vuonna 2026'), ('Cyber Monday on', 'Cyber Monday oli')),
        'itsenaisyyspaiva-2026': (('vietetään', 'vietettiin'), ('täyttää', 'täytti'),
            ('on tänä vuonna', 'oli vuonna 2026'), ('osuu sunnuntaille', 'osui sunnuntaille'), ('ei tuo', 'ei tuonut')),
        'halloween-tapahtumat-2026': (('Halloween on', 'Halloween oli'), ('tapahtumat ovat', 'tapahtumat olivat'),
            ('30.10. on', '30.10. oli'), ('on auki', 'oli auki'), ('Kirjastoissa on', 'Kirjastoissa oli'),
            ('Moni kunta suosittelee', 'Moni kunta suositteli')),
        'isanpaiva-tervehdykset-2026': (('Isänpäivä on', 'Isänpäivä oli'),),
    }
    if guide.get('past_notice'):
        for before, after in past_leads.get(slug, ()):
            guide['answer'] = guide['answer'].replace(before, after)
    if slug == 'isanpaiva-2026' and guide.get('past_notice'):
        guide['answer'] = guide['answer'].replace(
            'Isänpäivää vietetään Suomessa marraskuun toisena sunnuntaina, vuonna 2026 sunnuntaina 8. marraskuuta.',
            'Vuonna 2026 isänpäivä oli sunnuntaina 8. marraskuuta. Isänpäivää vietetään Suomessa marraskuun toisena sunnuntaina.')
    if slug == 'taysikuu-2026-2027':
        rows = phase_rows()
        full = [dt for dt, phase in rows if phase == 'Full Moon']
        upcoming = next((dt for dt in full if dt >= local), None)
        if upcoming:
            sentence = f'Seuraava täysikuu on {label(upcoming)} klo {upcoming:%H.%M} Suomen aikaa.'
        else:
            sentence = 'Oppaan täysikuut vuosilta 2026–2027 ovat ohi. Tarkista seuraava täysikuu almanakasta.'
        guide['answer'] = sentence + ' Kuu näyttää täydeltä noin vuorokauden ennen ja jälkeen tarkan hetken.'
        guide['description'] = sentence + ' Täysikuut 2026–2027 ja kuun vaiheet Suomen aikaan.'
        def instant(dt):
            return f'{label(dt)} klo {dt:%H.%M}'
        full_html = '<p>Täysikuut lokakuusta 2026 vuoden 2027 loppuun, Suomen aikaa:</p><ul>' + ''.join(
            f'<li>{instant(dt)}</li>' for dt in full) + '</ul>'
        phase_names = {'Full Moon': 'Täysikuu', 'New Moon': 'Uusikuu',
                       'First Quarter': 'Ensimmäinen neljännes', 'Last Quarter': 'Viimeinen neljännes'}
        phases_html = '<ul>' + ''.join(f'<li>{phase_names[phase]}: {instant(dt)}</li>'
                                     for dt, phase in rows if dt < datetime(2027, 4, 1, tzinfo=FI)) + '</ul>'
        guide['sections'] = ((guide['sections'][0][0], full_html),
                             (guide['sections'][1][0], phases_html), *guide['sections'][2:])
        guide['sections'] = tuple((title, re.sub(r'<p>Kuun vaiheiden hetket.*?</p>',
            '<p>Ajat perustuvat Yhdysvaltain laivaston observatorion (USNO) julkaistuihin kuun vaiheisiin ja on muunnettu Suomen aikaan.</p>', body))
            for title, body in guide['sections'])
        guide['source'] = 'https://aa.usno.navy.mil/data/MoonPhases'
        guide['source_label'] = 'USNO: kuun vaiheet 2026–2027 (UTC, muunnettu Suomen aikaan)'
    if slug == 'joulupaketit-2026' and local.date() >= date(2026, 12, 19):
        guide['answer'] = ('Postin tavallisten kotimaan joulupakettien viimeinen lähetyspäivä oli 18.12.2026 '
                           'ja kotimaan joulukorttien 16.12.2026. Matkahuollon ja DSV:n viimeinen päivä oli '
                           '21.12.2026 ja PostNordin 22.12.2026. Tarkista kuljetusyhtiöltä, onko jouluksi '
                           'ehtivää toimitusta enää saatavilla.')
        if local.date() < date(2026, 12, 23):
            guide['answer'] = ('Postin tavallisten kotimaan joulupakettien lähetysaika päättyi 18.12.2026 '
                               'ja joulukorttien 16.12.2026. Matkahuollon ja DSV:n viimeinen ilmoitettu '
                               'lähetyspäivä: 21.12.2026; PostNordin: 22.12.2026. Tavalliset lähetysajat '
                               'ovat jo pääosin ohi. Tarkista mahdollinen jouluksi ehtivä toimitus kuljetusyhtiöltä.')
    if slug in ('influenssarokotus-2026', 'koronarokotus-2026') and guide.get('past_notice'):
        guide['answer'] = ('Tämä opas kokoaa syksyn 2026 rokotuskampanjan tiedot. '
                           'Tarkista nykyiset rokotusajat ja rokotusoikeus omalta hyvinvointialueeltasi.')
    if slug == 'veronpalautus-2026' and guide.get('past_notice'):
        guide['answer'] = guide['answer'].replace('maksetaan', 'maksettiin').replace('päättyy', 'päättyi')
