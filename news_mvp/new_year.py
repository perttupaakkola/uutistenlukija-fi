"""Reviewed New Year programme. All views share the same approved rows."""
from datetime import date, datetime, timedelta
import html
import json
from pathlib import Path
import re
from string import Template
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo

from .editorial import digest, text, timestamp
from . import firework_bans, new_year_events, new_year_languages, new_year_transport, new_year_weather
from .source_policy import OUTLETS, check_search_url, domain_of, reject_wire

ROOT = Path(__file__).resolve().parents[1]
DATA_PATH = ROOT / 'data/uusivuosi_2026.json'
RELEASE_PATH = ROOT / 'sources/uusivuosi_2026_release.json'
HELSINKI = ZoneInfo('Europe/Helsinki')
FEED = 'muutokset.xml'
STATUSES = {'announced', 'decision', 'permit', 'programme-pending', 'fireworks-unannounced',
            'no-fireworks', 'cancelled'}


def facts_digest(row):
    """Reviews bind the facts and copy, independently of checks and promotion."""
    return digest({k: v for k, v in row.items()
                   if k not in ('checked_at', 'revised_at', 'permission_evidence', 'expires_at')})


def review_digest(row):
    """Changing an approved revision time also requires a fresh review."""
    return digest([facts_digest(row), row['revised_at'], row['permission_evidence']['reference']])


def _local(value):
    dt = datetime.fromisoformat(text(value, 'programme time'))
    if dt.tzinfo is None or dt.utcoffset() != dt.astimezone(HELSINKI).utcoffset():
        raise ValueError(f'Expected a Helsinki date and offset: {value}')
    return dt


def _copy(value):
    value = text(value, 'New Year copy')
    reject_wire(value)
    return value


def _link(source, *, primary=False):
    url = source['url']
    host = check_search_url(url)
    if primary and domain_of(host, OUTLETS):
        raise ValueError('Independent primary evidence required')
    credit = _copy(source['credit'])
    return (f'<a href="{html.escape(url)}" rel="noopener noreferrer">'
            f'{html.escape(credit)}</a>')


def _times(row, day, expires):
    """Give the two Finnish views named clocks from one schedule, in source order."""
    clocks = {}
    previous = None
    tomorrow = day + timedelta(days=1)
    if not isinstance(row['sessions'], list):
        raise ValueError('Expected a session list')
    if not row['sessions'] and row['status'] not in ('programme-pending', 'cancelled'):
        raise ValueError('Missing programme time')
    if row['sessions'] and row['status'] == 'programme-pending':
        raise ValueError('Unconfirmed time cannot be scheduled')
    if not day <= expires.date() <= tomorrow:
        raise ValueError('Expiry outside this edition')
    for n, session in enumerate(row['sessions'], 1):
        _copy(session['label'])
        start = _local(session['start'])
        if previous and start < previous:
            raise ValueError('Sessions out of order')
        previous = start
        if not isinstance(session.get('approximate', False), bool):
            raise ValueError('Invalid time precision')
        for field in ('start', 'end'):
            if field == 'end' and field not in session:
                continue
            t = _local(session[field])
            if (t.date() not in (day, tomorrow) or t > expires or t.second or t.microsecond
                    or (field == 'end' and t <= start)):
                raise ValueError('Invalid session bounds')
            key = field[0] + str(n)
            full = t.strftime('%H.%M')
            clocks[key + '_full'] = full
            clocks[key] = full if t.minute or t.hour < 10 else str(t.hour)
            if t.date() == tomorrow and t.hour == t.minute == 0:
                clocks[key + '_hour'] = '00'
                clocks[key + '_eve'] = '24'
                clocks[key + '_eve_full'] = '24.00'
    return clocks


