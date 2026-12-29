"""Where private fireworks are banned on New Year's Eve 2026, by municipality.

Each row was read on the rescue service's, wellbeing county's, city's or site owner's own page. `ROWS` holds
only bans that apply this New Year: dated for 2026, or stated by the authority as permanent. A town whose
2025 ban has not been renewed in public belongs in `LAST_YEAR` until its 2026 notice is out.
"""
import html

from .source_policy import OUTLETS, check_search_url, domain_of

TITLE = 'Saako ilotulitteita ampua uutenavuotena 2026? Kieltoalueet kunnittain'
ANCHOR = 'ilotulituskiellot'
SHOWN_FROM = '2026-12-24T01:00:00+02:00'

_VARSINAIS = ('https://pelastustoimi.fi/-/rajoitusalueet-ilotulitteille-varsinais-suomessa',
              'Varsinais-Suomen pelastuslaitos 21.12.2026')
_LAPPI = ('https://pelastustoimi.fi/-/uudenvuoden-ilotulituskiellot-lapissa', 'Lapin pelastuslaitos 21.12.2026')
_POHJANMAA = ('https://pohjanmaanhyvinvointi.fi/palvelumme/pelastuslaitos/onnettomuuksien-ehkaisy/'
              'vaaralliset-kemikaalit/ilotulitteet-ja-rajahteet/', 'Pohjanmaan pelastuslaitos')
_SAVO = ('https://pelastustoimi.fi/pohjois-savo/lomakkeet-ja-ohjeet/ilotulitteet', 'Pohjois-Savon pelastuslaitos')
_ITA = ('https://pelastustoimi.fi/ita-uusimaa/lomakkeet-ja-ohjeet/ilotulitteet-tehosteet-tulenteko',
        'Itä-Uudenmaan pelastuslaitos')
_MAP = 'Kartalla rajattu alue kaupungissa.'

