"""Markets of 2027 by month and town. First a section that leads the Christmas market guide.

Data: data/markkinat_2027.json, one row per market (or monthly series) from its organiser's or municipality's own page.
Reread every date with the engine's markkinat_recheck.py before a release. A market leaves the page after its last day.
"""
import html
import json
from datetime import date
from functools import lru_cache
from pathlib import Path

DATA_PATH = Path(__file__).resolve().parents[1] / 'data/markkinat_2027.json'
UPDATED = '2027-01-01'
SHOWN_FROM = '2027-01-01T00:00:00+02:00'  # the last Christmas markets of 2026 are still listed below
LAST_DAY = date(2027, 12, 13)
TITLE = 'Markkinat 2027 paikkakunnittain: päivät ja kellonajat'
ANCHOR = 'markkinat-2027'
PAGE_TITLE = 'Markkinat 2027 paikkakunnittain: markkinapäivät kuukausittain, lisäksi joulumarkkinat 2026'
TOUR = 'Kansainväliset Suurmarkkinat'
WEEKDAYS = ('ma', 'ti', 'ke', 'to', 'pe', 'la', 'su')
MONTHS = ('tammikuussa', 'helmikuussa', 'maaliskuussa', 'huhtikuussa', 'toukokuussa', 'kesäkuussa',
          'heinäkuussa', 'elokuussa', 'syyskuussa', 'lokakuussa', 'marraskuussa', 'joulukuussa')


@lru_cache(maxsize=1)
def rows():
    return tuple(json.loads(DATA_PATH.read_text(encoding='utf-8'))['rows'])


def _name_key(name):
    return name.lower().translate(str.maketrans({'å': '{', 'ä': '|', 'ö': '}'}))


def _join(names):
    return names[0] if len(names) == 1 else ', '.join(names[:-1]) + ' ja ' + names[-1]


def _days(start, end):
    """"pe–la 29.–30.1.", "to–su 29.7.–1.8."."""
    if start == end:
        return f'{WEEKDAYS[start.weekday()]} {start.day}.{start.month}.'
    first = f'{start.day}.' if start.month == end.month else f'{start.day}.{start.month}.'
    return f'{WEEKDAYS[start.weekday()]}–{WEEKDAYS[end.weekday()]} {first}–{end.day}.{end.month}.'


def markets(today):
    """Every market day or run that is not over, in date order."""
    found = []
    for row in rows():
        for start, end in row['paivat']:
            start, end = date.fromisoformat(start), date.fromisoformat(end)
            if end >= today:
                found.append((start, end, row))
    return sorted(found, key=lambda item: (item[0], item[1], _name_key(item[2]['kunta'])))


def _item(start, end, row):
    e = html.escape
    # The name is the link: a source in brackets left a lone bracket at the end of a phone's line.
    name = f'<a href="{e(row["url"])}" rel="noopener noreferrer">{e(row["nimi"][0].upper() + row["nimi"][1:])}</a>'
    told = ', '.join(filter(None, (name, e(row['paikka']), e(row['klo']))))
    return f'<li><strong>{e(row["kunta"])}</strong> {_days(start, end)}<br>{told}</li>'


def _month_lists(found):
    parts, by_month = [], {}
    for item in found:
        by_month.setdefault(item[0].month, []).append(item)
    for month, items in sorted(by_month.items()):
        parts.append(f'<h3>Markkinat {MONTHS[month - 1]} 2027</h3><ul>' + ''.join(_item(*i) for i in items) + '</ul>')
    return ''.join(parts)


def _one_weekday(days):
    """A monthly series keeps its weekday: "su 3.1., 7.2. ja 7.3."."""
    return [day if index == 0 else day.split(' ', 1)[1] for index, day in enumerate(days)]


def _town_list(found):
    towns = {}
    for start, end, row in found:
        towns.setdefault(row['kunta'], {}).setdefault(row['nimi'], []).append(_days(start, end))
    return '<ul>' + ''.join(
        f'<li><strong>{html.escape(town)}</strong>: ' + '; '.join(
            f'{html.escape(name)} {_join(_one_weekday(days))}' for name, days in towns[town].items()) + '</li>'
        for town in sorted(towns, key=_name_key)) + '</ul>'


def _next(found, count=4):
    """The nearest markets, one per town, for the first sentence."""
    told, towns = [], set()
    for start, end, row in found:
        if row['kunta'] not in towns:
            towns.add(row['kunta'])
            told.append(f'{row["kunta"]} {_days(start, end)}')
        if len(told) == count:
            break
    return _join(told)


def answer(today):
    found = markets(today)
    return f'Seuraavat markkinat vuonna 2027: {_next(found)} Koko vuoden markkinapäivät ovat alla kuukausittain. '


def description():
    return ('Markkinat 2027 paikkakunnittain: kevään, kesän ja syksyn markkinapäivät, kellonajat ja paikat kuukausittain. '
            'Mukana kuukausimarkkinat ja Kansainvälisten Suurmarkkinoiden kiertue. Alempana joulumarkkinat 2026.')


def section(now):
    found = markets(now.date())
    towns = {row['kunta'] for _, _, row in found}
    tour = [(start, end, row) for start, end, row in found if row.get('kiertue')]
    text = (f'<p><strong>Seuraavaksi: {html.escape(_next(found))}</strong></p>'
            f'<p>Listassa on {len(towns)} kunnan markkinat. Päivät on luettu järjestäjien, kaupunkien ja kuntien omilta '
            'sivuilta 1.1.2027, ja markkinoiden nimestä pääsee lähteeseen. Kellonaika ja paikka ovat mukana, jos ne on kerrottu. '
            'Tarkista aika järjestäjältä ennen lähtöä.</p>')
    text += _month_lists(found)
    if tour:
        text += (f'<h3>{TOUR} 2027: kiertueen aikataulu</h3><p>' + html.escape(', '.join(
            f'{row["kunta"]} {_days(start, end)}' for start, end, row in tour)) +
            '</p><p>Kojut ovat auki yleensä torstaista lauantaihin klo 10–20 ja sunnuntaina klo 10–18. '
            'Poikkeukset ovat kuukausilistoissa. Järjestäjä pidättää oikeuden muutoksiin.</p>')
    text += ('<h3>Kuukausimarkkinat 2027</h3><p>Lähes joka kuukausi markkinat pidetään ainakin neljässä kaupungissa: '
             'Helsingin Hakaniemessä kuun ensimmäisenä sunnuntaina, Hämeenlinnassa helmikuusta alkaen kuun ensimmäisenä '
             'tiistaina, Mikkelissä syyskuuhun asti yleensä ensimmäisenä lauantaina ja Pieksämäellä useimmiten '
             'ensimmäisenä maanantaina.</p>'
             '<h3>Näiden päiviä ei ole vielä kerrottu</h3><p>Porvoon ja Uudenkaupungin kevät- ja syysmarkkinoiden, '
             'Kaavin syysmarkkinoiden ja Tornion Peräpohjolan markkinoiden sivuilla oli 1.1.2027 vasta vuoden 2026 päivät. '
             'Haminan kaupunki kertoo, ettei Heikinmarkkinoita järjestetä vuonna 2027.</p>'
             '<h3>Markkinat kunnittain (A–Ö)</h3><details class="guide-lookup"><summary>'
             f'Näytä kaikki {len(towns)} kuntaa</summary>{_town_list(found)}</details>')
    return text
