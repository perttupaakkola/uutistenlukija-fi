"""Tänään: one deterministic, scannable daily briefing built from reviewed records."""
from datetime import date, datetime, timedelta
import html
import json
from zoneinfo import ZoneInfo

from . import calendar_feed, frontpage, junavahti, listing_alerts
from .editorial import timestamp

PATH = '/tanaan/'
JS_FILE = 'tanaan.js'
ORIGIN = 'https://uutistenlukija.fi'
TITLE = 'Tänään: päivän kooste'
DESCRIPTION = (
    'Päivän pääuutiset, tulevat pyhäpäivät ja Kelan maksupäivät, sää, '
    'valuuttakurssit, junien täsmällisyys sekä ajankohtaiset oppaat.'
)
HELSINKI = ZoneInfo('Europe/Helsinki')
WEEKDAYS = ('maanantai', 'tiistai', 'keskiviikko', 'torstai', 'perjantai', 'lauantai', 'sunnuntai')
WEEKDAYS_SHORT = ('ma', 'ti', 'ke', 'to', 'pe', 'la', 'su')
MONTHS = (
    'tammikuuta', 'helmikuuta', 'maaliskuuta', 'huhtikuuta', 'toukokuuta', 'kesäkuuta',
    'heinäkuuta', 'elokuuta', 'syyskuuta', 'lokakuuta', 'marraskuuta', 'joulukuuta',
)
MAX_RECENT_STORIES = 8
CALENDAR_WINDOW_DAYS = 14


def _fi_date(day):
    return f'{day.day}.{day.month}.{day.year}'


def _fi_short_date(day):
    return f'{WEEKDAYS_SHORT[day.weekday()]} {day.day}.{day.month}.{day.year}'


def upcoming_calendar(today, window_days=CALENDAR_WINDOW_DAYS):
    """Return verified Finnish calendar and Kela payment dates in [today, today + window_days]."""
    end = today + timedelta(days=window_days)
    items = []
    for source_order, source in ((0, calendar_feed.EVENTS), (1, calendar_feed.KELA_2026_EVENTS + calendar_feed.KELA_EVENTS)):
        for event_day, summary, path in source:
            if today <= event_day <= end:
                items.append((event_day, source_order, summary, path))
    items.sort(key=lambda row: (row[0], row[1], row[2]))
    return [(event_day, summary, path) for event_day, _order, summary, path in items]


def _weather_card():
    """Share the single header-data.json forecast asset so hourly weather never dirties HTML."""
    return (
        '<section class="tanaan-card"><h3>Sää (Helsinki)</h3>'
        '<dl class="tanaan-facts" id="tanaan-weather" hidden>'
        '<div><dt>Lämpötila nyt</dt><dd id="tanaan-weather-value"></dd></div></dl>'
        '<p id="tanaan-weather-empty">Helsingin lämpötila latautuu sivun säätiedosta, kun ennuste on saatavilla.</p>'
        '<p class="tanaan-card__note">Sääennuste: '
        '<a href="https://api.met.no/weatherapi/locationforecast/2.0/documentation" rel="noopener noreferrer">MET Norway</a> '
        '(<a href="https://creativecommons.org/licenses/by/4.0/" rel="noopener noreferrer">CC BY 4.0</a>). '
        'Lämpötila on pyöristetty.</p></section>'
    )


def _markets_card(snapshot, now):
    e = html.escape
    snapshot = snapshot or {}
    market = snapshot.get('markets') or {}
    inflation = snapshot.get('finnish_inflation') or {}
    rows = []
    notes = []
    if frontpage.current_markets(market, now):
        start = datetime.strptime(market['date'], '%Y-%m-%d').replace(tzinfo=HELSINKI)
        expiry = (start + timedelta(days=8)).isoformat()
        for symbol in ('USD', 'SEK', 'GBP'):
            rows.append(
                f'<div data-rate-from="{start.isoformat()}" data-rate-until="{expiry}">'
                f'<dt>EUR / {symbol}</dt><dd>{e(frontpage.fi_decimal(market["rates"][symbol], 4))}</dd></div>'
            )
        day_label = datetime.strptime(market['date'], '%Y-%m-%d').strftime('%d.%m.%Y')
        notes.append(
            f'<a id="market-time" href="{e(frontpage.ECB_SOURCE)}" rel="noopener noreferrer">'
            f'EKP · 1 euro · {day_label} · päiväkurssit</a>'
        )
    if frontpage.current_inflation(inflation, now):
        release = frontpage.date(inflation['updated_at'])
        validity = f'data-cpi-from="{release.isoformat()}" data-cpi-until="{(release + timedelta(days=50)).isoformat()}"'
        rows.append(
            f'<div {validity}><dt>Suomen inflaatio</dt><dd>{e(frontpage.fi_decimal(inflation["value"], 1))} %</dd></div>'
        )
        month_label = datetime.strptime(inflation['month'], '%YM%m').strftime('%m/%Y')
        notes.append(
            f'<a {validity} href="{e(frontpage.STATFI_SOURCE)}" rel="noopener noreferrer">'
            f'Tilastokeskus · kuluttajahintojen vuosimuutos · {month_label} · CC BY 4.0</a>'
        )
    if not rows:
        return (
            '<section class="tanaan-card"><h3>Markkinat ja inflaatio</h3>'
            '<p>Valuuttakurssit ja inflaatioluku eivät ole nyt saatavilla.</p></section>'
        )
    return (
        '<section class="tanaan-card"><h3>Markkinat ja inflaatio</h3>'
        f'<dl class="tanaan-facts">{"".join(rows)}</dl>'
        f'<p class="tanaan-card__note">{" · ".join(notes)}</p></section>'
    )