ROWS = (
    ('Helsinki', 'Ydinkeskusta: muun muassa Rautatientori, Asema-aukio, Kansalaistori, Musiikkitalon ja eduskuntatalon '
                 'edusta, Narinkkatori, Esplanadin puisto, Kauppatori ja Senaatintori.',
     ('https://paatokset.hel.fi/fi/asia/hel-2025-019382', 'Helsingin pelastuslaitoksen päätös, voimassa toistaiseksi')),
    ('Helsinki, Suomenlinna', 'Koko Suomenlinna: kielto koskee kaikkea pyrotekniikkaa, myös sädetikkuja.',
     ('https://suomenlinna.fi/tutustu/tapahtumatilat/hinnat-ehdot-ja-luvat/', 'Suomenlinnan hoitokunta')),
    ('Hämeenlinna', 'Keskusta ja linnan alue. Kaupunki ei järjestä omaa ilotulitusta.',
     ('https://www.hameenlinna.fi/tiedotteet/joulun-ja-uudenvuoden-ajan-aukioloajat/', 'Hämeenlinnan kaupunki 9.12.2026')),
    ('Jyväskylä', 'Ydinkeskusta: Yliopistonkadun, Harjukadun, Tapionkadun, Puutarhakadun, Tourukadun, Heikinkadun, '
                  'Rantaväylän, Hannikaisenkadun, Haarakadun, Seminaarinkadun ja Vaasankadun rajaama alue.',
     ('https://pelastustoimi.fi/-/ilotulitteiden-kayttokielto-jyvaskylan-keskusta-alueella-3',
      'Keski-Suomen pelastuslaitos 28.12.2026')),
    ('Kajaani', 'Keskusta-alue ja Kajaaninjoen ympäristö.',
     ('https://kajaani.fi/tiedotteet/vuodenvaihteen-ilotulituskielto-kaupungin-keskusta-alueella-ja-kajaaninjoen-ymparistossa/',
      'Kajaanin kaupunki 21.12.2026')),
    ('Kaskinen', _MAP, _POHJANMAA),
    ('Kemi', 'Sauvosaari.', _LAPPI),
    ('Kittilä, Levi', 'Levikeskuksen eturinteiden alue.',
     ('https://kittila.fi/2026/lapin-pelastuslaitos-tiedottaa-ilotulituskielto-kittilan-levikeskuksessa',
      'Lapin pelastuslaitos ja Kittilän kunta 21.12.2026')),
    ('Kristiinankaupunki', _MAP, _POHJANMAA),
    ('Kuopio', 'Ydinkeskusta, Petosen keskusta ja Nilsiän Tahko.', _SAVO),
    ('Kuusamo, Ruka', 'Rukan kylä 300 metrin säteellä ja rinnealue. Omia ilotulitteita saa ampua vain Kaltiolammen '
                      'eteläpään aidatulla alueella.',
     ('https://www.ruka.fi/fi/tapahtumat/uusivuosi', 'Ruka')),
    ('Lahti', 'Keskusta: Mannerheiminkadun, Lahdenkadun, Hollolankadun, Saimaankadun ja Vuoksenkadun rajaama alue.',
     ('https://paijatha.fi/tiedote/seka-ilotulitteiden-myynti-etta-kaytto-vaatii-tarkkuutta-muistuttaa-pelastuslaitos',
      'Päijät-Hämeen hyvinvointialue')),
    ('Laihia', 'Taajamien keskustat, asuinalueet ja rakennusten lähialueet. Kunnan mukaan ehto koskee koko Pohjanmaan '
               'pelastuslaitoksen aluetta.',
     ('https://laihia.fi/2026/12/28/ilotulitteiden-kaytto', 'Laihian kunta 28.12.2026')),
    ('Lappeenranta', 'Päätöksen karttaan rajattu alue: vain tähtisädetikut on sallittu, eikä ilotulitteita saa suunnata '
                     'aluetta kohti.',
     ('https://lappeenranta.fi/MFiles/MFFiles/Open?fileId=173824&objectId=126269&objectTypeId=0',
      'Etelä-Karjalan pelastuslaitoksen päätös 20.11.2026')),
    ('Loviisa', 'Voimalaitoksen alue.', _ITA),
    ('Naantali', 'Kartan mukaan Vanhakaupunki ja sen eteläpuoli Kuparivuorenkadulle asti.', _VARSINAIS),
    ('Närpiö', _MAP, _POHJANMAA),
    ('Parainen', 'Kartan mukaan keskustassa Malmin ja Kirkkomalmin alue kirkon ympärillä.', _VARSINAIS),
    ('Pelkosenniemi, Pyhä', 'Koko hiihtokeskuksen alue, myös rinteet.',
     ('https://pyha.fi/fi/tapahtumat/pyhan-uusivuosi-2026-2027', 'Pyhätunturi')),
    ('Porvoo', 'Keskustassa Vanha Porvoo, Linnamäki, empirekaupunginosa ja tori ympäri vuoden, lisäksi Kilpilahden '
               'yritysalue.', _ITA),
    ('Raisio', 'Kartan mukaan keskustan alue Raisiontien molemmin puolin, Nesteentien risteyksestä länteen.', _VARSINAIS),
    ('Salo', 'Kartan mukaan keskusta joen molemmin puolin sekä Lukkarinmäki ja Uskelan kirkon ympäristö.', _VARSINAIS),
    ('Seinäjoki', 'Keskusta, keskussairaalan ympäristö ja teollisuusalue. Kartalla alueeseen kuuluvat muun muassa Marttila, '
                  'Uppa, Jouppi, Huhtala, Kapernaumi, Roves ja Lellunneva.',
     ('https://pelastustoimi.fi/-/ilotulitteiden-kayttokielto-seinajoen-kaupungissa',
      'Etelä-Pohjanmaan pelastuslaitos 28.12.2026')),
    ('Tampere', 'Ydinkeskusta, Messukylän vanhan kirkon alue (Kivikirkontie 2) ja Haiharan kartanon alue '
                '(Haiharankatu 30).',
     ('https://www.tampere.fi/ajankohtaista/joulumuistio-2026', 'Tampereen kaupunki 18.12.2026')),
    ('Tornio', 'Suensaari.', _LAPPI),
    ('Turku', 'Kartan mukaan ydinkeskusta Aurajoen molemmin puolin, satama ja rantaa siitä Pansion suuntaan, alue Kupittaan '
              'ja Nummenmäen välissä sekä Turun lentokentän ympäristö.', _VARSINAIS),
    ('Uusikaarlepyy', _MAP, _POHJANMAA),
    ('Uusikaupunki', 'Kartan mukaan keskusta Pietolanlahdelta Itätulliin, myös Myllymäki.',
     ('https://uusikaupunki.fi/fi/uutiset/ilotulitteiden-kayttoa-rajoitetaan-uudenkaupungin-keskusta-alueella-uutena-vuotena-1',
      'Uudenkaupungin kaupunki 28.12.2026')),
    ('Vaasa', 'Kartan mukaan ydinkeskusta, Palosaari ja Vaskiluodon lounaisosa.', _POHJANMAA),
    ('Vantaa', 'Kuninkaala Tikkurilan maalitehtaan ympäristössä: Keravanjoen, Jokiniementien, Heidehofintien, '
               'kevyen liikenteen väylän ja radan rajaama alue. Myös lentoaseman lähellä ampumista on rajoitettu.',
     ('https://pelastustoimi.fi/keski-uusimaa/ohjeet-ja-lomakkeet',
      'Keski-Uudenmaan pelastuslaitos, voimassa toistaiseksi')),
    ('Varkaus', 'Päiviönsaari.', _SAVO),
)

