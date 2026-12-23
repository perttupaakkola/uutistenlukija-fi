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

from .local_links import bookmark

API = 'https://rata.digitraffic.fi/api/v1'
PATH = '/junavahti/'
ORIGIN = 'https://uutistenlukija.fi'
LICENSE = 'https://creativecommons.org/licenses/by/4.0/'
SOURCE = 'https://www.digitraffic.fi/rautatieliikenne/'
MIN_ROUTE_ARRIVALS = 5
HELSINKI = ZoneInfo('Europe/Helsinki')
CATEGORIES = {'Long-distance': 'Kaukoliikenne', 'Commuter': 'Lähiliikenne'}
TITLE = 'Junavahti: junien täsmällisyys'
METHOD = 'scheduled-terminal-v2'
STATION_METHOD = 'passenger-stops-v1'
LEGACY_METHOD = 'last-observed-v1'
MAX_DAILY_ATTEMPTS = 24
RECHECK = timedelta(hours=1)
STALE_RUNNING = timedelta(hours=6)
CSV_FIELDS = ('date', 'train', 'category', 'origin', 'destination', 'cancelled',
              'arrival_station', 'arrival_delay_minutes', 'on_time', 'within_15_minutes',
              'origin_code', 'destination_code', 'arrival_station_code', 'partly_cancelled')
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
            'partly_cancelled': sum(row['partly_cancelled'] for row in ran),
            'cancelled': len(rows) - len(ran), 'on_time': on_time, 'within_15': within_15,
            'on_time_pct': 100 * on_time / count if count else None,
            'within_15_pct': 100 * within_15 / count if count else None}


def compute(trains, stations, day):
    """Aggregate a Finnish departure-date cohort, keeping observation gaps explicit.

    Overnight trains stay in their API departureDate cohort. The final scheduled
    stop owns the observation, even if its station also occurred earlier.
    """
    date.fromisoformat(day)
    names = station_names(stations)
    passenger_stations = {row['stationShortCode'] for row in stations
                          if row.get('passengerTraffic') is True and row.get('type') in {'STATION', 'STOPPING_POINT'}}
    rows = []
    routes = defaultdict(list)
    departures = defaultdict(list)
    for train in trains:
        category = train.get('trainCategory')
        if category not in CATEGORIES or train.get('departureDate') != day:
            continue
        timetable = train.get('timeTableRows', [])
        cancelled = bool(train.get('cancelled', False))
        terminal = timetable[-1] if timetable else {}
        observed = (not cancelled and terminal.get('type') == 'ARRIVAL'
                    and not terminal.get('cancelled') and terminal.get('actualTime'))
        delay = _delay(terminal) if observed else None
        origin = timetable[0]['stationShortCode'] if timetable else ''
        destination = terminal.get('stationShortCode', '')
        row = {'date': day, 'train': f"{train['trainType']}{train['trainNumber']}",
               'category': category, 'origin': names.get(origin, origin),
               'destination': names.get(destination, destination), 'cancelled': cancelled,
               'origin_code': origin, 'destination_code': destination,
               'partly_cancelled': not cancelled and any(stop.get('cancelled') for stop in timetable),
               'arrival_station': names.get(destination, destination) if observed else '',
               'arrival_station_code': destination if observed else '',
               'arrival_delay_minutes': delay,
               'on_time': delay < 5 if delay is not None else None,
               'within_15_minutes': delay <= 15 if delay is not None else None}
        rows.append(row)
        routes[(origin, destination)].append(row)
        if not cancelled:
            for departure in timetable:
                value = _delay(departure)
                if (departure.get('type') == 'DEPARTURE' and departure.get('actualTime')
                        and not departure.get('cancelled') and value is not None
                        and departure.get('stationShortCode') in passenger_stations
                        and departure.get('trainStopping') is True and departure.get('commercialStop') is True):
                    departures[departure['stationShortCode']].append(value)
    totals = {category: _totals([row for row in rows if row['category'] == category])
              for category in CATEGORIES}
    route_totals = [{'origin': names.get(first, first), 'destination': names.get(last, last),
                     'origin_code': first, 'destination_code': last, **_totals(items)}
                    for (first, last), items in sorted(routes.items())]
    route_rows = [route for route in route_totals if route['arrivals'] >= MIN_ROUTE_ARRIVALS]
    station_rows = [{'station': names.get(code, code), 'departures': len(values),
                     'average_delay_minutes': math.fsum(values) / len(values)}
                    for code, values in sorted(departures.items()) if len(values) >= 20]
    worst = sorted((row for row in rows if row['category'] == 'Long-distance'
                    and row['arrival_delay_minutes'] is not None and row['arrival_delay_minutes'] > 0),
                   key=lambda row: (-row['arrival_delay_minutes'], row['train']))[:10]
    return {'date': day, 'method': METHOD, 'station_method': STATION_METHOD, 'totals': totals, 'trains': rows, 'worst_trains': worst,
            'route_totals': route_totals,
            'routes': sorted(route_rows, key=lambda row: (row['on_time_pct'], row['origin'], row['destination']))[:8],
            'stations': sorted(station_rows, key=lambda row: (-row['average_delay_minutes'], row['station']))[:8]}


