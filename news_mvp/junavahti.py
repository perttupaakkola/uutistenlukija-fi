"""Daily passenger-train punctuality from Fintraffic; computation needs no network."""
import csv
import gzip
import html
import io
import json
import logging
import math
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from http.client import HTTPException
from pathlib import Path
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

API = 'https://rata.digitraffic.fi/api/v1'
PATH = '/junavahti/'
ORIGIN = 'https://uutistenlukija.fi'
LICENSE = 'https://creativecommons.org/licenses/by/4.0/'
HELSINKI = ZoneInfo('Europe/Helsinki')
CATEGORIES = {'Long-distance': 'Kaukoliikenne', 'Commuter': 'Lähiliikenne'}
TITLE = 'Junavahti: junien täsmällisyys eilen'
CSV_FIELDS = ('date', 'train', 'category', 'origin', 'destination', 'cancelled',
              'arrival_station', 'arrival_delay_minutes', 'on_time', 'within_15_minutes')
LOG = logging.getLogger(__name__)


def yesterday(now=None):
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError('Timezone-aware clock required')
    return (now.astimezone(HELSINKI).date() - timedelta(days=1)).isoformat()


def fetch_json(url):
    """One retry, including for broken gzip/JSON, with Digitraffic's headers."""
    request = Request(url, headers={'Accept-Encoding': 'gzip',
                                   'Digitraffic-User': 'uutistenlukija.fi',
                                   'Accept': 'application/json'})
    for attempt in range(2):
        try:
            with urlopen(request, timeout=60) as response:
                raw = response.read()
                if response.headers.get('Content-Encoding', '').lower() == 'gzip' or raw[:2] == b'\x1f\x8b':
                    raw = gzip.decompress(raw)
            result = json.loads(raw)
            if not isinstance(result, list):
                raise ValueError('Expected a Digitraffic JSON array')
            return result
        except (OSError, EOFError, ValueError, HTTPException):
            if attempt:
                raise


def station_names(stations):
    return {row['stationShortCode']: row['stationName'].removesuffix(' asema')
            for row in stations}


def _delay(row):
    value = row.get('differenceInMinutes')
    return (value if isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value) else None)


def _totals(rows):
    ran = [row for row in rows if not row['cancelled']]
    measured = [row for row in ran if row['arrival_delay_minutes'] is not None]
    count = len(measured)
    on_time = sum(row['on_time'] for row in measured)
    within_15 = sum(row['within_15_minutes'] for row in measured)
    return {'trains': len(ran), 'arrivals': count, 'missing_arrivals': len(ran) - count,
            'cancelled': len(rows) - len(ran), 'on_time': on_time, 'within_15': within_15,
            'on_time_pct': 100 * on_time / count if count else None,
            'within_15_pct': 100 * within_15 / count if count else None}


def compute(trains, stations, day):
    """Aggregate a Finnish departure-date cohort, keeping observation gaps explicit.

    Overnight trains stay in their API departureDate cohort. The last observed
    ARRIVAL is selected in timetable order, never by maximum delay or timestamp.
    Freight and other non-passenger categories are excluded throughout.
    """
    date.fromisoformat(day)
    names = station_names(stations)
    rows = []
    routes = defaultdict(list)
    departures = defaultdict(list)
    for train in trains:
        category = train.get('trainCategory')
        if category not in CATEGORIES or train.get('departureDate') != day:
            continue
        timetable = train.get('timeTableRows', [])
        cancelled = bool(train.get('cancelled', False))
        arrivals = [row for row in timetable if row.get('type') == 'ARRIVAL' and row.get('actualTime')]
        arrival = arrivals[-1] if arrivals and not cancelled else {}
        delay = _delay(arrival)
        origin = timetable[0]['stationShortCode'] if timetable else ''
        destination = timetable[-1]['stationShortCode'] if timetable else ''
        row = {'date': day, 'train': f"{train['trainType']}{train['trainNumber']}",
               'category': category, 'origin': names.get(origin, origin),
               'destination': names.get(destination, destination), 'cancelled': cancelled,
               'arrival_station': names.get(arrival.get('stationShortCode'), arrival.get('stationShortCode', '')),
               'arrival_delay_minutes': delay,
               'on_time': delay < 5 if delay is not None else None,
               'within_15_minutes': delay <= 15 if delay is not None else None}
        rows.append(row)
        if not cancelled:
            if delay is not None:
                routes[(origin, destination)].append(row)
            for departure in timetable:
                value = _delay(departure)
                if (departure.get('type') == 'DEPARTURE' and departure.get('actualTime')
                        and not departure.get('cancelled') and value is not None):
                    departures[departure['stationShortCode']].append(value)
    totals = {category: _totals([row for row in rows if row['category'] == category])
              for category in CATEGORIES}
    route_rows = [{'origin': names.get(first, first), 'destination': names.get(last, last),
                   **_totals(items)} for (first, last), items in routes.items() if len(items) >= 5]
    station_rows = [{'station': names.get(code, code), 'departures': len(values),
                     'average_delay_minutes': sum(values) / len(values)}
                    for code, values in departures.items() if len(values) >= 20]
    worst = sorted((row for row in rows if row['category'] == 'Long-distance'
                    and row['arrival_delay_minutes'] is not None and row['arrival_delay_minutes'] > 0),
                   key=lambda row: (-row['arrival_delay_minutes'], row['train']))[:10]
    return {'date': day, 'totals': totals, 'trains': rows, 'worst_trains': worst,
            'routes': sorted(route_rows, key=lambda row: (row['on_time_pct'], row['origin'], row['destination']))[:8],
            'stations': sorted(station_rows, key=lambda row: (-row['average_delay_minutes'], row['station']))[:8]}