LAST_YEAR = (
    ('Joensuu', 'torin alue keskustassa',
     ('https://pelastustoimi.fi/-/vuosi-vaihtuu-ilotulitekieltoalue-joensuussa-sailyy',
      'Pohjois-Karjalan pelastuslaitos 29.12.2025')),
    # The wellbeing county's notice of 31.12.2024 (always banned here) has left the web; seen gone 28.12.2026.
    ('Pori', 'kaupunginosat 1–6, Uudenkoiviston alue ja satamat hyvinvointialueen aiemman ohjeen mukaan. Ohje on poistunut '
             'verkosta, joten varmista asia pelastuslaitokselta',
     ('https://pelastustoimi.fi/satakunta/ota-yhteytta', 'Satakunnan pelastuslaitoksen yhteystiedot')),
    ('Rauma', 'Vanha Rauma ja sataman alue',
     ('https://www.rauma.fi/ajankohtaista/sata-alue-turvallisesti-uuteen-vuoteen-ilotulita-vastuullisesti-valta-vammat-ja-roskispalot/',
      'Rauman kaupunki 30.12.2025')),
)

ESPOO = ('https://espoo.oncloudos.com/cgi/DREQUEST.PHP?id=20261775-19&page=meetingitem', 'Espoon kaupunginhallitus 21.12.2026')
SALES = ('https://tukes.fi/tuotteet-ja-palvelut/rajahteet-ilotulitteet-patruunat-ja-ruuti/ohjeita-ilotulitteiden-myyntiin-ja-varastointiin',
         'Tukes')
RULES = ('https://pelastustoimi.fi/koti-ja-arki/tulen-kasittely/ilotulitus', 'Pelastustoimi')


def _link(source):
    url, credit = source
    if domain_of(check_search_url(url), OUTLETS):
        raise ValueError('A ban needs the authority or the site owner as its source')
    return f'<a href="{html.escape(url)}" rel="noopener noreferrer">{html.escape(credit)}</a>'


def section():
    from .site import headline_html  # soft hyphens for long names, so none is cut on a phone
    rows = ''.join(f'<tr><th scope="row">{headline_html(town)}</th><td>{html.escape(area)} ({_link(source)})</td></tr>'
                   for town, area, source in ROWS)
    last = ''.join(f'<li><strong>{html.escape(town)}</strong>: {html.escape(area)}'
                   + f' ({_link(source)})</li>' for town, area, source in LAST_YEAR)
    return (
        '<p>Omia ilotulitteita saa ampua ilman ilmoitusta torstaina 31.12.2026 klo 18.00 – perjantaina 1.1.2027 '
        'klo 02.00, mutta ei kieltoalueilla. Muuna aikana käyttöön tarvitaan pelastuslaitoksen lupa. Ampujan on oltava '
        '18-vuotias, eikä ilotulitteita saa antaa alaikäisille tai päihtyneille, ei myöskään tähtisädetikkuja. '
        f'Kaupat saavat myydä ilotulitteita kuluttajille 27.12. alkaen, sillä myynti on kielletty 1.–26.12. ({_link(SALES)}). '
        f'Ampuminen on kielletty kovalla tuulella ja maastopalovaroituksen aikana ({_link(RULES)}).</p>'
        '<p>Taulukossa ovat kieltoalueet, jotka löytyivät pelastuslaitosten, hyvinvointialueiden, kaupunkien ja '
        'matkailukeskusten sivuilta 29.12.2026 mennessä. Tarkat rajat näkyvät lähteen kartasta. Kiellot eivät yleensä '
        'koske poliisille ilmoitettuja ilotulitusnäytöksiä. Jos kuntaasi ei ole '
        'listalla, tarkista asia vielä omalta pelastuslaitokselta, sillä uusia kieltoja annetaan vuoden viimeisiin '
        'päiviin asti.</p>'
        '<div class="guide-summary-table tree-table"><table><caption>Ilotulitteiden kieltoalueet uutenavuotena 2026–2027'
        '</caption><thead><tr><th scope="col">Kunta</th><th scope="col">Missä omia ilotulitteita ei saa ampua</th></tr>'
        f'</thead><tbody>{rows}</tbody></table></div>'
        '<h3>Kielto aiempina vuosina, vuoden 2026 päätöstä ei löytynyt 28.12.</h3>'
        f'<ul>{last}</ul>'
        '<h3>Espoossa kieltoalueita vasta valmistellaan</h3>'
        '<p>Espoon kaupunginhallitus päätti 21.12.2026 valmistella aloitteen, jossa pelastusviranomaista pyydetään '
        f'määrittämään kieltoalueet ensisijaisesti kaupunkikeskuksiin ({_link(ESPOO)}). Länsi-Uudenmaan pelastuslaitoksen '
        'ohjeessa ei ollut kieltoalueita 24.12.2026.</p>')
