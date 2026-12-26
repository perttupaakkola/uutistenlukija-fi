"""Getting home on New Year's Eve 2026: night trains, metro, trams and buses by city.

Every row was read on the operator's or the city's own page on 27.12.2026. A row says which timetable runs
and which night services the operator names; exact departures appear only where the operator lists them.
"""
import html

from .source_policy import OUTLETS, check_search_url, domain_of

TITLE = 'Yöliikenne uudenvuodenaattona 2026: metro, junat, ratikat ja bussit kaupungeittain'
ANCHOR = 'yoliikenne'
JUMP = 'Yöliikenne: näin pääset kotiin vuodenvaihteen jälkeen'
SHOWN_FROM = '2026-12-27T01:00:00+02:00'

_HSL = ('https://www.hsl.fi/hsl/uutiset/liikennetiedote/2026/11/joulun-ajan-ja-vuodenvaihteen-joukkoliikenne-2026',
        'HSL 30.11.2026')

ROWS = (
    ('Helsingin seutu: metro',
     'Kulkee noin kaksi tuntia tavallista pidempään. Viimeiset lähdöt Rautatientorilta: Kivenlahteen klo 1.36, '
     'Mellunmäkeen klo 1.38 ja Vuosaareen klo 1.46.', _HSL),
    ('Helsingin seutu: junat',
     'Lisäjunat Helsingistä yöllä: I-juna klo 0.36, 1.06, 1.36 ja 2.06, P-juna klo 2.18, 2.48, 3.18 ja 3.48. '
     'A-juna Leppävaaraan klo 0.23, 0.43, 0.53 ja 1.23. Muuten perjantain aikataulut.', _HSL),
    ('Helsinki, Kansalaistori',
     'Klo 21.45–02 Elielinaukion bussit ajavat Kamppiin ja ratikat 1T, 2, 4 ja 10 poikkeusreittiä. '
     'Metrolla juhlaan pääsee järjestäjän mukaan kätevimmin Kampin asemalta.',
     ('https://helsinginuusivuosi.fi/2026/12/14/uudenvuodenaattona-poikkeusjarjestelyja-keskustan-liikenteessa/',
      'Helsingin uusivuosi 14.12.2026')),
    ('Joensuu', 'Tavalliset torstain vuorot.',
     ('https://jojo.joensuu.fi/aikataulut-ja-reitit/poikkeuksia-ajopaivissa', 'JOJO')),
    ('Jyväskylä', 'Tavalliset arkivuorot.',
     ('https://linkki.jyvaskyla.fi/uutiset/2026-12-17_vuodenvaihteen-pyhapaivien-linkki-palvelut', 'Linkki 17.12.2026')),
    ('Kotka ja Hamina', 'Torstain vuorot, lisäksi linjojen 1 ja 13 viikonlopun yövuorot.',
     ('https://jonnejaminne.fi/aikataulut-ja-reitit/juhlapyhat-ja-loma-ajat', 'Jonne ja Minne')),
    ('Kouvola', 'Tavalliset arkivuorot.',
     ('https://kouvola.fi/ajankohtaiset/kouvolan-joukkoliikenne-joulun-pyhina-2026', 'Kouvolan kaupunki')),
    ('Kuopio', 'Linjat 4–35 perjantain aikatauluilla, muut torstain vuoroilla.',
     ('https://vilkku.kuopio.fi/ajankohtaista/2026/joulun-ja-vuodenvaihteen-2026-2027-poikkeukset-joukkoliikenteessa',
      'Vilkku')),
    ('Lahti', 'Perjantain aikataulut.',
     ('https://www.lsl.fi/ajankohtaista/joulun-ja-vuodenvaihteen-liikennointi-2026-2027/', 'Lahden seudun liikenne')),
    ('Mikkeli', 'Tavalliset torstain vuorot.',
     ('https://mikkeli.fi/wp-content/uploads/2026/09/Mikkelin_joulu_vuodenvaihde2026.pdf', 'Mikkelin kaupunki')),
    ('Oulu', 'Perjantain aikataulut.', ('https://osl.fi/poikkeustiedotteet', 'Oulun seudun liikenne')),
    ('Pori', 'Tavalliset arkivuorot.', ('https://pjl.pori.fi/poikkeukset-liikenteessa-2', 'Porin joukkoliikenne')),
    ('Seinäjoki', 'Uudenvuodenaatto ei ole ajoton päivä, mutta yövuoroista ei ole ilmoitettu. '
                  'Uudenvuodenpäivänä busseja ei ajeta.',
     ('https://harmanliikenne.fi/seinajoen-kaupunkiliikenne/info/poikkeuspaivat/', 'Härmän Liikenne')),
    ('Tampere', 'Loma-ajan arkivuorot ja lisäksi yövuorot linjoilla 2–10, 20, 30, 40, 50, 60, 70 ja 80Y.',
     ('https://www.nysse.fi/ajankohtaista/liikennekalenteri.html', 'Nysse')),
    ('Turku', 'Arkivuorot ja lisäksi yöliikenne sekä seutulinjojen myöhäiset lähdöt.',
     ('https://www.foli.fi/fi/aikataulut-ja-reitit/juhlapyh%C3%A4t-ja-lomap%C3%A4iv%C3%A4t', 'Föli')),
    ('Kaukojunat', 'Pääosin perjantain aikataulut. Osa vuoroista on peruttu ja joitakin on lisätty.',
     ('https://www.vr.fi/ajankohtaista/2026/11/23/junaliikenteen-poikkeukset-joulun-ja-uudenvuoden-aikana',
      'VR 23.11.2026')),
)

