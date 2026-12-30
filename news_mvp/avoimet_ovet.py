"""Open days 2027 of upper secondary and vocational schools, read from the schools' own pages.

Data: data/avoimet_ovet_2027.json, one row per school (or campus), its events and the page that shows them;
an event with its own `url` is shown on another page than the row's. Past days leave the page by themselves.
Before a release run the engine's openday_collect.py (new dates) and openday_recheck.py (every date and clock
still on its page), then set `checked`.
"""
import csv
import html
import io
import json
import re
from datetime import date
from pathlib import Path

DATA = json.loads((Path(__file__).resolve().parent.parent / 'data/avoimet_ovet_2027.json').read_text(encoding='utf-8'))
UPDATED = DATA['checked']
CSV_NAME = 'avoimet-ovet-2027.csv'
DATES = 'https://opintopolku.fi/konfo/fi/sivu/tarkeita-paivamaaria-perusopetuksen-jalkeisen-koulutuksen-yhteishaussa'
WEEKDAYS = ('ma', 'ti', 'ke', 'to', 'pe', 'la', 'su')
KINDS = {'lukio': 'Lukiot', 'ammatillinen': 'Ammatillinen koulutus', 'messut': 'Koulutusmessut'}
PEAK_ENDS = date(2027, 1, 28)
EVERYONE = re.compile(r'avoimet ovet|ilta\b|info')  # open to every applicant, not one field's visit
MANY = 8  # A school with more visits than this gets one line; the fields and clocks are on its own page.


def rows():
    result = DATA['rows']
    if len({(r['kunta'], r['koulu']) for r in result}) != len(result):
        raise ValueError('School listed twice')
    return result


def _short(value):
    day = date.fromisoformat(value)
    return f'{WEEKDAYS[day.weekday()]} {day.day}.{day.month}.'


def _clock(event):
    if not event.get('klo'):
        return ''
    first, last = (re.sub(r'\.00$', '', event.get(key) or '') for key in ('klo', 'loppu'))
    return f' klo {first}' + (f'–{last}' if last else '')


def _link(url, text):
    return f'<a href="{html.escape(url)}" rel="noopener noreferrer">{html.escape(text)}</a>'


def anchor(town):
    return 'kunta-' + re.sub(r'[^a-z]+', '-', town.lower().translate(str.maketrans('åäö', 'aao'))).strip('-')


def _upcoming(today):
    result = []
    for row in rows():
        events = [e for e in row['tilaisuudet'] if e['pvm'] >= today.isoformat()]
        if events:
            result.append({**row, 'tilaisuudet': events})
    return result


def upcoming_towns(today):
    """Towns with a day still to come, and so with an anchor on the page."""
    return sorted({row['kunta'] for row in _upcoming(today)})


def _school(row):
    events = row['tilaisuudet']
    name = f'<strong>{_link(row["url"], row["koulu"])}</strong>'
    tail = ''
    if len(events) > MANY and row['laji'] == 'ammatillinen' and not all(EVERYONE.search(e['nimi']) for e in events):  # An evening for every applicant must not vanish into the summary.
        fields = [e for e in events if not EVERYONE.search(e['nimi'])]
        events = [e for e in events if EVERYONE.search(e['nimi'])]
        signup = ' Paikka varataan etukäteen.' if all('ilmoittautuminen' in e.get('huom', '') for e in fields) else ''
        tail = (f'{len(fields)} alakohtaista tutustumista {_short(fields[0]["pvm"])}–{_short(fields[-1]["pvm"])} '
                f'Alat ja kellonajat ovat oppilaitoksen sivulla.{signup}')
        if not events:
            return f'<li>{name}: {tail}</li>'
        tail = '. Lisäksi ' + tail
    elif len(events) > MANY:
        return (f'<li>{name}: {len(events)} esittelyä {_short(events[0]["pvm"])}–{_short(events[-1]["pvm"])} '
                'Kellonajat ovat koulun sivulla.</li>')
    groups = {}
    for event in events:  # The same event on several days is one entry: "avoimet ovet ke 13.1. klo 13 ja la 23.1. klo 10".
        groups.setdefault((event['nimi'], event.get('kenelle'), event.get('huom'), event.get('url')), []).append(event)
    parts = []
    for (title, audience, note, url), same in groups.items():
        days = [_short(e['pvm']) + _clock(e) for e in same]
        when = ' ja '.join(filter(None, (', '.join(days[:-1]), days[-1])))
        label = _link(url, title) if url else html.escape(title)
        extra = '; '.join(filter(None, (audience, note)))
        parts.append(f'{when} {label}' + (f' ({html.escape(extra)})' if extra else ''))
    return f'<li>{name}: ' + '; '.join(parts) + tail + '</li>'