def _event(row, day, release, clocks, anchor):
    ident = row['id']
    status = row['status']
    if status not in STATUSES or not row['sources']:
        raise ValueError(f'Invalid status or missing sources: {ident}')
    _copy(row['issuer'])
    town = _copy(row['town'])
    venue = _copy(row['venue']) if row['venue'] is not None else None
    name = _copy(row.get('heading') or (f'{town}, {venue}' if venue else town))
    expires = _local(row['expires_at'])
    values = _times(row, day, expires)
    # The lead and meta description may cite an individual event's clock too.
    prefix = ident.removeprefix('uv26-').replace('-', '_') + '_'
    clocks.update({prefix + key: value for key, value in values.items()})
    programme = Template(_copy(row['programme'])).substitute(values)
    details = Template(_copy(row['detail'])).substitute(values)
    if status == 'cancelled':
        programme = 'Peruttu. ' + programme
        details = '– Peruttu. ' + details.removeprefix('– ')
    links = ', '.join(_link(source) for source in row['sources'])
    label = f'{day.day}.{day.month}.{day.year}'
    weekday = ('ma', 'ti', 'ke', 'to', 'pe', 'la', 'su')[day.weekday()]
    body = (f'<strong>{html.escape(name)}</strong>: {weekday} {label} '
            f'{html.escape(details)} ({links})')

    # Only the exact released facts AND the exact attributed public item may
    # retain unknown timestamps. A listing or permit is never a reuse grant.
    evidence = row.get('permission_evidence') or {}
    fingerprint = facts_digest(row)
    if row['checked_at'] is not None:
        timestamp(row['checked_at'])
    if release.get(ident) == fingerprint:
        if (evidence.get('basis') != 'released-attribution'
                or evidence.get('item_sha256') != digest(html.unescape(f'<li>{body}</li>'))
                or row['revised_at'] is not None):
            raise ValueError(f'Changed release evidence or artificial revision: {ident}')
    else:
        if (evidence.get('basis') != 'reviewed-attribution' or not row['checked_at']
                or not row['revised_at'] or not evidence.get('reference')
                or evidence.get('review_sha256') != review_digest(row)):
            raise ValueError(f'Missing factual review: {ident}')
        text(evidence.get('reference'), 'review evidence')
        timestamp(row['revised_at'])

    event = dict(id=ident, facts_sha256=fingerprint, town=town, locative=_copy(row['locative']), name=name,
                 venue=venue, place=venue or 'Paikkaa ei vielä ilmoitettu', status=status,
                 sessions=row['sessions'], programme=programme, html=body, sources=row['sources'],
                 anchor=anchor(town), expires_at=expires, revised_at=row['revised_at'],
                 date_label=label, startDate=day.isoformat())
    # startDate is the existing eve guide's grouping day. Schema and discovery
    # consume the actual local instants, including displays on 1 January.
    if any(_local(s.get('end', s['start'])).date() > day for s in row['sessions']):
        event['endDate'] = (day + timedelta(days=1)).isoformat()
    return event


def _changes(url, title, events):
    """A separate RSS feed of approved changes. No backfill or fabricated pubDate."""
    root = ET.Element('rss', version='2.0', attrib={'xmlns:dcterms': 'http://purl.org/dc/terms/'})
    channel = ET.SubElement(root, 'channel')
    ET.SubElement(channel, 'title').text = title
    ET.SubElement(channel, 'link').text = url
    ET.SubElement(channel, 'description').text = 'Uudenvuoden ohjelman muutokset paikkakunnittain.'
    changed = (event for event in events if event['revised_at'])
    for event in sorted(changed, key=lambda e: (timestamp(e['revised_at']), e['id']), reverse=True):
        item = ET.SubElement(channel, 'item')
        ET.SubElement(item, 'title').text = event['name']
        ET.SubElement(item, 'link').text = url + '#' + event['anchor']
        ET.SubElement(item, 'description').text = (
            '<p>' + html.escape(event['programme']) + '</p><p>' + event['html'] + '</p>')
        ET.SubElement(item, 'guid', isPermaLink='false').text = (
            event['id'] + '/' + event['facts_sha256'])
        ET.SubElement(item, 'dcterms:modified').text = event['revised_at']
    return ET.tostring(root, encoding='unicode', xml_declaration=True)


