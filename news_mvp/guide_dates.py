"""Dated guide facts and build-time Helsinki projections, never freshness stamps."""
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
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
    'joulumarkkinat-2026': ('2027-01-10', 'Oppaan viimeinen joulumarkkinapäivä oli'),
    'kauneimmat-joululaulut-2026': ('2027-01-06', 'Oppaan viimeinen laulutilaisuus oli'),
    'uudenvuoden-ilotulitukset-2026': ('2027-01-01', 'Oppaan viimeinen tapahtumapäivä oli'),
    'paasiainen-2027': ('2027-03-29', 'Pääsiäispyhät päättyivät'),
    'eduskuntavaalit-2027': ('2027-04-18', 'Vaalipäivä oli'),
}



@dataclass(frozen=True)
class DatedFact:
    """An exact piece of copy, its exclusive Helsinki expiry, and its successor.

    Use a dated fact for relative promises. Calendar tables explicitly naming an
    edition remain historical reference data. Do not roll unpublished dates into
    another year. The same projection feeds prose, metadata, FAQ and exports.
    """
    value: str
    expires: datetime
    afterwards: str = ''

    def __post_init__(self):
        if self.expires.tzinfo is None or self.expires.utcoffset() is None:
            raise ValueError('Dated facts require an aware Helsinki expiry')
        if not self.value:
            raise ValueError('Dated facts require nonempty copy')

    def at(self, now):
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError('Aware current time required')
        return self.value if now < self.expires else self.afterwards


def until(value, expiry, afterwards=''):
    return DatedFact(value, datetime.fromisoformat(expiry).replace(tzinfo=FI), afterwards)


