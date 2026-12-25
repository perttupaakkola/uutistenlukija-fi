"""Small, cached public snapshots. No page-load API calls, keys or new scheduler."""
import html
import json
import math
import re
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

HEADER_FILE = 'header-data.json'
HELSINKI_URL = 'https://api.met.no/weatherapi/locationforecast/2.0/compact?lat=60.1699&lon=24.9384'
# Representative regional capitals for Statistics Finland's 19 region codes
# (matching kunnallisvero.REGIONS). Code 1 reuses the Helsinki forecast directly.
REGION_CITIES = {
    1: ('Helsinki', 60.1699, 24.9384),
    2: ('Turku', 60.4518, 22.2666),
    4: ('Pori', 61.4851, 21.7974),
    5: ('Hämeenlinna', 60.9929, 24.4643),
    6: ('Tampere', 61.4978, 23.7610),
    7: ('Lahti', 60.9827, 25.6612),
    8: ('Kouvola', 60.8679, 26.7042),
    9: ('Lappeenranta', 61.0587, 28.1887),
    10: ('Mikkeli', 61.6886, 27.2723),
    11: ('Kuopio', 62.8924, 27.6770),
    12: ('Joensuu', 62.6010, 29.7636),
    13: ('Jyväskylä', 62.2426, 25.7473),
    14: ('Seinäjoki', 62.7903, 22.8403),
    15: ('Vaasa', 63.0951, 21.6165),
    16: ('Kokkola', 63.8385, 23.1307),
    17: ('Oulu', 65.0121, 25.4651),
    18: ('Kajaani', 64.2222, 27.7278),
    19: ('Rovaniemi', 66.5039, 25.7294),
    21: ('Maarianhamina', 60.0973, 19.9348),
}
ECB_URL = 'https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml'
ECB_SOURCE = 'https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html'
STATFI_URL = 'https://pxdata.stat.fi/PxWeb/api/v1/en/StatFin/khi/122p.px'
STATFI_SOURCE = 'https://stat.fi/fi/tilasto/khi'
STATFI_QUERY = {'query': [
    {'code': 'timeperiod_m', 'selection': {'filter': 'top', 'values': ['1']}},
    {'code': 'contentscode', 'selection': {'filter': 'item', 'values': ['Vuosimuutos']}},
], 'response': {'format': 'json-stat2'}}
UA = 'Uutistenlukija/1.0 (https://uutistenlukija.fi/)'
FI = ZoneInfo('Europe/Helsinki')


def date(value):
    if not isinstance(value, str):
        raise ValueError('Timestamp required')
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if result.tzinfo is None:
        raise ValueError('Timezone required')
    return result


def number(value, low, high):
    value = float(value)
    if not math.isfinite(value) or not low <= value <= high:
        raise ValueError('Value outside source bounds')
    return value


def fi_decimal(value, digits):
    """Fixed-precision Finnish decimal without changing the sourced value."""
    return f"{float(value):.{digits}f}".replace('.', ',')


def fetch(url):
    request = urllib.request.Request(url, headers={'User-Agent': UA})
    with urllib.request.urlopen(request, timeout=8) as response:
        raw = response.read(250001)
    if len(raw) > 250000:
        raise ValueError('Oversized snapshot')
    return raw


def fetch_inflation(url):
    """One bounded monthly StatFin query under the existing publisher snapshot lock."""
    request = urllib.request.Request(url, data=json.dumps(STATFI_QUERY).encode(),
                                     headers={'User-Agent': UA, 'Content-Type': 'application/json'})
    with urllib.request.urlopen(request, timeout=8) as response:
        raw = response.read(250001)
    if len(raw) > 250000:
        raise ValueError('Oversized Finnish inflation snapshot')
    return raw


