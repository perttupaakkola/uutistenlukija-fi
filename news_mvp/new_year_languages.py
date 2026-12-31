"""New Year's Eve fireworks in English and Swedish, for visitors and Swedish-speaking readers.

On 24.12.2026 no all-towns answer in English or Swedish turned up in OpenAI's search; the Finnish list did.
Clocks come from the approved rows in data/uusivuosi_2026.json, so a corrected time changes all languages.
A curated row whose event is cancelled, replaced or gone is left out, and any other display falls back to
the plain list below it: a late change on New Year's Eve never waits for a translation.
"""
from datetime import datetime
import html
import re
from string import Template

SHOWN_FROM = '2026-12-25T00:00:00+02:00'
TITLES = {'en': 'New Year’s Eve fireworks in Finland 2026: times and places by town',
          'sv': 'Nyårsfyrverkerier i Finland 2026: tider och platser ort för ort'}
ANCHORS = {'en': 'in-english', 'sv': 'pa-svenska'}
JUMPS = {'en': 'In English: New Year’s Eve fireworks', 'sv': 'På svenska: nyårsfyrverkerier'}

# (events, name and text in English, name and text in Swedish). ${1a} = first event, first session.
MAIN = (
    (('helsinki-kansalaistori',),
     'Helsinki', 'Kansalaistori square: free family concert ${1a}–${1a_end} with a pyrotechnics and laser show just '
     'before 18:00. Main concert from ${1b}, pyrotechnics and laser show at midnight.',
     'Helsingfors', 'Medborgartorget: gratis familjekonsert kl. ${1a}–${1a_end} med pyro- och lasershow strax före '
     'kl. 18. Huvudkonsert från kl. ${1b}, pyro- och lasershow vid midnatt.'),
    (('espoo-tapiola',),
     'Espoo', 'Lights of Tapiola ${1b}–${1b_end}, children’s programme from ${1a}. No fireworks announced.',
     'Esbo', 'Ljusfest i Hagalund kl. ${1b}–${1b_end}, barnprogram från kl. ${1a}. Inget fyrverkeri har meddelats.'),
    (('tampere-ratina',),
     'Tampere', 'Fireworks at ${1a} over the Ratina basin in the city centre. Good views from the Ratina, Laukontori, '
     'Koskikeskus and Hatanpää shores.',
     'Tammerfors', 'Fyrverkeri kl. ${1a} vid Ratina i centrum.'),
    (('turku-kupittaa', 'turku-samppalinnanmaki'),
     'Turku', 'Children’s fireworks at ${1b} in Kupittaa park. City fireworks at midnight on Samppalinnanmäki hill, '
     'best seen from the riverside.',
     'Åbo', 'Barnens fyrverkeri kl. ${1b} i Kuppisparken. Stadens fyrverkeri vid midnatt på Samppalinnaberget, syns '
     'bäst från åstranden.'),
    (('oulu-rotuaari',),
     'Oulu', 'Rotuaari: children’s party ${1b}–${1b_end}, fire and pyrotechnics show at ${1c}.',
     'Uleåborg', 'Rotuaari: barnfest kl. ${1b}–${1b_end}, eld- och pyroshow kl. ${1c}.'),
    (('vaasa-kaupungintalo',),
     'Vaasa', 'Light and music show on the City Hall every half hour ${1a}–${1h}. No fireworks.',
     'Vasa', 'Ljus- och musikshow på stadshuset varje halvtimme kl. ${1a}–${1h}. Inget fyrverkeri.'),
    (('mustasaari-raippaluoto',),
     'Mustasaari', 'Light show on the Replot Bridge at ${1a}, ${1b}, ${1c} and midnight. No fireworks.',
     'Korsholm', 'Ljusshow på Replotbron kl. ${1a}, ${1b}, ${1c} och vid midnatt. Inget fyrverkeri.'),
    (('maarianhamina-miramarpuisto-checked',),
     'Mariehamn (Åland)', 'Fireworks with music at midnight in Miramar park.',
     'Mariehamn', 'Musikfyrverkeri vid midnatt i Miramarparken.'),
    (('kirkkonummi-urheilupuisto',),
     'Kirkkonummi', 'Fireworks with music at ${1a} in the sports park in the centre.',
     'Kyrkslätt', 'Musikfyrverkeri kl. ${1a} i idrottsparken i centrum.'),
    (('sipoo-nikkila',),
     'Sipoo', 'Fireworks at ${1a} in Nikkilä.', 'Sibbo', 'Fyrverkeri kl. ${1a} i Nickby.'),
    (('loviisa-ungern',),
     'Loviisa', 'Light and dance show ${1a}–${1a_end} at Bastion Ungern. No fireworks announced.',
     'Lovisa', 'Ljus- och dansföreställning kl. ${1a}–${1a_end} vid Bastion Ungern. Inget fyrverkeri har meddelats.'),
    (('kokkola-kauppatori',),
     'Kokkola', 'New Year reception for families ${1a}–${1a_end} in the market square. No fireworks announced.',
     'Karleby', 'Nyårsmottagning för barnfamiljer kl. ${1a}–${1a_end} på salutorget. Inget fyrverkeri har meddelats.'),
    (('naantali-kylpyla',),
     'Naantali', 'Fireworks at midnight in front of Naantali Spa.',
     'Nådendal', 'Fyrverkeri vid midnatt utanför Nådendals spa.'),
    (('lappeenranta-satamatori',),
     'Lappeenranta', 'Fireworks at ${1a} and midnight at the harbour square (Satamatori).',
     'Villmanstrand', 'Fyrverkeri kl. ${1a} och vid midnatt på hamntorget (Satamatori).'),
    (('imatra-imatrankoski',),
     'Imatra', 'Imatrankoski rapids show and fireworks at ${1a}.',
     'Imatra', 'Forsföreställning och fyrverkeri vid Imatrankoski kl. ${1a}.'),
    (('rovaniemi-kemijoki',),
     'Rovaniemi', 'City fireworks at midnight on the Kemijoki river, seen from the Pohjanhovi shore. Family reception '
     '${1a}–${1a_end}.',
     'Rovaniemi', 'Stadens fyrverkeri vid midnatt vid Kemi älv, syns från stranden vid Pohjanhovi. Mottagning för '
     'familjer kl. ${1a}–${1a_end}.'),
    (('kittila-levi', 'kittila-kirkonkyla'),
     'Levi (Kittilä)', 'Fireworks at midnight on the Front Slopes. In Kittilä village at ${2a}.',
     'Levi (Kittilä)', 'Fyrverkeri vid midnatt i skidbackarna mitt i byn. I Kittilä kyrkby kl. ${2a}.'),
    (('kolari-yllas',),
     'Ylläs (Kolari)', 'Fireworks at about midnight.', 'Ylläs (Kolari)', 'Fyrverkeri omkring midnatt.'),
    (('inari-saariselka',),
     'Saariselkä (Inari)', 'Torchlight descent and fireworks at ${1b}, children’s disco at ${1a}.',
     'Saariselkä (Enare)', 'Fackelåkning och fyrverkeri kl. ${1b}, barndisko kl. ${1a}.'),
    (('kuusamo-rukansalonki',),
     'Ruka (Kuusamo)', 'Rukan Salonki hotel: children’s party with fireworks ${1a}–${1a_end} and fireworks at '
     'midnight, open to all. In Ruka village a torch ski show at 19:30 and midnight, no fireworks.',
     'Ruka (Kuusamo)', 'Hotellet Rukan Salonki: barnfest med fyrverkeri kl. ${1a}–${1a_end} och fyrverkeri vid '
     'midnatt, öppet för alla. I Ruka by fackelåkning kl. 19.30 och vid midnatt, inget fyrverkeri.'),
    (('pelkosenniemi-pyha',),
     'Pyhä (Pelkosenniemi)', 'Fire performance at ${1a}, torchlight descent at ${1b}. No fireworks.',
     'Pyhä (Pelkosenniemi)', 'Eldshow kl. ${1a}, fackelåkning kl. ${1b}. Inget fyrverkeri.'),
    (('tornio-victoriantori',),
     'Tornio–Haparanda', 'Victoria square on the border: fireworks at midnight Finnish time and again at midnight '
     'Swedish time (${1b} in Finland).',
     'Torneå–Haparanda', 'Victoriatorget vid gränsen: fyrverkeri vid midnatt finsk tid och igen vid midnatt svensk '
     'tid (kl. ${1b} i Finland).'),
    (('sotkamo-vuokatti',),
     'Vuokatti (Sotkamo)', 'Fireworks at ${1a} at the ski resort.',
     'Vuokatti (Sotkamo)', 'Fyrverkeri kl. ${1a} vid skidcentret.'),
    (('lieksa-koli',),
     'Koli (Lieksa)', 'Fireworks at ${1a} in Koli village, not at the hotel on the hill.',
     'Koli (Lieksa)', 'Fyrverkeri kl. ${1a} i Koli by, inte vid hotellet uppe på berget.'),
    (('kuopio-tahko-silta', 'kuopio-bellanranta'),
     'Kuopio and Tahko', 'Tahko ski resort: fireworks at ${1b} on the Tahko bridge. Kuopio, Bellanranta shore: '
     'fireworks at ${2a}.',
     'Kuopio och Tahko', 'Skidcentret Tahko: fyrverkeri kl. ${1b} vid Tahkobron. Kuopio, Bellanranta: fyrverkeri '
     'kl. ${2a}.'),
    (('jamsa-himos',),
     'Himos (Jämsä)', 'Fireworks at ${1a}.', 'Himos (Jämsä)', 'Fyrverkeri kl. ${1a}.'),
)