def update_history(history, result):
    """Keep 60 calendar days. Never silently mix old last-observation percentages in."""
    latest = date.fromisoformat(result['date'])
    cutoff = latest - timedelta(days=59)
    updated = {day: {'method': LEGACY_METHOD, **history[day]} for day in sorted(history)
               if cutoff <= date.fromisoformat(day) < latest}
    updated[result['date']] = {**result['totals'], 'method': result.get('method', LEGACY_METHOD),
                               'routes': result.get('route_totals', []), 'stations': result['stations']}
    return updated


def _read(path, default):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return default


def _still_running(rows, now):
    """Digitraffic can leave runningCurrently set for good on an ad-hoc train
    that never reports its terminal arrival (MV10411, 14 Dec 2026: the whole
    day was rejected for 15+ hours). Trust the flag only while the train's
    latest schedule, estimate or observation is recent; after that it is a
    genuinely missing terminal report, counted as a gap, not an observation."""
    times = [datetime.fromisoformat(row[field]) for row in rows
             for field in ('scheduledTime', 'liveEstimateTime', 'actualTime') if row.get(field)]
    return not times or max(times) + STALE_RUNNING > now


def _validate_day(trains, day, now):
    """Wait for overnight services, but allow a genuinely missing terminal report."""
    seen = set()
    for train in trains:
        if train.get('trainCategory') not in CATEGORIES:
            continue
        key = (train['trainType'], train['trainNumber'])
        if train.get('departureDate') != day or key in seen:
            raise ValueError('Wrong departure date or duplicate passenger train')
        seen.add(key)
        if train.get('cancelled'):
            continue
        terminal = train['timeTableRows'][-1]
        if terminal.get('type') != 'ARRIVAL' or not terminal.get('stationShortCode'):
            raise ValueError('Incomplete passenger timetable')
        if terminal.get('cancelled'):
            continue
        if train.get('runningCurrently') and _still_running(train['timeTableRows'], now):
            raise ValueError('Train still running')
        if terminal.get('actualTime'):
            if datetime.fromisoformat(terminal['actualTime']).tzinfo is None:
                raise ValueError('Terminal observation lacks a time zone')
        else:
            # An estimate is useful only for deciding when to retry. It is
            # never an observation, even when differenceInMinutes is present.
            if not terminal.get('scheduledTime'):
                raise ValueError('Missing terminal schedule')
            for field in ('scheduledTime', 'liveEstimateTime'):
                if terminal.get(field) and datetime.fromisoformat(terminal[field]) + RECHECK > now:
                    raise ValueError('Terminal report not due yet')


def load(state_dir):
    """day.json is the commit point, also across an interrupted history write."""
    if state_dir is None:
        return None, {}
    directory = Path(state_dir) / 'junavahti'
    result = _read(directory / 'day.json', None)
    if not result:
        return None, {}
    return result, update_history(_read(directory / 'history.json', {}), result)