EARLY_HEADING = 'Alkuillan ilotulitukset lapsiperheille: klo 17–21 kellonajan mukaan'
EARLY_FROM = '2026-12-23T06:00:00+02:00'
# Early-evening programmes whose organiser gives no exact minute for the fireworks.
EARLY_UNTIMED = (
    ('uv26-helsinki-kansalaistori', 'Helsinki (Kansalaistori): pyroshow hieman ennen klo 18'),
    ('uv26-seinajoki-lakeudenpuisto', 'Seinäjoki (Lakeudenpuisto): tilaisuus klo 19 alkaen, ilotulitus tervehdysten jälkeen'),
    ('uv26-iitti-kausala', 'Iitti (Kausalan tori): vastaanotto klo 19 alkaen, päätteeksi ilotulitus'),
    ('uv26-sulkava-tori', 'Sulkava (tori): vastaanotto klo 18, ohjelmassa ilotulitus'),
    ('uv26-lapinlahti-varpaisjarvi', 'Lapinlahti (Varpaisjärven tori): puhe klo 19, sen jälkeen ilotulitus'),
    ('uv26-lapinlahti-kunnantalo', 'Lapinlahti (kunnantalo): puhe klo 20.50, sen jälkeen ilotulitus'),
    ('uv26-taivalkoski-taivalvaara', 'Taivalkoski (Taivalvaara): ohjelmaa klo 19–21.10, mukana ilotulitus'),
    ('uv26-perho-kirjasto', 'Perho (kirjasto): tapahtuma klo 19 alkaen, ohjelmassa ilotulitus'),
    ('uv26-simo-simoniemi', 'Simo (Simoniemen ranta): klo 19 alkaen, pienimuotoinen ilotulitus'),
)


def _early_section(events, day):
    """Confirmed displays that start by 21 on the eve, by clock. Same approved rows as the table."""
    slots = {}
    for event in events:
        if event['status'] not in ('announced', 'decision'):
            continue
        for session in event['sessions']:
            start = _local(session['start'])
            if (not re.search(r'ilotulitu|pyro', session['label'], re.I) or start.date() != day
                    or start.hour * 60 + start.minute > 21 * 60):
                continue
            # A pyro show is not a fireworks display: say which one it is.
            kind = '' if 'ilotulitu' in session['label'].lower() else session['label'].lower()
            place = ', '.join(part for part in (event['venue'], kind) if part)
            entry = (event['town'], place, bool(session.get('approximate')))
            slots.setdefault(start.strftime('%H.%M'), set()).add(entry)
    rows = []
    for clock, entries in sorted(slots.items()):
        places = ', '.join((f'{town} ({venue})' if venue else town) + (' noin' if approximate else '')
                           for town, venue, approximate in sorted(entries))
        rows.append(f'<li><strong>Klo {html.escape(clock)}</strong>: {html.escape(places)}</li>')
    live = {event['id'] for event in events if event['status'] == 'announced'}
    untimed = [html.escape(line) for ident, line in EARLY_UNTIMED if ident in live]
    untimed = ('<p>Tarkkaa kellonaikaa ei ole ilmoitettu:</p><ul><li>' + '</li><li>'.join(untimed) + '</li></ul>'
               if untimed else '')
    return ('<p>Näillä paikkakunnilla ilotulitus alkaa jo alkuillasta torstaina '
            f'{day.day}.{day.month}.{day.year}, joten pienetkin ehtivät mukaan. Merkintä ”noin” tarkoittaa, että järjestäjä '
            'on ilmoittanut ajan suunnilleen. Lähteet ja tarkemmat ohjeet ovat kunkin paikkakunnan kohdalla.</p>'
            '<ul>' + ''.join(rows) + '</ul>' + untimed)


REGION_HEADING = 'Uudenvuoden ilotulitukset maakunnittain 31.12.2026'
REGION_FROM = '2026-12-23T13:00:00+02:00'


def _region_section(events):
    """The approved displays by region, so a reader can compare the nearest towns."""
    from .kunnallisvero import REGIONS, load_data
    region = {row['kunta']: REGIONS[row['maakuntanumero']] for row in load_data()}
    groups = {}
    for event in events:
        if event['status'] in ('announced', 'decision', 'permit', 'programme-pending'):
            groups.setdefault(region[event['town']], []).append(event)
    parts = ['<p>Samat ilotulitukset maakunnan mukaan, jotta löydät lähimmän. Paikkakunnan nimestä pääset '
             'tarkempiin tietoihin ja lähteeseen. Listalla ovat vain ilmoitetut ja luvan saaneet ilotulitukset '
             'sekä tuli- ja pyroshow’t.</p>']
    for name in sorted(groups):
        rows = ''.join(
            f'<li><a href="#{html.escape(event["anchor"])}">{html.escape(event["town"])}</a>'
            + (f' ({html.escape(event["venue"])})' if event['venue'] else '')
            + f': {html.escape(event["programme"][0].lower() + event["programme"][1:])}</li>'
            for event in sorted(groups[name], key=lambda event: event['town']))
        parts.append(f'<h3>{html.escape(name)}</h3><ul>{rows}</ul>')
    return ''.join(parts)