# Replacements approved on New Year's Eve: a new ID needs its own sentence; the row above stays for earlier clocks.
LATER = (
    (('kuusamo-rukansalonki-klo18',),
     'Ruka (Kuusamo)', 'Rukan Salonki hotel: children’s party from ${1a} with fireworks at ${1b}, and fireworks at midnight, open to all. '
     'In Ruka village a torch ski show at 19:30 and midnight, no fireworks.',
     'Ruka (Kuusamo)', 'Hotellet Rukan Salonki: barnfest från kl. ${1a} med fyrverkeri kl. ${1b}, och fyrverkeri vid midnatt, öppet för alla. '
     'I Ruka by fackelåkning kl. 19.30 och vid midnatt, inget fyrverkeri.'),
)

SV_TOWNS = {
    'Askola': 'Askola', 'Eurajoki': 'Euraåminne', 'Hanko': 'Hangö', 'Joroinen': 'Jorois', 'Hämeenlinna': 'Tavastehus', 'Iisalmi': 'Idensalmi', 'Iitti': 'Itis',
    'Isokyrö': 'Storkyro', 'Järvenpää': 'Träskända', 'Kaarina': 'S:t Karins', 'Kajaani': 'Kajana', 'Kerava': 'Kervo', 'Kirkkonummi': 'Kyrkslätt', 'Vantaa': 'Vanda',
    'Lieto': 'Lundo', 'Mikkeli': 'S:t Michel', 'Nurmijärvi': 'Nurmijärvi', 'Paimio': 'Pemar', 'Pomarkku': 'Påmark',
    'Pori': 'Björneborg', 'Porvoo': 'Borgå', 'Raahe': 'Brahestad', 'Rauma': 'Raumo', 'Savonlinna': 'Nyslott', 'Vihti': 'Vichtis',
}
# Venues that are ordinary Finnish words. Proper names stay as they are on the signs.
VENUES = {
    'keskustan urheilupuisto': ('sports park in the centre', 'idrottsparken i centrum'),
    'Nikinmäki, Vihervimma': ('Vihervimma garden centre, Nikinmäki', 'trädgårdsbutiken Vihervimma i Nissbacka'),
    'keskustan uimaranta': ('beach in the centre', 'badstranden i centrum'), 'liikuntakeskus': ('sports centre', 'idrottscentret'),
    'satama': ('harbour', 'hamnen'), 'urheilukenttä': ('sports field', 'idrottsplanen'), 'keskusta': ('town centre', 'centrum'),
    'linnanrauniot': ('castle ruins', 'slottsruinen'), 'Sisäsatama': ('inner harbour', 'inre hamnen'),
    'seurakuntatalon puistoalue': ('park by the parish hall', 'parken vid församlingshemmet'),
    'Kauppakeskus Veturi': ('Veturi shopping centre', 'köpcentret Veturi'), 'Tahko': ('Tahko', 'Tahko'),
    'Wirvoitusjuomatehdas': ('Laitila brewery', 'bryggeriet i Laitila'), 'Varpaisjärven tori': ('Varpaisjärvi market square', 'torget i Varpaisjärvi'),
    'kunnantalo': ('municipal hall', 'kommunhuset'), 'satamapuisto': ('harbour park', 'hamnparken'),
    'Liedon asema, Mannin Navetta': ('Liedon asema, Mannin Navetta', 'Lundo station, Mannin Navetta'),
    'Taavetin linnoitus': ('Taavetti fortress', 'fästningen i Taavetti'), 'Siuro, Siuronkosken silta': ('Siuro bridge', 'bron i Siuro'),
    'Nurmeksen kauppatori': ('market square', 'salutorget'), 'Kausalan tori': ('Kausala market square', 'torget i Kausala'),
    'Raatihuone ja Eteläranta': ('Eteläranta riverside', 'Eteläranta vid ån'), 'Kaaron koulu': ('Kaaro school', 'skolan i Kaaro'),
    'kirkonkylän ranta': ('village shore', 'stranden i kyrkbyn'), 'tori': ('market square', 'torget'), 'kauppatori': ('market square', 'salutorget'),
    'Taivalvaaran hiihtokeskus': ('Taivalvaara ski centre', 'skidcentret Taivalvaara'), 'Simoniemen ranta': ('Simoniemi shore', 'stranden i Simoniemi'),
    'Kirkonkylä, Kyläaukio': ('Kirkonkylä village square', 'byatorget i kyrkbyn'), 'Liikuntakeskus ja jäähalli': ('sports centre', 'idrottscentret'),
    'Monitoimiaukio ja Rantapuisto': ('Rantapuisto park', 'Rantapuisto'), 'Kontionkadun asukaspuisto': ('Kontionkatu park', 'parken på Kontionkatu'),
    'Sirkkalan puisto': ('Sirkkala park, by Hotel Kimmel', 'Sirkkalaparken, vid hotell Kimmel'),
    'Yläneen yhtenäiskoulu': ('Yläne school', 'skolan i Yläne'),
    'Kappelisatama': ('Kappelisatama harbour', 'Kapellhamnen'), 'liikenneasema Jari-Pekka': ('Jari-Pekka service station', 'servicestationen Jari-Pekka'),
    'Maaveden kylätalo': ('Maavesi village hall', 'byagården i Maavesi'), 'Jukajärven veneenlaskupaikka': ('Lake Jukajärvi boat ramp', 'båtrampen vid Jukajärvi'),
    'Sorsakosken ravintola': ('Sorsakoski restaurant', 'restaurangen i Sorsakoski'), 'Oravikosken urheilukenttä': ('Oravikoski sports field', 'idrottsplanen i Oravikoski'),
    'kirjasto': ('library', 'biblioteket'),
    'Kalli': ('Kalli ski centre', 'skidcentret Kalli'),
    'Haapasaari': ('Haapasaari island', 'ön Haapasaari'), 'Kirkkoaukio': ('church square', 'kyrkplatsen'), 'Punkaharju, Kruunupuisto': ('Punkaharju, Kruunupuisto', 'Punkaharju, Kruunupuisto'),
}
_MIDNIGHT = {'en': 'midnight', 'sv': 'midnatt'}


