"""Wanhojen tanssit and penkkarit 2027 by municipality, a section of the school dates guide (hiihtoloma.py).

Data: data/wanhat_2027.json, one row per upper secondary school from its own page. Find more schools with the
engine's wanhat_collect.py and reread every date with wanhat_recheck.py before a release.
"""
import html
import json
from datetime import date
from pathlib import Path

DATA_PATH = Path(__file__).resolve().parents[1] / 'data/wanhat_2027.json'
LAST_DAY = date(2027, 2, 25)  # Sonkajärvi's penkkarit; the section leaves the guide after this day
SECTION = 'Wanhojen tanssit ja penkkarit 2027: päivät ja kellonajat paikkakunnittain'
HELSINKI_PARADE = 'https://myhelsinki.fi/fi/events/penkkarit-2027'
PENKKARIT, TANSSIT = date(2027, 2, 11), date(2027, 2, 12)
WEEKDAYS = ('ma', 'ti', 'ke', 'to', 'pe', 'la', 'su')


def schools():
    return json.loads(DATA_PATH.read_text(encoding='utf-8'))['rows']


def _name_key(name):
    return name.lower().translate(str.maketrans({'å': '{', 'ä': '|', 'ö': '}'}))


def _day(value):
    day = date.fromisoformat(value)
    return f'{WEEKDAYS[day.weekday()]} {day.day}.{day.month}.'


def _join(names):
    return names[0] if len(names) == 1 else ', '.join(names[:-1]) + ' ja ' + names[-1]


def _link(url, text):
    return f'<a href="{html.escape(url)}" rel="noopener noreferrer">{html.escape(text)}</a>'


def _dances(events):
    """"pe 19.2. klo 14.00 koululle, klo 17.00 ja 18.30 vanhemmille (Paasitorni)"."""
    days = {}
    for event in events:
        days.setdefault(event['pvm'], []).append(event)
    parts = []
    for day, shows in sorted(days.items()):
        groups = []  # shows with the same audience and place are told once
        for show in shows:
            key = (show.get('kenelle', ''), show.get('paikka', ''))
            if groups and groups[-1][0] == key:
                groups[-1][1].append(show)
            else:
                groups.append((key, [show]))
        told = []
        for (audience, place), same in groups:
            clocks = [show['klo'] for show in same if show.get('klo')]
            text = ' '.join(filter(None, ('klo ' + _join(clocks) if clocks else '', audience)))
            told.append((text + (f' ({place})' if place else '')).strip())
        parts.append(' '.join(filter(None, (_day(day), '; '.join(filter(None, told))))))
    return ' sekä '.join(parts)


def _school(row):
    bench, told = row['penkkarit'], []
    if bench:
        clock = f' klo {bench["klo"]}' if bench.get('klo') else ''
        note = f' ({bench["huom"]})' if bench.get('huom') else ''
        label = _link(bench['url'], 'penkkarit') if bench.get('url') else 'penkkarit'
        told.append(f'{label} {_day(bench["pvm"])}{clock}{html.escape(note)}')
    if row['tanssit']:
        told.append('tanssit ' + html.escape(_dances(row['tanssit'])))
    return ', '.join(told)


def _town_list(rows):
    towns = {}
    for row in rows:
        towns.setdefault(row['kunta'], []).append(row)
    items = []
    for town in sorted(towns, key=_name_key):
        same = {}  # schools that tell exactly the same share one line
        for row in towns[town]:
            same.setdefault(_school(row), []).append(_link(row['url'], row['koulu']))
        lines = [f'{_join(names)}<br>{told}' for told, names in same.items()]
        items.append(f'<li><strong>{html.escape(town)}</strong>' + (
            ', ' + lines[0] if len(lines) == 1 else '<ul>' + ''.join(f'<li>{line}</li>' for line in lines) + '</ul>') + '</li>')
    return '<ul>' + ''.join(items) + '</ul>'


def _later(rows):
    """Towns that dance a week after most: every school we read, and those where only some do."""
    towns = {}
    for row in rows:
        if row['tanssit']:
            towns.setdefault(row['kunta'], []).append(min(e['pvm'] for e in row['tanssit']) >= '2027-02-18')
    every = sorted((t for t, late in towns.items() if all(late)), key=_name_key)
    some = sorted((t for t, late in towns.items() if any(late) and not all(late)), key=_name_key)
    return every, some


def _other_bench_days(rows):
    days = {}
    for row in rows:
        if row['penkkarit'] and row['penkkarit']['pvm'] != PENKKARIT.isoformat():
            # one school of many: name it, the other schools of the city may keep 11 February
            town = 'Jyväskylä (normaalikoulu)' if row['koulu'] == 'Jyväskylän normaalikoulu' else row['kunta']
            days.setdefault(row['penkkarit']['pvm'], []).append(town)
    return ', '.join(f'{_join(sorted(set(towns), key=_name_key))} {_day(day)}' for day, towns in sorted(days.items()))


