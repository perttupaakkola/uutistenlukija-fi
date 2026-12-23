"""Municipal tax guide and CSV projected from the checked official dataset."""
import csv
import html
import io
import json
import unicodedata
from datetime import date
from decimal import Decimal
from pathlib import Path

from .local_links import bookmark

DATA_PATH = Path(__file__).resolve().parents[1] / 'data/kuntavero_2027.json'
UPDATED = '2026-12-09'
CSV_NAME = 'kunnallisvero-2027.csv'
VERO_SOURCE = 'https://www.vero.fi/syventavat-vero-ohjeet/paatokset/47465/kuntien-ja-seurakuntien-tuloveroprosentit-vuonna-2027'
FINLEX_SOURCE = 'https://www.finlex.fi/fi/lainsaadanto/2026/1040'
KUNTALIITTO_SOURCE = 'https://www.kuntaliitto.fi/talous-ja-elinvoima/verotus/kuntien-veroprosentit'

# Statistics Finland's official region codes; 03 and 20 are not current codes.
REGIONS = {
    1: 'Uusimaa', 2: 'Varsinais-Suomi', 4: 'Satakunta', 5: 'Kanta-Häme',
    6: 'Pirkanmaa', 7: 'Päijät-Häme', 8: 'Kymenlaakso', 9: 'Etelä-Karjala',
    10: 'Etelä-Savo', 11: 'Pohjois-Savo', 12: 'Pohjois-Karjala',
    13: 'Keski-Suomi', 14: 'Etelä-Pohjanmaa', 15: 'Pohjanmaa',
    16: 'Keski-Pohjanmaa', 17: 'Pohjois-Pohjanmaa', 18: 'Kainuu',
    19: 'Lappi', 21: 'Ahvenanmaa',
}


def load_data():
    return json.loads(DATA_PATH.read_text(encoding='utf-8'), parse_float=Decimal)


def _fi(value):
    """Two decimal places at most, with at least one decimal and a Finnish comma."""
    value = format(value, '.2f').rstrip('0')
    return (value + '0' if value.endswith('.') else value).replace('.', ',')


def _integer(value):
    return format(value, ',').replace(',', ' ')


def _change(row):
    return row['v2027'] - row['v2026']


def _signed(value):
    return ('+' if value > 0 else '−' if value < 0 else '') + _fi(abs(value))


def _name_key(row):
    return row['kunta'].lower().translate(str.maketrans({'å': '{', 'ä': '|', 'ö': '}'}))


def _anchor(name):
    return unicodedata.normalize('NFKD', name).encode('ascii', 'ignore').decode().lower()


def _table(rows, caption, population=False, anchors=False):
    headers = ('Kunta', '2027 (%)', 'Muutos (pp)', '2026 (%)')
    if population:
        headers += ('Asukasluku',)
    body = []
    for row in rows:
        cells = (_fi(row['v2027']), _signed(_change(row)), _fi(row['v2026']))
        if population:
            cells += (_integer(row['asukasluku']),)
        body.append(('<tr id="vero-' + str(row['kuntanumero']) + '">' if anchors else '<tr>') + '<th scope="row">' + html.escape(row['kunta']) + '</th>' +
                    ''.join('<td>' + cell + '</td>' for cell in cells) + '</tr>')
    return ('<div class="guide-summary-table municipal-tax"><table><caption>' + html.escape(caption) +
            '</caption><thead><tr>' + ''.join('<th scope="col">' + title + '</th>'
                                             for title in headers) +
            '</tr></thead><tbody>' + ''.join(body) + '</tbody></table></div>')


def _extremes(rows, label):
    parts = []
    for label_part, select in (('matalin', min), ('korkein', max)):
        rate = select(row['v2027'] for row in rows)
        names = ', '.join(row['kunta'] for row in sorted(rows, key=_name_key)
                          if row['v2027'] == rate)
        parts.append(f'{label_part} {names} ({_fi(rate)} %)')
    return label + ': ' + ', '.join(parts) + '.'


def _koski(row, url):
    updated = date.fromisoformat(UPDATED)
    return (f'<section id="kunta-284"><h4>{html.escape(row["kunta"])}</h4>'
            f'<p>Kunnallisvero on {_fi(row["v2026"])} % vuonna 2026 ja {_fi(row["v2027"])} % vuonna 2027. '
            f'Muutos on {_signed(_change(row))} prosenttiyksikköä.</p>'
            f'<p>Päivitetty <time datetime="{UPDATED}">{updated.day}.{updated.month}.{updated.year}</time>. '
            f'Lähteinä <a href="{KUNTALIITTO_SOURCE}" rel="noopener noreferrer">Kuntaliitto</a> ja '
            f'<a href="{FINLEX_SOURCE}" rel="noopener noreferrer">Verohallinnon päätös</a>.</p>' +
            bookmark(url + '#kunta-284', 'Koski Tl – suora linkki veroprosentteihin') + '</section>')