# The same times inside the Christmas guide. Google has never opened the New Year list (or any address of ours
# from after 20 Oct 2026), but it re-reads the Christmas guide every few days (26 Dec 2026).
TIMETABLE = 'Uudenvuoden ilotulitukset 31.12.2026: kellonajat ja paikat kunnittain'
TIMETABLE_ANCHOR = 'ilotulitukset'
TIMETABLE_FROM = '2026-12-26T23:00:00+02:00'
TIMETABLE_UNTIL = '2027-01-01T02:00:00+02:00'


def timetable(guide):
    """Every announced display, from the approved rows of the New Year guide: a corrected time changes both pages."""
    shown = [event for event in guide['events'] if event['status'] in ('announced', 'decision', 'permit', 'programme-pending')]
    rows = ''.join(
        f'<tr role="row"><th scope="row" role="rowheader"><a href="{guide["path"]}#{html.escape(event["anchor"])}">'
        f'{html.escape(event["town"])}</a></th><td role="cell">{html.escape(event["programme"])}</td>'
        f'<td role="cell">{html.escape(event["place"])}</td></tr>'
        for event in sorted(shown, key=lambda event: event['town']))
    head = ''.join(f'<th scope="col" role="columnheader">{name}</th>' for name in ('Kunta', 'Aika ja ohjelma', 'Paikka'))
    towns = len({event['town'] for event in shown})
    return (f'<p>Ilotulitus tai pyroshow on ilmoitettu {towns} kunnassa. Lahden, Jyväskylän ja Joensuun kaupungit eivät järjestä omaa '
            'ilotulitusta, ja Vaasassa nähdään valoesityksiä. Kova tuuli voi siirtää tai perua ilotulituksen, joten tarkista '
            'tilanne järjestäjän sivulta. Kunnan nimestä pääset lähteeseen ja tarkempiin tietoihin.</p>'
            f'<p><a href="{guide["path"]}">Kaikki uudenvuoden ilotulitukset, tanssit ja lasten juhlat sekä kieltoalueet</a></p>'
            '<div class="guide-summary-table guide-lookup programme-table" tabindex="0" role="region" '
            'aria-label="Uudenvuoden ilotulitukset kunnittain"><table role="table"><thead role="rowgroup">'
            f'<tr role="row">{head}</tr></thead><tbody role="rowgroup">{rows}</tbody></table></div>')


def _copy_at(released, revisions, now):
    """The text live at `now`. Add a revision to the list, never replace an older one: a
    render for the time in between would fall back to copy citing superseded rows."""
    current = _revision_at(revisions, now)
    return current['text'] if current else released


def _revision_at(revisions, now):
    if isinstance(revisions, dict):
        revisions = [revisions]
    live = [r for r in revisions or () if timestamp(r['revised_at']) <= now]
    return max(live, key=lambda r: timestamp(r['revised_at'])) if live else None


def _advertises_cancelled(revisions, now, events):
    """One small town calling its display off must not take the lead away from every other reader. A revision
    may list the rows it names in `cites`; text without that list is withdrawn after any cancellation."""
    cancelled = {event['id'] for event in events if event['status'] == 'cancelled'}
    current = _revision_at(revisions, now)
    if not current or 'cites' not in current:
        return bool(cancelled)
    live = {event['id'] for event in events}
    # A replaced row also counts: the text still describes the old one.
    return bool(cancelled & set(current['cites'])) or not set(current['cites']) <= live


