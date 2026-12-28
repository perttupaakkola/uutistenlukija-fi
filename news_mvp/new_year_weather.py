"""The weather on New Year's Eve 2026 by town, from the Finnish Meteorological Institute's edited forecast.

`data/uusivuosi_saa.json` is written by the operator's nye_weather.py and holds one forecast run. A forecast that has
grown old says nothing useful, so the section leaves the page by itself MAX_AGE after the run it is based on.
"""
from datetime import datetime, timedelta
import html
import json
from pathlib import Path
from zoneinfo import ZoneInfo

from .editorial import timestamp

DATA_PATH = Path(__file__).resolve().parents[1] / 'data/uusivuosi_saa.json'
HELSINKI = ZoneInfo('Europe/Helsinki')
TITLE = 'Uudenvuoden sää 31.12.2026: ennuste paikkakunnittain klo 18 ja keskiyöllä'
ANCHOR = 'saa'
JUMP = 'Sää uudenvuodenaattona: sade, lämpötila ja tuuli paikkakunnittain'
MAX_AGE = timedelta(hours=48)
UNTIL = '2027-01-01T01:00:00+02:00'

# The institute's own names for its WeatherSymbol3 codes, with the words used in the other two languages.
SYMBOLS = {
    1: ('selkeää', 'clear', 'klart'), 2: ('puolipilvistä', 'partly cloudy', 'halvklart'),
    3: ('pilvistä', 'cloudy', 'mulet'),
    21: ('heikkoja sadekuuroja', 'light showers', 'lätta regnskurar'), 22: ('sadekuuroja', 'showers', 'regnskurar'),
    23: ('voimakkaita sadekuuroja', 'heavy showers', 'kraftiga regnskurar'),
    31: ('heikkoa vesisadetta', 'light rain', 'lätt regn'), 32: ('vesisadetta', 'rain', 'regn'),
    33: ('voimakasta vesisadetta', 'heavy rain', 'kraftigt regn'),
    41: ('heikkoja lumikuuroja', 'light snow showers', 'lätta snöbyar'), 42: ('lumikuuroja', 'snow showers', 'snöbyar'),
    43: ('voimakkaita lumikuuroja', 'heavy snow showers', 'kraftiga snöbyar'),
    51: ('heikkoa lumisadetta', 'light snow', 'lätt snöfall'), 52: ('lumisadetta', 'snow', 'snöfall'),
    53: ('voimakasta lumisadetta', 'heavy snow', 'kraftigt snöfall'),
    71: ('heikkoja räntäkuuroja', 'light sleet showers', 'lätta byar av snöblandat regn'),
    72: ('räntäkuuroja', 'sleet showers', 'byar av snöblandat regn'),
    73: ('voimakkaita räntäkuuroja', 'heavy sleet showers', 'kraftiga byar av snöblandat regn'),
    81: ('heikkoa räntäsadetta', 'light sleet', 'lätt snöblandat regn'), 82: ('räntäsadetta', 'sleet', 'snöblandat regn'),
    83: ('voimakasta räntäsadetta', 'heavy sleet', 'kraftigt snöblandat regn'),
    91: ('utua', 'mist', 'dis'), 92: ('sumua', 'fog', 'dimma'),
}
DRY = {1, 2, 3, 91, 92}
SNOW = {41, 42, 43, 51, 52, 53}

ABROAD = {
    'en': ('Weather forecast for New Year’s Eve', 'at midnight', 'gusts', 'Finnish Meteorological Institute, forecast of',
           (('Helsinki', 'Helsinki'), ('Turku', 'Turku'), ('Tampere', 'Tampere'), ('Oulu', 'Oulu'),
            ('Rovaniemi', 'Rovaniemi'), ('Kittilä', 'Kittilä (Levi)'), ('Kuusamo', 'Kuusamo (Ruka)'))),
    'sv': ('Vädret på nyårsafton', 'vid midnatt', 'byar', 'Meteorologiska institutet, prognos',
           (('Helsinki', 'Helsingfors'), ('Turku', 'Åbo'), ('Tampere', 'Tammerfors'), ('Vaasa', 'Vasa'),
            ('Kokkola', 'Karleby'), ('Maarianhamina', 'Mariehamn'), ('Rovaniemi', 'Rovaniemi'))),
}
MAIN = ('Helsinki', 'Espoo', 'Tampere', 'Vantaa', 'Oulu', 'Turku', 'Jyväskylä', 'Kuopio', 'Lahti', 'Pori', 'Joensuu', 'Rovaniemi')
LINK = '<a href="https://{}" rel="noopener noreferrer">{}</a>'


def load(now):
    """The forecast to show at `now`, or None before it was made and once it is too old."""
    data = json.loads(DATA_PATH.read_text(encoding='utf-8'))
    issued = timestamp(data['issued'])
    if not issued <= now < min(issued + MAX_AGE, timestamp(UNTIL)):
        return None
    towns = [row['town'] for row in data['rows']]
    if len(set(towns)) != len(towns) or any(row[key]['symbol'] not in SYMBOLS for row in data['rows'] for key in ('klo18', 'klo24')):
        raise ValueError('Unreadable New Year forecast')
    return {**data, 'issued': issued.astimezone(HELSINKI)}


