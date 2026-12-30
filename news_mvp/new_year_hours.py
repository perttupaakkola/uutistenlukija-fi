"""Shop opening hours for New Year's Eve and New Year's Day, inside the Christmas guide.

data/uudenvuoden_aukiolo_2026.json: [town, shop, page, 31.12., 1.1.], read on 24.12.2026 from the shops' own pages
(S-group with engine/s_hours.py, Lidl from the opening hours in each store page, centres one by one; K shops 2.-17.12.).
An S-group shop is listed only when it has itself marked New Year's Day as an exception or is open round the clock:
before that the page shows the ordinary Friday, which looks like an answer but is not one.
"""
import html
import json
from collections import Counter
from functools import lru_cache
from pathlib import Path

DATA_PATH = Path(__file__).resolve().parents[1] / 'data/uudenvuoden_aukiolo_2026.json'
TITLE = 'Kaupat auki uudenvuodenaattona 31.12.2026 ja uudenvuodenpäivänä 1.1.2027'
ANCHOR = 'uudenvuoden-aukiolo'
SHOWN_FROM = '2026-12-25T00:00:00+02:00'
# From here the 24.-26.12. tables have expired, and the New Year tables by town take their place.
FULL_FROM = '2026-12-26T23:00:00+02:00'
# New Year's Day is over: the tables are history and leave the guide.
SHOWN_UNTIL = '2027-01-01T23:00:00+02:00'
HOK = 'https://hok-elanto.fi/artikkeli/joulun-ja-uuden-vuoden-aukioloajat-2026'
ALKO = 'https://www.alko.fi/fi/palvelut/asiointi-myymalassa/aukioloajat'
DAY = '24 h'


@lru_cache(maxsize=1)
def data():
    return json.loads(DATA_PATH.read_text(encoding='utf-8'))


def towns():
    return sorted({row[0] for row in data()['shops'] + data()['centres']})


def shop_towns():
    """Towns with their own table, and so with an anchor of their own on the page."""
    return sorted({row[0] for row in data()['shops']})


def answer(eve_over):
    eve = ('' if eve_over else
           'Uudenvuodenaattona torstaina 31.12.2026 ruokakaupat ovat auki, mutta moni kauppa ja kauppakeskus sulkee tavallista '
           'aiemmin, usein klo 18–21. ')
    return (eve + 'Uudenvuodenpäivänä perjantaina 1.1.2027 useimmat ruokakaupat ovat auki ja moni '
            'kauppakeskus on kiinni. Alkoista palvelevat 1.1. vain ne, jotka ovat auki myös sunnuntaisin. Etsi oman kauppasi '
            'aika paikkakunnan kohdalta.')


def description():
    return (f'Kauppojen aukioloajat uudenvuodenaattona 31.12.2026 ja uudenvuodenpäivänä 1.1.2027: {len(data()["shops"])} ruokakauppaa '
            f'{len(shop_towns())} paikkakunnalla, kauppakeskukset ja Alko. Lisäksi ilotulitusten kellonajat ja loppiaisen 6.1. tapahtumat.')


def _link(url, name):
    return f'<a href="{html.escape(url)}" rel="nofollow noopener">{html.escape(name)}</a>'


def _table(caption, first, rows):
    # tree-table: three text columns that fit a phone without sideways scrolling.
    return (f'<div class="guide-summary-table tree-table"><table><caption>{html.escape(caption)}</caption><thead><tr>'
            f'<th scope="col">{first}</th><th scope="col">31.12.</th><th scope="col">1.1.</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>')


def _rows(rows, town=False):
    return [f'<tr><th scope="row">{html.escape(row[0]) + ": " if town else ""}{_link(row[2], row[1])}</th>'
            f'<td>{html.escape(row[3])}</td><td>{html.escape(row[4])}</td></tr>' for row in rows]


