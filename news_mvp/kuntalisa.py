"""Municipal supplement to the home care allowance (kotihoidon tuen kuntalisä), every row read from the town's own page or decision."""
import csv
import html
import io
import json
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / 'data/kotihoidon_kuntalisa_2027.json'
CSV_NAME = 'kotihoidon-tuen-kuntalisa-2027.csv'
SECTION = 'Kotihoidon tuen kuntalisä 2027: mitkä kunnat maksavat ja paljonko?'
ANCHOR = 'kotihoidon-tuen-kuntalisa'
SURVEY = 'https://www.kuntaliitto.fi/julkaisut/2026/2387-selvitys-kotihoidontuen-ja-yksityisen-hoidon-tuen-kuntalisista-ja-niiden'
KELA = 'https://www.kela.fi/kotihoidontuki'
KAUHAVA = 'https://kauhava-d10.oncloudos.com/dyninternet/cgi/DREQUEST.PHP?page=meetingitem&id=2026640-4'
TUUSULA = 'https://tuusula.fi/2026/11/10/tuusulan-valtuuston-paatoksia-9-11-2026/'
# Said "yes" in the survey of spring 2026, but their own pages give no amount.
NO_AMOUNT = ('Eurajoki', 'Hamina', 'Hyrynsalmi', 'Inari', 'Kivijärvi', 'Kolari', 'Lapinjärvi', 'Luoto', 'Merikarvia', 'Perho', 'Puolanka')


def data():
    return json.loads(DATA.read_text(encoding='utf-8'))


def csv_data():
    """Paying towns, then the ones whose term ran out, then the ones that stopped."""
    from . import kunnallisvero
    codes = {r['kunta']: r for r in kunnallisvero.load_data()}
    value = data()
    output = io.StringIO(newline='')
    writer = csv.writer(output, delimiter=';', lineterminator='\n')
    writer.writerow(('kunta', 'kuntanumero', 'maakunta', 'tilanne', 'eur_kk_nuorimmasta', 'ehdot', 'lahde_url', 'tarkistettu'))
    for state, rows in (('kaytossa', value['kunnat']), ('jatko_ei_tiedossa', value['auki']), ('paattynyt', value['loppunut'])):
        for row in rows:
            town = codes[row['kunta']]
            writer.writerow((row['kunta'], f'{town["kuntanumero"]:03d}', kunnallisvero.REGIONS[town['maakuntanumero']], state,
                             row.get('vertailu') or '', row.get('miten') or row.get('tila'), row['lahde'], value['checked']))
    return output.getvalue()


def _link(url, text):
    return f'<a href="{html.escape(url)}" rel="noopener noreferrer">{html.escape(text)}</a>'