def parse_weather(raw):
    data = json.loads(raw)['properties']
    updated = date(data['meta']['updated_at']).isoformat()
    if data['meta']['units']['air_temperature'] != 'celsius':
        raise ValueError('Wrong temperature unit')
    hours = []
    for item in data['timeseries'][:60]:
        details = item['data']['instant']['details']
        hours.append({'time': date(item['time']).isoformat(),
                      'temperature': number(details['air_temperature'], -70, 60),
                      'wind': number(details['wind_speed'], 0, 150)})
        for period in ('next_1_hours', 'next_6_hours', 'next_12_hours'):
            symbol = item['data'].get(period, {}).get('summary', {}).get('symbol_code')
            if isinstance(symbol, str) and re.fullmatch(r'[a-z_]{1,60}', symbol):
                hours[-1]['symbol_code'] = symbol
                break
    if not hours:
        raise ValueError('Empty forecast')
    return {'updated_at': updated, 'hours': hours}


def parse_markets(raw):
    root = ET.fromstring(raw)
    daily = next((e for e in root.iter() if 'time' in e.attrib), None)
    if daily is None:
        raise ValueError('Missing exchange-rate date')
    day = datetime.strptime(daily.attrib['time'], '%Y-%m-%d').date().isoformat()
    rates = {e.attrib['currency']: number(e.attrib['rate'], .0001, 1000000)
             for e in daily if e.attrib.get('currency') in ('USD', 'SEK', 'GBP')}
    if len(rates) != 3:
        raise ValueError('Missing exchange rate')
    return {'date': day, 'rates': rates}


def parse_inflation(raw):
    """Accept only the exact official year-on-year CPI cell and its dated release."""
    item = json.loads(raw)
    if (item.get('class') != 'dataset' or item.get('id') != ['timeperiod_m', 'contentscode'] or
            item.get('size') != [1, 1] or item.get('source') != 'Statistics Finland, consumer price index'):
        raise ValueError('Unexpected StatFin table identity')
    month = next(iter(item['dimension']['timeperiod_m']['category']['index']))
    if (not re.fullmatch(r'20[0-9]{2}M(?:0[1-9]|1[0-2])', month) or
            item['dimension']['contentscode']['category']['index'] != {'Vuosimuutos': 0} or
            item['dimension']['contentscode']['category']['unit']['Vuosimuutos']['base'] not in ('per cent', 'change percentage') or
            len(item['value']) != 1):
        raise ValueError('Unexpected StatFin CPI dimension')
    return {'month': month, 'value': number(item['value'][0], -20, 50),
            'updated_at': date(item['updated']).isoformat()}


def region_weather_url(lat, lon):
    return f'https://api.met.no/weatherapi/locationforecast/2.0/compact?lat={lat:.4f}&lon={lon:.4f}'


def build_regional_weather(fetcher=fetch, *, helsinki=None, previous=None, now=None, ttl=3600):
    """Fetch bounded regional MET Norway forecasts, reusing Helsinki for region 1."""
    now = now or datetime.now(timezone.utc)
    previous = previous if isinstance(previous, dict) else {}
    reused = {}
    if isinstance(helsinki, dict) and helsinki.get('updated_at') and helsinki.get('hours'):
        entry = {'city': REGION_CITIES[1][0], 'updated_at': helsinki['updated_at'],
                 'hours': helsinki['hours']}
        if helsinki.get('fetched_at'):
            entry['fetched_at'] = helsinki['fetched_at']
        reused['1'] = entry

    pending = [(code, city, lat, lon) for code, (city, lat, lon) in REGION_CITIES.items()
               if str(code) not in reused]

    def update_region(spec):
        code, city, lat, lon = spec
        key = str(code)
        prev = previous.get(key)
        prev = prev if isinstance(prev, dict) else {}
        try:
            age = (now - date(prev['fetched_at'])).total_seconds()
            if 0 <= age < ttl and prev.get('updated_at') and prev.get('hours'):
                return key, {**prev, 'city': city}
        except (KeyError, TypeError, ValueError):
            pass
        try:
            raw = fetcher(region_weather_url(lat, lon))
            parsed = parse_weather(raw)
            return key, {'city': city, **parsed, 'fetched_at': now.isoformat()}
        except Exception:
            if prev.get('updated_at') and prev.get('hours'):
                return key, {**prev, 'city': city}
            return key, None

    fetched = {}
    if pending:
        with ThreadPoolExecutor(max_workers=6) as executor:
            for key, value in executor.map(update_region, pending):
                if value is not None:
                    fetched[key] = value
    result = {}
    for code in REGION_CITIES:
        key = str(code)
        if key in reused:
            result[key] = reused[key]
        elif key in fetched:
            result[key] = fetched[key]
    return result


