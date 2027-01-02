"""Municipal baby bonus (vauvaraha) by town, every row read from the town's own page or decision."""
import csv
import html
import io
import json
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / 'data/vauvaraha_2027.json'
CSV_NAME = 'vauvaraha-2027.csv'
SECTION = 'Vauvaraha 2027: mitkä kunnat maksavat ja paljonko?'
ANCHOR = 'vauvaraha-kunnittain'
SURVEY = 'https://www.kuntaliitto.fi/tiedotteet/2025/vauvarahaa-maksavien-kuntien-maara-kasvussa'
TAX_CARD = 'https://kittila.fi/odotus-ja-vauva-aika'


def data():
    return json.loads(DATA.read_text(encoding='utf-8'))


def csv_data():
    """Paying towns first, then the towns that stop; municipality codes join it to other tables."""
    from . import kunnallisvero
    codes = {r['kunta']: r for r in kunnallisvero.load_data()}
    value = data()
    output = io.StringIO(newline='')
    writer = csv.writer(output, delimiter=';', lineterminator='\n')
    writer.writerow(('kunta', 'kuntanumero', 'maakunta', 'tilanne', 'muoto', 'summa', 'ehdot', 'lahde_url', 'tarkistettu'))
    for state, rows in (('kaytossa', value['kunnat']), ('paattyy', value['loppuu'])):
        for row in rows:
            town = codes[row['kunta']]
            writer.writerow((row['kunta'], f'{town["kuntanumero"]:03d}', kunnallisvero.REGIONS[town['maakuntanumero']],
                             state, row.get('laji', ''), row['summa'], row.get('miten', ''), row['lahde'], value['checked']))
    return output.getvalue()


def _link(url, text):
    return f'<a href="{html.escape(url)}" rel="noopener noreferrer">{html.escape(text)}</a>'


def section():
    from .site import headline_html
    value = data()
    rows = value['kunnat']
    cash = [r for r in rows if r['laji'] == 'raha']
    source = {r['kunta']: r['lahde'] for r in rows + value['loppuu']}
    town = lambda name: _link(source[name], name)
    body = ''.join(
        f'<tr><th scope="row"><a href="{html.escape(r["lahde"])}" rel="noopener noreferrer">{headline_html(r["kunta"])}</a></th>'
        f'<td><strong>{html.escape(r["summa"])}</strong>. {html.escape(r["miten"])}</td></tr>' for r in rows)
    return (
        f'<p>Löysimme <strong>{len(cash)} kuntaa</strong>, jotka maksavat vauvarahaa, ja {len(rows) - len(cash)} kuntaa, jotka '
        'antavat lahjakortin, palvelua tai tavaralahjan. Eniten maksaa <strong>Luhanka, 10 000 euroa</strong> kymmenessä vuodessa. '
        'Tervola ja Vesanto maksavat 6 000 euroa, Miehikkälä ja Simo 5 000 euroa. Vimpeli maksaa 1 000 euroa joka vuosi, kunnes lapsi täyttää viisi. Vauvaraha tulee kunnalta, ei Kelalta, '
        'ja sitä pitää useimmiten hakea itse.</p>'
        '<h3>Vauvarahan haku tammikuussa 2027</h3>'
        '<p>Monessa kunnassa edellisenä vuonna syntyneen lapsen raha haetaan heti vuoden alussa:</p><ul>'
        f'<li><strong>{town("Vimpeli")}</strong>: viimeistään su 10.1.2027</li>'
        f'<li><strong>{town("Sotkamo")}</strong>: viimeistään ma 11.1.2027</li>'
        f'<li><strong>{town("Salla")}</strong>: tammikuun viimeiseen arkipäivään eli pe 29.1.2027 mennessä</li>'
        f'<li><strong>{town("Posio")}, {town("Sodankylä")}, {town("Outokumpu")} ja {town("Vesanto")}</strong>: '
        'tammikuun loppuun mennessä</li>'
        f'<li><strong>{town("Veteli")}</strong>: tammi–maaliskuussa</li>'
        f'<li><strong>{town("Saarijärvi")}</strong>: hakulomake julkaistaan vuoden 2027 alussa</li></ul>'
        '<h3>Mikä muuttuu vuonna 2027?</h3><ul>'
        f'<li><strong>{town("Soini")}</strong> kaksinkertaistaa vauvarahan: 1 000 euroa vuodessa, yhteensä 3 000 euroa.</li>'
        f'<li><strong>{town("Alavieska")}</strong> aloitti 500 euron tuen 1.12.2026. Saman summan saa kuntaan muuttavasta lapsesta.</li>'
        f'<li><strong>{town("Jämijärvi")}</strong> valmistelee 1 000 euron kokeilua vuosille 2027–2028.</li>'
        f'<li><strong>{town("Nousiainen")}</strong>: 200 euron vauvaraha koski vuosina 2023–2026 syntyneitä, eikä sitä ole vuonna 2027 syntyville.</li>'
        f'<li><strong>{town("Savitaipale")}</strong>: vauvaraha poistuu vuoden 2027 alusta. Vuonna 2026 syntyneet saavat sen vanhoin ehdoin.</li>'
        f'<li><strong>{town("Ähtäri")}</strong> ei maksa vuonna 2025 tai sen jälkeen syntyneistä.</li></ul>'
        f'<details class="guide-lookup"><summary>Näytä kaikki {len(rows)} kuntaa (A–Ö)</summary>'
        '<div class="guide-summary-table tree-table"><table><caption>Vauvarahat ja vauvalahjat kunnittain</caption>'
        '<thead><tr><th scope="col">Kunta</th><th scope="col">Summa yhteensä ja ehdot</th></tr></thead>'
        f'<tbody>{body}</tbody></table></div></details>'
        '<p>Summat on luettu kuntien omilta sivuilta, päätöksistä ja talousarvioista 28.12.2026; kunnan nimestä pääsee lähteeseen. '
        'Jos rivillä lukee vain vuosi 2026, kunta ei ollut vielä kertonut vuonna 2027 syntyvien summaa. '
        f'{_link(SURVEY, "Kuntaliiton vuoden 2025 selvityksen")} mukaan vauvarahaa maksoivat myös Karvia, Kolari, Kuhmoinen, Pello ja Perho, '
        'mutta niiden omilta sivuilta emme löytäneet ajantasaista summaa. '
        f'<a href="/oppaat/kelan-maksupaivat-2026-2027/{CSV_NAME}" download>Lataa taulukko (CSV)</a></p>'
        '<p><strong>Verotus:</strong> useimmat kunnat ilmoittavat vauvarahan veronalaiseksi tuloksi, ja hakemukseen tarvitaan usein '
        f'<a href="/oppaat/verokortti-2027/">etuusverokortti</a> OmaVerosta ({_link(TAX_CARD, "Kittilän ohje")}). '
        f'Miehikkälän lahjaraha ei ole kunnan mukaan veronalaista tuloa ({town("Miehikkälä")}).</p>')