def current(state_dir, result):
    """Only the successful response to the latest attempt may trigger a release."""
    attempts = _read(Path(state_dir) / 'junavahti/attempts.json', {})
    return bool(result and result.get('method') == METHOD and result.get('fetched_at')
                and result.get('date') == yesterday() == attempts.get('date')
                and attempts.get('at') == result['fetched_at'])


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
        attempts = _read(directory / 'attempts.json', {})
        count = 0
        if attempts.get('date') == day:
            count = attempts['count']
            if count >= MAX_DAILY_ATTEMPTS or now - datetime.fromisoformat(attempts['at']) < RECHECK:
                return previous
        # A failed response must not replace the good day or reset the retry
        # budget. The timer, manual refresh and render share the same lock.
        atomic_write(directory / 'attempts.json', json.dumps(
            {'date': day, 'at': now.isoformat(), 'count': count + 1}) + '\n')
        reader = reader or fetch_json
        trains = reader(f'{API}/trains/{day}')
        _validate_day(trains, day, now)
        stations = reader(f'{API}/metadata/stations')
        if not trains or not stations:
            raise ValueError('Empty Digitraffic daily data or station metadata')
        result = compute(trains, stations, day)
        for totals in result['totals'].values():
            if not totals['arrivals'] and (totals['trains'] or not totals['cancelled']):
                raise ValueError('Missing passenger category or all observations absent')
        if previous and previous['date'] == day:
            old = {row['train'] for row in previous['trains']}
            if old.difference(row['train'] for row in result['trains']):
                raise ValueError('Incomplete repeat of passenger cohort')
        result['fetched_at'] = now.isoformat()
        history = update_history(_read(directory / 'history.json', {}), result)
        atomic_write(directory / 'history.json', json.dumps(history, ensure_ascii=False) + '\n')
        atomic_write(directory / 'day.json', json.dumps(result, ensure_ascii=False) + '\n')
        return result
    except Exception as error:
        # Keep the reason, not just the class: overnight trains make 'not due
        # yet' a normal morning state, and only the text tells it from a fault.
        reason = f'{type(error).__name__}: {error}'[:200]
        LOG.warning('Junavahti refresh failed (%s); retaining last good data', reason)
        try:
            attempts = _read(directory / 'attempts.json', {})
            if attempts.get('date') == day:
                atomic_write(directory / 'attempts.json', json.dumps({**attempts, 'error': reason}) + '\n')
        except Exception:
            pass
        return previous


def csv_data(result):
    output = io.StringIO(newline='')
    writer = csv.DictWriter(output, fieldnames=CSV_FIELDS)
    writer.writeheader()
    writer.writerows(sorted(result['trains'], key=lambda row: (row['category'], row['train'])))
    return output.getvalue()


def exports(result, history):
    """Deterministic public inputs for the reader tables and release identity."""
    return {'junavahti/junavahti.csv': csv_data(result),
            'data/junavahti-history.json': json.dumps(history, ensure_ascii=False, sort_keys=True) + '\n'}


def display_date(day):
    value = date.fromisoformat(day)
    return f'{value.day}.{value.month}.{value.year}'


def title(day):
    return f'{TITLE} {display_date(day)}'


def _number(value):
    return '–' if value is None else f'{value:.1f}'.replace('.', ',')


def _percent(value):
    return '–' if value is None else _number(value) + ' %'


def summary(result):
    long = result['totals']['Long-distance']
    commuter = result['totals']['Commuter']
    if result.get('method') != METHOD:
        return (f"{display_date(result['date'])} viimeisen havaitun saapumisen mukaan ajallaan oli "
                f"kaukojunista {_percent(long['on_time_pct'])} ja lähijunista {_percent(commuter['on_time_pct'])}. "
                "Havainto voi olla väliasemalta.")
    first = (f"kaukojunista {_percent(long['on_time_pct'])} saapui määränpäähän ajallaan (alle 5 min myöhässä)."
             if long['arrivals'] else 'kaukojunien toteutuneita saapumisia ei ollut aineistossa.')
    second = (f"Lähijunista ajallaan saapui {_percent(commuter['on_time_pct'])}."
              if commuter['arrivals'] else 'Lähijunien toteutuneita saapumisia ei ollut aineistossa.')
    return (f"{display_date(result['date'])} {first} {second} "
            f"Junia peruttiin {long['cancelled'] + commuter['cancelled']}.")