def guide(path, origin, anchor, now):
    data = json.loads(DATA_PATH.read_text(encoding='utf-8'))
    original = json.loads(RELEASE_PATH.read_text(encoding='utf-8'))
    if path != original['guide']:
        raise ValueError('Mismatched guide evidence')
    if domain_of(check_search_url(data['source']), OUTLETS):
        raise ValueError('Guide requires an independent primary source')
    release = original['facts_sha256']
    day = date.fromisoformat(data['edition'])
    updated = date.fromisoformat(original['updated'])
    clocks, towns, ids, events = {}, {}, set(), []
    # A released row is never edited in place (earlier renders must stay reproducible).
    # A reviewed row may instead name it in `supersedes`; from the new row's revision
    # time onward the old row is left out, before that the old row still renders.
    superseded = set()
    replaceable = set(release) | {row['id'] for row in data['events'] if row.get('revised_at')}
    for row in data['events']:
        old = row.get('supersedes')
        if old is None:
            continue
        if (old not in replaceable or not row.get('revised_at')
                or (row.get('permission_evidence') or {}).get('basis') != 'reviewed-attribution'):
            raise ValueError('Only a reviewed row may supersede a released or reviewed row')
        if timestamp(row['revised_at']) <= now:
            superseded.add(old)
    for row in data['events']:
        ident = row['id']
        if not re.fullmatch(r'uv26-[a-z0-9]+(?:-[a-z0-9]+)*', ident) or ident in ids:
            raise ValueError('Duplicate or malformed event ID')
        ids.add(ident)
        if ident in superseded:
            continue
        if row.get('status') == 'held' and row.get('permission_evidence'):
            evidence = row.get('permission_evidence') or {}
            if (not row.get('checked_at') or not row.get('revised_at') or
                    evidence.get('basis') != 'reviewed-attribution' or
                    not evidence.get('reference') or evidence.get('review_sha256') != review_digest(row)):
                raise ValueError('Missing review for withheld programme')
            revision = timestamp(row['revised_at'])
            if revision <= now:
                updated = max(updated, revision.astimezone(HELSINKI).date())
                continue
        if ident not in release and (row.get('status') == 'held' or not row.get('permission_evidence')):
            continue
        # A new row reviewed after `now` did not exist yet at that moment: renders for an
        # earlier clock (archives, fixed-clock tests) leave it out instead of failing.
        if ident not in release and row.get('revised_at') and timestamp(row['revised_at']) > now:
            continue
        event = _event(row, day, release, clocks, anchor)
        key = event['anchor']
        place = (event['town'], event['locative'])
        if (not key or key in ('guide-picker', 'guide-town', 'guide-go', 'tapahtumat-lyhyesti')
                or towns.setdefault(key, place) != place):
            raise ValueError(f'Ambiguous town fragment: {key}')
        if event['revised_at']:
            revision = timestamp(event['revised_at'])
            if revision > now:
                raise ValueError('Future factual revision')
            updated = max(updated, revision.astimezone(HELSINKI).date())
        events.append(event)
    if not release or release.keys() - ids or not events:
        raise ValueError('Released events must be accounted for, including cancellations')

    sections = []
    if timestamp(EARLY_FROM) <= now:
        sections.append((EARLY_HEADING, _early_section(events, day)))
        updated = max(updated, timestamp(EARLY_FROM).astimezone(HELSINKI).date())
    if timestamp(REGION_FROM) <= now:
        sections.insert(0, (REGION_HEADING, _region_section(events)))
        updated = max(updated, timestamp(REGION_FROM).astimezone(HELSINKI).date())
    forecast = new_year_weather.load(now)
    if timestamp(new_year_languages.SHOWN_FROM) <= now:
        rides = timestamp(new_year_transport.SHOWN_FROM) <= now
        sections[:0] = [(new_year_languages.TITLES[code], new_year_languages.section(events, code)
                         + (new_year_transport.abroad(code) if rides else '')
                         + (new_year_weather.abroad(code, forecast) if forecast else '')) for code in ('en', 'sv')]
        updated = max(updated, timestamp(new_year_languages.SHOWN_FROM).astimezone(HELSINKI).date())
    if timestamp(new_year_events.SHOWN_FROM) <= now:
        sections.insert(0, (new_year_events.TITLE, new_year_events.section()))
        updated = max(updated, timestamp(new_year_events.SHOWN_FROM).astimezone(HELSINKI).date())
    if timestamp(new_year_events.DAY_FROM) <= now < timestamp(new_year_events.DAY_UNTIL):
        sections.insert(0, (new_year_events.DAY_TITLE, new_year_events.day_section()))
        updated = max(updated, timestamp(new_year_events.DAY_FROM).astimezone(HELSINKI).date())
    if timestamp(new_year_transport.SHOWN_FROM) <= now:
        sections.insert(0, (new_year_transport.TITLE, new_year_transport.section()))
        updated = max(updated, timestamp(new_year_transport.SHOWN_FROM).astimezone(HELSINKI).date())
    if timestamp(firework_bans.SHOWN_FROM) <= now:
        sections.insert(0, (firework_bans.TITLE, firework_bans.section()))
        updated = max(updated, timestamp(firework_bans.SHOWN_FROM).astimezone(HELSINKI).date())
    if forecast:
        sections.insert(0, (new_year_weather.TITLE, new_year_weather.section(forecast)))
        updated = max(updated, forecast['issued'].date())
    town_notes = {}
    for note in data['notes']:
        # A note added later (with revised_at) is left out of renders for an earlier clock,
        # so archived/fixed-clock renders stay reproducible.
        if note.get('revised_at') and timestamp(note['revised_at']) > now:
            continue
        if note.get('superseded_at') and timestamp(note['superseded_at']) <= now:
            continue
        body = html.escape(_copy(note['text']))
        if 'source' in note:
            body += ' ' + _link(note['source'], primary=True) + '.'
        heading = _copy(note['heading'])
        if note.get('towns'):
            for town in note['towns']:
                town_notes.setdefault(_copy(town), []).append((heading, f'<p>{body}</p>'))
        else:
            sections.append((heading, f'<p>{body}</p>'))
    if any(not re.fullmatch(r'/oppaat/[a-z0-9-]+/', url) for url, _ in data['related']):
        raise ValueError('Invalid guide crosslink')
    service = data['service']
    _copy(service['name'])
    _copy(service['summary'])
    service['end'] = max(e['expires_at'] for e in events).isoformat()
    title = _copy(data['title'])
    # The released introduction and metadata highlight specific acts.
    # Avoid advertising a cancelled performance there.
    description_copy = _copy_at(data['description'], data.get('description_revision'), now)
    description = service['summary'] if _advertises_cancelled(
        data.get('description_revision'), now, events) else Template(_copy(description_copy)).substitute(clocks)
    # A rewritten lead applies from its revision time; earlier renders keep the released one.
    lead = _copy_at(data['answer'], data.get('answer_revision'), now)
    answer = service['summary'] if _advertises_cancelled(
        data.get('answer_revision'), now, events) else Template(_copy(lead)).substitute(clocks)
    return dict(path=path, title=title, service=service, updated=updated.isoformat(),
                description=description, answer=answer,
                source=data['source'], source_label=_copy(data['source_label']),
                calendar_note=_copy(data['calendar_note']), sections=tuple(sections),
                events=tuple(events), related=tuple(map(tuple, data['related'])),
                town_notes=town_notes,
                fireworks_over=max(event['expires_at'] for event in events) <= now,
                change_feed=FEED, downloads={FEED: _changes(origin + path, title, events)})


