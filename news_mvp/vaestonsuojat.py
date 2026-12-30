"""Public civil defence shelters town by town: which 14 towns have them, where, and which regions have none.

Rows come from the rescue services' and towns' own pages; three facts rest on a named newspaper and say so.
The full list is a section of the power-cut guide; a short one stands under our own stories about the missile.
"""
import html
import json
import re
from datetime import date
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / 'data/vaestonsuojat.json'
UPDATED = '2026-12-30'
ANCHOR = 'yleiset-vaestonsuojat'
GUIDE = '/oppaat/sahkokatko/'
SECTION = 'Missä on lähin väestönsuoja? Yleiset väestönsuojat paikkakunnittain'
ADVICE = 'https://pelastustoimi.fi/varautuminen/vaestonsuojelu/vastauksia-kysymyksiin-vaestonsuojista'
WARNING = 'https://pelastustoimi.fi/pelastustoimi/varautuminen/drooniuhka'
REPORT = 'https://julkaisut.valtioneuvosto.fi/bitstream/handle/10024/165109/VN_2023_57.pdf?isAllowed=y&sequence=4'
BILL = 'https://finlex.fi/fi/hallituksen-esitykset/2026/278'
SERVICE_MAP = 'https://palvelukartta.hel.fi/fi/'
NEWSPAPER = 'https://www.is.fi/kotimaa/art-2000008657534.html'
TOPIC = re.compile(r'(?i)ohju(?:s|ks)|väestönsuoj')


def data():
    return json.loads(DATA.read_text(encoding='utf-8'))


def _link(url, text):
    return f'<a href="{html.escape(url)}" rel="noopener noreferrer">{html.escape(text)}</a>'


def _names(names):
    return ', '.join(names[:-1]) + ' ja ' + names[-1]


def _day(value):
    day = date.fromisoformat(value)
    return f'{day.day}.{day.month}.{day.year}'


def matches(job, draft):
    """A domestic story of these months about the missile or about shelters."""
    value = data()
    if draft.get('category') != 'Kotimaa' or not value['from'] <= str(job.get('created_at', ''))[:10] <= value['until']:
        return False
    return bool(TOPIC.search(' '.join([draft.get('title', ''), draft.get('summary', '')]
                                      + [p.get('text', '') for p in draft.get('paragraphs', ())])))


def _row(row):
    places = ': ' + '; '.join(row['paikat']) if row['paikat'] else ''
    return (f'<li><strong>{html.escape(row["kunta"])}</strong> – {html.escape(row["teksti"] + places)}.'
            f'<br>{_link(row["url"], row["lahde"])}</li>')


