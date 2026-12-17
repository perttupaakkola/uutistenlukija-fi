"""Oma kunta: one bookmarkable municipal hub for all 308 Finnish municipalities."""
from decimal import Decimal
import hashlib
import html
import json
from datetime import date

from . import junavahti, kunnallisvero, utility_guides
from .editorial import timestamp

PATH = '/oma-kunta/'
JSON_FILE = 'oma-kunta.json'
JS_FILE = 'oma-kunta.js'
ORIGIN = 'https://uutistenlukija.fi'
TITLE = 'Oma kunta: vero, uutiset, oppaat ja junat'
DESCRIPTION = (
    'Valitse oma kuntasi 308 Suomen kunnan joukosta: vuoden 2027 kunnallisvero, '
    'paikalliset uutiset, ajankohtaiset oppaat ja junaliikenteen täsmällisyys.'
)
MAX_LOCAL_NEWS = 6
MAX_RAIL_ROUTES = 4

# Aliases mapping place names used in guides/continuations to official kunta names.
_PLACE_ALIASES = {
    'Koski': 'Koski Tl',
    'Pedersöre': 'Pedersören kunta',
    'Haukipudas': 'Oulu',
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
                  category_display_fn, semantic_datetime_fn):
    """Build the clean, allowlisted per-municipality payload for all 308 municipalities."""
    rows = sorted(kunnallisvero.load_data(), key=kunnallisvero._name_key)
    known = {row['kunta'] for row in rows}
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
            'category': category_display_fn(draft.get('category')),
        }
        seen_places = set()
        for raw_place in sorted(subj.places):
            kunta = _canonical_place(raw_place, known)
            if not kunta or kunta in seen_places:
                continue
            seen_places.add(kunta)
            if len(news_by_kunta[kunta]) < MAX_LOCAL_NEWS:
                news_by_kunta[kunta].append(item)

    rail_map, rail_date = _rail_by_municipality(train_result, known)
    municipalities = []
    for row in rows:
        kunta = row['kunta']
        slug = municipality_slug(kunta)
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
            'code': f'{row["kuntanumero"]:03d}',
            'region': region,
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
        '<th scope="col">Arvio 40 000 € tulolla</th><th scope="col">Uutiset</th>'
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

    body = (
        '<article class="story single-article oma-kunta-page">'
        '<header><p class="article-kicker">Palvelu</p>'
        '<h1>Oma kunta</h1>'
        f'<p class="lead">Tarkista oman kuntasi vuoden 2027 kunnallisvero, tuoreimmat paikallisuutiset, '
        f'ajankohtaiset oppaat ja junaliikenteen täsmällisyys. Mukana ovat kaikki {len(municipalities)} Suomen kuntaa.</p>'
        '</header>'
        f'<div id="oma-kunta-app" class="oma-kunta" data-url="{e(data_url)}">'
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
        'Euromääräinen arvio on laskettu 40 000 euron verotettavalla ansiotulolla ilman vähennyksiä.</p>'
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
        '<li><a href="/junavahti/">Junavahti: junien täsmällisyys</a></li>'
        '<li><a href="/tanaan/">Tänään: päivän kooste</a></li>'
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