def _clock(value, language):
    return datetime.fromisoformat(value).strftime('%H:%M' if language == 'en' else '%H.%M')


def _key(event):
    return event['id'].removeprefix('uv26-')


def _values(events, language):
    values = {}
    for number, event in enumerate(events, 1):
        for letter, session in zip('abcdefghij', event['sessions']):
            values[f'{number}{letter}'] = _clock(session['start'], language)
            if 'end' in session:
                values[f'{number}{letter}_end'] = _clock(session['end'], language)
    return values


class _Row(Template):
    idpattern = r'[0-9][a-z](?:_end)?'


def _times(event, language):
    """Only the displays themselves; a reception or a disco is not a fireworks time."""
    shown, kinds = [], set()
    for session in event['sessions']:
        label = session['label'].lower()
        if not re.search(r'ilotulitu|pyro|tulitai', label):
            continue
        kinds.add('fire' if 'ilotulitu' not in label else 'fireworks')
        clock = _clock(session['start'], language)
        midnight = clock in ('00:00', '00.00')
        about = {'en': 'about ', 'sv': 'omkring '}[language] if session.get('approximate') else ''
        shown.append(about + (_MIDNIGHT[language] if midnight else
                              clock if language == 'en' or any(' kl. ' in f' {s}' for s in shown) else 'kl. ' + clock))
    if not shown:
        return {'en': 'fireworks during the evening, no exact time given',
                'sv': 'fyrverkeri under kvällen, exakt tid har inte meddelats'}[language]
    kind = '' if kinds == {'fireworks'} else {'en': ' (pyrotechnics or fire show)', 'sv': ' (pyro- eller eldshow)'}[language]
    return {'en': ' and ', 'sv': ' och '}[language].join(shown) + kind