def degrees(value):
    return ('+' if value > 0 else '−' if value < 0 else '') + str(abs(value))


def _cell(point):
    return f'{degrees(point["temperature"])} °C, {SYMBOLS[point["symbol"]][0]}, puuskat {point["gust"]} m/s'


def _names(names):
    return names[0] if len(names) == 1 else ', '.join(names[:-1]) + ' ja ' + names[-1]


def _summary(rows):
    """Every figure in the opening lines comes from the table below it."""
    night = [(row['town'], row['klo24']) for row in rows]
    total = len(night)
    dry = [town for town, point in night if point['symbol'] in DRY]
    snow = [town for town, point in night if point['symbol'] in SNOW]
    lines = []
    if not dry:
        lines.append(f'Keskiyöllä vettä, räntää tai lunta ennustetaan kaikille {total} paikkakunnalle.')
    elif len(dry) == total:
        lines.append(f'Keskiyöllä poutaa ennustetaan kaikille {total} paikkakunnalle.')
    else:
        lines.append(f'Keskiyöllä sadetta ennustetaan {total - len(dry)} paikkakunnalle ja poutaa {len(dry)} paikkakunnalle.')
        if len(dry) <= 25:
            lines.append(f'Poutaa: {_names(dry)}.')
    if snow and len(snow) < total:
        lines.append(f'Lunta ennustetaan {len(snow)} paikkakunnalle.')
    high, low = (pick(point['temperature'] for _, point in night) for pick in (max, min))
    cold = [town for town, point in night if point['temperature'] == low]
    lines.append(f'Lämpötila on silloin {degrees(low)}…{degrees(high)} °C.')
    if len(cold) <= 3:
        lines.append(f'Kylmintä: {_names(cold)}.')
    gust = max(point['gust'] for _, point in night)
    windy = [town for town, point in night if point['gust'] == gust]
    if len(windy) <= 4:
        lines.append(f'Kovimmat puuskat, {gust} m/s: {_names(windy)}.')
    return ' '.join(lines)


def _table(rows, caption):
    from .site import headline_html  # soft hyphens for long names, so none is cut on a phone
    body = ''.join(f'<tr><th scope="row">{headline_html(row["town"])}</th><td>Klo 18: {html.escape(_cell(row["klo18"]))}<br>'
                   f'Klo 24: {html.escape(_cell(row["klo24"]))}</td></tr>' for row in rows)
    return (f'<div class="guide-summary-table tree-table"><table><caption>{caption}</caption>'
            '<thead><tr><th scope="col">Paikkakunta</th><th scope="col">Ennuste</th></tr></thead>'
            f'<tbody>{body}</tbody></table></div>')


def section(data):
    """The big cities in sight, every other town behind one tap: 103 rows would fill 14 phone screens."""
    rows = {row['town']: row for row in data['rows']}
    others = sorted((row for town, row in rows.items() if town not in MAIN),
                    key=lambda row: row['town'].lower().replace('å', 'z1').replace('ä', 'z2').replace('ö', 'z3'))
    made = f'{data["issued"].day}.{data["issued"].month}.{data["issued"].year} klo {data["issued"].strftime("%H.%M")}'
    return (
        f'<p>{html.escape(_summary(data["rows"]))}</p>'
        '<p>Ilotulituksen voi peittää myös matala pilvi tai sumu, ja kova tuuli voi perua sen kokonaan. Tarkista tilanne '
        'järjestäjän sivulta ennen lähtöä.</p>'
        + _table([rows[town] for town in MAIN], 'Sääennuste 31.12.2026: suurimmat kaupungit ja Rovaniemi')
        + f'<details class="guide-lookup"><summary>Muut {len(others)} paikkakuntaa aakkosjärjestyksessä</summary>'
        + _table(others, 'Sääennuste 31.12.2026: muut paikkakunnat') + '</details>'
        + f'<p>Ennuste on tehty {made}, ja se voi vielä muuttua. Lähde: '
        + LINK.format('www.ilmatieteenlaitos.fi/paikallissaa', 'Ilmatieteen laitos') + ', '
        + LINK.format('www.ilmatieteenlaitos.fi/avoin-data-lisenssi', 'avoin data, CC BY 4.0')
        + '. Lukemat on pyöristetty, ja ne koskevat kunnan keskustaa.</p>')


def abroad(language, data):
    heading, when, gusts, credit, places = ABROAD[language]
    word = 1 if language == 'en' else 2
    rows = {row['town']: row['klo24'] for row in data['rows']}
    items = ''.join(f'<li><strong>{html.escape(name)}</strong>: {degrees(rows[town]["temperature"])} °C, '
                    f'{SYMBOLS[rows[town]["symbol"]][word]}, {gusts} {rows[town]["gust"]} m/s</li>' for town, name in places)
    made = f'{data["issued"].day}.{data["issued"].month}.{data["issued"].year}'
    return (f'<h3>{heading} ({when})</h3><ul>{items}</ul><p>'
            + LINK.format('en.ilmatieteenlaitos.fi/local-weather' if language == 'en' else 'sv.ilmatieteenlaitos.fi/lokalvadret', credit + ' ' + made) + ', CC BY 4.0.</p>')
