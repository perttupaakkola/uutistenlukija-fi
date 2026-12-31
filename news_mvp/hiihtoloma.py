"""School term start in January and winter break (hiihtoloma) 2027 by municipality.

Data: data/hiihtoloma_2027.json, one row per town from its own page. Until the last schools are back
(START_ENDS) the guide answers "when does school start again"; after that it leads with the winter break.
Reread the pages with the engine's lomat_recheck.py; lomat_collect.py finds towns that are missing.
"""
import csv
import html
import io
import json
import re
import unicodedata
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from . import kansalaisopistot, kunnallisvero, wanhat
from .guide_ui import table_roles

DATA_PATH = Path(__file__).resolve().parents[1] / 'data/hiihtoloma_2027.json'
UPDATED = '2026-12-31'
CSV_NAME = 'hiihtoloma-2027.csv'
OPH_SOURCE = 'https://www.oph.fi/fi/uutiset/2026/koulujen-tyo-ja-loma-ajat-lukuvuonna-2026-2027'
START_ENDS = date(2027, 1, 11)
WEEK_DATES = {
    8: '22.–26.2.2027',
    9: '1.–5.3.2027',
    10: '8.–12.3.2027',
}


def load_data():
    return json.loads(DATA_PATH.read_text(encoding='utf-8'))


def _name_key(row):
    return row['kunta'].lower().translate(str.maketrans({'å': '{', 'ä': '|', 'ö': '}'}))


def _anchor(name):
    ascii_value = unicodedata.normalize('NFKD', name).encode('ascii', 'ignore').decode()
    return re.sub(r'[^a-z0-9]+', '-', ascii_value.lower()).strip('-')


def _integer(value):
    return format(value, ',').replace(',', ' ')


def _pct(part, whole):
    value = (Decimal(part) * Decimal(100) / Decimal(whole)).quantize(
        Decimal('0.1'), rounding=ROUND_HALF_UP)
    return format(value, '.1f').replace('.', ',')


def places():
    return tuple(row['kunta'] for row in sorted(load_data(), key=_name_key))


def _population_stats(rows):
    municipal = kunnallisvero.load_data()
    by_code = {row['kuntanumero']: row for row in municipal}
    total_finland = sum(row['asukasluku'] for row in municipal)
    covered = 0
    weeks = {}
    for week in (8, 9, 10):
        subset = sorted((r for r in rows if r['viikko'] == week), key=_name_key)
        pop = 0
        for row in subset:
            ref = by_code[row['kuntanumero']]
            if ref['kunta'] != row['kunta'] or ref['asukasluku'] != row['asukasluku']:
                raise ValueError(f'Population mismatch for {row["kunta"]}')
            pop += ref['asukasluku']
        covered += pop
        weeks[week] = {'rows': subset, 'count': len(subset), 'population': pop}
    for week in weeks.values():
        week['share'] = _pct(week['population'], covered)
    return total_finland, covered, weeks


def _source_link(row):
    return (f'<a href="{html.escape(row["lahde_url"])}" rel="noopener noreferrer">'
            f'{html.escape(row["lahde_nimi"])}</a>')


def _day(value):
    return re.sub(r'\.2027$', '.', value)