def _always():
    places = {'Helsinki': ['Prisma Itäkeskus', 'Prisma Kaari', 'Prisma Tripla'], 'Espoo': ['Prisma Olari'], 'Kerava': ['Prisma Kerava']}
    for town, name, _, eve, day in data()['shops']:
        if eve == day == DAY:
            words = name.split()
            places.setdefault(town, []).append(' '.join(w for i, w in enumerate(words) if i == 0 or w not in (town, words[i - 1])))
    return '; '.join(f'{town}: {", ".join(shops)}' for town, shops in sorted(places.items()))


def section(town_lookup, anchor, full):
    """town_lookup and anchor are the guide module's own builders."""
    shops, centres = data()['shops'], sorted(data()['centres'])
    s_group = [r for r in shops if 's-kaupat.fi' in r[2]]
    lidl = [r for r in shops if r[1].startswith('Lidl ')]
    usual = [hours for hours, _ in Counter(r[4] for r in lidl).most_common(2)]
    opened = lambda rows: sum(r[4] not in ('suljettu', 'ei tietoa') for r in rows)
    parts = [
        '<p>Uudenvuodenaatto on torstai 31.12.2026. Se ei ole pyhäpäivä, mutta moni kauppa ja kauppakeskus sulkee tavallista '
        'aiemmin, usein klo 18–21. Uudenvuodenpäivä on perjantai 1.1.2027 ja arkipyhä: useimmat ruokakaupat ovat auki, mutta '
        'moni kauppakeskus on kiinni.</p><ul>'
        f'<li><strong>S-ryhmä:</strong> {len(s_group)} Prismaa, S-markettia, Salea ja Alepaa on ilmoittanut uudenvuodenpäivän ajan, ja '
        f'niistä {opened(s_group)} on auki. Pääkaupunkiseudun S-marketit ja Alepat palvelevat 1.1. sunnuntain ajoin, ja Sokos '
        f'Helsinki, Sokos Kaari ja Food Market Herkku ovat kiinni ({_link(HOK, "HOK-Elanto")}).</li>'
        f'<li><strong>Lidl:</strong> {opened(lidl)} myymälää {len(lidl)}:stä on auki uudenvuodenpäivänä, useimmat klo '
        f'{" tai ".join(usual)}. Uudenvuodenaattona useimmat sulkevat klo 20, 21 tai 22.</li>'
        '<li><strong>Alko:</strong> uudenvuodenaattona myymälän lauantain ajoin, kuitenkin vähintään klo 18 asti. '
        'Uudenvuodenpäivänä auki ovat vain myymälät, jotka palvelevat myös sunnuntaisin '
        f'({_link(ALKO, "Alko")}).</li>'
        f'<li><strong>Auki ympäri vuorokauden molempina päivinä:</strong> {_always()}.</li></ul>'
        '<h3>Kauppakeskukset uudenvuodenaattona ja uudenvuodenpäivänä</h3>'
        '<p>Ruokakauppojen ja ravintoloiden omat ajat voivat olla pidemmät. ”Osa auki” tarkoittaa, että liikkeet päättävät '
        'aukiolosta itse.</p>',
        _table('Kauppakeskusten uudenvuoden aukioloajat', 'Kauppakeskus', _rows(centres, town=True))]
    if full:
        by_town = {}
        for row in shops:
            by_town.setdefault(row[0], []).append(row)
        names = sorted(by_town)
        parts.append('<h3>Ruokakaupat paikkakunnittain</h3>' + town_lookup(names)
                     + '<details class="guide-shop-hours"><summary>Kaikkien paikkakuntien kauppojen uudenvuoden aukioloajat</summary>'
                     + ''.join(f'<section id="{anchor(town)}"><h3>{html.escape(town)}</h3>'
                               + _table(town + ': uudenvuoden aukioloajat', 'Myymälä', _rows(by_town[town])) + '</section>'
                               for town in names) + '</details>')
    parts.append('<p>Kauppakeskusten, S-ryhmän ja Lidlin ajat on luettu niiden omilta sivuilta 30.12.2026 (Matkus 24.12.) ja '
                 'K-kauppojen ajat 2.–17.12.2026. ”Ei tietoa” tarkoittaa, ettei aikaa ollut vielä ilmoitettu. Tarkista aika kaupan nimen linkistä.</p>')
    return ''.join(parts)