def _table(caption, headings, rows):
    e = html.escape
    body = ''.join('<tr>' + ''.join(f'<td>{e(str(cell))}</td>' for cell in row) + '</tr>' for row in rows)
    if not body:
        body = f'<tr><td colspan="{len(headings)}">Ei vertailuun riittäviä havaintoja.</td></tr>'
    return ('<div class="guide-summary-table" role="region" tabindex="0" aria-label="' + e(caption) + '"><table>'
            f'<caption>{e(caption)}</caption><thead><tr>' +
            ''.join(f'<th scope="col">{e(heading)}</th>' for heading in headings) +
            '</tr></thead><tbody>' + body + '</tbody></table></div>')


def _kerava(result):
    """Keep the direction and destination stable even outside the daily ranking."""
    routes = result.get('route_totals', ()) if result.get('method') == METHOD else ()
    route = next((row for row in routes
                  if (row['origin_code'], row['destination_code']) == ('HKI', 'KE')), None)
    if route is None:
        text = 'Tälle suunnalle ei ole vertailukelpoisia pääteasematietoja.'
    else:
        count = route['arrivals']
        text = (f'Keravalla mitattiin {count} junan saapuminen. ' if count else
                'Keravalta ei saatu saapumishavaintoja. ')
        if count >= MIN_ROUTE_ARRIVALS:
            text += (f'Niistä {route["on_time"]} ({_percent(route["on_time_pct"])}) saapui ajallaan '
                     'eli alle 5 minuuttia myöhässä. ')
        else:
            text += f'Osuuden laskemiseen tarvitaan vähintään {MIN_ROUTE_ARRIVALS} havaintoa. '
        text += (f'Puuttuvia saapumishavaintoja oli {route["missing_arrivals"]} ja '
                 f'kokonaan peruttuja junia {route["cancelled"]}.')
        if route['partly_cancelled']:
            text += (f' Osittain peruttuja vuoroja oli {route["partly_cancelled"]}. '
                     'Ne sisältyvät edellä oleviin lukuihin.')
    day = result['date']
    return ('<section id="reitti-hki-ke"><h2>Helsinki → Kerava</h2>'
            f'<p>Lähtöpäivä <time datetime="{day}">{display_date(day)}</time>. '
            f'Mukana ovat junat, joiden aikataulun mukainen lähtöasema oli Helsinki ja pääteasema Kerava. '
            f'{html.escape(text)}</p>'
            f'<p>Lähteenä on <a href="{SOURCE}">Fintrafficin Digitraffic-aineisto</a>.</p>' +
            bookmark(ORIGIN + PATH + '#reitti-hki-ke', 'Suora linkki reitille Helsinki → Kerava') +
            '</section>')