FAILURES_FILE = 'frontpage-failures.json'


def record_failures(state_dir, failures, raw, now):
    """Private: which sources are failing, since when and why, and the last answer we could not read."""
    from .site import atomic_write
    path = Path(state_dir) / FAILURES_FILE
    try:
        old = json.loads(path.read_text())
        if not isinstance(old, dict):
            old = {}
    except (OSError, ValueError):
        old = {}
    value = {key: {'since': (old.get(key) or {}).get('since') or now.isoformat(), 'tried': now.isoformat(), 'error': error}
             for key, error in sorted(failures.items())}
    try:
        for key, data in raw.items():
            if isinstance(data, bytes) and 0 < len(data) <= 10_000_000:
                (Path(state_dir) / ('frontpage-failed-' + key + '.raw')).write_bytes(data)
        if value != old:
            atomic_write(path, json.dumps(value, ensure_ascii=False, indent=1) + '\n')
    except OSError:
        pass  # Diagnosis must never cost readers the data that did arrive.


def refresh(state_dir, now=None, reader=fetch, *, include_regions=None):
    """Called under the existing publisher lock. Failures retain bounded old data."""
    now = now or datetime.now(timezone.utc)
    path = Path(state_dir) / 'frontpage-data.json'
    try:
        cache = json.loads(path.read_text())
    except (OSError, ValueError):
        cache = {}
    if not isinstance(cache, dict):
        cache = {}
    targets = {'helsinki': (HELSINKI_URL, parse_weather, 3600)}
    targets['markets'] = (ECB_URL, parse_markets, 21600)
    targets['finnish_inflation'] = (STATFI_URL, parse_inflation, 86400)
    from . import current_alerts
    targets['warnings'] = (current_alerts.URL, lambda raw: current_alerts.parse(raw, now), 0)

    failures, raw_failed = {}, {}

    def update(key):
        url, parser, ttl = targets[key]
        previous = cache.get(key) or {}
        raw = None
        try:
            age = (now - date(previous['fetched_at'])).total_seconds()
            if 0 <= age < ttl:
                return key, previous
        except (KeyError, TypeError, ValueError):
            pass
        try:
            if reader is fetch and key == 'warnings':
                raw = current_alerts.fetch(url)
            else:
                raw = fetch_inflation(url) if key == 'finnish_inflation' and reader is fetch else reader(url)
            return key, {**parser(raw), 'fetched_at': now.isoformat()}
        except Exception as error:
            # No upstream exception text (or headers) goes into public output. The private record below
            # keeps the reason: on 25 Dec the warnings stood still for six hours and nothing said why.
            failures[key] = (type(error).__name__ + ': ' + str(error))[:200]
            raw_failed[key] = raw
            return key, previous

    with ThreadPoolExecutor(max_workers=6) as executor:
        result = dict(executor.map(update, targets))
    record_failures(state_dir, failures, raw_failed, now)
    if not result.get('warnings'):
        result.pop('warnings', None)
    if reader is fetch:
        from . import road_status
        result['traffic'] = road_status.refresh(state_dir, cache.get('traffic'), now)
    want_regions = (reader is fetch) if include_regions is None else bool(include_regions)
    if want_regions:
        regions = build_regional_weather(
            fetcher=reader,
            helsinki=result.get('helsinki'),
            previous=cache.get('regions'),
            now=now,
            ttl=3600,
        )
        if regions:
            result['regions'] = regions
    from .site import atomic_write
    atomic_write(path, json.dumps(result, ensure_ascii=False) + '\n')
    return result