def project(value, facts, now):
    """Project copy once, before consumers derive their own representation."""
    if isinstance(value, str):
        for fact in facts:
            value = value.replace(fact.value, fact.at(now))
        return value
    if isinstance(value, dict):
        return {key: project(item, facts, now) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return type(value)(project(item, facts, now) for item in value)
    return value


FACTS = {
    'joulukuusen-kerays-2027': (
        until('Vaasan puutarhajäteasema on auki vain 31.12.2026 asti', '2027-01-01T00:00',
              'Vaasan puutarhajäteasema oli auki vain 31.12.2026 asti'),
        until('Maksuton, jos kuusi on keräyspaikalla viimeistään loppiaisena 6.1.2027; keräys alkaa torstaina 7.1.',
              '2027-01-07T00:00',
              'Maksuton, jos kuusi oli keräyspaikalla viimeistään loppiaisena 6.1.2027; keräys alkoi torstaina 7.1.'),
    ),
    'black-friday-2026': (
        until('Cyber Monday on maanantaina 30.11.2026.', '2026-12-01T00:00',
              'Cyber Monday oli maanantaina 30.11.2026.'),
        until('Black Friday on perjantaina 27.11.2026 ja Cyber Monday', '2026-12-01T00:00',
              'Black Friday oli perjantaina 27.11.2026 ja Cyber Monday'),
    ),
    'joulumarkkinat-2026': (
        until('on Senaatintorilla perjantaista 27.11. tiistaihin 22.12.2026', '2026-12-22T19:00',
              'oli Senaatintorilla perjantaista 27.11. tiistaihin 22.12.2026'),
        until('Tampereen Joulutori Keskustorilla on auki', '2026-12-23T00:00',
              'Tampereen Joulutorin päivät Keskustorilla olivat'),
        until('Helsingin ja Tampereen joulunavaukset ovat', '2026-11-22T00:00',
              'Helsingin ja Tampereen joulunavaukset olivat'),
    ),
    'paasiainen-2027': (
        until('Pääsiäinen 2027 on', '2027-03-30T00:00', 'Pääsiäinen 2027 oli'),
        until('pääsiäisestä tulee neljän päivän vapaa', '2027-03-30T00:00',
              'pääsiäisestä tuli neljän päivän vapaa'),
    ),
    'kaamos-2026': (
        until('Kaamos alkaa vuonna 2026', '2027-01-17T00:00', 'Kaamos alkoi vuonna 2026'),
        until('aurinko ei laskelmamme mukaan nouse', '2027-01-17T00:00', 'aurinko ei laskelmamme mukaan noussut'),
        until('kaamos on noin', '2027-01-09T00:00', 'kaamos oli noin'),
        until('Helsingissä lyhin päivä 21.12.2026 on noin', '2026-12-22T00:00',
              'Helsingissä lyhin päivä 21.12.2026 oli noin'),
    ),
    'elakkeet-2027': (
        until('työeläkkeet nousevat 1.1.2027', '2027-01-01T00:00', 'työeläkkeet nousivat 1.1.2027'),
        until('työeläkkeet nousevat 2,58 %', '2027-01-01T00:00', 'työeläkkeet nousivat 2,58 %'),
        until('prosentin korotus tehdään 1.1.2027', '2027-01-01T00:00',
              'prosentin korotus tehtiin 1.1.2027'),
        until('hinta on helmikuun loppuun 30,20 euroa', '2027-03-01T00:00', 'hinta oli helmikuun loppuun 30,20 euroa'),
        until('käynnin enimmäishinnan on määrä nousta 1.3.2027 37,20 euroon', '2027-03-01T00:00',
              'käynnin enimmäishinta nousi 1.3.2027 37,20 euroon'),
    ),
    'itsenaisyyspaiva-2026': (
        until('Seuraava arkipäivä</strong>: maanantai 7.12.2026 on tavallinen työpäivä',
              '2026-12-07T00:00',
              'Itsenäisyyspäivän jälkeinen arkipäivä</strong>: maanantai 7.12.2026 oli tavallinen työpäivä'),
        until('Seuraavina vuosina tilanne on parempi:', '2027-01-01T00:00', ''),
    ),
    'laskettelukausi-2026-2027': (
        # No official closing day is known. Expire this opening-season claim
        # after its stated December/January window, never invent a season end.
        until('Laskettelukausi 2026–2027 on käynnissä:', '2027-02-01T00:00',
              'Laskettelukausi 2026–2027:'),
        until('ovat jo talvikaudessa, ja Etelä- sekä Keski-Suomen keskukset avaavat rinteitä pakkastilanteen mukaan joulun ja tammikuun aikana.',
              '2027-02-01T00:00',
              'avasivat kauden syksyllä 2026. Avoimet rinteet ja hissit tarkistat keskusten omilta sivuilta.'),
    ),
    'kauneimmat-joululaulut-2026': (
        until('Vilkkain päivä on 3. adventti', '2026-12-14T00:00', 'Vilkkain päivä oli 3. adventti'),
        until('Kauneimpia Joululauluja lauletaan vuonna 2026', '2027-01-07T00:00',
              'Kauneimpia Joululauluja laulettiin vuonna 2026'),
        until('Helsingissä tilaisuuksia on yli 150.', '2027-01-07T00:00',
              'Helsingissä tilaisuuksia oli yli 150.'),
        until('jolloin esimerkiksi Tampereella on ainakin kymmenen tilaisuutta ja Hyvinkään kirkossa lauletaan tauotta', '2026-12-14T00:00',
              'jolloin esimerkiksi Tampereella oli ainakin kymmenen tilaisuutta ja Hyvinkään kirkossa laulettiin tauotta'),
    ),
    'joulupaketit-2026': (
        until('Tarkista kuljetusyhtiöltä, onko jouluksi ehtivää toimitusta enää saatavilla.',
              '2026-12-25T00:00'),
    ),
    'eduskuntavaalit-2027': (
        until('vaalipäivä on sunnuntai 18.4.2027', '2027-04-18T20:00',
              'vaalipäivä oli sunnuntai 18.4.2027'),
        until('Vaalipäivänä äänestyspaikat ovat auki kello 9–20.', '2027-04-18T20:00',
              'Vaalipäivän äänestys päättyi 18.4.2027 kello 20.'),
        until('Ennakkoon voi äänestää kotimaassa keskiviikosta 7.4. tiistaihin 13.4.2027 ja ulkomailla 7.–10.4.2027.',
              '2027-04-11T00:00',
              'Ennakkoäänestys kotimaassa: 7.–13.4.2027. Ulkomaan ennakkoäänestys päättyi 10.4.2027.'),
        until('Ennakkoäänestys kotimaassa: 7.–13.4.2027.', '2027-04-14T00:00',
              'Kotimaan ennakkoäänestys päättyi 13.4.2027.'),
    ),
    'veronpalautus-2026': (
        until('Verotus päättyy syyskuussa:', '2026-10-01T00:00', 'Verotus päättyi syyskuussa:'),
        until('Verotus päättyy lokakuussa:', '2026-11-01T00:00', 'Verotus päättyi lokakuussa:'),
    ),
    'pyhapaivat-2027': (
        until('viikko 52 päättyy sunnuntaina 2.1.2028', '2028-01-03T00:00',
              'viikko 52 päättyi sunnuntaina 2.1.2028'),
        until('viikko 1 alkaa ma 4.1.2027', '2027-01-05T00:00',
              'viikko 1 alkoi ma 4.1.2027'),
        until('ensimmäinen viikko alkaa maanantaina 4.1.2027', '2027-01-05T00:00',
              'ensimmäinen viikko alkoi maanantaina 4.1.2027'),
    ),
    'joulu-2026': (
        until('Joulu 2026 osuu', '2026-12-27T00:00', 'Joulu 2026 osui'),
        until('Peruskoulujen joululoma alkaa useimmissa kaupungeissa maanantaina 21.12. tai keskiviikkona 23.12.2026 ja päättyy loppiaisena 6.1.2027.',
              '2027-01-07T00:00',
              'Peruskoulujen joululoma alkoi useimmissa kaupungeissa 21.12. tai 23.12.2026 ja päättyi loppiaisena 6.1.2027.'),
        until('Mikkelissä se päättyy jo 3.1.2027', '2027-01-04T00:00', 'Mikkelissä se päättyi jo 3.1.2027'),
        until('lauantaihin: jouluaatto on torstaina 24.12.', '2026-12-27T00:00',
              'lauantaihin: jouluaatto oli torstaina 24.12.'),
        until('Välipäivät ovat ma 28.–to 31.12., uudenvuodenpäivä on perjantaina', '2027-01-07T00:00',
              'Välipäivät olivat ma 28.–to 31.12., uudenvuodenpäivä oli perjantaina'),
        until(' Jos työskentelet maanantaista perjantaihin ja jouluaatto sekä pyhät ovat vapaita, neljä vapaata välipäivää riittää yhtenäiseen lomaan jouluaatosta sunnuntaihin 3.1.2027.', '2027-01-06T23:01',  # the usual opening returns after Epiphany
             
              ''),
    ),
    'verokortti-2027': (
        until('tulee voimaan 1.1.2027', '2027-01-01T00:00', 'tuli voimaan 1.1.2027'),
        until('Verokortti saapuu OmaVeroon', '2026-12-16T00:00', 'Verokortti toimitettiin OmaVeroon'),
        until('Vuoden 2027 verokortti tulee sähköisesti OmaVeroon', '2026-12-09T00:00',
              'Vuoden 2027 verokortti tuli sähköisesti OmaVeroon'),
        until('verokortti tulee postitse <strong>joulukuun 2026', '2027-01-01T00:00',
              'verokortti tuli postitse <strong>joulukuun 2026'),
        until('tulee voimaan <strong>1.1.2027</strong>', '2027-01-01T00:00',
              'tuli voimaan <strong>1.1.2027</strong>'),
        until('Vuoden 2026 verokortin voi tilata OmaVerossa', '2026-12-19T00:00',
              'Vuoden 2026 verokortin saattoi tilata OmaVerossa'),
    ),
    'pyhainpaiva-halloween-2026': (
        until('Halloween on lauantaina 31.10.2026', '2026-11-01T00:00',
              'Halloween oli lauantaina 31.10.2026'),
    ),
    'adventti-2026': (
        until('Ensimmäinen adventtisunnuntai on 29.11.2026', '2026-12-21T00:00',
              'Ensimmäinen adventtisunnuntai oli 29.11.2026'),
        until('Jouluaatto on torstaina 24.12.2026.', '2026-12-25T00:00',
              'Jouluaatto oli torstaina 24.12.2026.'),
    ),
    'isanpaiva-tervehdykset-2026': (
        until('Isänpäivä on su 8.11.2026', '2026-11-09T00:00',
              'Isänpäivä oli su 8.11.2026'),
    ),
    'kelan-maksupaivat-2026-2027': (
        until('takuueläke maksetaan tiistaina 22.12.', '2026-12-24T00:00',
              'takuueläke maksettiin tiistaina 22.12.'),
        until('siirtää kuukauden alun maksut maanantaille 4.1.2027, jolloin maksetaan', '2027-01-05T00:00',
              'siirsi kuukauden alun maksut maanantaille 4.1.2027, jolloin maksettiin'),
        until('Tammikuun maksu tulee maanantaina 4.1.2027, koska 1.1. on uudenvuodenpäivä', '2027-01-05T00:00',
              'Tammikuun maksu tuli maanantaina 4.1.2027, koska 1.1. oli uudenvuodenpäivä'),
        until('Kelan kansaneläke tulee loppiaisen (ke 6.1.) jälkeen torstaina 7.1., elatustuki etukäteen perjantaina 8.1. (10.1. on sunnuntai), takuueläke perjantaina 22.1. ja lapsilisä tiistaina 26.1.2027.', '2027-01-27T00:00',
              'Kelan kansaneläke tuli loppiaisen (ke 6.1.) jälkeen torstaina 7.1., elatustuki etukäteen perjantaina 8.1. (10.1. oli sunnuntai), takuueläke perjantaina 22.1. ja lapsilisä tiistaina 26.1.2027. Kaikki vuoden 2027 maksupäivät ovat tämän sivun taulukossa.'),
        until('Kunnan vauvaraha haetaan monessa kunnassa tammikuussa.', '2027-02-01T00:00',
              'Kunnan vauvaraha haetaan monessa kunnassa heti vuoden alussa.'),
        until('raha haetaan heti vuoden alussa:', '2027-02-01T00:00', 'raha haettiin heti vuoden alussa:'),
        until('hakulomake julkaistaan vuoden 2027 alussa', '2027-02-01T00:00', 'hakulomake julkaistiin vuoden 2027 alussa'),
    ),
}


def declared_facts(guide):
    slug = guide['path'].strip('/').split('/')[-1]
    facts = FACTS.get(slug, ()) + tuple(guide.get('dated_facts', ()))
    # Relative year references in an edition refer to its named year, including
    # attributed event copy. Greetings quoted for reuse are not date promises.
    if '2026' in slug:
        facts += tuple(until(value, '2027-01-01T00:00', 'vuonna 2026')
                       for value in ('tänä vuonna', 'tänäkään vuonna'))
    if slug == 'uudenvuoden-ilotulitukset-2026':
        end = max(event['expires_at'] for event in guide['events'])
        over = 'Uudenvuoden 2026–2027 tapahtumat ovat päättyneet.'
        # 1.1. has concerts and dances of its own: the page may not say that everything is over until the day is.
        today = {'answer': 'Uudenvuoden ilotulitukset ovat ohi. Uudenvuodenpäivänä perjantaina 1.1.2027 on konsertteja, tansseja, '
                           'luistelua ja muita tapahtumia: ajat ja paikat ovat heti alla paikkakunnittain. Useimmat ruokakaupat ovat '
                           'auki, mutta moni kauppakeskus on kiinni.',
                 'description': 'Uudenvuodenpäivän tapahtumat pe 1.1.2027 paikkakunnittain: konsertit, tanssit, luistelu ja muu ohjelma '
                                'kellonaikoineen. Myös uudenvuodenyön ilotulitusten lista.'}
        after = {'answer': over + ' Loppiainen on keskiviikkona 6.1.2027, ja koulut alkavat kunnasta riippuen 4.–11.1.2027.',
                 'description': over}
        for field in ('answer', 'description'):
            value = guide[field]
            # Keep reviewed programmes/dates below, without advertising a show
            # that already ended. No unannounced following year is generated.
            if value.startswith(over):
                continue
            if value != today[field]:
                facts += (DatedFact(value, end, today[field]),)
            facts += (until(today[field], '2027-01-02T00:00', after[field]),)
        facts += (until(after['answer'], '2027-01-07T00:00', over),)
    if slug == 'taysikuu-2026-2027':
        # Declare the existing USNO projection; its selection algorithm stays put.
        facts += tuple(DatedFact(
            f'Seuraava täysikuu on {label(dt)} klo {dt:%H.%M} Suomen aikaa.', dt)
            for dt, phase in phase_rows() if phase == 'Full Moon')
    return facts


def expiries(guides):
    """Every declared boundary, including the existing data-driven projections."""
    result = {fact.expires for guide in guides for fact in declared_facts(guide)}
    result.update(datetime.combine(date.fromisoformat(end) + timedelta(days=1), time(), FI)
                  for end, _ in EVENT_ENDS.values())
    result.update(dt for dt, phase in phase_rows() if phase == 'Full Moon')
    result.update(datetime.fromisoformat(value).replace(tzinfo=FI) for value in (
        '2026-10-26T00:00', '2026-11-02T00:00', '2026-11-09T00:00',
        '2026-12-13T19:00', '2026-12-19T00:00', '2026-12-23T00:00',
        '2026-12-24T16:30', '2026-12-26T23:00'))
    for guide in guides:
        for event in guide.get('events', ()):
            if event.get('expires_at'):
                result.add(event['expires_at'])
    return sorted(result)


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
        'black-friday-2026': (('on vuonna 2026', 'oli vuonna 2026'),),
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
        upcoming = next((dt for dt in full if dt > local), None)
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

    facts = declared_facts(guide)
    projected = project({key: value for key, value in guide.items() if key != 'dated_facts'}, facts, now)
    guide.update(projected)