def update_history(history, result):
    """At most 60 calendar days, with missing days left missing."""
    updated = {**history, result['date']: result['totals']}
    latest = date.fromisoformat(max(updated))
    cutoff = latest - timedelta(days=59)
    return {day: updated[day] for day in sorted(updated)
            if cutoff <= date.fromisoformat(day) <= latest}


def _read(path, default):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return default


def refresh(state_dir, now=None, reader=None):
    """Refresh under the publisher lock; keep the last successful data on failure.

    Like frontpage-data.json, persistent data belongs to the configured state,
    never the source tree. Rendering also exports the history to output/data/.
    """
    from .site import atomic_write
    directory = Path(state_dir) / 'junavahti'
    previous = _read(directory / 'day.json', None)
    try:
        now = now or datetime.now(timezone.utc)
        day = yesterday(now)
        if previous and previous['date'] == day and previous.get('fetched_at'):
            age = (now - datetime.fromisoformat(previous['fetched_at'])).total_seconds()
            if 0 <= age < 3600:
                return previous
        reader = reader or fetch_json
        trains = reader(f'{API}/trains/{day}')
        stations = reader(f'{API}/metadata/stations')
        if not trains or not stations:
            raise ValueError('Empty Digitraffic daily data or station metadata')
        result = compute(trains, stations, day)
        if not any(row['arrivals'] for row in result['totals'].values()):
            raise ValueError('No observed passenger arrivals for the requested day')
        result['fetched_at'] = now.isoformat()
        history = update_history(_read(directory / 'history.json', {}), result)
        atomic_write(directory / 'history.json', json.dumps(history, ensure_ascii=False) + '\n')
        atomic_write(directory / 'day.json', json.dumps(result, ensure_ascii=False) + '\n')
        return result
    except Exception as error:
        LOG.warning('Junavahti refresh failed (%s); retaining last good data', type(error).__name__)
        return previous


def csv_data(result):
    output = io.StringIO(newline='')
    writer = csv.DictWriter(output, fieldnames=CSV_FIELDS)
    writer.writeheader()
    writer.writerows(result['trains'])
    return output.getvalue()


def _number(value):
    return '–' if value is None else f'{value:.1f}'.replace('.', ',')


def _percent(value):
    return '–' if value is None else _number(value) + ' %'


def summary(result):
    long = result['totals']['Long-distance']
    commuter = result['totals']['Commuter']
    first = (f"Kaukojunista {_percent(long['on_time_pct'])} saapui määränpäähän ajallaan (alle 5 min myöhässä)."
             if long['arrivals'] else 'Kaukojunien toteutuneita saapumisia ei ollut aineistossa.')
    second = (f"Lähiliikenteessä osuus oli {_percent(commuter['on_time_pct'])}."
              if commuter['arrivals'] else 'Lähijunien toteutuneita saapumisia ei ollut aineistossa.')
    return f"{first} {second} Junia peruttiin {long['cancelled'] + commuter['cancelled']}."