def _town(event, language):
    return SV_TOWNS.get(event['town'], event['town']) if language == 'sv' else event['town']


def _place(event, language):
    venue = event['venue']
    return VENUES[venue][language == 'sv'] if venue in VENUES else venue


def _main_rows(live, language):
    offset = 1 if language == 'en' else 3
    rows, used = [], set()
    for row in (*MAIN, *LATER):
        if any(ident not in live or live[ident]['status'] == 'cancelled' for ident in row[0]):
            continue
        events = [live[ident] for ident in row[0]]
        try:
            body = _Row(row[offset + 1]).substitute(_values(events, language))
        except KeyError:  # the programme got fewer or open-ended sessions than this sentence describes
            continue
        used.update(row[0])
        rows.append(f'<tr><th scope="row"><a href="#{html.escape(events[0]["anchor"])}">{html.escape(row[offset])}</a></th>'
                    f'<td>{html.escape(body)}</td></tr>')
    return ''.join(rows), used


def _others(live, used, language):
    towns = {}
    for ident, event in live.items():
        if ident not in used and event['status'] in ('announced', 'decision', 'permit', 'programme-pending'):
            towns.setdefault((_town(event, language), event['anchor']), []).append(event)
    items = []
    for (town, anchor), events in sorted(towns.items(), key=lambda item: item[0][0].replace('Å', 'Zz').replace('Ä', 'Zzz')):
        body = '; '.join(_times(event, language) + (f' ({_place(event, language)})' if event['venue'] else '')
                         for event in events)
        items.append(f'<li><a href="#{html.escape(anchor)}">{html.escape(town)}</a>: {html.escape(body)}</li>')
    return '<ul>' + ''.join(items) + '</ul>'


