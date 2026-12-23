"""Seuraa: popup-free, tracking-free follow hub for Uutistenlukija."""
import html
import json

from . import calendar_feed, seo

PATH = '/seuraa/'
ORIGIN = 'https://uutistenlukija.fi'
TITLE = 'Seuraa Uutistenlukijaa'
DESCRIPTION = (
    'Seuraa Uutistenlukijaa ilman tiliä tai ponnahdusikkunoita: päivän kooste klo 07.00 ja 16.30, '
    'Oma kunta, pää- ja osastokohtaiset RSS-syötteet, iCalendar-kalenterit ja Bluesky.'
)
BLUESKY_HANDLE = '@uutistenlukija.bsky.social'


def _rss_row(label, href, meta, feedback_id):
    e = html.escape
    full_url = ORIGIN + href
    return (
        '<li class="seuraa-rss-item">'
        '<div class="seuraa-rss-item__info">'
        f'<a class="seuraa-rss-item__link" href="{e(href)}">{e(label)}</a>'
        f'<span class="seuraa-rss-item__meta">{e(meta)}</span>'
        f'<code class="seuraa-rss-item__url">{e(full_url)}</code>'
        '</div>'
        '<div class="seuraa-rss-item__actions">'
        f'<button type="button" class="oma-kunta-btn seuraa-copy-btn" '
        f'data-rss-copy-url="{e(full_url)}" aria-describedby="{e(feedback_id)}" hidden>'
        'Kopioi osoite</button>'
        f'<span id="{e(feedback_id)}" class="seuraa-copy-feedback" role="status" aria-live="polite"></span>'
        '</div></li>'
    )