def render(result, history, page, public=True, snapshot=None):
    e = html.escape
    day = date.fromisoformat(result['date'])
    display = display_date(result['date'])
    heading = title(result['date'])
    method = result.get('method', LEGACY_METHOD)
    intro = summary(result)
    boxes = ''
    for category, label in CATEGORIES.items():
        totals = result['totals'][category]
        facts = [('Ajallaan', _percent(totals['on_time_pct'])),
                 ('Enintään 15 min myöhässä', _percent(totals['within_15_pct'])),
                 ('Ajetut junat', totals['trains']), ('Perutut junat', totals['cancelled']),
                 ('Saapumishavainnot', totals['arrivals']), ('Ilman saapumishavaintoa', totals['missing_arrivals'])]
        if totals.get('partly_cancelled'):
            facts.append(('Ajetuista osittain peruttuja', totals['partly_cancelled']))
        boxes += (f'<section class="article-key-facts"><h2 class="article-key-facts__title">{e(label)}</h2>'
                  '<dl class="article-key-facts__grid">' + ''.join(
                      f'<div class="article-key-facts__row"><dt class="article-key-facts__label">{e(key)}</dt>'
                      f'<dd class="article-key-facts__value">{e(str(value))}</dd></div>' for key, value in facts) + '</dl></section>')
    worst = _table('Kaukojunien suurimmat saapumisviiveet', ('Juna', 'Reitti', 'Viive (min)'),
                   [(row['train'], row['origin'] + ' → ' + row['destination'], _number(row['arrival_delay_minutes']))
                    for row in result['worst_trains']])
    routes = _table(f'Reittien heikoin täsmällisyys (vähintään {MIN_ROUTE_ARRIVALS} saapumishavaintoa)',
                    ('Reitti', 'Ajallaan / havainnot', 'Ajallaan', 'Enintään 15 min'),
                    [(row['origin'] + ' → ' + row['destination'], f"{row['on_time']} / {row['arrivals']}",
                      _percent(row['on_time_pct']), _percent(row['within_15_pct'])) for row in result['routes']])
    stations = _table('Asemien suurimmat keskimääräiset lähtöviiveet (vähintään 20 lähtöä)',
                      ('Asema', 'Lähtöjä', 'Keskiviive (min)'),
                      [(row['station'], row['departures'], _number(row['average_delay_minutes'])) for row in result['stations'] if result.get('station_method') == STATION_METHOD])
    history_rows = []
    for offset in range(14):
        history_day = day - timedelta(days=offset)
        totals = history.get(history_day.isoformat(), {})
        if totals.get('method', LEGACY_METHOD) != method:
            totals = {}
        long, commuter = totals.get('Long-distance', {}), totals.get('Commuter', {})
        history_rows.append((f'{history_day.day}.{history_day.month}.{history_day.year}',
                             _percent(long.get('on_time_pct')), _percent(commuter.get('on_time_pct')),
                             long.get('cancelled', 0) + commuter.get('cancelled', 0) if totals else '–'))
    trend = _table('Viimeiset 14 päivää', ('Päivä', 'Kaukojunat ajallaan', 'Lähijunat ajallaan', 'Peruttuja'), history_rows)
    if method == METHOD:
        rule = ('<p>ajallaan = alle 5 min myöhässä määränpäässä. '
                'Viive on aikataulun pääteaseman viimeisen ARRIVAL-rivin differenceInMinutes. '
                'Rivillä pitää olla toteutunut saapumisaika (actualTime). Aikaisempi käynti samalla asemalla, '
                'väliaseman havainto tai arvio ei korvaa puuttuvaa pääteaseman havaintoa. ')
        if any(item.get('method') == LEGACY_METHOD for item in history.values()):
            start = min(key for key, item in history.items() if item.get('method') == METHOD)
            trend += (f'<p>Pääteaseman havaintoihin perustuva sarja alkaa {display_date(start)}. '
                      'Aiemmat luvut perustuivat viimeiseen havaittuun saapumiseen, joten ne on jätetty vertailusta pois.</p>')
    else:
        rule = (f'<p>Aineistopäivän {display} luvut perustuvat aikataulun viimeiseen havaittuun saapumiseen, '
                'joka voi olla väliasemalta. Ajallaan tarkoittaa alle viiden minuutin viivettä. ')
    body = (f'<article class="story single-article junavahti-page"><header><p>Junaliikenne</p><h1>{heading}</h1>'
            f'<p class="guide-updated">Aineistopäivä: <time datetime="{day.isoformat()}">{display}</time></p>'
            f'<p class="lead">{e(intro)}</p></header><div class="article-reading-grid">'
            '<div class="article-reading-main"><div class="content article-body">' + boxes +
            '<p><a href="#reitti-hki-ke">Helsinki → Kerava</a> · '
            '<a href="/junavahti/junavahti.csv" download>Lataa data (CSV)</a></p>'
            '<section><h2>Eniten myöhästyneet kaukojunat</h2>' + worst + '</section>' +
            _kerava(result) +
            '<section><h2>Reittivertailu</h2>' + routes + '</section>'
            '<section><h2>Asemien lähtöviiveet</h2>' + (stations if result.get('station_method') == STATION_METHOD else '<p>Asemakohtaisia pysähdystietoja ei ole vielä saatavilla.</p>') + '</section>'
            '<section><h2>Täsmällisyys viime päivinä</h2>' + trend + '</section>'
            '<section><h2>Näin luvut lasketaan</h2>' + rule +
            'Sama raja koskee kauko- ja lähijunia. '
            'Toinen osuus sisältää enintään 15 minuuttia myöhässä saapuneet, myös tasan 15 minuuttia. '
            'Etuajassa saapuneet ovat ajallaan.</p>'
            '<p>Päivä on junan lähtöpäivä Suomen ajassa (Europe/Helsinki), Digitrafficin departureDate-kentän mukaan. '
            'Yön yli kulkevan junan saapuminen kuuluu sen lähtöpäivään. Mukana ovat vain '
            'Long-distance- ja Commuter-luokat, eivät tavarajunat.</p>'
            '<p>Jos saapumisaika tai viivetieto puuttuu, juna näkyy erikseen ja jää prosenttien ulkopuolelle. '
            'Kokonaan perutut junat (cancelled) lasketaan erikseen. Osittain perutut junat luetaan ajettuihin. '
            'Perutulta pääteasemalta ei lasketa saapumista.</p>'
            '<p>Reitti määräytyy aikataulun ensimmäisen ja viimeisen aseman mukaan, ja suunnat lasketaan erikseen. '
            'Reittivertailu yhdistää kauko- ja lähijunat. Asemavertailu käyttää näiden junien toteutuneita '
            'DEPARTURE-rivejä matkustaja-asemien kaupallisilta pysähdyksiltä ja viiveiden aritmeettista keskiarvoa; negatiivinen viive tarkoittaa etuajassa lähtöä. '
            f'Reiteiltä vaaditaan vähintään {MIN_ROUTE_ARRIVALS} saapumishavaintoa ja asemilta 20 lähtöhavaintoa. '
            'Prosentit on pyöristetty yhteen desimaaliin. Viiva tarkoittaa, ettei vertailukelpoista lukua ole.</p></section>'
            f'<p>Lähde: <a href="{SOURCE}">Fintraffic / digitraffic.fi</a>, '
            f'lisenssi <a href="{LICENSE}">CC BY 4.0</a>.</p>'
            '<p><a href="/oppaat/">Kaikki oppaat</a></p></div></div></div></article>')
    description = intro
    schema = {'@context': 'https://schema.org', '@type': 'Dataset', 'name': heading,
              'description': description, 'url': ORIGIN + PATH, 'license': LICENSE,
              'creator': {'@type': 'Organization', 'name': 'Fintraffic'}, 'dateModified': day.isoformat(),
              'temporalCoverage': day.isoformat(), 'inLanguage': 'fi',
              'distribution': {'@type': 'DataDownload', 'encodingFormat': 'text/csv',
                               'contentUrl': ORIGIN + PATH + 'junavahti.csv'}}
    meta = (f'<meta name="description" content="{e(description)}">'
            f'<meta property="og:title" content="{e(heading)}">'
            f'<meta property="og:description" content="{e(description)}">'
            f'<meta property="og:url" content="{ORIGIN + PATH}">'
            '<meta property="og:type" content="website"><meta property="og:locale" content="fi_FI">'
            '<meta property="og:site_name" content="Uutistenlukija">'
            '<script type="application/ld+json">' + json.dumps(schema, ensure_ascii=False).replace('<', '\\u003c') + '</script>')
    return page(heading, body, PATH if public else None, head_meta=meta,
                snapshot=snapshot, active_section='/oppaat/', article_page=True)


def build(output_dir, state_dir, page, public=True, snapshot=None):
    """Render one dated snapshot. A partial write must never become a release."""
    from .site import atomic_write
    result, history = load(state_dir)
    if not result:
        return False
    files = exports(result, history)
    files['junavahti/index.html'] = render(result, history, page, public, snapshot)
    for path, contents in files.items():
        atomic_write(Path(output_dir) / path, contents)
    return result['date']