def section():
    rows = schools()
    towns = len({row['kunta'] for row in rows})
    every, some = _later(rows)
    return (
        '<p id="wanhojen-tanssit">Lukioiden <strong>penkkarit ovat useimmissa kunnissa torstaina 11.2.2027 ja wanhojen '
        'tanssit perjantaina 12.2.2027</strong>. Päivät eivät silti ole kaikkialla samat. '
        f'Viikkoa myöhemmin, 18.–19.2., tanssitaan ainakin näissä kunnissa: {html.escape(_join(every))}. '
        f'Osa lukioista tanssii silloin myös näissä: {html.escape(_join(some))}. '
        'Kaustisen musiikkilukiossa tanssit ovat jo pe 5.2.</p>'
        f'<p>Penkkarit ovat muuna päivänä kuin 11.2. ainakin täällä: {html.escape(_other_bench_days(rows))}</p>'
        '<h3>Missä ja mihin aikaan penkkariajelut kulkevat?</h3><ul>'
        '<li><strong>Helsinki</strong>, to 11.2.: autot kokoontuvat Merisatamanrantaan klo 12.30 alkaen, ja letka lähtee '
        'noin klo 13. Reitti: Ehrenströmintie, Laivasillankatu, Eteläranta, Pohjoisesplanadi, Lönnrotinkatu, '
        'Hietalahdentori, Bulevardi, Yrjönkatu, Uudenmaankatu, Erottajankatu, Eteläesplanadi ja Eteläranta '
        f'({_link(HELSINKI_PARADE, "MyHelsinki")}).</li>'
        '<li><strong>Tampere</strong>, to 11.2.: Tampereen yhteiskoulun lukion autot lähtevät koululta klo 12.45, ja '
        'ajelu on Hämeenpuistossa klo 13–14.</li>'
        '<li><strong>Turku</strong>, to 11.2.: ajelu alkaa kaupungilla klo 13, kertoo Puolalanmäen lukio.</li>'
        '<li><strong>Joensuu</strong>, to 11.2.: yhteiskoulun lukion 13 autoa lähtevät raviradalta klo 12.30.</li>'
        '<li><strong>Järvenpää</strong>, to 11.2.: abirekat lähtevät lukiolta noin klo 12, kiertävät kaupungin koulut ja '
        'palaavat noin klo 13.55. Ajat ovat arvioita.</li>'
        '<li><strong>Kerava</strong>, to 11.2.: ajelu noin klo 12–13.30, lukio tarkentaa ohjelman alkuvuodesta.</li></ul>'
        '<p>Muut kaupungit ja lukiot kertovat reitit yleensä vasta tammi–helmikuun vaihteessa.</p>'
        '<h3>Kuka pääsee katsomaan wanhojen tansseja?</h3>'
        '<p>Iltanäytös on useimmiten tanssijoiden läheisille, ja paikan saa kutsulla tai tanssijan varaamalla lipulla. '
        'Kaikille avoimia ovat koulujen mukaan ainakin nämä:</p><ul>'
        '<li><strong>Jyväskylä</strong>: Schildtin lukion tanssit Hipposhallissa pe 12.2. klo 12–13.15, ilmainen.</li>'
        '<li><strong>Tampere</strong>: Tampereen yhteiskoulun lukion esitys Koskikeskuksessa pe 12.2., kellonaika tarkentuu.</li>'
        '<li><strong>Lahti</strong>: Lahden yhteiskoulun päivänäytökset pe 12.2. alustavasti klo 8.30, 9.35 ja 12.</li>'
        '<li><strong>Sonkajärvi</strong>: lukion yleisönäytös pe 12.2., kellonaika tarkentuu.</li></ul>'
        '<p>Suorana verkossa näytetään ainakin Jyväskylän yhteinen iltaesitys (pe 12.2. klo 18), Lohjan yhteislyseon, '
        'Varkauden lukion ja Kokkolan (pe 19.2. klo 18) näytökset.</p>'
        f'<h3>Wanhojen tanssit ja penkkarit: {len(rows)} lukiota, {towns} kuntaa</h3>'
        '<p>Tiedot on luettu lukioiden omilta sivuilta ja lukuvuosikalentereista 29.12.2026; koulun nimestä pääsee lähteeseen. '
        'Kellonaika on mukana, jos koulu on sen kertonut. Tarkista aika koululta vielä ennen lähtöä.</p>'
        '<details class="guide-lookup"><summary>Näytä kaikki kunnat (A–Ö)</summary>'
        f'{_town_list(rows)}</details>')