def _lookup(rows, path, starting, dances, courses):
    ordered = sorted(rows, key=_name_key)
    options = ''.join(
        f'<option value="{_anchor(row["kunta"])}">'
        f'{html.escape(row["kunta"])} ('
        + (f'koulu {_day(row["kevat_alkaa"])}, loma ' if starting else '') + f'vko {row["viikko"]})</option>'
        for row in ordered)
    links = ''.join(
        f'<li><a href="#{_anchor(row["kunta"])}">{html.escape(row["kunta"])}</a></li>'
        for row in ordered)
    return (
        '<nav class="guide-town-jump guide-lookup" aria-label="Hae oma kunta">'
        '<div id="guide-picker" hidden>'
        '<label for="guide-town">Valitse kunta</label> '
        f'<select id="guide-town" autocomplete="off">{options}</select> '
        '<button type="button" id="guide-go">Siirry</button>'
        '</div>'
        '<ul>'
        '<li><a href="#viikko-8">Viikko 8 (22.–26.2.)</a></li>'
        '<li><a href="#viikko-9">Viikko 9 (1.–5.3.)</a></li>'
        '<li><a href="#viikko-10">Viikko 10 (8.–12.3.)</a></li>'
        f'<li><a href="#kaikki-kunnat">Kaikki {len(ordered)} kuntaa (A–Ö)</a></li>'
        + ('<li><a href="#wanhojen-tanssit">Wanhojen tanssit ja penkkarit 2027</a></li>' if dances else '')
        + ('<li><a href="#kansalaisopistot">Kansalaisopistojen ilmoittautuminen, kevät 2027</a></li>' if courses else '') +
        '</ul>'
        f'<details><summary>Kaikki {len(ordered)} kuntaa (A–Ö)</summary>'
        f'<ul>{links}</ul></details>'
        '</nav>'
        f'<p><a href="{path}{CSV_NAME}" download>Lataa data (CSV)</a></p>'
    )


def _summary_table(total_count, covered_pop, weeks):
    headers = ('Lomaviikko', 'Ajankohta', 'Kunnat', 'Asukkaat ja osuus')
    body = []
    for week in (8, 9, 10):
        info = weeks[week]
        body.append(
            f'<tr><th scope="row"><a href="#viikko-{week}">Viikko {week}</a></th>'
            f'<td>{WEEK_DATES[week]}</td>'
            f'<td>{info["count"]}</td>'
            f'<td>{_integer(info["population"])} ({info["share"]} %)</td></tr>'
        )
    body.append(
        f'<tr><th scope="row">Yhteensä aineistossa</th>'
        f'<td>22.2.–12.3.2027</td>'
        f'<td>{total_count}</td>'
        f'<td>{_integer(covered_pop)} (100,0 %)</td></tr>'
    )
    return (
        '<div class="guide-summary-table guide-lookup value-table" tabindex="0" role="region" '
        'aria-label="Hiihtolomaviikkojen väestöjakauma 2027">'
        '<table><caption>Tarkistettujen kuntien väestöjakauma hiihtolomaviikoittain 2027</caption>'
        '<thead><tr>' + ''.join(f'<th scope="col">{h}</th>' for h in headers) +
        '</tr></thead><tbody>' + ''.join(body) + '</tbody></table></div>'
    )


def _region_names(rows):
    """"Uusimaa: Askola, Espoo ..." one line per region; every town's source link is in the A-Z table."""
    regions = {}
    for row in sorted(rows, key=_name_key):
        regions.setdefault(row['maakuntanumero'], []).append(row['kunta'])
    return '<ul>' + ''.join(
        f'<li><strong>{html.escape(kunnallisvero.REGIONS[number])}</strong>: {html.escape(", ".join(names))}</li>'
        for number, names in sorted(regions.items())) + '</ul>'


def _join(names):
    return names[0] if len(names) == 1 else ', '.join(names[:-1]) + ' ja ' + names[-1]


def _different_week(rows):
    """Towns whose winter break is in another week than most of their region's."""
    regions = {}
    for row in sorted(rows, key=_name_key):
        regions.setdefault(row['maakuntanumero'], []).append(row)
    items = ''
    for number, towns in sorted(regions.items()):
        usual = max((8, 9, 10), key=lambda w: sum(r['viikko'] == w for r in towns))
        for week in (8, 9, 10):
            names = [r['kunta'] for r in towns if r['viikko'] == week]
            if week != usual and names:
                items += (f'<li><strong>{html.escape(kunnallisvero.REGIONS[number])}</strong>: {html.escape(_join(names))} '
                          f'{"lomailee" if len(names) == 1 else "lomailevat"} viikolla {week} ({WEEK_DATES[week]}), '
                          f'muut maakunnan tarkistetut kunnat viikolla {usual}.</li>')
    return f'<ul>{items}</ul>'


