"""Oma kunta: one bookmarkable municipal hub for all 308 Finnish municipalities."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from functools import lru_cache
import hashlib
import html
import json
import re
from zoneinfo import ZoneInfo

from . import consequence, frontpage, junavahti, kunnallisvero, listing_alerts, utility_guides
from .editorial import timestamp

PATH = '/oma-kunta/'
JSON_FILE = 'oma-kunta.json'
JS_FILE = 'oma-kunta.js'
ORIGIN = 'https://uutistenlukija.fi'
FMI_WARNINGS_URL = 'https://www.ilmatieteenlaitos.fi/varoitukset'
HELSINKI = ZoneInfo('Europe/Helsinki')
TITLE = 'Oma kunta: vero, sää, uutiset, oppaat ja junat'
DESCRIPTION = (
    'Valitse oma kuntasi 308 Suomen kunnan joukosta: vuoden 2027 kunnallisvero, '
    'alueellinen sää ja varoitukset, paikalliset uutiset, ajankohtaiset oppaat '
    'ja junaliikenteen täsmällisyys.'
)
MAX_LOCAL_NEWS = 6
MAX_RAIL_ROUTES = 4
MAX_REGIONAL_WARNINGS = 5
WARNING_FALLBACK_MAX_AGE = timedelta(hours=36)

# Aliases mapping place names used in guides/continuations to official kunta names.
_PLACE_ALIASES = {
    'Koski': 'Koski Tl',
    'Haukipudas': 'Oulu',
    'Helsingfors': 'Helsinki', 'Esbo': 'Espoo', 'Vanda': 'Vantaa',
    'Åbo': 'Turku', 'Tammerfors': 'Tampere', 'Uleåborg': 'Oulu',
    'Mariehamn': 'Maarianhamina', 'Borgå': 'Porvoo', 'Björneborg': 'Pori',
    'Vasa': 'Vaasa', 'Jakobstad': 'Pietarsaari', 'Karleby': 'Kokkola',
    'Raseborg': 'Raasepori', 'Hangö': 'Hanko', 'Lovisa': 'Loviisa',
    'Grankulla': 'Kauniainen', 'Kyrkslätt': 'Kirkkonummi', 'Sjundeå': 'Siuntio',
    'Ingå': 'Inkoo', 'Kimitoön': 'Kemiönsaari', 'Kimito': 'Kemiönsaari',
    'Pargas': 'Parainen', 'Närpes': 'Närpiö', 'Korsholm': 'Mustasaari',
    'Korsnäs': 'Korsnäs', 'Malax': 'Maalahti', 'Nykarleby': 'Uusikaarlepyy',
    'Kristinestad': 'Kristiinankaupunki', 'Kaskö': 'Kaskinen',
    'Kronoby': 'Kruunupyy', 'Larsmo': 'Luoto', 'Pedersöre': 'Pedersören kunta',
    'Vörå': 'Vöyri', 'Lohjo': 'Lohja', 'Sibbo': 'Sipoo', 'Lappträsk': 'Lapinjärvi',
    'Borgnäs': 'Pornainen', 'Mörskom': 'Myrskylä', 'Pyttis': 'Pyhtää',
    'Lahtis': 'Lahti', 'Tavastehus': 'Hämeenlinna', 'Nyslott': 'Savonlinna',
    'Villmanstrand': 'Lappeenranta', 'S:t Michel': 'Mikkeli', 'Idensalmi': 'Iisalmi',
}

# Station display names (after stripping ' asema') -> official kunta name.
_STATION_ALIASES = {
    'Kupittaa': 'Turku',
    'Turku satama': 'Turku',
    'Karjaa': 'Raasepori',
    'Kotkan satama': 'Kotka',
    'Kymi': 'Kotka',
    'Lentoasema': 'Vantaa',
    'Tikkurila': 'Vantaa',
    'Martinlaakso': 'Vantaa',
    'Vantaankoski': 'Vantaa',
    'Leppävaara': 'Espoo',
    'Kauklahti': 'Espoo',
    'Pasila': 'Helsinki',
    'Toijala': 'Akaa',
    'Kontiomäki': 'Paltamo',
    'Pännäinen': 'Pedersören kunta',
    'Haapamäki': 'Keuruu',
    'Vammala': 'Sastamala',
    'Karkku': 'Sastamala',
    'Turenki': 'Janakkala',
    'Myllykoski': 'Kouvola',
    'Inkeroinen': 'Kouvola',
    'Vainikkala': 'Lappeenranta',
    'Joutseno': 'Lappeenranta',
    'Simpele': 'Rautjärvi',
    'Ruukki': 'Siikajoki',
    'Viinijärvi': 'Liperi',
    'Hanko-Pohjoinen': 'Hanko',
}

# Station short codes -> official kunta name (fallback when station metadata is absent).
_STATION_CODES = {
    'HKI': 'Helsinki', 'PSL': 'Helsinki', 'TPE': 'Tampere', 'TKU': 'Turku',
    'KUT': 'Turku', 'TUS': 'Turku', 'OL': 'Oulu', 'KUO': 'Kuopio',
    'JY': 'Jyväskylä', 'LH': 'Lahti', 'KV': 'Kouvola', 'JNS': 'Joensuu',
    'VS': 'Vaasa', 'SK': 'Seinäjoki', 'HL': 'Hämeenlinna', 'KE': 'Kerava',
    'JP': 'Järvenpää', 'KKN': 'Kirkkonummi', 'KR': 'Raasepori', 'HNK': 'Hanko',
    'PRI': 'Pori', 'ROI': 'Rovaniemi', 'KAJ': 'Kajaani', 'IMR': 'Imatra',
    'KTS': 'Kotka', 'KTA': 'Kotka', 'NOA': 'Nokia', 'ILM': 'Iisalmi',
    'KEU': 'Keuruu', 'ALV': 'Alavus', 'NRM': 'Nurmes', 'KJÄ': 'Kemijärvi',
    'KLI': 'Kolari', 'PAR': 'Parikkala', 'RI': 'Riihimäki', 'LEN': 'Vantaa',
    'TKL': 'Vantaa', 'LPV': 'Espoo', 'KLH': 'Espoo', 'EPO': 'Espoo',
    'STI': 'Siuntio', 'SLO': 'Salo', 'TL': 'Akaa', 'PM': 'Pieksämäki',
    'MI': 'Mikkeli', 'KOK': 'Kokkola', 'YV': 'Ylivieska', 'SL': 'Savonlinna',
    'LR': 'Lappeenranta', 'TOR': 'Tornio', 'KEM': 'Kemi', 'KON': 'Paltamo',
}


def municipality_slug(name):
    return utility_guides._anchor(name)


@lru_cache(maxsize=1)
def municipality_index():
    """Map casefolded Finnish municipality names and known aliases to (kunta, slug)."""
    rows = sorted(kunnallisvero.load_data(), key=kunnallisvero._name_key)
    index = {}
    known = set()
    for row in rows:
        kunta = row['kunta']
        known.add(kunta)
        index[kunta.casefold()] = (kunta, municipality_slug(kunta))
    for alias, target in _PLACE_ALIASES.items():
        if target in known:
            index[alias.casefold()] = (target, municipality_slug(target))
    return index


def match_municipalities(places, limit=3, title=''):
    """Return up to `limit` unique (kunta, slug) tuples matching `places`."""
    if not places or limit <= 0:
        return []
    index = municipality_index()
    folded_title = str(title or '').casefold()
    found = {}
    for raw_place in places:
        entry = index.get(str(raw_place or '').strip().casefold())
        if entry and entry[1] not in found:
            found[entry[1]] = entry

    def order_key(entry):
        name, slug = entry
        if folded_title:
            stem = name.casefold()[:max(3, len(name) - 2)]
            pos = folded_title.find(name.casefold())
            if pos == -1:
                pos = folded_title.find(stem)
            if pos != -1:
                return (0, pos, name.casefold(), slug)
        return (1, 0, name.casefold(), slug)

    return sorted(found.values(), key=order_key)[:limit]


_COMPOUND_REGIONS_RE = re.compile(
    r'\b((?:(?:etelä|pohjois|keski|kanta|päijät|varsinais)-(?:,\s*|\s+(?:ja|sekä)\s+))+)'
    r'(etelä|pohjois|keski|kanta|päijät|varsinais)-(karjal\w*|savo\w*|pohjanmaa\w*|häm\w*|suom\w*|lap\w*)',
    re.I,
)
_PREFIX_RE = re.compile(r'(etelä|pohjois|keski|kanta|päijät|varsinais)-', re.I)

_REGION_PATTERNS = (
    (1, re.compile(r'\b(?:uusimaa\w*|uudenmaa\w*|uudellamaa\w*|uudeltamaa\w*|uudellemaa\w*|uudessamaa\w*|uuttamaa\w*)', re.I)),
    (2, re.compile(r'\bvarsinais-suom\w*', re.I)),
    (4, re.compile(r'\bsatakun(?:ta|na)\w*', re.I)),
    (5, re.compile(r'\bkanta-häm\w*', re.I)),
    (6, re.compile(r'\bpirkanmaa\w*', re.I)),
    (7, re.compile(r'\bpäijät-häm\w*', re.I)),
    (8, re.compile(r'\bkymenlaakso\w*', re.I)),
    (9, re.compile(r'\betelä-karjal\w*', re.I)),
    (10, re.compile(r'\betelä-savo\w*', re.I)),
    (11, re.compile(r'\bpohjois-savo\w*', re.I)),
    (12, re.compile(r'\bpohjois-karjal\w*', re.I)),
    (13, re.compile(r'\bkeski-suom\w*', re.I)),
    (14, re.compile(r'\betelä-pohjanmaa\w*', re.I)),
    (15, re.compile(r'(?<!etelä-)(?<!keski-)(?<!pohjois-)\bpohjanmaa\w*', re.I)),
    (16, re.compile(r'\bkeski-pohjanmaa\w*', re.I)),
    (17, re.compile(r'\bpohjois-pohjanmaa\w*', re.I)),
    (18, re.compile(r'\bkainuu\w*', re.I)),
    (19, re.compile(r'(?:^|[^\w-])(?:(?:pohjois|etelä|keski|itä|länsi|meri)-)?lap(?:pi|pia|piin|in|issa|ista)\b', re.I)),
    (21, re.compile(r'\bahvenanmaa\w*', re.I)),
)

_WARNING_END_RANGE_RE = re.compile(
    r'(?:Ilmoitettu päättymisaika:\s*|[–-]\s*)(\d{1,2})\.(\d{1,2})\.(20\d\d)\s+klo\s+(\d{1,2})\.(\d{2})',
    re.I,
)
_WARNING_END_UNTIL_RE = re.compile(
    r'(\d{1,2})\.(\d{1,2})\.(20\d\d)\s+klo\s+(\d{1,2})\.(\d{2})(?:\s*\(Suomen aika\))?\s*(?:asti|saakka|mennessä)\b',
    re.I,
)
_WARNING_SAME_DAY_RANGE_RE = re.compile(
    r'(\d{1,2})\.(\d{1,2})\.(20\d\d)\s+klo\s+\d{1,2}\.\d{2}\s*[–-]\s*(\d{1,2})\.(\d{2})(?!\.\d)',
    re.I,
)


def _expand_compound_regions(text):
    def repl(match):
        prefixes = _PREFIX_RE.findall(match.group(1))
        prefixes.append(match.group(2))
        suffix = match.group(3)
        return ' '.join(f'{prefix}-{suffix}' for prefix in prefixes)
    return _COMPOUND_REGIONS_RE.sub(repl, text)


def match_warning_regions(text, fallback_places=(), muni_to_region=None):
    """Match Finnish region names, stems and compound forms to Statistics Finland region codes."""
    expanded = _expand_compound_regions(str(text or ''))
    matched = [code for code, pattern in _REGION_PATTERNS if pattern.search(expanded)]
    if not matched and fallback_places and muni_to_region:
        known = set(muni_to_region)
        codes = set()
        for raw_place in fallback_places:
            kunta = _canonical_place(raw_place, known)
            if kunta and kunta in muni_to_region:
                codes.add(muni_to_region[kunta])
        matched = sorted(codes)
    return matched


def _is_fmi_warning(packet):
    if not isinstance(packet, dict):
        return False
    basis = packet.get('publication_basis')
    if isinstance(basis, dict) and basis.get('provider') == 'fmi-warnings':
        return True
    if str(packet.get('story_key') or '').startswith('fmi-warning:'):
        return True
    sources = packet.get('sources') or []
    primary = sources[0] if isinstance(sources, list) and sources else {}
    return 'ilmatieteenlaitos.fi/varoitukset' in str(primary.get('url') or '').casefold()


def _parse_fi_datetime(day_s, month_s, year_s, hour_s, minute_s):
    day_i, month_i, year_i = int(day_s), int(month_s), int(year_s)
    hour_i, minute_i = int(hour_s), int(minute_s)
    if hour_i == 24 and minute_i == 0:
        base = datetime(year_i, month_i, day_i, 0, 0, tzinfo=HELSINKI, fold=0) + timedelta(days=1)
        return base.astimezone(timezone.utc)
    return datetime(year_i, month_i, day_i, hour_i, minute_i, tzinfo=HELSINKI, fold=0).astimezone(timezone.utc)


def _extract_warning_end(packet, draft):
    sources = packet.get('sources') or []
    primary = sources[0] if isinstance(sources, list) and sources else {}
    for raw_iso in (packet.get('valid_until'), primary.get('expires')):
        if isinstance(raw_iso, str) and raw_iso.strip():
            try:
                return timestamp(raw_iso).astimezone(timezone.utc)
            except (TypeError, ValueError):
                pass
    draft_text = '\n'.join(
        [str(draft.get('title') or ''), str(draft.get('summary') or '')]
        + [str(p.get('text') or '') for p in (draft.get('paragraphs') or []) if isinstance(p, dict)]
    )
    for corpus in (str(primary.get('text') or ''), draft_text):
        ends = []
        for pattern in (_WARNING_END_RANGE_RE, _WARNING_END_UNTIL_RE, _WARNING_SAME_DAY_RANGE_RE):
            for match in pattern.findall(corpus):
                try:
                    ends.append(_parse_fi_datetime(*match))
                except ValueError:
                    continue
        if ends:
            return max(ends)
    return None


def extract_regional_warnings(eligible, subjects, muni_to_region, article_path_fn,
                              semantic_datetime_fn, now):
    """Extract currently active FMI warnings grouped by Statistics Finland region code string."""
    now_utc = now.astimezone(timezone.utc)
    grouped = {}
    seen_per_region = {}
    for job, packet, draft, _review in eligible:
        if not _is_fmi_warning(packet):
            continue
        sources = packet.get('sources') or []
        primary = sources[0] if isinstance(sources, list) and sources else {}
        end_dt = _extract_warning_end(packet, draft)
        if end_dt is not None:
            if end_dt <= now_utc:
                continue
            valid_until = end_dt.isoformat(timespec='seconds').replace('+00:00', 'Z')
        else:
            if consequence.expired_transport(primary, now_utc):
                continue
            try:
                created_dt = timestamp(job['created_at']).astimezone(timezone.utc)
            except (KeyError, TypeError, ValueError):
                continue
            age = now_utc - created_dt
            if not (timedelta(minutes=-5) <= age <= WARNING_FALLBACK_MAX_AGE):
                continue
            valid_until = None

        parts = [
            str(primary.get('title') or ''),
            str(primary.get('text') or ''),
            str(draft.get('title') or ''),
            str(draft.get('summary') or ''),
            *(str(p.get('text') or '') for p in (draft.get('paragraphs') or []) if isinstance(p, dict)),
        ]
        subj = subjects.get(job['id']) if subjects else None
        region_codes = match_warning_regions(
            '\n'.join(parts),
            fallback_places=subj.places if subj else (),
            muni_to_region=muni_to_region,
        )
        if not region_codes:
            continue
        published_iso, _visible = semantic_datetime_fn(job['created_at'])
        path = '/' + article_path_fn(job)
        entry = {
            'title': draft['title'],
            'path': path,
            'published': published_iso,
            'valid_until': valid_until,
        }
        for code in region_codes:
            key = str(code)
            seen = seen_per_region.setdefault(key, set())
            if path in seen:
                continue
            bucket = grouped.setdefault(key, [])
            if len(bucket) < MAX_REGIONAL_WARNINGS:
                seen.add(path)
                bucket.append(entry)
    return grouped


def _canonical_place(place, known):
    if place in known:
        return place
    mapped = _PLACE_ALIASES.get(place)
    return mapped if mapped in known else None


def _station_municipality(name, code, known):
    cleaned = str(name or '').strip()
    if cleaned.endswith(' asema'):
        cleaned = cleaned[:-6].strip()
    if cleaned in _STATION_ALIASES and _STATION_ALIASES[cleaned] in known:
        return _STATION_ALIASES[cleaned]
    if cleaned in known:
        return cleaned
    mapped = _STATION_CODES.get(str(code or '').strip().upper())
    return mapped if mapped in known else None


def _rail_by_municipality(train_result, known):
    if not train_result or not isinstance(train_result, dict):
        return {}, None
    day = train_result.get('date')
    route_totals = train_result.get('route_totals') or []
    if not day or not route_totals:
        return {}, None
    buckets = {}
    for route in route_totals:
        origin = _station_municipality(route.get('origin'), route.get('origin_code'), known)
        dest = _station_municipality(route.get('destination'), route.get('destination_code'), known)
        for kunta in {m for m in (origin, dest) if m}:
            buckets.setdefault(kunta, []).append(route)
    summaries = {}
    for kunta, routes in buckets.items():
        trains = sum(int(r.get('trains', 0)) for r in routes)
        arrivals = sum(int(r.get('arrivals', 0)) for r in routes)
        on_time = sum(int(r.get('on_time', 0)) for r in routes)
        cancelled = sum(int(r.get('cancelled', 0)) for r in routes)
        if not trains and not cancelled:
            continue
        pct = round(100.0 * on_time / arrivals, 1) if arrivals > 0 else None
        ranked = sorted(
            (r for r in routes if int(r.get('arrivals', 0)) > 0),
            key=lambda r: (-int(r.get('arrivals', 0)), r.get('origin', ''), r.get('destination', '')),
        )[:MAX_RAIL_ROUTES]
        route_items = [{
            'label': f"{r['origin']} → {r['destination']}",
            'arrivals': int(r['arrivals']),
            'on_time': int(r['on_time']),
            'on_time_pct': round(float(r['on_time_pct']), 1) if r.get('on_time_pct') is not None else None,
        } for r in ranked]
        summaries[kunta] = {
            'date': day,
            'trains': trains,
            'arrivals': arrivals,
            'on_time': on_time,
            'cancelled': cancelled,
            'on_time_pct': pct,
            'routes': route_items,
            'path': junavahti.PATH + ('#reitti-hki-ke' if kunta == 'Kerava' else ''),
        }
    return summaries, day


def _guide_href(entry, kunta, tax_link):
    if entry.path == '/oppaat/kunnallisvero-2027/':
        return tax_link
    if entry.path in utility_guides.EVENT_GUIDE_PATHS or entry.path == '/oppaat/joulu-2026/':
        return f'{entry.path}#{utility_guides._anchor(kunta)}'
    return entry.path


def _euro_label(euros):
    if euros == 0:
        return '0 €/vuosi'
    sign = '+' if euros > 0 else '−'
    return f'{sign}{kunnallisvero._integer(abs(euros))} €/vuosi'


def build_dataset(eligible, subjects, current_services, train_result, article_path_fn,
                  category_display_fn, semantic_datetime_fn, *, now=None):
    """Build the clean, allowlisted per-municipality payload for all 308 municipalities."""
    rows = sorted(kunnallisvero.load_data(), key=kunnallisvero._name_key)
    known = {row['kunta'] for row in rows}
    muni_to_region = {row['kunta']: row['maakuntanumero'] for row in rows}
    news_by_kunta = {kunta: [] for kunta in known}
    for job, _packet, draft, _review in eligible:
        subj = subjects.get(job['id'])
        if not subj or not subj.places:
            continue
        published_iso, visible = semantic_datetime_fn(job['created_at'])
        date_only = visible.split(' klo ', 1)[0]
        item = {
            'title': draft['title'],
            'path': '/' + article_path_fn(job),
            'published': published_iso,
            'date': date_only,
            'category': listing_alerts.label(job) or category_display_fn(draft.get('category')),
        }
        seen_places = set()
        for raw_place in sorted(subj.places):
            kunta = _canonical_place(raw_place, known)
            if not kunta or kunta in seen_places:
                continue
            seen_places.add(kunta)
            if len(news_by_kunta[kunta]) < MAX_LOCAL_NEWS:
                news_by_kunta[kunta].append(item)

    regional_warnings = extract_regional_warnings(
        eligible, subjects, muni_to_region, article_path_fn, semantic_datetime_fn,
        now or datetime.now(timezone.utc),
    )
    rail_map, rail_date = _rail_by_municipality(train_result, known)
    municipalities = []
    for row in rows:
        kunta = row['kunta']
        slug = municipality_slug(kunta)
        region_code = str(row['maakuntanumero'])
        region = kunnallisvero.REGIONS[row['maakuntanumero']]
        region_anchor = kunnallisvero._anchor(region)
        change = kunnallisvero._change(row)
        euro_change = int(round(change * Decimal(400)))
        tax_link = ('/oppaat/kunnallisvero-2027/#kunta-284' if row['kuntanumero'] == 284
                    else f'/oppaat/kunnallisvero-2027/#{region_anchor}')
        local_guides = []
        for entry in current_services:
            if not entry.places:
                continue
            matched = kunta in entry.places or any(
                _PLACE_ALIASES.get(p) == kunta for p in entry.places
            )
            if not matched:
                continue
            local_guides.append({
                'name': entry.name,
                'summary': entry.summary,
                'path': _guide_href(entry, kunta, tax_link),
            })
        municipalities.append({
            'slug': slug,
            'name': kunta,
            'aliases': [alias for alias, target in _PLACE_ALIASES.items() if target == kunta],
            'code': f'{row["kuntanumero"]:03d}',
            'region': region,
            'region_code': region_code,
            'region_anchor': region_anchor,
            'population': int(row['asukasluku']),
            'tax_2026': kunnallisvero._fi(row['v2026']),
            'tax_2027': kunnallisvero._fi(row['v2027']),
            'tax_change': kunnallisvero._signed(change),
            'tax_change_num': float(change),
            'euro_change_40k': euro_change,
            'tax_link': tax_link,
            'news': news_by_kunta[kunta],
            'guides': local_guides,
            'rail': rail_map.get(kunta),
        })
    return {
        'tax_updated': kunnallisvero.UPDATED,
        'rail_date': rail_date,
        'regional_warnings': regional_warnings,
        'municipalities': municipalities,
    }


def json_bytes(dataset):
    return (json.dumps(dataset, ensure_ascii=False, separators=(',', ':')) + '\n').encode('utf-8')


def render(dataset, assets, js_url, page, public=True, snapshot=None):
    e = html.escape
    raw_json = json_bytes(dataset)
    data_version = hashlib.sha256(raw_json).hexdigest()[:12]
    data_url = f'/{assets}/{JSON_FILE}?v={data_version}'
    municipalities = dataset['municipalities']
    top20 = sorted(municipalities, key=lambda m: (-m['population'], m['name']))[:20]

    options = ''.join(
        f'<option value="{e(m["slug"])}">{e(m["name"])} ({e(m["region"])})</option>'
        for m in municipalities
    )
    datalist_options = ''.join(f'<option value="{e(m["name"])}"></option>' for m in municipalities)

    top_rows = []
    for m in top20:
        news_count = len(m['news'])
        news_text = f'{news_count} uutista' if news_count != 1 else '1 uutinen'
        top_rows.append(
            f'<tr><th scope="row"><a href="{PATH}#{e(m["slug"])}">{e(m["name"])}</a></th>'
            f'<td>{e(m["region"])}</td>'
            f'<td>{e(kunnallisvero._integer(m["population"]))}</td>'
            f'<td>{e(m["tax_2026"])} %</td>'
            f'<td>{e(m["tax_2027"])} %</td>'
            f'<td>{e(m["tax_change"])}</td>'
            f'<td>{e(_euro_label(m["euro_change_40k"]))}</td>'
            f'<td>{e(news_text)}</td></tr>'
        )
    top_table = (
        '<div class="guide-lookup oma-kunta-table" role="region" tabindex="0" '
        'aria-label="20 suurinta kuntaa">'
        '<table><caption>Suomen 20 suurinta kuntaa: kunnallisvero 2026–2027 ja paikalliset uutiset</caption>'
        '<thead><tr>'
        '<th scope="col">Kunta</th><th scope="col">Maakunta</th><th scope="col">Asukasluku</th>'
        '<th scope="col">Vero 2026</th><th scope="col">Vero 2027</th><th scope="col">Muutos (pp)</th>'
        '<th scope="col">Veron muutos 40 000 € tulolla</th><th scope="col">Uutiset</th>'
        '</tr></thead><tbody>' + ''.join(top_rows) + '</tbody></table></div>'
    )

    by_region = {}
    for m in municipalities:
        by_region.setdefault(m['region'], []).append(m)
    region_blocks = []
    for region_name in kunnallisvero.REGIONS.values():
        items = by_region.get(region_name, ())
        if not items:
            continue
        links = ''.join(
            f'<li><a href="{PATH}#{e(m["slug"])}">{e(m["name"])}</a> '
            f'<span class="oma-kunta-rate">{e(m["tax_2027"])} % ({e(m["tax_change"])})</span></li>'
            for m in items
        )
        region_blocks.append(
            f'<details class="oma-kunta-region">'
            f'<summary>{e(region_name)} ({len(items)} kuntaa)</summary>'
            f'<ul class="oma-kunta-region__list">{links}</ul></details>'
        )

    tax_updated = date.fromisoformat(dataset['tax_updated'])
    tax_updated_fi = f'{tax_updated.day}.{tax_updated.month}.{tax_updated.year}'
    rail_note = ''
    if dataset.get('rail_date'):
        rail_d = date.fromisoformat(dataset['rail_date'])
        rail_note = (
            f' Junaliikenteen täsmällisyystiedot ovat lähtöpäivältä '
            f'<time datetime="{e(dataset["rail_date"])}">{rail_d.day}.{rail_d.month}.{rail_d.year}</time>.'
        )

    weather_url = f'/{assets}/{frontpage.HEADER_FILE}'
    body = (
        '<article class="story single-article oma-kunta-page">'
        '<header><p class="article-kicker">Palvelu</p>'
        '<h1>Oma kunta</h1>'
        f'<p class="lead">Tarkista oman kuntasi vuoden 2027 kunnallisvero, alueellinen sää ja varoitukset, '
        f'tuoreimmat paikallisuutiset, ajankohtaiset oppaat ja junaliikenteen täsmällisyys. Mukana ovat kaikki {len(municipalities)} Suomen kuntaa.</p>'
        '</header>'
        f'<div id="oma-kunta-app" class="oma-kunta" data-url="{e(data_url)}" data-weather-url="{e(weather_url)}">'
        '<noscript><p>Kunnan tietokortti tarvitsee JavaScriptin. Kuntien veroprosentit löytyvät alta maakuntalistasta ja <a href="/oppaat/kunnallisvero-2027/">kunnallisvero-oppaasta</a>.</p></noscript>'
        '<section class="oma-kunta-picker" aria-labelledby="oma-kunta-picker-title">'
        '<h2 id="oma-kunta-picker-title">Valitse oma kunta</h2>'
        '<div class="oma-kunta-controls">'
        '<div class="oma-kunta-field">'
        '<label for="oma-kunta-search">Hae kuntaa nimellä</label>'
        '<input id="oma-kunta-search" type="search" list="oma-kunta-list" '
        'placeholder="Esim. Oulu, Helsinki, Turku" autocomplete="off">'
        f'<datalist id="oma-kunta-list">{datalist_options}</datalist>'
        '</div>'
        '<div class="oma-kunta-field">'
        '<label for="oma-kunta-select">Tai valitse listasta (308 kuntaa)</label>'
        '<select id="oma-kunta-select"><option value="">Valitse kunta…</option>'
        f'{options}</select>'
        '</div>'
        '<button id="oma-kunta-go" type="button" class="oma-kunta-btn oma-kunta-btn--primary">Näytä kunta</button>'
        '</div>'
        '<p id="oma-kunta-status" class="oma-kunta-status" role="status" aria-live="polite"></p>'
        '</section>'
        '<section id="oma-kunta-card" class="oma-kunta-card" aria-live="polite" hidden></section>'
        '</div>'
        '<section class="oma-kunta-section" aria-labelledby="oma-kunta-top20-title">'
        '<h2 id="oma-kunta-top20-title">20 suurinta kuntaa</h2>'
        '<p>Valitse kunta taulukosta tai alta maakuntalistasta. '
        'Euromääräinen veron muutos on laskettu 40 000 euron verotettavalla ansiotulolla ilman vähennyksiä.</p>'
        f'{top_table}</section>'
        '<section class="oma-kunta-section" aria-labelledby="oma-kunta-all-title">'
        f'<h2 id="oma-kunta-all-title">Kaikki {len(municipalities)} kuntaa maakunnittain</h2>'
        '<p>Avaa oma maakuntasi ja valitse kunta nähdäksesi sen tiedot.</p>'
        f'<div class="oma-kunta-regions">{"".join(region_blocks)}</div>'
        '</section>'
        '<section class="oma-kunta-section" aria-labelledby="oma-kunta-sources-title">'
        '<h2 id="oma-kunta-sources-title">Lähteet ja muut palvelut</h2>'
        f'<p>Kunnallisverotiedot tarkistettu <time datetime="{e(dataset["tax_updated"])}">{tax_updated_fi}</time>.{rail_note}</p>'
        '<ul>'
        f'<li><a href="/oppaat/kunnallisvero-2027/">Kunnallisvero 2027 – täydellinen taulukko ja CSV</a></li>'
        f'<li><a href="{e(kunnallisvero.VERO_SOURCE)}" rel="noopener noreferrer">Verohallinto: kuntien tuloveroprosentit 2027</a></li>'
        f'<li><a href="{e(kunnallisvero.FINLEX_SOURCE)}" rel="noopener noreferrer">Finlex 1040/2026: Verohallinnon päätös</a></li>'
        f'<li><a href="{e(kunnallisvero.KUNTALIITTO_SOURCE)}" rel="noopener noreferrer">Kuntaliitto: kuntien veroprosentit</a></li>'
        f'<li><a href="{e(FMI_WARNINGS_URL)}" rel="noopener noreferrer">Ilmatieteen laitos: voimassa olevat säävaroitukset</a></li>'
        '<li><a href="https://api.met.no/weatherapi/locationforecast/2.0/documentation" rel="noopener noreferrer">MET Norway: sääennusteet (CC BY 4.0)</a></li>'
        '<li><a href="/junavahti/">Junavahti: junien täsmällisyys</a></li>'
        '<li><a href="/tanaan/">Tänään: päivän kooste</a></li>'
        '<li><a href="/seuraa/">Seuraa Uutistenlukijaa: RSS, kalenterit ja Bluesky</a></li>'
        '<li><a href="/oppaat/">Kaikki oppaat</a></li>'
        '</ul></section></article>'
    )

    schema = {
        '@context': 'https://schema.org',
        '@type': 'WebPage',
        'name': TITLE,
        'url': ORIGIN + PATH,
        'description': DESCRIPTION,
        'inLanguage': 'fi',
        'isPartOf': {'@type': 'WebSite', 'url': ORIGIN + '/'},
        'breadcrumb': {
            '@type': 'BreadcrumbList',
            'itemListElement': [
                {'@type': 'ListItem', 'position': 1, 'name': 'Etusivu', 'item': ORIGIN + '/'},
                {'@type': 'ListItem', 'position': 2, 'name': 'Oma kunta', 'item': ORIGIN + PATH},
            ],
        },
    }
    meta = (
        f'<meta name="description" content="{e(DESCRIPTION)}">'
        f'<meta property="og:title" content="{e(TITLE)}">'
        f'<meta property="og:description" content="{e(DESCRIPTION)}">'
        f'<meta property="og:url" content="{ORIGIN + PATH}">'
        '<meta property="og:type" content="website"><meta property="og:locale" content="fi_FI">'
        '<meta property="og:site_name" content="Uutistenlukija">'
        '<script type="application/ld+json">'
        + json.dumps(schema, ensure_ascii=False).replace('<', '\\u003c')
        + '</script>'
    )
    extra_scripts = f'<script src="{e(js_url)}" defer></script>'
    return page(
        TITLE, body, PATH if public else None, head_meta=meta,
        snapshot=snapshot, active_section=PATH, article_page=True,
        extra_scripts=extra_scripts,
    )
