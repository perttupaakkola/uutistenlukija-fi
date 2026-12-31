"""Adult education centres (kansalaisopisto): when spring 2027 enrolment opens, a section of the school dates guide.

Data: data/kansalaisopistot_2027.json, built by the engine's opisto_build.py from the centres' own course shops
(opisto_shop.py) and, for those without one, their own pages. Rebuild before a release: openings do move.
"""
import html
import json
from datetime import date, datetime
from pathlib import Path

from .guide_dates import FI

DATA_PATH = Path(__file__).resolve().parents[1] / 'data/kansalaisopistot_2027.json'
LAST_DAY = date(2027, 1, 31)  # by then every listed centre is open and most courses have begun
SECTION = 'Kansalaisopistojen kevät 2027: milloin ilmoittautuminen alkaa?'
UNION = 'https://kansalaisopistot.fi/kansalaisopistot/'
WEEKDAYS = ('ma', 'ti', 'ke', 'to', 'pe', 'la', 'su')


def data():
    return json.loads(DATA_PATH.read_text(encoding='utf-8'))


def _name_key(name):
    return name.lower().translate(str.maketrans({'å': '{', 'ä': '|', 'ö': '}'}))


def _moment(value):
    return datetime.fromisoformat(value).replace(tzinfo=FI)


def _day(moment):
    return f'{WEEKDAYS[moment.weekday()]} {moment.day}.{moment.month}.'


def _clock(moment):
    return f'klo {moment.hour}' + (f'.{moment.minute:02d}' if moment.minute else '')


def _join(names):
    return names[0] if len(names) == 1 else ', '.join(names[:-1]) + ' ja ' + names[-1]


def _link(row):
    return f'<a href="{html.escape(row["url"])}" rel="noopener noreferrer">{html.escape(row["nimi"])}</a>'


def coming(now):
    """(opening, centre, the opening's own facts) still ahead, soonest first."""
    found = [(_moment(o['aika']), row, o) for row in data()['opistot'] for o in row['avautuu']]
    return sorted((p for p in found if p[0] > now), key=lambda p: (p[0], _name_key(p[1]['nimi'])))


def _state(row, now):
    ahead = [t for t in (_moment(o['aika']) for o in row['avautuu']) if t > now]
    if ahead:
        return f'ilmoittautuminen alkaa {_day(min(ahead))} {_clock(min(ahead))}'
    count = f', {row["kevat"]} kevätkurssia' if row.get('kevat', 0) > 1 else ''
    return 'ilmoittautuminen on auki' + count


def _opening(moment, row, facts):
    """The town first, the link on a line of its own: links are blocks on a phone and would leave the commas behind."""
    count = facts.get('kursseja')
    return (f'<li><strong>{_clock(moment)}</strong> {html.escape(_join([_town(t) for t in row["kunnat"]]))}'
            + (f', {count} kurssia' if count else '')
            + (f' ({row["auki"]} muuta on jo auki)' if count and row.get('auki', 0) >= 10 else '')
            + (f'. {html.escape(facts["huom"])}' if facts.get('huom') else '') + f'<br>{_link(row)}</li>')


def _town(name):
    return 'Pedersöre' if name == 'Pedersören kunta' else name


def _town_item(town, rows, now):
    told = [f'{_state(row, now)}<br>{_link(row)}' for row in sorted(rows, key=lambda r: _name_key(r['nimi']))]
    return f'<li><strong>{html.escape(_town(town))}</strong>' + (
        f': {told[0]}' if len(told) == 1 else '<ul>' + ''.join(f'<li>{one}</li>' for one in told) + '</ul>') + '</li>'


def section(now):
    value = data()
    rows, ahead = value['opistot'], coming(now)
    waiting = {row['nimi'] for _, row, _ in ahead}
    checked = date.fromisoformat(value['tarkistettu'])
    if ahead:
        first = [row['nimi'] for moment, row, _ in ahead if moment.date() == ahead[0][0].date()]
        lead = (f'Kansalaisopistojen ja työväenopistojen kevään 2027 kursseille <strong>voi jo ilmoittautua '
                f'{len(rows) - len(waiting)} opistossa</strong>. <strong>{len(waiting)} opistossa ilmoittautuminen alkaa vasta tammikuussa</strong>, '
                f'seuraavaksi {_day(ahead[0][0])}: {html.escape(_join(list(dict.fromkeys(first))))}. '
                'Paikat täytetään yleensä ilmoittautumisjärjestyksessä.')
    else:
        lead = (f'Kansalaisopistojen ja työväenopistojen kevään 2027 kursseille <strong>voi ilmoittautua nyt kaikissa '
                f'{len(rows)} opistossa</strong>, joiden tiedot luimme. Paikat täytetään yleensä ilmoittautumisjärjestyksessä, '
                'joten osa kursseista voi olla jo täynnä.')
    days = {}
    for moment, row, facts in ahead:
        days.setdefault(moment.date(), []).append((moment, row, facts))
    openings = ''
    if days:
        openings = '<h3>Ilmoittautuminen alkaa tammikuussa: päivät ja kellonajat</h3><ul>' + ''.join(
            f'<li><strong>{_day(same[0][0]).capitalize()}</strong><ul>'
            + ''.join(_opening(*one) for one in same) + '</ul></li>'
            for same in days.values()) + '</ul>'
    towns = {}
    for row in rows:
        for town in row['kunnat']:
            towns.setdefault(town, []).append(row)
    items = ''.join(_town_item(town, towns[town], now) for town in sorted(towns, key=_name_key))
    return (
        f'<p id="kansalaisopistot">{lead}</p>{openings}'
        f'<h3>Mikä kansalaisopisto toimii omassa kunnassasi? {len(towns)} kuntaa</h3>'
        f'<p>Tiedot on luettu {checked.day}.{checked.month}.{checked.year} opistojen omista kurssikaupoista ja verkkosivuilta. '
        f'Toiminta-alueet ovat <a href="{UNION}" rel="noopener noreferrer">Kansalaisopistojen liiton luettelosta</a>. '
        'Opistot lisäävät kursseja pitkin kevättä, ja yksittäisellä kurssilla voi olla oma ilmoittautumisaikansa.</p>'
        '<details class="guide-lookup"><summary>Näytä kaikki kunnat (A–Ö)</summary>'
        f'<ul>{items}</ul></details>')