def section():
    value = data()
    rows = value['kunnat']
    source = {r['kunta']: r['lahde'] for group in ('kunnat', 'auki', 'loppunut') for r in value[group]}
    town = lambda name: _link(source[name], name)
    body = ''.join(
        f'<tr><th scope="row">{_link(r["lahde"], r["kunta"])}</th>'
        f'<td><strong>{html.escape(r["summa"])}</strong>. {html.escape(r["miten"])}</td></tr>' for r in rows)
    ended = ', '.join(f'{town(r["kunta"])} ({html.escape(r["tila"])})' for r in value['loppunut'])
    return (
        f'<p>Löysimme <strong>{len(rows)} kuntaa</strong>, jotka maksavat kotihoidon tuen kuntalisää. Eniten maksavat '
        '<strong>Pyhäjoki ja Toivakka, 500 euroa kuukaudessa</strong>. Lestijärvellä ja Somerolla lisä on 400 euroa ja Luhangassa '
        '350 euroa. Helsingissä saa 264 euroa, mutta vain alle 1-vuotiaasta. Espoossa ja Keravalla lisä on 160 euroa.</p>'
        '<p>Kuntalisä tulee Kelan kotihoidon tuen päälle, kun alle 3-vuotias lapsi hoidetaan kotona. Useimmissa kunnissa Kela maksaa '
        'sen ilman eri hakemusta. Kuntalisä on veronalaista tuloa.</p>'
        '<h3>Mikä muuttuu vuonna 2027?</h3><ul>'
        f'<li><strong>{town("Siikajoki")}</strong> maksaa 300 euroa 1.1.2027 alkaen. Lisä on uusi.</li>'
        f'<li><strong>{town("Lestijärvi")}</strong> maksaa 400 euroa 1.1.2027 alkaen. Lisä on uusi.</li>'
        f'<li><strong>{town("Pyhäjoki")}</strong> maksaa nyt 500 euroa myös 2 vuotta täyttäneestä. Aiemmin summa oli 200 euroa.</li>'
        f'<li><strong>{town("Sipoo")}</strong> laski lisän 200 eurosta 175 euroon ja sisaruslisän 40 eurosta 30 euroon.</li>'
        f'<li><strong>{town("Helsinki")}</strong> suunnitteli lisän lopettamista, mutta kaupungin sivulla lisä on yhä 264 euroa.</li>'
        f'<li><strong>Kauhava</strong> pitää 300 euron lisän. {_link(KAUHAVA, "Valtuusto hylkäsi puolituksen 14.12.2026")}.</li>'
        f'<li><strong>Tuusula</strong> pitää 150 euron lisän. {_link(TUUSULA, "Valtuusto hylkäsi leikkauksen 9.11.2026")}.</li></ul>'
        f'<p>Jatko on auki kahdessa kunnassa: {town("Sauvo")} ja {town("Kruunupyy")}. Kuntien sivuilla maksukausi päättyi 31.12.2026, '
        'eikä uutta päätöstä löytynyt. Kysy kunnasta.</p>'
        f'<details class="guide-lookup"><summary>Näytä kaikki {len(rows)} kuntaa (A–Ö)</summary>'
        '<div class="guide-summary-table tree-table"><table><caption>Kotihoidon tuen kuntalisä kunnittain, euroa kuukaudessa</caption>'
        '<thead><tr><th scope="col">Kunta</th><th scope="col">Summa kuukaudessa ja ehdot</th></tr></thead>'
        f'<tbody>{body}</tbody></table></div></details>'
        f'<p><strong>Kuntalisä on loppunut:</strong> {ended}.</p>'
        f'<p><strong>Ei kuntalisää</strong> {_link(SURVEY, "Kuntaliiton kevään 2026 kyselyn")} mukaan: muun muassa Vantaa, Tampere, '
        'Turku, Jyväskylä, Lahti, Pori, Kouvola, Lappeenranta, Hämeenlinna, Vaasa, Rovaniemi, Mikkeli, Kotka ja Porvoo. '
        f'Kyselyssä lisää kertoivat maksavansa myös {", ".join(NO_AMOUNT[:-1])} ja {NO_AMOUNT[-1]}, mutta summaa emme löytäneet '
        'niiden sivuilta.</p>'
        '<h3>Paljonko kotihoidon tuki on yhteensä?</h3>'
        '<p>Kela maksaa hoitorahaa 377,68 euroa kuukaudessa yhdestä alle 3-vuotiaasta. Muista alle 3-vuotiaista tulee 113,07 euroa ja '
        'yli 3-vuotiaista alle kouluikäisistä 72,66 euroa. Tuloista riippuva hoitolisä on enintään 202,12 euroa. Jos kunta maksaa '
        '300 euron lisän, yhden lapsen tuki on siis 677,68–879,80 euroa kuukaudessa ennen veroja.</p>'
        f'<p><strong>Uusi ehto 1.1.2027:</strong> Suomeen vuodenvaihteen jälkeen muuttaneen hoitajan pitää olla asunut vähintään '
        f'3 vuotta Suomessa, EU- tai Eta-maassa tai Sveitsissä. Ehto ei koske ennen 1.1.2027 muuttaneita. Lähde: {_link(KELA, "Kela")}.</p>'
        f'<p>Summat on luettu kuntien omilta sivuilta ja päätöksistä {value["checked"]}; kunnan nimestä pääsee lähteeseen. Jos rivillä '
        'lukee vuosi 2026, kunta ei ollut vielä julkaissut uuden vuoden ehtoja. '
        f'<a href="/oppaat/kelan-maksupaivat-2026-2027/{CSV_NAME}" download>Lataa taulukko (CSV)</a></p>')