def _table(caption, headings, rows):
    e = html.escape
    body = ''.join('<tr>' + ''.join(f'<td>{e(str(cell))}</td>' for cell in row) + '</tr>' for row in rows)
    if not body:
        body = f'<tr><td colspan="{len(headings)}">Ei vertailuun riittäviä havaintoja.</td></tr>'
    return ('<div class="guide-summary-table" role="region" tabindex="0" aria-label="' + e(caption) + '"><table>'
            f'<caption>{e(caption)}</caption><thead><tr>' +
            ''.join(f'<th scope="col">{e(heading)}</th>' for heading in headings) +
            '</tr></thead><tbody>' + body + '</tbody></table></div>')


def render(result, history, page, public=True, snapshot=None):
    e = html.escape
    day = date.fromisoformat(result['date'])
    display = f'{day.day}.{day.month}.{day.year}'
    intro = summary(result)
    boxes = ''
    for category, label in CATEGORIES.items():
        totals = result['totals'][category]
        facts = [('Ajallaan', _percent(totals['on_time_pct'])),
                 ('Enintään 15 min myöhässä', _percent(totals['within_15_pct'])),
                 ('Ajetut junat', totals['trains']), ('Perutut junat', totals['cancelled']),
                 ('Saapumishavainnot', totals['arrivals']), ('Ilman saapumishavaintoa', totals['missing_arrivals'])]
        boxes += (f'<section class="article-key-facts"><h2 class="article-key-facts__title">{e(label)}</h2>'
                  '<dl class="article-key-facts__grid">' + ''.join(
                      f'<div class="article-key-facts__row"><dt class="article-key-facts__label">{e(key)}</dt>'
                      f'<dd class="article-key-facts__value">{e(str(value))}</dd></div>' for key, value in facts) + '</dl></section>')
    worst = _table('Kaukojunien suurimmat saapumisviiveet', ('Juna', 'Reitti', 'Viive (min)'),
                   [(row['train'], row['origin'] + ' → ' + row['destination'], _number(row['arrival_delay_minutes']))
                    for row in result['worst_trains']])
    routes = _table('Reittien heikoin täsmällisyys (vähintään 5 saapumishavaintoa)',
                    ('Reitti', 'Junia', 'Ajallaan', 'Enintään 15 min'),
                    [(row['origin'] + ' → ' + row['destination'], row['arrivals'],
                      _percent(row['on_time_pct']), _percent(row['within_15_pct'])) for row in result['routes']])
    stations = _table('Asemien suurimmat keskimääräiset lähtöviiveet (vähintään 20 lähtöä)',
                      ('Asema', 'Lähtöjä', 'Keskiviive (min)'),
                      [(row['station'], row['departures'], _number(row['average_delay_minutes'])) for row in result['stations']])
    history_rows = []
    for offset in range(14):
        history_day = day - timedelta(days=offset)
        totals = history.get(history_day.isoformat(), {})
        long, commuter = totals.get('Long-distance', {}), totals.get('Commuter', {})
        history_rows.append((f'{history_day.day}.{history_day.month}.{history_day.year}',
                             _percent(long.get('on_time_pct')), _percent(commuter.get('on_time_pct')),
                             long.get('cancelled', 0) + commuter.get('cancelled', 0) if totals else '–'))
    trend = _table('Viimeiset 14 päivää', ('Päivä', 'Kaukojunat ajallaan', 'Lähijunat ajallaan', 'Peruttuja'), history_rows)
    body = (f'<article class="story single-article"><header><p>Junaliikenne</p><h1>{TITLE}</h1>'
            f'<p class="guide-updated">Aineistopäivä: <time datetime="{day.isoformat()}">{display}</time></p>'
            f'<p class="lead">{e(intro)}</p></header><div class="article-reading-grid">'
            '<div class="article-reading-main"><div class="content article-body">' + boxes +
            '<p><a href="/junavahti/junavahti.csv" download>Lataa data (CSV)</a></p>'
            '<section><h2>Eniten myöhästyneet kaukojunat</h2>' + worst + '</section>'
            '<section><h2>Reittivertailu</h2>' + routes + '</section>'
            '<section><h2>Asemien lähtöviiveet</h2>' + stations + '</section>'
            '<section><h2>Täsmällisyys viime päivinä</h2>' + trend + '</section>'
            '<section><h2>Näin luvut lasketaan</h2>'
            '<p>ajallaan = alle 5 min myöhässä määränpäässä. Sama raja koskee kauko- ja lähijunia. '
            'Toinen osuus sisältää enintään 15 minuuttia myöhässä saapuneet, myös tasan 15 minuuttia. '
            'Etuajassa saapuneet ovat ajallaan.</p>'
            '<p>Päivä on junan lähtöpäivä Suomen ajassa (Europe/Helsinki), Digitrafficin departureDate-kentän mukaan. '
            'Yön yli kulkevan junan saapuminen kuuluu sen lähtöpäivään. Mukana ovat vain '
            'Long-distance- ja Commuter-luokat, eivät tavarajunat.</p>'
            '<p>Saapumisviive on aikataulun viimeisen toteutuneen ARRIVAL-rivin differenceInMinutes. '
            'Jos pääteaseman havainto puuttuu, viimeinen toteutunut saapuminen voi olla väliasemalta. '
            'Junat ilman saapumisviivettä näkyvät erikseen ja jäävät prosenttien ulkopuolelle. '
            'Kokonaan perutut junat (cancelled) lasketaan erikseen; osittaiset peruutukset eivät ole tässä peruttuja junia.</p>'
            '<p>Reitti määräytyy aikataulun ensimmäisen ja viimeisen aseman mukaan, ja suunnat lasketaan erikseen. '
            'Reittivertailu yhdistää kauko- ja lähijunat. Asemavertailu käyttää näiden junien toteutuneita '
            'DEPARTURE-rivejä ja viiveiden aritmeettista keskiarvoa; negatiivinen viive tarkoittaa etuajassa lähtöä. '
            'Reiteiltä vaaditaan vähintään 5 saapumishavaintoa ja asemilta 20 lähtöhavaintoa. '
            'Prosentit on pyöristetty yhteen desimaaliin. Historiataulukon viiva tarkoittaa puuttuvaa päivää.</p></section>'
            '<p>Lähde: <a href="https://www.digitraffic.fi/rautatieliikenne/">Fintraffic / digitraffic.fi</a>, '
            f'lisenssi <a href="{LICENSE}">CC BY 4.0</a>.</p>'
            '<p><a href="/oppaat/">Kaikki oppaat</a></p></div></div></div></article>')
    description = f'Junien täsmällisyys {display}: {intro}'
    schema = {'@context': 'https://schema.org', '@type': 'Dataset', 'name': 'Junavahti: junien täsmällisyys',
              'description': description, 'url': ORIGIN + PATH, 'license': LICENSE,
              'creator': {'@type': 'Organization', 'name': 'Fintraffic'}, 'dateModified': day.isoformat(),
              'temporalCoverage': day.isoformat(), 'inLanguage': 'fi',
              'distribution': {'@type': 'DataDownload', 'encodingFormat': 'text/csv',
                               'contentUrl': ORIGIN + PATH + 'junavahti.csv'}}
    meta = (f'<meta name="description" content="{e(description)}">'
            f'<meta property="og:title" content="{e(TITLE)}">'
            f'<meta property="og:description" content="{e(description)}">'
            f'<meta property="og:url" content="{ORIGIN + PATH}">'
            '<meta property="og:type" content="website"><meta property="og:locale" content="fi_FI">'
            '<meta property="og:site_name" content="Uutistenlukija">'
            '<script type="application/ld+json">' + json.dumps(schema, ensure_ascii=False).replace('<', '\\u003c') + '</script>')
    return page(TITLE, body, PATH if public else None, head_meta=meta,
                snapshot=snapshot, active_section='/oppaat/', article_page=True)


def build(output_dir, state_dir, page, public=True, snapshot=None):
    """Purely local build, consuming the daily snapshot just like the site shell."""
    from .site import atomic_write
    if state_dir is None:
        return False
    directory = Path(state_dir) / 'junavahti'
    result = _read(directory / 'day.json', None)
    if not result:
        return False
    try:
        history = _read(directory / 'history.json', {})
        rendered = render(result, history, page, public, snapshot)
        csv_text = csv_data(result)
        output = Path(output_dir)
        atomic_write(output / 'junavahti/index.html', rendered)
        atomic_write(output / 'junavahti/junavahti.csv', csv_text)
        atomic_write(output / 'data/junavahti-history.json', json.dumps(history, ensure_ascii=False) + '\n')
        return True
    except Exception as error:
        LOG.warning('Junavahti build failed (%s); retaining last good page', type(error).__name__)
        return False
