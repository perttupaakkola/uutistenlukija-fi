"""Shop opening hours in English, 25.12.2026-1.1.2027, inside the Christmas guide.

On 24.12.2026 OpenAI's search showed our Finnish guide for the English questions although it had no English text.
Times come from the shops' own pages: S-group shops read 24.12., K-Citymarkets 2.-17.12. A test keeps the
Christmas Day and Boxing Day columns equal to the Finnish tables. None = the shop has not published that day.
"""
import html

from .christmas_smarket import SMARKET_ROWS

SHOWN_FROM = '2026-12-25T00:00:00+02:00'
SHOWN_UNTIL = '2027-01-02T00:00:00+02:00'
TITLE = 'In English: shops open on Christmas Day, Boxing Day and New Year’s Day 2026–2027'
ANCHOR = 'in-english'
JUMP = 'In English: shop opening hours'
HOK = 'https://hok-elanto.fi/artikkeli/joulun-ja-uuden-vuoden-aukioloajat-2026'
S, K = 'https://www.s-kaupat.fi/myymala/', 'https://www.k-ruoka.fi/kauppa/'
DAY = '24 h'
DAYS = {'suljettu': 'closed', DAY: 'open 24 h'}
# Place, shop, page, Christmas Day, Boxing Day, New Year's Eve, New Year's Day.
ROWS = (
    ('Helsinki', 'Prisma Itäkeskus, Prisma Kaari, Prisma Tripla', HOK, DAY, DAY, DAY, DAY),
    ('Helsinki', 'K-Citymarket Ruoholahti', K + 'k-citymarket-helsinki-ruoholahti/aukioloajat', DAY, DAY, DAY, DAY),
    ('Espoo', 'Prisma Olari', HOK, DAY, DAY, DAY, DAY),
    ('Vantaa', 'K-Citymarket Tammisto', K + 'k-citymarket-vantaa-tammisto/aukioloajat', DAY, DAY, DAY, DAY),
    ('Vantaa', 'Prisma Jumbo', S + 'prisma-jumbo/613761030', '10–21', '6–24', None, None),
    ('Tampere', 'Prisma Kaleva', S + 'prisma-kaleva/517609418', DAY, DAY, DAY, DAY),
    ('Tampere', 'Prisma Hämeenkatu, city centre', S + 'prisma-hameenkatu-tampere/726413330', '10–22', '9–24', '7–22', '9–24'),
    ('Turku', 'Prisma Tampereentie', S + 'prisma-tampereentie/512905688', DAY, DAY, DAY, DAY),
    ('Oulu', 'K-Citymarket Kaakkuri', K + 'k-citymarket-oulu-kaakkuri/aukioloajat', '12–18', '10–21', '7–21', '10–21'),
    ('Oulu', 'Prisma Raksila', S + 'prisma-raksila-oulu/516528759', 'suljettu', '10–22', '7–21', '10–22'),
    ('Jyväskylä', 'K-Citymarket Keljo', K + 'k-citymarket-jyvaskyla-keljo/aukioloajat', '10–21', '10–21', '8–21', '10–20'),
    ('Kuopio', 'K-Citymarket Päiväranta', K + 'k-citymarket-kuopio-paivaranta/aukioloajat', '9–20', '7–22', '7–22', '7–22'),
    ('Rovaniemi', 'S-market Talvitie', S + 's-market-talvitie/726407211', '9–22', '7–22', None, None),
    ('Rovaniemi', 'S-market Saarenkylä', S + 's-market-saarenkyla/720563139', '11–21', '9–22', '6.30–22', '9–22'),
    ('Rovaniemi', 'Prisma Rovaniemi', S + 'prisma-rovaniemi/552112880', 'suljettu', '9–23', '8–21', '10–21'),
    ('Levi area', 'S-market Kittilä, Kittilä village', S + 's-market-kittila/613757699', '11–19', '8–22', '7–22', '9–22'),
    ('Ylläs area', 'S-market Kolari', S + 's-market-kolari/644409864', '11–19', '9–21', '7–21', '9–21'),
    ('Muonio', 'S-market Muonio', S + 's-market-muonio/726522643', '11–19', '10–21', '8–21', '10–21'),
    ('Inari', 'Sale Inari', S + 'sale-inari/725917623', '11–19', '9–21', '9–21', '9–21'),
    ('Ivalo', 'S-market Ivalo', S + 's-market-ivalo/502098866', '11–19', '9–21', '7–21', '9–22'),
    ('Ruka', 'Sale Ruka', S + 'sale-ruka/517608261', '12–18', '12–18', None, None),
    ('Sodankylä', 'S-market Sodankylä', S + 's-market-sodankyla/590782637', '11–19', '9–22', '6.30–21', '9–22'),
)