# The same answer for visitors, added under the English and Swedish lists.
ABROAD = {
    'en': ('Getting home after midnight',
           'In the Helsinki region the last metro trains leave the Central Railway Station at 1:36 (Kivenlahti), 1:38 '
           '(Mellunmäki) and 1:46 (Vuosaari). Extra trains to the airport leave Helsinki at 0:36, 1:06, 1:36 and 2:06 '
           '(I) and at 2:18, 2:48, 3:18 and 3:48 (P). Tampere and Turku also run night services. On New Year’s Day '
           'most cities run a Sunday timetable.',
           ('https://hsl.fi/en/hsl/news/service-updates/2026/11/public-transport-over-christmas-and-new-year-2026', 'HSL')),
    'sv': ('Hem efter midnatt',
           'I Helsingforsregionen går de sista metrotågen från Järnvägstorget kl. 1.36 (Stensvik), 1.38 (Mellungsbacka) '
           'och 1.46 (Nordsjö). Extra tåg till flygplatsen går från Helsingfors kl. 0.36, 1.06, 1.36 och 2.06 (I) samt '
           'kl. 2.18, 2.48, 3.18 och 3.48 (P). Också Tammerfors och Åbo har nattrafik. På nyårsdagen kör de flesta '
           'städer enligt söndagstidtabell.',
           ('https://hsl.fi/sv/hrt/nyheter/liikennetiedotteet/2026/11/kollektivtrafiken-under-julhelgen-och-nyar-2026',
            'HRT')),
}


def _link(source):
    url, credit = source
    if domain_of(check_search_url(url), OUTLETS):
        raise ValueError('A timetable needs the operator or the city as its source')
    return f'<a href="{html.escape(url)}" rel="noopener noreferrer">{html.escape(credit)}</a>'


def abroad(language):
    heading, body, source = ABROAD[language]
    return f'<h3>{html.escape(heading)}</h3><p>{html.escape(body)} ({_link(source)})</p>'


def section():
    from .site import headline_html  # soft hyphens for long names, so none is cut on a phone
    rows = ''.join(f'<tr><th scope="row">{headline_html(place)}</th><td>{html.escape(body)} ({_link(source)})</td></tr>'
                   for place, body, source in ROWS)
    return (
        '<p>Vuodenvaihteen jälkeen kotiin pääsee joukkoliikenteellä ainakin Helsingin seudulla, Tampereella, Turussa ja '
        'Kotkassa, joissa ajetaan yövuoroja torstain 31.12.2026 ja perjantain 1.1.2027 välisenä yönä. Kaupungeissa, joissa '
        'ajetaan tavalliset arkivuorot, viimeinen bussi voi lähteä jo ennen puoltayötä. Tarkista oman pysäkkisi lähtö '
        'reittioppaasta.</p>'
        '<div class="guide-summary-table tree-table"><table><caption>Joukkoliikenne uudenvuodenyönä 31.12.2026–1.1.2027'
        '</caption><thead><tr><th scope="col">Missä</th><th scope="col">Mitä ajetaan 31.12. illalla ja yöllä</th></tr>'
        f'</thead><tbody>{rows}</tbody></table></div>'
        '<p>Tiedot on luettu liikennöitsijöiden ja kaupunkien sivuilta 27.12.2026. Uudenvuodenpäivänä 1.1.2027 useimmissa '
        'kaupungeissa ajetaan sunnuntain vuorot.</p>')