def csv_data(rows):
    output = io.StringIO(newline='')
    writer = csv.writer(output, delimiter=';', lineterminator='\n')
    writer.writerow(('kunta', 'kuntanumero', 'maakuntanumero', 'maakunta', 'asukasluku',
                     'v2026', 'v2027', 'muutos_prosenttiyksikkoa'))
    for row in sorted(rows, key=_name_key):
        writer.writerow((row['kunta'], f'{row["kuntanumero"]:03d}',
                         f'{row["maakuntanumero"]:02d}', REGIONS[row['maakuntanumero']],
                         row['asukasluku'], _fi(row['v2026']), _fi(row['v2027']),
                         _fi(_change(row))))
    return output.getvalue()


def guide(path, origin):
    rows = load_data()
    raising = sorted((r for r in rows if _change(r) > 0),
                     key=lambda r: (-_change(r), _name_key(r)))
    lowering = sorted((r for r in rows if _change(r) < 0),
                      key=lambda r: (_change(r), _name_key(r)))
    unchanged = len(rows) - len(raising) - len(lowering)
    population = sum(r['asukasluku'] for r in raising)
    mainland = [r for r in rows if r['maakuntanumero'] != 21]
    aland = [r for r in rows if r['maakuntanumero'] == 21]
    largest = raising[0]
    largest_names = ', '.join(r['kunta'] for r in raising if _change(r) == _change(largest))
    extremes = _extremes(mainland, 'Manner-Suomi') + ' ' + _extremes(aland, 'Ahvenanmaa')
    title = (f'Kunnallisvero 2027: kaikkien kuntien tuloveroprosentit – '
             f'{len(raising)} kuntaa nostaa')
    description = (f'Kaikkien {len(rows)} kunnan kunnallisvero 2027: {len(raising)} nostaa, '
                   f'{len(lowering)} laskee ja {unchanged} pitää ennallaan. '
                   f'Korotuskunnissa {_integer(population)} asukasta. {extremes}')
    answer = (f'Vuonna 2027 kunnallisveroa nostaa {len(raising)} kuntaa, laskee '
              f'{len(lowering)} kuntaa ja ennallaan pitää {unchanged} kuntaa. {extremes} '
              f'Suurin korotus on {largest_names}: {_fi(largest["v2026"])} → '
              f'{_fi(largest["v2027"])} % eli {_fi(_change(largest))} prosenttiyksikköä. '
              f'Veroa nostavissa kunnissa asuu aineiston asukasluvuilla yhteensä '
              f'{_integer(population)} asukasta.')
    jump = ('<nav class="guide-town-jump" aria-label="Siirry maakuntaan"><ul>' +
            ''.join(f'<li><a href="#{_anchor(name)}">{html.escape(name)}</a></li>'
                    for name in REGIONS.values()) + '</ul></nav>' +
            f'<p><a href="{path}{CSV_NAME}" download>Lataa data (CSV)</a></p>')
    regions = []
    for code, name in REGIONS.items():
        municipalities = sorted((r for r in rows if r['maakuntanumero'] == code), key=_name_key)
        local = ''
        for row in municipalities:
            if row['kuntanumero'] == 284:
                jump += '<p><a href="#kunta-284">Koski Tl – kunnallisveron muutos</a></p>'
                local = _koski(row, origin + path)
        regions.append(f'<section><h3 id="{_anchor(name)}">{html.escape(name)}</h3>' +
                       _table(municipalities, f'{name}: kunnallisvero 2026 ja 2027', anchors=True) + local + '</section>')
    options = ''.join(f'<option value="vero-{row["kuntanumero"]}">{html.escape(row["kunta"])}</option>' for row in sorted(rows, key=_name_key))
    lookup = ('<div class="guide-lookup"><div id="guide-picker" hidden><label for="guide-town">Kunta</label>'
              f'<select id="guide-town">{options}</select><button id="guide-go" type="button">Näytä veroprosentti</button></div></div>')
    # Only the full regional list owns each unique fragment.
    sections = (
        ('Etsi kunnan veroprosentti', lookup + jump),
        ('Kunnat, jotka nostavat veroa 2027',
         '<p>Kunnat on järjestetty suurimmasta korotuksesta pienimpään. '
         'Muutos ilmoitetaan prosenttiyksikköinä.</p>' +
         _table(raising, f'Kunnallisveroa nostavat {len(raising)} kuntaa')),
        ('Kunnat, jotka laskevat veroa',
         '<p>Suurimmat alennukset ovat taulukossa ensin.</p>' +
         _table(lowering, f'Kunnallisveroa laskevat {len(lowering)} kuntaa')),
        ('Korkeimmat ja matalimmat', '<p>' + html.escape(extremes) + '</p>' +
         _table(sorted(mainland, key=lambda r: (-r['v2027'], _name_key(r)))[:5],
                'Manner-Suomen viisi korkeinta veroprosenttia 2027') +
         _table(sorted(mainland, key=lambda r: (r['v2027'], _name_key(r)))[:5],
                'Manner-Suomen viisi matalinta veroprosenttia 2027')),
        ('Suurimmat kaupungit',
         '<p>Aineiston 20 asukasluvultaan suurinta kuntaa, suurimmasta alkaen. '
         'Asukasluvut ovat vertailuaineistosta.</p>' +
         _table(sorted(rows, key=lambda r: (-r['asukasluku'], _name_key(r)))[:20],
                '20 suurimman kunnan kunnallisvero 2026 ja 2027', population=True)),
        (f'Kaikkien {len(rows)} kunnan veroprosentit maakunnittain',
         '<p>Kunnat ovat maakunnittain aakkosjärjestyksessä. '
         'Maakuntajako käyttää Tilastokeskuksen maakuntakoodeja.</p>' + ''.join(regions)),
        ('Mitä veroprosentti tarkoittaa sinulle?',
         '<p>Esimerkiksi 0,1 prosenttiyksikön korotus tarkoittaa 40 000 euron '
         'verotettavalla ansiotulolla noin 40 euroa lisää vuodessa: '
         '40 000 € × 0,1 / 100 = 40 €. Laskelma on likimääräinen ja jättää '
         'vähennykset huomiotta. Vertailun tulopohja on verotettava ansiotulo.</p>'
         '<p>Prosenttiyksikkö kuvaa veroprosenttien erotusta. Taulukoiden muutos '
         'on vuoden 2027 veroprosentti miinus vuoden 2026 veroprosentti.</p>'),
        ('Lähteet ja ladattava aineisto',
         '<p>Tiedot tarkistettu 9.12.2026. Veroprosentit on koottu Kuntaliiton '
         'taulukosta, ja jokainen vuoden 2027 prosentti on verrattu '
         'Verohallinnon vahvistettuun päätökseen Finlexissä.</p><ul>' +
         ''.join(f'<li><a href="{url}" rel="noopener noreferrer">{label}</a></li>'
                 for url, label in ((VERO_SOURCE, 'Verohallinto: kuntien ja seurakuntien tuloveroprosentit vuonna 2027'),
                                    (FINLEX_SOURCE, 'Finlex 1040/2026: Verohallinnon päätös 18.11.2026'),
                                    (KUNTALIITTO_SOURCE, 'Kuntaliitto: kuntien veroprosentit'))) +
         f'</ul><p><a href="{path}{CSV_NAME}" download>Lataa data (CSV)</a>. '
         'CSV sisältää kaikki kunnat, kunta- ja maakuntakoodit, maakuntien nimet, '
         'asukasluvut, vuosien 2026 ja 2027 veroprosentit sekä muutoksen. '
         'Erotin on puolipiste ja desimaalierotin pilkku. '
         'Aineisto on julkista viranomaistietoa.</p>'),
    )
    article = {
        '@context': 'https://schema.org', '@type': 'Article', 'headline': title,
        'description': description, 'inLanguage': 'fi', 'dateModified': UPDATED,
        'mainEntityOfPage': origin + path,
        'author': {'@type': 'Organization', 'name': 'Uutistenlukija', 'url': origin + '/'},
    }
    dataset = {
        '@context': 'https://schema.org', '@type': 'Dataset',
        'name': 'Kuntien tuloveroprosentit 2026–2027', 'description': description,
        'url': origin + path, 'dateModified': UPDATED, 'inLanguage': 'fi',
        'creator': {'@type': 'Organization', 'name': 'Verohallinto', 'url': 'https://www.vero.fi/'},
        'license': 'Julkista viranomaistietoa.',
        'isBasedOn': [VERO_SOURCE, FINLEX_SOURCE, KUNTALIITTO_SOURCE],
        'temporalCoverage': '2026/2027', 'spatialCoverage': 'Suomi',
        'distribution': {'@type': 'DataDownload', 'encodingFormat': 'text/csv',
                         'contentUrl': origin + path + CSV_NAME},
    }
    return dict(path=path, title=title, description=description, answer=answer,
                source=VERO_SOURCE, source_label='Verohallinto: vahvistetut tuloveroprosentit 2027',
                sections=sections, downloads={CSV_NAME: csv_data(rows)},
                structured_data=(article, dataset),
                related=(('/oppaat/verokortti-2027/', 'Verokortti 2027: veroprosentti, tuloraja ja maksut'),
                         ('/oppaat/veronpalautus-2026/', 'Veronpalautus 2026: maksupäivät'),
                         ('/oppaat/elakkeet-2027/', 'Eläkkeet 2027'),
                         ('/categories/talous/', 'Talousuutiset')))
