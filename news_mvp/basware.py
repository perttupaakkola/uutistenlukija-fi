"""Who has said the Basware data breach of December 2026 concerns them: one list under every story about it.

Every row is the organisation's own latest notice in plain words; the one newspaper row names its paper.
Rows are lookups, not article text: the reviewed prose of the stories above the list never changes.
"""
import html
import json
import re
from datetime import date
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / 'data/basware_2026.json'
GUIDE = 'https://www.suomi.fi/oppaat/tietovuoto'
PROVINCIA = 'https://provincia.fi/basware-p2p-jarjestelma-on-jalleen-kaytettavissa/'
LAHTI = 'https://www.lahti.fi/uutiset/lahden-kaupungin-ostolaskujen-maksamisessa-esiintynyt-virhetilanne-on-korjattu/'
BREACH = re.compile(r'(?i)tietomur|tietoturvaloukka|tietoturvapoikke')


def data():
    return json.loads(DATA.read_text(encoding='utf-8'))


def _day(value):
    day = date.fromisoformat(value)
    return f'{day.day}.{day.month}.'


def matches(job, primary, draft):
    """A story of these months that names Basware, or tells of a breach at a purchase invoice supplier."""
    value = data()
    if not value['from'] <= str(job.get('created_at', ''))[:10] <= value['until']:
        return False
    prose = ' '.join([draft.get('title', ''), draft.get('summary', '')]
                     + [p.get('text', '') for p in draft.get('paragraphs', ())])
    text = prose + ' ' + (primary or {}).get('text', '')
    return 'basware' in text.casefold() or ('ostolasku' in text.casefold() and bool(BREACH.search(text)))


def blocks():
    value = data()
    checked = date.fromisoformat(value['checked'])
    result = [
        '<section class="article-context__block" id="baswaren-tietomurto">'
        '<div class="article-context__head"><h2>Koskeeko Baswaren tietomurto minua?</h2></div>'
        '<p class="article-context__note">Basware tekee järjestelmää, jolla kunnat ja yritykset käsittelevät niille '
        '<strong>saapuvia laskuja</strong>. Vuotaneet tiedot liittyvät siksi ennen kaikkea niihin, jotka ovat laskuttaneet näitä '
        'tahoja tai saaneet niiltä maksun. Hämeenlinnan ja Oma Hämeen mukaan laskujen liitteissä voi olla myös henkilötietoja.</p>'
        '<p class="article-context__note">Muun muassa Imatra, Mikkeli ja Varha pyytävät varomaan huijauslaskuja ja tietojen kalastelua. '
        'Jos viesti kertoo tilinumeron vaihtuneen, varmista asia yhteystiedoista, jotka tiesit jo ennestään. '
        f'<a href="{GUIDE}" rel="noopener noreferrer">Suomi.fi: ohjeet, jos omia tietoja on vuotanut</a>.</p>'
        '<p class="article-context__note">Alla on kunkin tahon viimeisin tieto. '
        f'Luettelo on tarkistettu {checked.day}.{checked.month}.{checked.year}. '
        f'Taloushallinnon palveluyhtiö Provincia kertoi 30.12., että sen <a href="{PROVINCIA}" rel="noopener noreferrer">järjestelmä on '
        'taas käytössä</a>. Sen palveluja käyttävät muun muassa Heinola, Hämeenlinna ja Oma Häme.</p>'
        '<p class="article-context__note">Myös Helsinki, Lahti ja HSY ovat kertoneet saapuvien laskujen järjestelmän tietoturvaloukkauksesta, '
        'mutta niiden tiedotteissa ei nimetä järjestelmän toimittajaa. Lahti maksaa laskuja taas 30.12. alkaen. '
        f'<a href="{LAHTI}" rel="noopener noreferrer">Lahden mukaan</a> kaupungin lasku-, toimittaja-, tilaus- ja käyttäjätietoja on voinut '
        'päätyä ulkopuolisille.</p></section>']
    for group in value['groups']:
        rows = ''.join(
            f'<li><a href="{html.escape(row["url"])}" rel="noopener noreferrer">'
            f'<span class="article-context__title">{html.escape(row["name"])}</span>'
            f'<span class="article-context__fact">{html.escape(row["text"])}'
            + (f' (Tieto {_day(row["date"])})' if row.get('date') else '') + '</span></a></li>'
            for row in group['rows'])
        result.append('<section class="article-context__block"><div class="article-context__head">'
                      f'<h2>{html.escape(group["title"])}</h2></div><ul>{rows}</ul></section>')
    return result