def _hours(days):
    shown = [f'{label} {DAYS.get(hours, hours.replace(".", ":"))}'.replace(' ', '\N{NO-BREAK SPACE}')
             for label, hours in zip(('25 Dec', '26 Dec', '31 Dec', '1 Jan'), days) if hours is not None]
    later = ', '.join(shown[2:]) or '31 Dec and 1 Jan: see the shop’s page'
    return ', '.join(shown[:2]) + '<br>' + later


def section():
    link = '<a href="{}" rel="nofollow noopener">{}</a>'
    rows, always = [], {}
    for place, shop, url, *days in ROWS:
        if set(days) == {DAY}:
            always.setdefault(place, []).append(link.format(html.escape(url), html.escape(shop)))
        else:
            rows.append(f'<tr><th scope="row">{place}: {link.format(html.escape(url), html.escape(shop))}</th><td>{_hours(days)}</td></tr>')
    always = ''.join(f'<li>{place}: {" and ".join(shops)}</li>' for place, shops in always.items())
    opened = sum(row[3] not in ('suljettu', 'ei tietoa') for row in SMARKET_ROWS)
    return (
        '<ul><li><strong>Christmas Day, Friday 25 December:</strong> the quietest day of the year. All Alko and Lidl stores are '
        f'closed. Many supermarkets open for shorter hours: {opened} of the {len(SMARKET_ROWS)} S-market stores we checked are '
        'open. Several cities have no buses at all. In Helsinki the metro, trams and buses start at about 11:00 and local '
        'trains at about 7:00.</li>'
        '<li><strong>Boxing Day, Saturday 26 December:</strong> most supermarkets are open. Alko opens only the stores that are '
        'normally open on Sundays.</li>'
        '<li><strong>New Year’s Eve, Thursday 31 December:</strong> many shops close early. All Alko stores are open at least '
        'until 18:00.</li>'
        '<li><strong>New Year’s Day, Friday 1 January:</strong> most supermarkets are open with Sunday hours. Alko opens only the '
        'stores that are normally open on Sundays. In Helsinki the Sokos department stores are closed.</li></ul>'
        f'<p><strong>Open 24 hours every day, also on Christmas Day and New Year’s Day:</strong></p><ul>{always}</ul>'
        '<div class="guide-summary-table tree-table"><table><caption>Other supermarkets in cities and Lapland resorts</caption>'
        '<thead><tr><th scope="col">Place and shop</th><th scope="col">Opening hours</th></tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table></div>'
        '<p>Times are from the shops’ own pages, checked in December 2026; S-group shops (Prisma, S-market, Sale) on 24 December. '
        f'More: {link.format("https://www.alko.fi/en/services/shopping-alko-store/opening-hours", "Alko")}, '
        f'{link.format(HOK, "HOK-Elanto (Helsinki region, in Finnish)")}, '
        '<a href="#aukioloajat">hundreds of other shops by town (in Finnish)</a> and '
        '<a href="/oppaat/uudenvuoden-ilotulitukset-2026/#in-english">New Year’s Eve fireworks by town (in English)</a>.</p>')