def _trains_card(train_result):
    e = html.escape
    if not train_result or not isinstance(train_result, dict) or not train_result.get('date'):
        return (
            '<section class="tanaan-card"><h3>Junaliikenne (Junavahti)</h3>'
            '<p>Junavahti-aineistoa ei ole nyt saatavilla.</p></section>'
        )
    day = train_result['date']
    display = junavahti.display_date(day)
    totals = train_result.get('totals') or {}
    long_d = totals.get('Long-distance') or {}
    commuter = totals.get('Commuter') or {}
    cancelled = int(long_d.get('cancelled', 0)) + int(commuter.get('cancelled', 0))
    rows = (
        f'<div><dt>Lähtöpäivä</dt><dd><time datetime="{e(day)}">{e(display)}</time></dd></div>'
        f'<div><dt>Kaukojunat ajallaan</dt><dd>{e(junavahti._percent(long_d.get("on_time_pct")))}</dd></div>'
        f'<div><dt>Lähijunat ajallaan</dt><dd>{e(junavahti._percent(commuter.get("on_time_pct")))}</dd></div>'
        f'<div><dt>Peruttuja junia</dt><dd>{cancelled}</dd></div>'
    )
    return (
        '<section class="tanaan-card"><h3>Junaliikenne (Junavahti)</h3>'
        f'<dl class="tanaan-facts">{rows}</dl>'
        f'<p class="tanaan-card__note"><a href="{junavahti.PATH}">Avaa koko Junavahti</a> · '
        f'<a href="{e(junavahti.SOURCE)}" rel="noopener noreferrer">Fintraffic / Digitraffic (CC BY 4.0)</a></p></section>'
    )