def section():
    value = data()
    towns, areas, checked = value['kunnat'], value['alueet'], _day(value['checked'])
    without = [a for a in areas if 'ei_yleisia' in a]
    own = {}
    for row in towns:
        own.setdefault(row['alue'], []).append(row['kunta'])
    table = ''.join(
        f'<tr><th scope="row">{html.escape(a["alue"])}</th>'
        f'<td>{html.escape(", ".join(own[a["alue"]])) if a["alue"] in own else "ei ole"}</td>'
        f'<td>{a["osuus"]} %</td></tr>' for a in areas)
    nowhere = ''.join(
        f'<li><strong>{html.escape(a["alue"])}</strong>: {html.escape(", ".join(k for k in a["kunnat"] if k not in own.get(a["alue"], [])))}'
        + (f'<br>{_link(a["ei_yleisia"], "Pelastuslaitoksen sivu")}' if a['ei_yleisia'] != NEWSPAPER else '')
        + (f'<br>{html.escape(a["huom"]["teksti"])}.<br>{_link(a["huom"]["url"], a["huom"]["lahde"])}' if a.get('huom') else '') + '</li>'
        for a in without)
    return (
        f'<p id="{ANCHOR}"><strong>Yleinen väestönsuoja löytyi {len(towns)} kunnasta: {_names([r["kunta"] for r in towns])}.</strong> '
        f'Koko maassa niitä on {_link(BILL, "hallituksen esityksen")} mukaan alle sata. Muualla suoja on oman talon, '
        'koulun tai työpaikan väestönsuoja. Jos sellaista ei ole, ohje on mennä sisälle rakennuksen keskiosiin.</p>'
        f'<p>{_link(ADVICE, "Pelastustoimen sivun")} mukaan Suomeen ei kohdistu sotilaallista uhkaa, eikä väestönsuojia ole tarve '
        f'ottaa käyttöön (tarkistettu {checked}).</p>'
        '<h3>Mitä teen, jos tulee vaaratiedote?</h3><ol>'
        f'<li><strong>Mene heti sisälle</strong> ja pysy poissa ikkunoiden ja ovien läheltä. Paras paikka on rakennuksen '
        'keskellä huoneessa, jossa on vahvat seinät. Siirry korkean talon ylimmistä kerroksista alemmas.'
        f'<br>{_link(WARNING, "Pelastustoimen ohje drooniuhkaan")}</li>'
        '<li><strong>Älä lähde etsimään yleistä suojaa.</strong> Väestönsuojat otetaan käyttöön vain viranomaisen '
        'määräyksestä, ja niiden kuntoon laittamiseen on 72 tuntia. Jos suojaan ei ehdi muutamassa minuutissa, mennään sisälle.</li>'
        '<li><strong>Selvitä oman talon suoja etukäteen.</strong> Se lukee pelastussuunnitelmassa, ja isännöitsijä tietää sen. '
        'Lähimpään väestönsuojaan saa mennä kuka tahansa, jos siellä on tilaa.</li></ol>'
        '<h3>Yleiset väestönsuojat ja niiden osoitteet</h3>'
        f'<ul>{"".join(_row(r) for r in towns)}</ul>'
        f'<p><strong>Helsingin {len(value["helsinki"])} kohdetta:</strong> {html.escape("; ".join(value["helsinki"]))}. '
        f'Lähde on {_link(SERVICE_MAP, "Helsingin palvelukartta")}.</p>'
        '<h3>Kuinka monelle on paikka väestönsuojassa?</h3>'
        '<p>Osuus kertoo, kuinka suurelle osalle asukkaista alueen kaikissa väestönsuojissa on paikka, talojen omat suojat mukaan '
        f'luettuina. Luvut ovat {_link(REPORT, "sisäministeriön selvityksestä")} ja vuodelta 2022.</p>'
        '<div class="guide-summary-table tree-table"><table><caption>Yleiset väestönsuojat ja kaikki suojapaikat alueittain'
        '</caption><thead><tr><th scope="col">Alue</th><th scope="col">Yleinen suoja</th><th scope="col">Osuus</th></tr></thead>'
        f'<tbody>{table}</tbody></table></div>'
        '<h3>Näissä kunnissa ei ole yleistä väestönsuojaa</h3>'
        f'<p>{len(without)} alueen pelastuslaitos on kertonut, ettei alueella ole yleisiä väestönsuojia. '
        'Muilta alueilta niitä löytyi vain yllä luetelluista kunnista.</p>'
        f'<ul>{nowhere}</ul>'
        f'<ul><li>Kainuun, Pohjois-Savon ja Satakunnan tieto on listasta, jonka {_link(NEWSPAPER, "Ilta-Sanomat")} kokosi '
        'pelastuslaitoksilta maaliskuussa 2022.</li></ul>'
        f'<p>Lista on koottu pelastuslaitosten ja kuntien sivuilta {checked}. Osa tiedoista on '
        'vuodelta 2022, ja niiden päivä on lähteen kohdalla. Tuoreimman tiedon saat oman alueesi pelastuslaitokselta.</p>')


def blocks():
    value = data()
    rows = ''.join(
        f'<li><a href="{html.escape(r["url"])}" rel="noopener noreferrer"><span class="article-context__title">{html.escape(r["kunta"])}</span>'
        f'<span class="article-context__fact">{html.escape((r["teksti"][:1].upper() + r["teksti"][1:]).replace("Osoitteet ovat alempana", "Osoitteet ovat oppaassa"))}'
        + (': ' + html.escape('; '.join(r['paikat'])) if r['paikat'] else '') + '</span></a></li>' for r in value['kunnat'])
    return [
        '<section class="article-context__block" id="vaestonsuojat"><div class="article-context__head">'
        '<h2>Missä on lähin väestönsuoja?</h2></div>'
        '<p class="article-context__note">Jos saat vaaratiedotteen, <strong>mene sisälle</strong> rakennuksen keskiosiin ja pois '
        'ikkunoiden luota. Väestönsuojaan mennään vasta, kun viranomainen määrää suojat käyttöön. Oman talon suojan paikka lukee '
        'talon pelastussuunnitelmassa.</p>'
        f'<p class="article-context__note">Pelastustoimen mukaan ({_day(value["checked"])}) Suomeen ei kohdistu sotilaallista uhkaa, eikä '
        'suojia ole tarve ottaa käyttöön. Kaikille avoin yleinen väestönsuoja löytyi '
        f'{len(value["kunnat"])} kunnasta. <a href="{GUIDE}#{ANCHOR}">Katso kaikki alueet ja Helsingin osoitteet</a>.</p></section>',
        '<section class="article-context__block"><div class="article-context__head"><h2>Yleiset väestönsuojat kunnittain</h2></div>'
        f'<ul>{rows}</ul></section>']
