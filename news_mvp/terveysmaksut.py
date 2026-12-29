"""Health-centre fees 2027 by wellbeing services county, from each county's own price list or decision."""
import csv
import html
import io
import json
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / 'data/terveysmaksut_2027.json'
UPDATED = '2026-12-29'
CSV_NAME = 'terveyskeskusmaksut-2027.csv'
SECTION = 'Terveyskeskusmaksu 2027: paljonko lääkärikäynti maksaa hyvinvointialueittain?'
STM = 'https://valtioneuvosto.fi/-/1271139/sote-asiakasmaksuihin-indeksitarkistuksia-vuoden-2027-alussa-maksukatto-pysyy-ennallaan'
STM_MARCH = ('https://stm.fi/documents/1271139/1373796/Terveydenhuollon_asiakasmaksuihin_ehdotetut_muutokset.pdf/'
             '78533b4a-c98f-c546-edc3-25a7936a4585')
LAW = 'https://eduskunta.fi/asiat-ja-aanestykset/valtiopaivaasiat/HE%20185%2F2026%20vp'
LUVN = 'https://www.luvn.fi/fi/uutiset/2026/12/asiakasmaksuihin-muutoksia-112027-alkaen'
PAIJAT = ('https://paijatha.fi/tiedote/takuuelakkeen-saajat-ja-vahavaraiset-asiakkaat-voivat-hakea-vapautusta-'
          'tasasuuruisista-asiakasmaksuista')
SOITE = 'https://soite.fi/wp-content/uploads/2026/12/Asiakas_ja_potilasmaksuhinnasto_2027_final_nettisivuversio.pdf'
JANUARY_MAX, MARCH_MAX = '31,00', '37,20'


def _data():
    return json.loads(DATA.read_text(encoding='utf-8'))


def areas():
    return _data()['areas']


def csv_data():
    """One row per county. An untold March price stays empty and its reason is in the note."""
    value = _data()
    output = io.StringIO(newline='')
    writer = csv.writer(output, delimiter=';', lineterminator='\n')
    writer.writerow(('hyvinvointialue', 'laakarikaynti_1_1_2027_eur', 'laakarikaynti_1_3_2027_eur',
                     'huomautus', 'lahde_url', 'tarkistettu'))
    for row in value['areas']:
        writer.writerow((row['alue'], row['tammi'], row['maalis'] or '', row['huom'], row['lahde'], value['checked']))
    return output.getvalue()


def _price(value):
    return 'maksuton' if value == '0' else f'{value} €'


def _march(row):
    if row['maalis'] is None:
        return row['huom']
    return _price(row['maalis'])


def _names(rows):
    names = [row['alue'] for row in rows]
    return ', '.join(names[:-1]) + ' ja ' + names[-1]


def _link(url, text):
    return f'<a href="{html.escape(url)}" rel="noopener noreferrer">{html.escape(text)}</a>'