def section(events, language):
    live = {_key(event): event for event in events}
    rows, used = _main_rows(live, language)
    others = _others(live, used, language)
    if language == 'en':
        return (
            '<p>Thursday 31 December 2026. All times are Finnish time (UTC+2) and come from the cities and organisers. '
            'The town links lead to details in Finnish and to the organiser’s own page. The cities of Lahti and Jyväskylä '
            'do not hold fireworks this year. Displays can be moved or cancelled because of strong wind, so check the '
            'organiser’s page on the day.</p>'
            '<div class="guide-summary-table tree-table"><table><caption>Cities and ski resorts, New Year’s Eve 2026'
            '</caption><thead><tr><th scope="col">Place</th><th scope="col">Fireworks and programme</th></tr></thead>'
            f'<tbody>{rows}</tbody></table></div>'
            f'<h3>Fireworks in other towns</h3>{others}'
            '<h3>Can you set off your own fireworks?</h3>'
            '<p>Yes, from 18:00 on 31 December to 02:00 on 1 January, if you are at least 18 years old. Many city centres and ski '
            'resorts ban private fireworks, among them the centres of Helsinki, Tampere and Turku, Levi’s Front Slopes and '
            'Ruka village: <a href="#ilotulituskiellot">list of banned areas (in Finnish)</a>.</p>')
    return (
        '<p>Torsdagen den 31 december 2026. Alla tider är finsk tid och kommer från städerna och arrangörerna. Länkarna '
        'leder till uppgifter på finska och till arrangörens egen sida. Städerna Lahtis och Jyväskylä ordnar inget '
        'fyrverkeri i år. Hård vind kan flytta eller stoppa ett fyrverkeri, så kontrollera arrangörens sida samma dag.</p>'
        '<div class="guide-summary-table tree-table"><table><caption>Städer och skidorter på nyårsafton 2026</caption>'
        '<thead><tr><th scope="col">Ort</th><th scope="col">Fyrverkeri och program</th></tr></thead>'
        f'<tbody>{rows}</tbody></table></div>'
        f'<h3>Fyrverkerier på andra orter</h3>{others}'
        '<h3>Får man skjuta egna raketer?</h3>'
        '<p>Ja, från kl. 18 på nyårsafton till kl. 02 på nyårsdagen, om man har fyllt 18 år. I många stadskärnor och på skidorter är '
        'det förbjudet, bland annat i centrum av Helsingfors, Tammerfors och Åbo samt i delar av Vasa: '
        '<a href="#ilotulituskiellot">lista över förbudsområden (på finska)</a>.</p>')
