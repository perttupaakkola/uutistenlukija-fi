"""School winter break (hiihtoloma) 2027 guide and CSV projected from verified official data."""
import csv
import html
import io
import json
import re
import unicodedata
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

from . import kunnallisvero
from .guide_ui import table_roles

DATA_PATH = Path(__file__).resolve().parents[1] / 'data/hiihtoloma_2027.json'
UPDATED = '2026-12-18'
CSV_NAME = 'hiihtoloma-2027.csv'
OPH_SOURCE = 'https://www.oph.fi/fi/uutiset/2026/koulujen-tyo-ja-loma-ajat-lukuvuonna-2026-2027'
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


def _lookup(rows, path):
    ordered = sorted(rows, key=_name_key)
    options = ''.join(
        f'<option value="{_anchor(row["kunta"])}">'
        f'{html.escape(row["kunta"])} (vko {row["viikko"]})</option>'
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


def _week_table(week, rows):
    headers = ('Kunta', 'Maakunta', 'Kevätlukukausi alkaa', 'Lähde')
    body = []
    for row in rows:
        region = kunnallisvero.REGIONS[row['maakuntanumero']]
        body.append(
            f'<tr><th scope="row">{html.escape(row["kunta"])}</th>'
            f'<td>{html.escape(region)}</td>'
            f'<td>{html.escape(row["kevat_alkaa"])}</td>'
            f'<td>{_source_link(row)}</td></tr>'
        )
    caption = f'Viikon {week} ({WEEK_DATES[week]}) talvilomakunnat ({len(rows)} kuntaa)'
    return (
        '<div class="guide-summary-table pair-table" tabindex="0" role="region" '
        f'aria-label="{html.escape(caption)}">'
        + table_roles(f'<table><caption>{html.escape(caption)}</caption>'
                      '<thead><tr>' + ''.join(f'<th scope="col">{h}</th>' for h in headers) +
                      '</tr></thead><tbody>' + ''.join(body) + '</tbody></table>') + '</div>'
    )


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


def guide(path, origin):
    rows = load_data()
    total_finland, covered_pop, weeks = _population_stats(rows)
    covered_share = _pct(covered_pop, total_finland)
    w8, w9, w10 = weeks[8], weeks[9], weeks[10]

    standard_spring = [r for r in rows if r['kevat_alkaa'] == '7.1.2027']
    tampere_spring = sorted((r for r in rows if r['kevat_alkaa'] == '11.1.2027'), key=_name_key)
    early_spring = sorted((r for r in rows if r['kevat_alkaa'] == '4.1.2027'), key=_name_key)
    tampere_pop = sum(r['asukasluku'] for r in tampere_spring)
    early_pop = sum(r['asukasluku'] for r in early_spring)
    tampere_names = ', '.join(r['kunta'] for r in tampere_spring)
    early_names = ', '.join(r['kunta'] for r in early_spring)

    title = (f'Hiihtoloma 2027 kunnittain: Helsinki, Tampere, Oulu ja '
             f'{len(rows) - 3} muuta kuntaa – viikko 8, 9 vai 10?')
    description = (
        f'Tarkistetut hiihtolomat 2027 {len(rows)} kunnasta ({_integer(covered_pop)} asukasta, '
        f'{covered_share} % Suomen väestöstä). Vko 8 (22.–26.2.) {w8["share"]} %, '
        f'vko 9 (1.–5.3.) {w9["share"]} %, vko 10 (8.–12.3.) {w10["share"]} %. '
        'Kuntahaku, poikkeukset ja CSV.'
    )
    answer = (
        f'Hiihtoloma 2027 jakautuu viikoille 8, 9 ja 10. Aineistossa on {len(rows)} virallisista '
        f'lähteistä tarkistettua kuntaa, joissa asuu {_integer(covered_pop)} suomalaista '
        f'({covered_share} % Suomen {_integer(total_finland)} asukkaasta). '
        f'Yli puolet aineiston väestöstä ({_integer(w8["population"])} asukasta, {w8["share"]} %) '
        f'lomailee jo viikolla 8 (22.–26.2.2027): muun muassa Helsinki, Espoo, Vantaa, Turku, Pori '
        f'ja Riihimäki. Viikolla 9 (1.–5.3.2027) lomailee {w9["count"]} kuntaa ja '
        f'{_integer(w9["population"])} asukasta ({w9["share"]} %), mukaan lukien Tampere, Jyväskylä, '
        f'Lahti, Hämeenlinna, Vaasa ja Mikkeli. Viikolla 10 (8.–12.3.2027) lomailee {w10["count"]} '
        f'kuntaa ja {_integer(w10["population"])} asukasta ({w10["share"]} %), muun muassa Oulu, '
        'Kuopio, Joensuu, Kajaani ja Rovaniemi. Kevätlukukauden alku useimmissa kunnissa: torstai '
        '7.1.2027. Lukuvuoden viimeinen koulupäivä: lauantai 5.6.2027.'
    )

    distribution_html = (
        f'<p>Kun {len(rows)} tarkistetun kunnan hiihtolomaviikot yhdistetään kuntien väestötietoihin '
        f'({_integer(covered_pop)} asukasta eli {covered_share} % Suomen {_integer(total_finland)} '
        'asukkaasta), lomakuormitus painottuu selvästi ensimmäiselle viikolle: yli puolet '
        f'({w8["share"]} %) aineiston väestöstä pitää talviloman jo viikolla 8. '
        f'Viikolla 9 lomailee {w9["share"]} % ja viikolla 10 enää {w10["share"]} % aineiston '
        'väestöstä. Siksi Lapin yöjunat, lennot ja eteläisimmät hiihtokeskukset ruuhkautuvat '
        'voimakkaimmin jo helmikuun lopulla.</p>' +
        _summary_table(len(rows), covered_pop, weeks)
    )

    exceptions_html = (
        '<ul>'
        '<li><strong>Riihimäki lomailee viikolla 8 (22.–26.2.2027)</strong>, vaikka muut '
        'tarkistetut Kanta-Hämeen kunnat (Forssa, Hämeenlinna ja Janakkala) pitävät talviloman '
        'viikolla 9 (1.–5.3.2027).</li>'
        f'<li><strong>Tampereen seutu aloittaa kevätlukukauden ma 11.1.2027</strong>: '
        f'{len(tampere_spring)} kuntaa ({html.escape(tampere_names)}; yhteensä '
        f'{_integer(tampere_pop)} asukasta) jatkaa joululomaa loppiaisen yli sunnuntaihin '
        '10.1.2027 asti tavallisen torstain 7.1.2027 sijaan.</li>'
        f'<li><strong>Mikkeli, Heinola ja Hollola aloittavat jo ma 4.1.2027</strong>: '
        f'{len(early_spring)} kuntaa ({html.escape(early_names)}; yhteensä '
        f'{_integer(early_pop)} asukasta) palaa kouluun ennen loppiaista, jolloin loppiainen '
        'ke 6.1.2027 jää yksittäiseksi vapaapäiväksi keskelle viikkoa.</li>'
        '</ul>'
    )

    week_blocks = []
    week_notes = {
        8: ('Pääkaupunkiseutu, Uusimaa, Varsinais-Suomi, Satakunta sekä Kanta-Hämeestä Riihimäki. '
            'Viikko 8 on väestöltään ylivoimaisesti suurin lomaviikko.'),
        9: ('Pirkanmaa, Keski-Suomi, Päijät-Häme, Kymenlaakso, Etelä-Karjala, Etelä-Savo, '
            'Pohjanmaa, Etelä-Pohjanmaa, Keski-Pohjanmaa sekä Kanta-Hämeestä Forssa, Hämeenlinna '
            'ja Janakkala.'),
        10: ('Pohjois-Pohjanmaa, Pohjois-Savo, Pohjois-Karjala, Kainuu ja Lappi. '
             'Viikon 10 jälkeen pääsiäiseen (26.–29.3.2027) on enää kaksi viikkoa.'),
    }
    for week in (8, 9, 10):
        info = weeks[week]
        heading = (f'Viikko {week} ({WEEK_DATES[week]}) – {info["count"]} kuntaa, '
                   f'{_integer(info["population"])} asukasta ({info["share"]} %)')
        week_blocks.append(
            f'<section><h3 id="viikko-{week}">{html.escape(heading)}</h3>'
            f'<p>{week_notes[week]}</p>' +
            _week_table(week, info['rows']) + '</section>'
        )

    full_html = (
        f'<p>Kaikki {len(rows)} tarkistettua kuntaa aakkosjärjestyksessä (A–Ö). '
        'Lähde-sarakkeen linkki vie suoraan kunnan omaan viralliseen lukuvuosisivuun tai '
        'Opetushallituksen koosteeseen.</p>' +
        _full_table(rows)
    )

    christmas_html = (
        '<p>Joulu osuu vuonna 2026 torstaille: jouluaatto on to 24.12., joulupäivä pe 25.12. ja '
        'tapaninpäivä la 26.12. Useimmissa kunnissa viimeinen koulupäivä ennen joulua on perjantai '
        '18.12. tai tiistai 22.12. Loppiainen ke 6.1.2027 on kaikille kouluille yhteinen '
        f'vapaapäivä.</p><p>Aineiston {len(rows)} kunnasta {len(standard_spring)} aloittaa '
        f'kevätlukukauden torstaina 7.1.2027, {len(tampere_spring)} Tampereen seudun kuntaa '
        f'({html.escape(tampere_names)}) maanantaina 11.1.2027 ja {len(early_spring)} kuntaa '
        f'({html.escape(early_names)}) jo maanantaina 4.1.2027.</p>'
    )

    spring_holidays_html = (
        '<ul>'
        '<li><strong>Loppiainen</strong>: ke 6.1.2027</li>'
        '<li><strong>Pääsiäinen</strong>: pitkäperjantai 26.3. ja 2. pääsiäispäivä ma 29.3.2027</li>'
        '<li><strong>Vappu</strong>: la 1.5.2027</li>'
        '<li><strong>Helatorstai</strong>: to 6.5.2027</li>'
        '<li><strong>Lukuvuoden päätös</strong>: la 5.6.2027</li>'
        '</ul>'
        '<p>Lukuvuodessa 2026–2027 on Opetushallituksen mukaan 189 koulupäivää. '
        'Monet kunnat antavat helatorstain jälkeisen perjantain (7.5.2027) vapaaksi, mutta '
        'käytäntö vaihtelee kunnittain.</p>'
    )

    sources_html = (
        f'<p>Tiedot on tarkistettu 18.12.2026 suoraan <a href="{OPH_SOURCE}" '
        'rel="noopener noreferrer">Opetushallituksen lukuvuoden 2026–2027 koosteesta</a> '
        'sekä kuntien omilta virallisilta .fi-verkkosivuilta. Kunkin kunnan oma lähdelinkki '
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

    sections = (
        ('Hae oma kunta', _lookup(rows, path)),
        ('Millä viikolla useimmat suomalaiset pitävät hiihtoloman 2027?', distribution_html),
        ('Mitkä kunnat poikkeavat oman alueensa hiihtolomasta tai joululomasta?', exceptions_html),
        ('Hiihtoloma 2027 viikoittain', ''.join(week_blocks)),
        (f'Kaikkien {len(rows)} kunnan hiihtolomat 2027 (A–Ö)', full_html),
        ('Joululoma 2026 ja kevätlukukauden alku: milloin koulu alkaa tammikuussa 2027?', christmas_html),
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
        'creator': {
            '@type': 'Organization',
            'name': 'Opetushallitus ja Suomen kunnat',
            'url': 'https://www.oph.fi/',
        },
        'license': 'Julkista viranomaistietoa.',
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