def schema_item(event, url):
    """Do not promote a land-use permit to an event or guess a time or venue."""
    item = {'identifier': event['id'], 'name': event['name'], 'url': url,
            'description': event['programme']}
    if event['status'] == 'permit':
        return {'@type': 'Thing', **item}
    location = {'@type': 'Place', 'address': {'@type': 'PostalAddress', 'addressLocality': event['town']}}
    if event['venue']:
        location['name'] = event['venue']
    item.update({'@type': 'Event', 'location': location})
    if event['status'] == 'cancelled':
        item['eventStatus'] = 'https://schema.org/EventCancelled'

    def timing(session):
        if session.get('approximate'):
            return {'startDate': _local(session['start']).date().isoformat()}
        result = {'startDate': session['start']}
        if 'end' in session:
            result['endDate'] = session['end']
        return result

    sessions = event['sessions']
    if not sessions:
        item['startDate'] = event['startDate']
    elif len(sessions) == 1:
        item.update(timing(sessions[0]))
    else:
        item['startDate'] = timing(sessions[0])['startDate']
        item['subEvent'] = [
            {'@type': 'Event', 'name': session['label'], **timing(session),
             **({'eventStatus': item['eventStatus']} if 'eventStatus' in item else {})}
            for session in sessions]
    return item