def render(populated_categories, page, public=True, snapshot=None):
    """Render the popup-free /seuraa/ follow hub."""
    e = html.escape
    cat_rows = ''.join(
        _rss_row(
            f'{display} (RSS)',
            f'/categories/{slug}/rss.xml',
            'Enintään 50 uusinta uutista',
            f'seuraa-rss-feedback-{slug}',
        )
        for slug, display, _count in populated_categories
    )
    categories_block = (
        '<h3>Osastojen RSS-syötteet</h3>'
        f'<ul class="seuraa-rss-list">{cat_rows}</ul>'
        if cat_rows else ''
    )

    holidays_ics = calendar_feed.PATH
    kela_ics = calendar_feed.KELA_PATH
    body = (
        '<article class="story single-article seuraa-page">'
        '<header><p class="article-kicker">Palvelu</p>'
        '<h1>Seuraa Uutistenlukijaa</h1>'
        '<p class="lead">Kaikki tavat seurata Uutistenlukijaa ilman käyttäjätiliä, '
        'ponnahdusikkunoita tai sähköpostilistaa: päivän kooste, Oma kunta, '
        'RSS-syötteet, kalenterisyötteet ja Bluesky.</p>'
        '</header>'
        '<section class="seuraa-section" aria-labelledby="seuraa-kooste-title">'
        '<h2 id="seuraa-kooste-title">Päivän rutiinit</h2>'
        '<div class="seuraa-grid">'
        '<section class="seuraa-card">'
        '<h3>Aamu- ja iltapäiväkooste</h3>'
        '<p>Päivän kooste päivittyy aamulla klo 07.00 ja iltapäivällä klo 16.30. '
        'Yhdellä sivulla ovat päivän pääuutiset, tulevat pyhäpäivät ja Kelan maksupäivät, '
        'sää, markkinat sekä junaliikenteen täsmällisyys.</p>'
        '<p class="seuraa-card__action"><a class="oma-kunta-btn oma-kunta-btn--primary" href="/tanaan/">Avaa Tänään-kooste</a></p>'
        '</section>'
        '<section class="seuraa-card">'
        '<h3>Oma kunta</h3>'
        '<p>Tallenna kotikuntasi suoraan selaimeesi ilman tiliä tai seurantaa. '
        'Näet kuntasi kunnallisveron 2027, alueellisen sään ja säävaroitukset, '
        'paikalliset uutiset, oppaat ja junien täsmällisyyden.</p>'
        '<p class="seuraa-card__action"><a class="oma-kunta-btn oma-kunta-btn--primary" href="/oma-kunta/">Valitse oma kunta</a></p>'
        '</section>'
        '</div></section>'
        '<section class="seuraa-section" aria-labelledby="seuraa-rss-title">'
        '<h2 id="seuraa-rss-title">RSS-syötteet</h2>'
        '<p>Tilaa uutiset suoraan haluamaasi RSS-lukijaan. Pääsyöte sisältää enintään 100 uusinta '
        'uutista ja jokaisen osaston syöte enintään 50 uusinta uutista.</p>'
        '<ul class="seuraa-rss-list">'
        + _rss_row('Kaikki uutiset (RSS)', '/rss.xml', 'Enintään 100 uusinta uutista', 'seuraa-rss-feedback-main')
        + '</ul>'
        + categories_block
        + '</section>'
        '<section class="seuraa-section" aria-labelledby="seuraa-kalenterit-title">'
        '<h2 id="seuraa-kalenterit-title">Kalenterisyötteet (iCalendar / .ics)</h2>'
        '<p>Lisää suomalaiset pyhäpäivät ja Kelan maksupäivät omaan kalenterisovellukseesi.</p>'
        '<div class="seuraa-grid">'
        '<section class="seuraa-card">'
        '<h3>Suomen pyhäpäivät ja liputuspäivät 2026–2027</h3>'
        '<p>Arkipyhät, liputuspäivät, hiihtolomat, eduskuntavaalit ja veronpalautukset 2026–2027. '
        'Jokaisessa merkinnässä on linkki vastaavaan oppaaseen.</p>'
        '<p class="calendar-subscribe">'
        f'<a href="https://calendar.google.com/calendar/r?cid=webcal://uutistenlukija.fi{e(holidays_ics)}" rel="noopener noreferrer">Google-kalenteri</a> · '
        f'<a href="webcal://uutistenlukija.fi{e(holidays_ics)}">iPhone / Outlook</a> · '
        f'<a href="{e(holidays_ics)}">.ics-tiedosto</a></p>'
        '</section>'
        '<section class="seuraa-card">'
        '<h3>Kelan maksupäivät 2027</h3>'
        '<p>Yleinen asumistuki, opintoraha, työeläke, eläkkeensaajan asumistuki, '
        'kansaneläke, elatustuki, takuueläke ja lapsilisä vuonna 2027.</p>'
        '<p class="calendar-subscribe">'
        f'<a href="https://calendar.google.com/calendar/r?cid=webcal://uutistenlukija.fi{e(kela_ics)}" rel="noopener noreferrer">Google-kalenteri</a> · '
        f'<a href="webcal://uutistenlukija.fi{e(kela_ics)}">iPhone / Outlook</a> · '
        f'<a href="{e(kela_ics)}">.ics-tiedosto</a></p>'
        '</section>'
        '</div></section>'
        '<section class="seuraa-section" aria-labelledby="seuraa-bluesky-title">'
        '<h2 id="seuraa-bluesky-title">Bluesky</h2>'
        '<div class="seuraa-card">'
        '<p>Julkaisemme uutispoiminnat ja korjausilmoitukset Blueskyssa. '
        'Voit seurata tiliä tai ilmoittaa havaitsemastasi virheestä suoraan Blueskyn kautta.</p>'
        f'<p class="seuraa-card__action"><a class="oma-kunta-btn" href="{e(seo.BLUESKY_PROFILE)}" '
        f'rel="me noopener noreferrer">{e(BLUESKY_HANDLE)} Blueskyssa</a></p>'
        '</div></section>'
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
                {'@type': 'ListItem', 'position': 2, 'name': 'Seuraa', 'item': ORIGIN + PATH},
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
    return page(
        TITLE, body, PATH if public else None, head_meta=meta,
        snapshot=snapshot, active_section=PATH, article_page=True,
    )