def _towns(current):
    towns = {}
    for row in current:
        towns.setdefault(row['kunta'], []).append(row)
    if not towns:
        return '<p>Listalla ei ole enää tulevia avoimia ovia.</p>'
    options = ''.join(f'<option value="{anchor(t)}">{html.escape(t)}</option>' for t in towns)
    links = ''.join(f'<li><a href="#{anchor(t)}">{html.escape(t)}</a></li>' for t in towns)
    jump = ('<nav class="guide-town-jump guide-lookup" aria-label="Siirry kuntaan">'
            '<div id="guide-picker" hidden><label for="guide-town">Kunta</label> '
            f'<select id="guide-town" autocomplete="off">{options}</select> '
            '<button type="button" id="guide-go">Siirry</button></div>'
            f'<details><summary>Kaikki kunnat ({len(towns)})</summary><ul>{links}</ul></details></nav>')
    parts = []
    for town, schools in towns.items():
        body = ''
        for kind, label in KINDS.items():
            items = [_school(r) for r in schools if r['laji'] == kind]
            if items:
                body += f'<p>{label}</p><ul>{"".join(items)}</ul>'
        parts.append(f'<section id="{anchor(town)}"><h3>{html.escape(town)}</h3>{body}</section>')
    return jump + ''.join(parts)


def _by_day(current):
    days = {}
    for row in current:
        if row['laji'] == 'lukio' and len(row['tilaisuudet']) <= MANY:
            for event in row['tilaisuudet']:
                clocks = days.setdefault(event['pvm'], {}).setdefault((row['kunta'], row['koulu']), [])
                clock = re.sub(r'\.00$', '', event.get('klo') or '')
                if clock and clock not in clocks:
                    clocks.append(clock)
    items = ''
    for day, schools in sorted(days.items()):
        towns = {}
        for (town, school), clocks in schools.items():
            towns.setdefault(town, []).append(school + (f' klo {" ja ".join(clocks)}' if clocks else ''))
        items += (f'<li><strong>{_short(day)}</strong> ' + '; '.join(
            f'{html.escape(town)}: {html.escape(", ".join(names))}' for town, names in towns.items()) + '</li>')
    return f'<p>Kellonaika on tilaisuuden alku. Kohderyhmä ja ilmoittautuminen ovat kunnan kohdalla.</p><ul>{items}</ul>'


def csv_data():
    output = io.StringIO(newline='')
    writer = csv.writer(output, delimiter=';', lineterminator='\n')
    writer.writerow(('kunta', 'oppilaitos', 'tyyppi', 'paiva', 'alkaa', 'paattyy', 'tilaisuus', 'kenelle', 'huomautus', 'lahde'))
    for r in rows():
        for e in r['tilaisuudet']:
            writer.writerow((r['kunta'], r['koulu'], r['laji'], e['pvm'], e.get('klo', ''), e.get('loppu', ''), e['nimi'],
                             e.get('kenelle', ''), e.get('huom', ''), e.get('url') or r['url']))
    return output.getvalue()