def refresh_if_enabled(config):
    """Best-effort snapshot refresh for live frontpage_snapshots paths."""
    if not isinstance(config, dict):
        return None
    if config.get('frontpage_snapshots') is not True or config.get('backend') == 'fixture':
        return None
    state_dir = config.get('state_dir')
    if not state_dir:
        return None
    try:
        return refresh(state_dir)
    except Exception:
        return None


def load(state_dir):
    try:
        value = json.loads((Path(state_dir) / 'frontpage-data.json').read_text())
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def current_weather(item, now):
    try:
        age = (now - date(item['updated_at'])).total_seconds()
        if not 0 <= age <= 18 * 3600:
            return None
        hour = min(item['hours'], key=lambda h: abs((date(h['time']) - now).total_seconds()))
        if abs((date(hour['time']) - now).total_seconds()) > 5400:
            return None
        return hour
    except (KeyError, TypeError, ValueError):
        return None


def current_markets(item, now):
    try:
        age = (now.astimezone(FI).date() - datetime.strptime(item['date'], '%Y-%m-%d').date()).days
        return 0 <= age <= 7 and all(0 < float(item['rates'][s]) < 1000000 for s in ('USD','SEK','GBP'))
    except (KeyError, TypeError, ValueError):
        return False


def current_inflation(item, now):
    try:
        updated = date(item['updated_at'])
        month = item['month']
        if not isinstance(month, str) or not re.fullmatch(r'20[0-9]{2}M(?:0[1-9]|1[0-2])', month):
            return False
        now = now.astimezone(FI)
        year, number_month = int(month[:4]), int(month[-2:])
        age = (now - updated).total_seconds()
        return (0 <= age <= 50 * 86400 and (year, number_month) <= (now.year, now.month)
                and -20 <= float(item['value']) <= 50)
    except (KeyError, TypeError, ValueError):
        return False


def weather(snapshot=None, now=None, *, assets=None):
    """The site shell always uses the same hidden slot, including on an outage."""
    if assets is not None:
        attrs = f'id="header-forecast" data-url="/{assets}/{HEADER_FILE}" hidden'
        value = ''
    else:
        hour = current_weather((snapshot or {}).get('helsinki'), now or datetime.now(timezone.utc))
        if not hour:
            return ''
        attrs = 'class="portal-weather"'
        value = f'{hour["temperature"]:.0f} °C'
    attribution = 'Sääennuste: MET Norway, CC BY 4.0 (lämpötila pyöristetty)'
    return (f'<div {attrs} title="{attribution}" aria-label="{attribution}">'
            '<svg id="weather-icon" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="27" height="27" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" hidden></svg>'
            f'<span><strong id="weather-value">{value}</strong><small id="weather-city">Helsinki</small></span>'
            '</div>')