def _full_table(rows):
    headers = ('Kunta', 'Maakunta', 'Viikko', 'Talviloma 2027', 'Kevätlukukausi alkaa', 'Lähde')
    body = []
    for row in sorted(rows, key=_name_key):
        region = kunnallisvero.REGIONS[row['maakuntanumero']]
        body.append(
            f'<tr id="{_anchor(row["kunta"])}">'
            f'<th scope="row">{html.escape(row["kunta"])}</th>'
            f'<td>{html.escape(region)}</td>'
            f'<td>Vko {row["viikko"]}</td>'
            f'<td>{html.escape(row["talviloma"])}</td>'
            f'<td>{html.escape(row["kevat_alkaa"])}</td>'
            f'<td>{_source_link(row)}</td></tr>'
        )
    caption = f'Kaikkien {len(rows)} tarkistetun kunnan talvilomat ja kevätlukukauden alku 2027'
    return (
        '<div id="kaikki-kunnat" class="guide-summary-table holiday-table" tabindex="0" role="region" '
        f'aria-label="{html.escape(caption)}">'
        + table_roles(f'<table><caption>{html.escape(caption)}</caption>'
                      '<thead><tr>' + ''.join(f'<th scope="col">{h}</th>' for h in headers) +
                      '</tr></thead><tbody>' + ''.join(body) + '</tbody></table>') + '</div>'
    )


def csv_data(rows):
    output = io.StringIO(newline='')
    writer = csv.writer(output, delimiter=';', lineterminator='\n')
    writer.writerow(('kunta', 'kuntanumero', 'maakuntanumero', 'maakunta', 'asukasluku',
                     'viikko', 'talviloma_2027', 'kevat_alkaa', 'lukuvuosi_paattyy',
                     'lahde_nimi', 'lahde_url'))
    for row in sorted(rows, key=_name_key):
        writer.writerow((
            row['kunta'],
            f'{row["kuntanumero"]:03d}',
            f'{row["maakuntanumero"]:02d}',
            kunnallisvero.REGIONS[row['maakuntanumero']],
            row['asukasluku'],
            row['viikko'],
            row['talviloma'],
            row['kevat_alkaa'],
            row['lukuvuosi_paattyy'],
            row['lahde_nimi'],
            row['lahde_url'],
        ))
    return output.getvalue()