def guide(path, origin, now):
    today = now.date()
    data, current = rows(), _upcoming(today)
    schools, towns = len({(r['kunta'], r['koulu']) for r in data}), len({r['kunta'] for r in data})
    title = 'Lukioiden ja ammattikoulujen avoimet ovet 2027 kunnittain'
    description = (f'Avoimet ovet ja esittelyillat tammi–maaliskuussa 2027: {towns} kuntaa. Espoon lukiot to 14.1. ja ti 19.1., '
                   'Tampereella useita la 23.1., Turun lukiot 12.–26.1. Päivät ja kellonajat koulujen omilta sivuilta.')
    answer = ('Useimmat lukiot ja ammattioppilaitokset esittäytyvät ysiluokkalaisille ja huoltajille 12.–28.1.2027. Espoon '
              'kaupungin lukioihin voi tutustua to 14.1. ja ti 19.1. klo 13.30 alkaen, Tampereella usealla lukiolla on '
              'avoimet ovet la 23.1., ja Turun lukioiden esittelyillat ovat 12.–26.1. Yhteishaku on 16.2.–16.3.2027.')
    if today > PEAK_ENDS:
        answer = ('Useimpien lukioiden ja ammattioppilaitosten avoimet ovet olivat 12.–28.1.2027. '
                  + ('Kunnittain-listassa ovat päivät, jotka ovat vielä tulossa.' if current else 'Listan kaikki päivät ovat ohi.')
                  + ' Kevään yhteishaku: 16.2.–16.3.2027.')
    checked = date.fromisoformat(UPDATED)
    sections = (
        ('Avoimet ovet ja esittelyillat kunnittain',
         f'<p>Listalla on {schools} oppilaitosta tai toimipistettä. Koulun nimi on linkki sivulle, jolta päivät on luettu. Ajat ovat vuotta 2027, ja menneet päivät poistuvat listalta. '
         f'<a href="{path}{CSV_NAME}" download>Lataa kaikki päivät taulukkona (CSV)</a></p>' + _towns(current)),
        ('Lukioiden avoimet ovet päivä kerrallaan', _by_day(current)),
        ('Milloin yhteishaku 2027 on?',
         '<ul><li><strong>Hakuaika</strong>: ti 16.2.2027 klo 8 – ti 16.3.2027 klo 15</li>'
         '<li><strong>Valintatulokset</strong>: aikaisintaan to 17.6.2027</li>'
         '<li><strong>Paikan vastaanotto</strong>: viimeistään to 1.7.2027</li></ul>'
         f'<p>Päivät ovat {_link(DATES, "Opintopolun")} ohjeesta.</p>'),
        ('Mitä jos oma koulu puuttuu?',
         f'<p>Päivät on luettu koulujen ja kuntien omilta sivuilta {checked.day}.{checked.month}.{checked.year}. Osa kouluista '
         'julkaisee päivänsä vasta tammikuussa, ja osa piti avoimet ovet jo marras–joulukuussa. Silloin koulun opinto-ohjaajalta '
         'voi kysyä omaa tutustumisaikaa. Moni tilaisuus vaatii ilmoittautumisen, ja sen hoitaa usein oma opinto-ohjaaja. '
         'Tarkista aika koulun sivulta ennen lähtöä.</p>'),
    )
    organisation = {'@type': 'Organization', 'name': 'Uutistenlukija', 'url': origin + '/'}
    article = {'@context': 'https://schema.org', '@type': 'Article', 'headline': title, 'description': description,
               'inLanguage': 'fi', 'dateModified': UPDATED, 'mainEntityOfPage': origin + path, 'author': organisation}
    dataset = {'@context': 'https://schema.org', '@type': 'Dataset', 'name': title, 'description': description,
               'url': origin + path, 'dateModified': UPDATED, 'inLanguage': 'fi', 'creator': organisation,
               'temporalCoverage': '2027-01/2027-03', 'spatialCoverage': 'Suomi',
               'distribution': {'@type': 'DataDownload', 'encodingFormat': 'text/csv', 'contentUrl': origin + path + CSV_NAME}}
    result = dict(path=path, title=title, description=description, answer=answer, source=DATES,
                  source_label='Opintopolku: yhteishaun päivät 2027',
                  sections=sections, downloads={CSV_NAME: csv_data()}, structured_data=(article, dataset),
                  related=(('/oppaat/koulujen-loma-ajat-2026-2027/', 'Koulujen loma-ajat ja hiihtoloma 2027'),
                           ('/oppaat/pyhapaivat-2027/', 'Kalenteri 2027: pyhäpäivät'),
                           ('/oppaat/kelan-maksupaivat-2026-2027/', 'Kelan maksupäivät 2027'),
                           ('/categories/kotimaa/', 'Kotimaan uutiset')))
    if not current:
        result['past_notice'] = 'Kevään 2027 avoimet ovet ovat ohi.'
    return result