def render(now, eligible, edition, snapshot, train_result, current_services, page,
           article_path_fn, category_display_fn, time_html_fn, public=True,
           *, kunta_data_url=None, weather_url=None, js_url=None):
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError('Aware current time required')
    e = html.escape
    local = now.astimezone(HELSINKI)
    today = local.date()
    iso_week = local.isocalendar().week
    date_sentence = f'{WEEKDAYS[today.weekday()]} {today.day}. {MONTHS[today.month - 1]} {today.year} · viikko {iso_week}'

    # 1. Calendar summary (today + next 14 days)
    cal_items = upcoming_calendar(today)
    today_events = [row for row in cal_items if row[0] == today]
    next_events = [row for row in cal_items if row[0] > today]

    cal_parts = []
    if today_events:
        rows = ''.join(
            f'<li><strong>Tänään {_fi_date(d)}:</strong> <a href="{e(path)}">{e(summary)}</a></li>'
            for d, summary, path in today_events
        )
        cal_parts.append(f'<ul class="tanaan-cal-list tanaan-cal-list--today">{rows}</ul>')
    if next_events:
        rows = ''.join(
            f'<li><time datetime="{d.isoformat()}">{_fi_short_date(d)}</time> · '
            f'<a href="{e(path)}">{e(summary)}</a></li>'
            for d, summary, path in next_events
        )
        cal_parts.append(
            f'<h3>Seuraavat {CALENDAR_WINDOW_DAYS} päivää</h3>'
            f'<ul class="tanaan-cal-list">{rows}</ul>'
        )
    if not cal_parts:
        cal_parts.append(
            f'<p>Seuraavan {CALENDAR_WINDOW_DAYS} päivän aikana ei ole kalenterin pyhäpäiviä tai '
            'Kelan yleisiä maksupäiviä. Katso koko vuosi '
            '<a href="/oppaat/pyhapaivat-2027/">Arkipyhät 2027</a>- ja '
            '<a href="/oppaat/kelan-maksupaivat-2026-2027/">Kelan maksupäivät</a> -oppaista.</p>'
        )

    # 2. Päivän pääkohdat (Edition + newest reviewed stories within 48h)
    by_id = {job['id']: (job, packet, draft) for job, packet, draft, _review in eligible}
    recent_48h = [
        (job, packet, draft) for job, packet, draft, _review in eligible
        if timedelta(0) <= now - timestamp(job['created_at']) <= timedelta(hours=48)
    ]
    recent_ids = {job['id'] for job, _p, _d in recent_48h}

    highlights = []
    if edition and edition.change and edition.change[0] in by_id:
        job, _packet, draft = by_id[edition.change[0]]
        status = edition.change[1]
        label = 'Korjattu' if status['kind'] == 'corrected' else 'Päivitetty'
        highlights.append(
            '<div class="tanaan-highlight">'
            f'<p class="tanaan-highlight__label">{label} · {time_html_fn(status["at"])}</p>'
            f'<h3><a href="/{e(article_path_fn(job))}">{e(draft["title"])}</a></h3>'
            f'<p>{e(status["note"])}</p></div>'
        )
    if edition and edition.deadline and edition.deadline[0] in by_id:
        job, _packet, draft = by_id[edition.deadline[0]]
        dl_day = date.fromisoformat(edition.deadline[1])
        highlights.append(
            '<div class="tanaan-highlight">'
            f'<p class="tanaan-highlight__label">Määräpäivä <time datetime="{e(edition.deadline[1])}">{_fi_date(dl_day)}</time></p>'
            f'<h3><a href="/{e(article_path_fn(job))}">{e(draft["title"])}</a></h3>'
            f'<p>{e(draft["summary"])}</p></div>'
        )

    lead_html = ''
    shown_ids = set()
    if edition and edition.lead and edition.lead in recent_ids:
        job, _packet, draft = by_id[edition.lead]
        shown_ids.add(job['id'])
        lead_html = (
            '<div class="tanaan-lead">'
            f'<p class="tanaan-highlight__label">Pääuutinen · {e(listing_alerts.label(job) or category_display_fn(draft.get("category")))} · '
            f'Julkaistu {time_html_fn(job["created_at"])}</p>'
            f'<h3><a href="/{e(article_path_fn(job))}">{e(draft["title"])}</a></h3>'
            f'<p>{e(draft["summary"])}</p></div>'
        )

    story_rows = []
    for job, _packet, draft in recent_48h:
        if job['id'] in shown_ids:
            continue
        if len(story_rows) + (1 if lead_html else 0) >= MAX_RECENT_STORIES:
            break
        story_rows.append(
            '<li>'
            f'<span class="tanaan-story__meta">{e(listing_alerts.label(job) or category_display_fn(draft.get("category")))} · '
            f'Julkaistu {time_html_fn(job["created_at"])}</span>'
            f'<a class="tanaan-story__title" href="/{e(article_path_fn(job))}">{e(draft["title"])}</a>'
            '</li>'
        )

    if lead_html or story_rows:
        stories_html = (
            ''.join(highlights) + lead_html +
            (f'<ul class="tanaan-story-list">{"".join(story_rows)}</ul>' if story_rows else '') +
            '<p class="tanaan-more"><a href="/tuoreimmat/">Katso kaikki tuoreimmat uutiset</a></p>'
        )
    else:
        stories_html = (
            ''.join(highlights) +
            '<p>Viimeisen 48 tunnin aikana ei ole julkaistu uusia uutisia.</p>'
            '<p class="tanaan-more"><a href="/tuoreimmat/">Katso tuoreimmat uutiset arkistosta</a></p>'
        )

    # 3. Weather, markets & trains
    snapshot_grid = (
        '<div class="tanaan-grid">'
        + _weather_card()
        + _markets_card(snapshot, now)
        + _trains_card(train_result)
        + '</div>'
    )

    # 4. Current guides + tools (Oma kunta, RSS, .ics)
    guide_rows = ''.join(
        f'<li><a href="{e(entry.path)}">{e(entry.name)}</a>'
        f'<span class="tanaan-guide__summary">{e(entry.summary)}</span></li>'
        for entry in current_services[:10]
    )
    guides_html = (
        f'<ul class="tanaan-guide-list">{guide_rows}</ul>' if guide_rows
        else '<p><a href="/oppaat/">Selaa kaikkia oppaita</a>.</p>'
    )

    tools_html = (
        '<div class="tanaan-tools">'
        '<h3>Palvelut, RSS ja kalenterit</h3>'
        '<ul>'
        '<li><a href="/oma-kunta/">Oma kunta</a> – kunnallisvero 2027, sää, varoitukset, paikallisuutiset, oppaat ja junat omalle kunnallesi</li>'
        '<li><a href="/seuraa/">Seuraa Uutistenlukijaa</a> – kaikki RSS-syötteet, kalenterit ja Bluesky yhdellä sivulla</li>'
        '<li><a href="/oppaat/">Kaikki oppaat</a> – tapahtumat, pyhäpäivät ja arjen ohjeet</li>'
        '<li><a href="/rss.xml">Tilaa uutiset RSS-syötteenä</a></li>'
        '</ul>'
        '<p class="calendar-subscribe"><strong>Pyhäpäivät omaan kalenteriin:</strong> '
        '<a href="https://calendar.google.com/calendar/r?cid=webcal://uutistenlukija.fi/kalenteri/suomen-pyhapaivat.ics" rel="noopener">Google-kalenteri</a> · '
        '<a href="webcal://uutistenlukija.fi/kalenteri/suomen-pyhapaivat.ics">iPhone / Outlook</a> · '
        '<a href="/kalenteri/suomen-pyhapaivat.ics">.ics-tiedosto</a></p>'
        '<p class="calendar-subscribe"><strong>Kelan maksupäivät 2027 omaan kalenteriin:</strong> '
        '<a href="https://calendar.google.com/calendar/r?cid=webcal://uutistenlukija.fi/kalenteri/kelan-maksupaivat-2027.ics" rel="noopener">Google-kalenteri</a> · '
        '<a href="webcal://uutistenlukija.fi/kalenteri/kelan-maksupaivat-2027.ics">iPhone / Outlook</a> · '
        '<a href="/kalenteri/kelan-maksupaivat-2027.ics">.ics-tiedosto</a></p>'
        '</div>'
    )

    data_attrs = ''
    if kunta_data_url:
        data_attrs += f' data-url="{e(kunta_data_url)}"'
    if weather_url:
        data_attrs += f' data-weather-url="{e(weather_url)}"'
    oma_kunta_card = (
        f'<section id="tanaan-oma-kunta" class="tanaan-oma-kunta" aria-labelledby="tanaan-oma-kunta-title"{data_attrs}>'
        '<h2 id="tanaan-oma-kunta-title" class="visually-hidden">Oma kunta tänään</h2>'
        '<p class="tanaan-oma-kunta__prompt">Tallenna oma kuntasi nähdäksesi paikallisen sään, '
        'varoitukset, junat ja uutiset joka aamu <span aria-hidden="true">→</span> '
        '<a href="/oma-kunta/">Valitse oma kunta</a>.</p>'
        '</section>'
    )

    body = (
        '<article class="story single-article tanaan-page">'
        '<header><p class="article-kicker">Päivän kooste</p>'
        '<h1>Tänään</h1>'
        f'<p class="guide-updated"><time datetime="{today.isoformat()}">{e(date_sentence)}</time></p>'
        '<p class="lead">Päivän pääkohdat, tulevat pyhäpäivät ja Kelan maksupäivät, '
        'sää, markkinat, junaliikenteen täsmällisyys sekä ajankohtaiset oppaat yhdellä sivulla.</p>'
        '</header>'
        f'{oma_kunta_card}'
        '<section class="tanaan-section" aria-labelledby="tanaan-yhteenveto-title">'
        '<h2 id="tanaan-yhteenveto-title">Päivän yhteenveto ja kalenteri</h2>'
        f'{"".join(cal_parts)}</section>'
        '<section class="tanaan-section" aria-labelledby="tanaan-paakohdat-title">'
        '<h2 id="tanaan-paakohdat-title">Päivän pääkohdat</h2>'
        f'{stories_html}</section>'
        '<section class="tanaan-section" aria-labelledby="tanaan-luvut-title">'
        '<h2 id="tanaan-luvut-title">Sää, markkinat ja junat</h2>'
        f'{snapshot_grid}</section>'
        '<section class="tanaan-section" aria-labelledby="tanaan-oppaat-title">'
        '<h2 id="tanaan-oppaat-title">Ajankohtaiset oppaat nyt</h2>'
        f'{guides_html}{tools_html}</section>'
        '</article>'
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
                {'@type': 'ListItem', 'position': 2, 'name': 'Tänään', 'item': ORIGIN + PATH},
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
    extra_scripts = f'<script src="{e(js_url)}" defer></script>' if js_url else ''
    return page(
        TITLE, body, PATH if public else None, head_meta=meta,
        snapshot=snapshot, active_section=PATH, article_page=True,
        extra_scripts=extra_scripts,
    )