def guide(path, origin, now):
    rows = load_data()
    starting = now.date() <= START_ENDS
    dances = now.date() <= wanhat.LAST_DAY
    courses = now.date() <= kansalaisopistot.LAST_DAY
    total_finland, covered_pop, weeks = _population_stats(rows)
    covered_share = _pct(covered_pop, total_finland)
    w8, w9, w10 = weeks[8], weeks[9], weeks[10]
    starts = {day: [r['kunta'] for r in sorted(rows, key=_name_key) if r['kevat_alkaa'] == day]
              for day in ('4.1.2027', '7.1.2027', '8.1.2027', '11.1.2027')}
    if sum(map(len, starts.values())) != len(rows):
        raise ValueError('Unlisted first school day')
    early = _join(starts['4.1.2027'])
    region = {r['kunta']: r['maakuntanumero'] for r in rows}
    late = _join([t for t in starts['11.1.2027'] if region[t] == 6])  # Pirkanmaa
    late_elsewhere = [t for t in starts['11.1.2027'] if region[t] != 6]
    if late_elsewhere != ['Luoto']:
        raise ValueError('Name every town outside Pirkanmaa that starts on 11 January')

    title = (f'Hiihtoloma 2027 kunnittain: Helsinki, Tampere, Oulu ja '
             f'{len(rows) - 3} muuta kuntaa – viikko 8, 9 vai 10?')
    breaks = (f'Hiihtoloma on viikolla 8 (22.–26.2.2027) muun muassa Helsingissä, Espoossa, Vantaalla, Turussa ja Porissa, '
              'viikolla 9 (1.–5.3.2027) Tampereella, Jyväskylässä, Lahdessa ja Vaasassa ja viikolla 10 (8.–12.3.2027) '
              'Oulussa, Kuopiossa, Joensuussa ja Rovaniemellä.')
    begin = lambda day: 'alkavat' if now.date() <= date(2027, 1, day) else 'alkoivat'
    if starting:
        description = (
            'Ensimmäinen koulupäivä joululoman jälkeen: useimmissa kunnissa to 7.1.2027, Tampereen seudulla ma 11.1., '
            f'Mikkelissä ma 4.1. Päivät ja hiihtolomaviikot {len(rows)} kunnasta kuntien omilta sivuilta.')
        answer = (
            f'Koulut {begin(7)} joululoman jälkeen useimmissa kunnissa torstaina 7.1.2027, loppiaisen jälkeisenä päivänä. '
            f'Maanantaina 4.1. koulut {begin(4)} jo näissä kunnissa: {early}. '
            f'Vasta maanantaina 11.1. ne {begin(11)} Tampereella ja 12 muussa Pirkanmaan kunnassa ({late.replace("Tampere, ", "")}) sekä Luodossa Pohjanmaalla. {breaks}')
    else:
        description = (
            f'Tarkistetut hiihtolomat 2027 {len(rows)} kunnasta ({covered_share} % suomalaisista). '
            'Vko 8 (22.–26.2.): Helsinki, Espoo, Turku. Vko 9 (1.–5.3.): Tampere, Jyväskylä, Lahti. '
            'Vko 10 (8.–12.3.): Oulu, Kuopio, Rovaniemi. Kuntahaku ja CSV.')
        answer = (f'{breaks} Listalla on {len(rows)} kuntaa, joissa asuu {covered_share} % suomalaisista. '
                  'Lukuvuoden viimeinen koulupäivä: lauantai 5.6.2027.')

    distribution_html = (
        f'<p>{len(rows)} tarkistetussa kunnassa asuu {_integer(covered_pop)} ihmistä eli {covered_share} % '
        f'Suomen {_integer(total_finland)} asukkaasta. Heistä {w8["share"]} % asuu kunnissa, joiden koulut '
        f'lomailevat viikolla 8, {w9["share"]} % viikon 9 kunnissa ja {w10["share"]} % viikon 10 kunnissa.</p>' +
        _summary_table(len(rows), covered_pop, weeks)
    )

    week_blocks = []
    for week in (8, 9, 10):
        info = weeks[week]
        heading = (f'Viikko {week} ({WEEK_DATES[week]}) – {info["count"]} kuntaa, '
                   f'{_integer(info["population"])} asukasta ({info["share"]} %)')
        note = ('<p>Viikon 10 jälkeen pääsiäiseen (26.–29.3.2027) on enää kaksi viikkoa.</p>' if week == 10 else '')
        week_blocks.append(
            f'<section><h3 id="viikko-{week}">{html.escape(heading)}</h3>{note}' +
            _region_names(info['rows']) + '</section>'
        )

    full_html = (
        f'<p>Kaikki {len(rows)} tarkistettua kuntaa aakkosjärjestyksessä (A–Ö). '
        'Lähde-sarakkeen linkki vie kunnan tai koulun omalle sivulle tai Opetushallituksen koosteeseen.</p>' +
        _full_table(rows)
    )

    christmas_html = (
        '<ul>'
        f'<li><strong>Ma 4.1.2027</strong> ({len(starts["4.1.2027"])} kuntaa): {html.escape(early)}. '
        'Loppiainen ke 6.1.2027: vapaapäivä.</li>'
        f'<li><strong>To 7.1.2027</strong> ({len(starts["7.1.2027"])} kuntaa): muun muassa Helsinki, Espoo, Vantaa, Oulu, '
        'Turku, Jyväskylä, Kuopio, Lahti, Pori, Joensuu, Lappeenranta, Vaasa, Seinäjoki ja Rovaniemi.</li>'
        f'<li><strong>Pe 8.1.2027</strong>: {html.escape(_join(starts["8.1.2027"]))}. Torstai 7.1.: opettajien koulutuspäivä.</li>'
        f'<li><strong>Ma 11.1.2027</strong> ({len(starts["11.1.2027"])} kuntaa): Pirkanmaalla {html.escape(late)}, Pohjanmaalla Luoto.</li>'
        '</ul>'
        '<p>Päivät koskevat peruskouluja. Lukion, ammattioppilaitoksen tai esiopetuksen alku voi olla eri päivänä '
        '(esimerkiksi Pälkäne: esiopetus to 7.1., koulut ma 11.1.). '
        '<a href="#kaikki-kunnat">Kaikkien kuntien alkamispäivät</a> ovat A–Ö-taulukossa.</p>'
    )

    spring_holidays_html = (
        '<ul>'
        '<li><strong>Loppiainen</strong>: ke 6.1.2027</li>'
        '<li><strong>Pääsiäinen</strong>: pitkäperjantai 26.3. ja 2. pääsiäispäivä ma 29.3.2027</li>'
        '<li><strong>Vappu</strong>: la 1.5.2027</li>'
        '<li><strong>Helatorstai</strong>: to 6.5.2027</li>'
        '<li><strong>Lukuvuoden päätös</strong>: la 5.6.2027 (Ahvenanmaalla ti 8.6.)</li>'
        '</ul>'
        '<p>Lukuvuodessa 2026–2027 on Opetushallituksen mukaan 189 koulupäivää. '
        'Monet kunnat antavat helatorstain jälkeisen perjantain (7.5.2027) vapaaksi, mutta '
        'käytäntö vaihtelee kunnittain.</p>'
    )

    sources_html = (
        f'<p>Tiedot on luettu 18.–27.12.2026 <a href="{OPH_SOURCE}" '
        'rel="noopener noreferrer">Opetushallituksen lukuvuoden 2026–2027 koosteesta</a> '
        'ja kuntien ja koulujen omilta verkkosivuilta. Kunkin kunnan oma lähdelinkki '
        'on taulukoissa kunnan rivillä. Väestöosuudet on laskettu yhdistämällä kunnat '
        'kuntien väestövertailuaineistoon (<a href="/oppaat/kunnallisvero-2027/">kunnallisvero '
        '2027 -aineiston</a> asukasluvut, 308 kuntaa, yhteensä '
        f'{_integer(total_finland)} asukasta).</p>'
        f'<p><a href="{path}{CSV_NAME}" download>Lataa data (CSV)</a>. '
        f'CSV sisältää kaikki {len(rows)} tarkistettua kuntaa, kunta- ja maakuntakoodit, '
        'maakuntien nimet, asukasluvut, talvilomaviikon, päivämäärät sekä lähdeosoitteen. '
        'Erotin on puolipiste (UTF-8). Aineisto on julkista viranomaistietoa.</p>'
    )

    limits_html = (
        f'<p>Taulukot koskevat peruskouluja {len(rows)} tarkistetussa kunnassa ({covered_share} % '
        'Suomen väestöstä). Jos oma kuntasi puuttuu taulukosta, tarkista talvilomaviikko kunnan '
        'verkkosivuilta tai Wilmasta. Esiopetuksen, lukioiden, ammatillisten oppilaitosten ja '
        'yksityiskoulujen lomat voivat poiketa kunnan peruskoulujen ajoista, ja kunnan oma päätös '
        'ratkaisee aina. Varhaiskasvatus eli päiväkodit eivät pidä koululomia, mutta ne voivat '
        'kysyä lomaviikkojen hoidontarpeesta etukäteen.</p>'
    )

    term_start = ('Joululoma 2026 ja kevätlukukauden alku: milloin koulu alkaa tammikuussa 2027?', christmas_html)
    lookup = ('Hae oma kunta', _lookup(rows, path, starting, dances, courses))
    enrolment = ((kansalaisopistot.SECTION, kansalaisopistot.section(now)),) if courses else ()
    sections = (
        *((term_start, lookup, *enrolment) if starting else (lookup,)),
        ('Hiihtoloma 2027 viikoittain', ''.join(week_blocks)),
        *(((wanhat.SECTION, wanhat.section()),) if dances else ()),
        *(() if starting else enrolment),
        ('Mitkä kunnat poikkeavat oman alueensa hiihtolomasta?', _different_week(rows)),
        ('Millä viikolla useimmat suomalaiset pitävät hiihtoloman 2027?', distribution_html),
        (f'Kaikkien {len(rows)} kunnan hiihtolomat 2027 (A–Ö)', full_html),
        *(() if starting else (term_start,)),
        ('Mitkä muut vapaapäivät kouluissa on keväällä 2027?', spring_holidays_html),
        ('Lähteet ja ladattava aineisto', sources_html),
        ('Mitä tästä ei voi päätellä?', limits_html),
    )

    source_urls = [OPH_SOURCE, *sorted({r['lahde_url'] for r in rows if r['lahde_url'] != OPH_SOURCE})]
    article = {
        '@context': 'https://schema.org',
        '@type': 'Article',
        'headline': title,
        'description': description,
        'inLanguage': 'fi',
        'dateModified': UPDATED,
        'mainEntityOfPage': origin + path,
        'author': {'@type': 'Organization', 'name': 'Uutistenlukija', 'url': origin + '/'},
    }
    dataset = {
        '@context': 'https://schema.org',
        '@type': 'Dataset',
        'name': f'Suomen kuntien hiihtolomat 2027 ({len(rows)} kuntaa)',
        'description': description,
        'url': origin + path,
        'dateModified': UPDATED,
        'inLanguage': 'fi',
        # We compiled the table; the municipalities' own pages are its sources (isBasedOn).
        'creator': {'@type': 'Organization', 'name': 'Uutistenlukija', 'url': origin + '/'},
        'isBasedOn': source_urls,
        'temporalCoverage': '2026/2027',
        'spatialCoverage': 'Suomi',
        'distribution': {
            '@type': 'DataDownload',
            'encodingFormat': 'text/csv',
            'contentUrl': origin + path + CSV_NAME,
        },
    }
    return dict(
        path=path,
        title=title,
        description=description,
        answer=answer,
        source=OPH_SOURCE,
        source_label=f'Opetushallitus ja {len(rows)} kuntaa: koulujen työ- ja loma-ajat 2026–2027',
        updated=UPDATED,
        sections=sections,
        downloads={CSV_NAME: csv_data(rows)},
        structured_data=(article, dataset),
        related=(
            ('/oppaat/pyhapaivat-2027/', 'Arkipyhät 2027 ja pitkät viikonloput'),
            ('/oppaat/paasiainen-2027/', 'Pääsiäinen 2027: pitkäperjantai ja pääsiäispyhät'),
            ('/oppaat/laskettelukausi-2026-2027/', 'Laskettelukausi 2026–2027'),
            ('/oppaat/talvirenkaat-2026/', 'Talvirenkaat 2026: milloin ne pitää vaihtaa?'),
            ('/oppaat/kunnallisvero-2027/', 'Kunnallisvero 2027: kaikkien kuntien veroprosentit'),
            ('/categories/kotimaa/', 'Kotimaan uutiset'),
        ),
    )