def section():
    from .site import headline_html
    rows = areas()
    full = [r for r in rows if r['maalis'] == MARCH_MAX]
    pending = [r for r in rows if r['maalis'] is None]
    body = ''.join(
        f'<tr><th scope="row"><a href="{html.escape(r["lahde"])}" rel="noopener noreferrer">{headline_html(r["alue"])}</a></th>'
        f'<td>{html.escape(_price(r["tammi"]))}</td><td>{html.escape(_march(r))}</td></tr>' for r in rows)
    return (
        f'<p>Terveyskeskuslääkärin käynti maksaa 1.1.2027 alkaen <strong>{JANUARY_MAX} euroa</strong> lähes kaikilla '
        'hyvinvointialueilla (vuonna 2026: 30,20 €). <strong>Helsingissä käynti on maksuton</strong>, ja Vantaalla ja '
        'Keravalla hinta on helmikuun loppuun 30,20 euroa. Maksu peritään enintään kolmelta käynniltä vuodessa, eikä '
        'alle 18-vuotiailta peritä mitään.</p>'
        f'<p><strong>Maaliskuussa erot kasvavat.</strong> Eduskunta {_link(LAW, "hyväksyi asiakasmaksulain muutoksen")} '
        f'joulukuussa 2026, ja käynnin enimmäishinnan on määrä nousta 1.3.2027 {MARCH_MAX} euroon '
        f'({_link(STM_MARCH, "STM:n taulukko")}). Alue saa periä vähemmän: Vantaalla ja Keravalla hinta laskee '
        '28 euroon, Pirkanmaalla ja Kanta-Hämeessä se jää 31 euroon ja Länsi-Uudellamaalla valtuusto linjasi '
        f'33,20 euroa. Täyteen {MARCH_MAX} euroon nousevat {_names(full)}.</p>'
        '<div class="guide-summary-table tree-table"><table><caption>Terveyskeskuslääkärin käyntimaksu 2027 '
        'hyvinvointialueittain</caption><thead><tr><th scope="col">Alue</th><th scope="col">1.1.2027 alkaen</th>'
        f'<th scope="col">1.3.2027 alkaen</th></tr></thead><tbody>{body}</tbody></table></div>'
        '<p>Hinnat on luettu alueiden omista hinnastoista, päätöksistä ja tiedotteista 28.12.2026; alueen nimestä pääsee '
        f'lähteeseen. Maaliskuun hinta puuttui vielä {len(pending)} alueelta: osa ei ole kertonut sitä, ja Lapissa ja '
        'Pohjois-Pohjanmaalla aluehallitus päättää siitä myöhemmin. '
        f'<a href="/oppaat/elakkeet-2027/{CSV_NAME}" download>Lataa taulukko (CSV)</a></p>'
        '<h3>Takuueläkkeen saaja voi päästä lääkäriin ilmaiseksi</h3>'
        '<p>Ainakin kolme aluetta on päättänyt, ettei takuueläkkeen saaja maksa terveyskeskuslääkäristä:</p><ul>'
        f'<li><strong>Länsi-Uusimaa</strong>: käynnit muuttuvat maksuttomiksi 1.1.2027 ({_link(LUVN, "Länsi-Uudenmaan hyvinvointialue 18.12.2026")}).</li>'
        '<li><strong>Päijät-Häme</strong>: lasku hyvitetään, kun ilmoitat siitä 30 päivän kuluessa eräpäivästä ja toimitat '
        f'takuueläketodistuksen ({_link(PAIJAT, "Päijät-Hämeen hyvinvointialue")}).</li>'
        '<li><strong>Keski-Pohjanmaa</strong>: lääkärikäynnit, poliklinikkamaksut ja hammashoidon maksut ovat maksuttomia '
        f'Kelan takuueläkepäätöksellä ({_link(SOITE, "Soiten hinnasto 2027")}).</li></ul>'
        '<h3>Sairaalan poliklinikka, peruuttamaton aika ja maksukatto</h3><ul>'
        '<li><strong>Poliklinikkamaksu</strong> on 1.1.2027 alkaen enintään 73,20 euroa ja 1.3. alkaen enintään 80,50 euroa. '
        'Pirkanmaalla se nousee maaliskuussa 76,70 euroon, ja Kanta-Häme pitää sen 73,20 eurossa.</li>'
        '<li><strong>Peruuttamatta jätetty aika</strong> maksaa enintään 75,70 euroa, Helsingissä 62,20 euroa. Maksun voi '
        'saada myös käynnistä, joka olisi ollut maksuton.</li>'
        f'<li><strong>Maksukatto</strong> pysyy 815 eurossa ({_link(STM, "STM 20.11.2026")}). Kun se täyttyy, useimmat '
        'terveydenhuollon käynnit ovat loppuvuoden maksuttomia. Peruuttamattoman ajan maksu ei kerrytä kattoa.</li></ul>')