def markets(snapshot=None, now=None):
    """Use the existing market panel and its original theme classes."""
    snapshot = snapshot or {}
    market = snapshot.get('markets') or {}
    finnish = snapshot.get('finnish_inflation') or {}
    now = now or datetime.now(timezone.utc)
    rows = ''
    if current_markets(market, now):
        start = datetime.strptime(market['date'], '%Y-%m-%d').replace(tzinfo=FI)
        expiry = (start + timedelta(days=8)).isoformat()
        rows += ''.join(f'<div data-rate-until="{expiry}" data-rate-from="{start.isoformat()}"><dt>EUR / {symbol}</dt><dd>{fi_decimal(market["rates"][symbol], 4)}</dd></div>' for symbol in ('USD','SEK','GBP'))
    label = ('EKP · 1 euro · ' + datetime.strptime(market['date'], '%Y-%m-%d').strftime('%d.%m.%Y') + ' · päiväkurssit') if rows else 'Valuuttakurssit eivät ole nyt saatavilla.'
    if current_inflation(finnish, now):
        release = date(finnish['updated_at'])
        validity = f'data-cpi-from="{release.isoformat()}" data-cpi-until="{(release + timedelta(days=50)).isoformat()}"'
        rows += f'<div {validity}><dt>Suomen inflaatio</dt><dd>{fi_decimal(finnish["value"], 1)} %</dd></div>'
        month_label = datetime.strptime(finnish['month'], '%YM%m').strftime('%m/%Y')
        inflation_note = (f'<p class="portal-market__note" {validity}><a href="{STATFI_SOURCE}">'
                          f'Tilastokeskus · kuluttajahintojen vuosimuutos · {month_label} · CC BY 4.0</a></p>')
    else:
        inflation_note = ''
    values = '<dl>' + rows + '</dl>' if rows else ''
    return ('<section class="portal-market"><div class="portal-module-head"><h2>Markkinat</h2></div>'
            f'<div id="market-values">{values}</div><p class="portal-market__note"><a id="market-time" href="{ECB_SOURCE}">{html.escape(label)}</a></p>{inflation_note}</section>')


def _allowlist_forecast(item):
    hours = item['hours']
    if not isinstance(hours, list) or not 1 <= len(hours) <= 60:
        raise ValueError('Invalid forecast length')
    readings = []
    for hour in hours:
        if type(hour['temperature']) not in (int, float):
            raise ValueError('Invalid temperature')
        readings.append({'time': date(hour['time']).isoformat(),
                         'temperature': number(hour['temperature'], -70, 60)})
        symbol = hour.get('symbol_code')
        if isinstance(symbol, str) and re.fullmatch(r'[a-z_]{1,60}', symbol):
            readings[-1]['symbol_code'] = symbol
    return {'updated_at': date(item['updated_at']).isoformat(), 'hours': readings}


def header_data(snapshot=None):
    """Public allowlist. Keep cache metadata and unrelated feeds out of the asset."""
    data = {}
    if not isinstance(snapshot, dict):
        return json.dumps(data, separators=(',', ':'), allow_nan=False) + '\n'
    from . import current_alerts
    try:
        data['warnings'] = current_alerts.public(snapshot['warnings'])
    except (TypeError, KeyError, ValueError, OverflowError):
        pass
    try:
        data['helsinki'] = _allowlist_forecast(snapshot['helsinki'])
    except (TypeError, KeyError, ValueError, OverflowError):
        pass
    raw_regions = snapshot.get('regions')
    if isinstance(raw_regions, dict):
        regions = {}
        for code, (city, _lat, _lon) in REGION_CITIES.items():
            key = str(code)
            if key not in raw_regions:
                continue
            try:
                regions[key] = {'city': city, **_allowlist_forecast(raw_regions[key])}
            except (TypeError, KeyError, ValueError, OverflowError):
                continue
        if regions and '1' not in regions and 'helsinki' in data:
            regions['1'] = {'city': REGION_CITIES[1][0], **data['helsinki']}
        if regions:
            data['regions'] = regions
    def encoded():
        return json.dumps(data, separators=(',', ':'), allow_nan=False) + '\n'
    payload = encoded()
    forecasts = ([data['helsinki']] if 'helsinki' in data else []) + list(data.get('regions', {}).values())
    # Keep every current FMI warning together. Far-future forecast hours are
    # expendable; a truncated warning list must never imply an all-clear.
    while len(payload.encode('utf-8')) >= 80_000 and any(len(row['hours']) > 24 for row in forecasts):
        max(forecasts, key=lambda row: len(row['hours']))['hours'].pop()
        payload = encoded()
    # The 132 regional warnings of 27 June 2026 did not fit in 80 kB beside even 24 h forecasts.
    if len(payload.encode('utf-8')) >= 250_000:
        data.pop('warnings', None)  # Clients explicitly show “not available”.
        payload = encoded()
    return payload
