"""Subscribable iCalendar feeds of Finnish holidays, flag days and Kela payment dates.

Every event links back to the guide that explains it, so calendar subscribers return
to the site when the day comes. Dates are calendar facts mirrored from the guides.
"""
from datetime import date, timedelta, timezone

ORIGIN = 'https://uutistenlukija.fi'
PATH = '/kalenteri/suomen-pyhapaivat.ics'
KELA_PATH = '/kalenteri/kelan-maksupaivat-2027.ics'
KELA_GUIDE_PATH = '/oppaat/kelan-maksupaivat-2026-2027/'

# (date, summary, guide path)
EVENTS = (
    (date(2026, 10, 31), 'Pyhäinpäivä ja halloween', '/oppaat/pyhainpaiva-halloween-2026/'),
    (date(2026, 11, 1), 'Talvirengaskausi alkaa (1.11.–31.3.)', '/oppaat/talvirenkaat-2026/'),
    (date(2026, 11, 3), 'Veronpalautuksen 1. maksupäivä', '/oppaat/veronpalautus-2026/'),
    (date(2026, 11, 8), 'Isänpäivä (liputuspäivä)', '/oppaat/isanpaiva-2026/'),
    (date(2026, 11, 27), 'Black Friday', '/oppaat/black-friday-2026/'),
    (date(2026, 11, 29), '1. adventtisunnuntai', '/oppaat/adventti-2026/'),
    (date(2026, 12, 3), 'Veronpalautuksen 2. maksupäivä', '/oppaat/veronpalautus-2026/'),
    (date(2026, 12, 6), 'Itsenäisyyspäivä (liputuspäivä)', '/oppaat/itsenaisyyspaiva-2026/'),
    (date(2026, 12, 24), 'Jouluaatto', '/oppaat/joulu-2026/'),
    (date(2026, 12, 25), 'Joulupäivä', '/oppaat/joulu-2026/'),
    (date(2026, 12, 26), 'Tapaninpäivä', '/oppaat/joulu-2026/'),
    (date(2026, 12, 31), 'Uudenvuodenaatto', '/oppaat/joulu-2026/'),
    (date(2027, 1, 1), 'Uudenvuodenpäivä', '/oppaat/pyhapaivat-2027/'),
    (date(2027, 1, 6), 'Loppiainen', '/oppaat/pyhapaivat-2027/'),
    (date(2027, 2, 5), 'J. L. Runebergin päivä (liputuspäivä)', '/oppaat/pyhapaivat-2027/'),
    (date(2027, 2, 7), 'Laskiaissunnuntai', '/oppaat/paasiainen-2027/'),
    (date(2027, 2, 22), 'Hiihtolomaviikko 8 alkaa (Helsinki, Espoo, Vantaa, Turku, Pori)',
     '/oppaat/koulujen-loma-ajat-2026-2027/'),
    (date(2027, 2, 28), 'Kalevalan päivä, suomalaisen kulttuurin päivä (liputuspäivä)',
     '/oppaat/pyhapaivat-2027/'),
    (date(2027, 3, 1), 'Hiihtolomaviikko 9 alkaa (Tampere, Jyväskylä, Lahti, Mikkeli, Vaasa ym.)',
     '/oppaat/koulujen-loma-ajat-2026-2027/'),
    (date(2027, 3, 8), 'Hiihtolomaviikko 10 alkaa (Oulu, Kuopio, Joensuu, Kajaani, Rovaniemi)',
     '/oppaat/koulujen-loma-ajat-2026-2027/'),
    (date(2027, 3, 19), 'Minna Canthin päivä, tasa-arvon päivä (liputuspäivä)',
     '/oppaat/pyhapaivat-2027/'),
    (date(2027, 3, 21), 'Palmusunnuntai', '/oppaat/paasiainen-2027/'),
    (date(2027, 3, 26), 'Pitkäperjantai', '/oppaat/paasiainen-2027/'),
    (date(2027, 3, 28), 'Pääsiäispäivä; kesäaika alkaa (kellot tunti eteenpäin)',
     '/oppaat/paasiainen-2027/'),
    (date(2027, 3, 29), '2. pääsiäispäivä', '/oppaat/paasiainen-2027/'),
    (date(2027, 4, 7), 'Eduskuntavaalit: ennakkoäänestys alkaa (7.–13.4.)',
     '/oppaat/eduskuntavaalit-2027/'),
    (date(2027, 4, 9), 'Mikael Agricolan päivä, suomen kielen päivä (liputuspäivä)',
     '/oppaat/pyhapaivat-2027/'),
    (date(2027, 4, 18), 'Eduskuntavaalit (vaalipäivä, liputuspäivä)',
     '/oppaat/eduskuntavaalit-2027/'),
    (date(2027, 4, 27), 'Kansallinen veteraanipäivä (liputuspäivä)', '/oppaat/pyhapaivat-2027/'),
    (date(2027, 5, 1), 'Vappu, suomalaisen työn päivä (liputuspäivä)', '/oppaat/pyhapaivat-2027/'),
    (date(2027, 5, 6), 'Helatorstai', '/oppaat/pyhapaivat-2027/'),
    (date(2027, 5, 9), 'Eurooppa-päivä ja äitienpäivä (liputuspäivä)', '/oppaat/pyhapaivat-2027/'),
    (date(2027, 5, 12), 'J. V. Snellmanin päivä, suomalaisuuden päivä (liputuspäivä)',
     '/oppaat/pyhapaivat-2027/'),
    (date(2027, 5, 16), 'Helluntai', '/oppaat/pyhapaivat-2027/'),
    (date(2027, 5, 16), 'Kaatuneitten muistopäivä (liputuspäivä)', '/oppaat/pyhapaivat-2027/'),
    (date(2027, 6, 4), 'Puolustusvoimain lippujuhlan päivä (liputuspäivä)',
     '/oppaat/pyhapaivat-2027/'),
    (date(2027, 6, 25), 'Juhannusaatto', '/oppaat/pyhapaivat-2027/'),
    (date(2027, 6, 26), 'Juhannuspäivä, Suomen lipun päivä (liputuspäivä)',
     '/oppaat/pyhapaivat-2027/'),
    (date(2027, 7, 6), 'Eino Leinon päivä, runon ja suven päivä (liputuspäivä)',
     '/oppaat/pyhapaivat-2027/'),
    (date(2027, 8, 28), 'Suomen luonnon päivä (liputuspäivä)', '/oppaat/pyhapaivat-2027/'),
    (date(2027, 10, 1), 'Miina Sillanpään ja kansalaisvaikuttamisen päivä (liputuspäivä)',
     '/oppaat/pyhapaivat-2027/'),
    (date(2027, 10, 10), 'Aleksis Kiven päivä, suomalaisen kirjallisuuden päivä (liputuspäivä)',
     '/oppaat/pyhapaivat-2027/'),
    (date(2027, 10, 24), 'YK:n päivä (liputuspäivä)', '/oppaat/pyhapaivat-2027/'),
    (date(2027, 10, 31), 'Talviaika alkaa (kellot tunti taaksepäin)', '/oppaat/pyhapaivat-2027/'),
    (date(2027, 11, 6), 'Pyhäinpäivä', '/oppaat/pyhapaivat-2027/'),
    (date(2027, 11, 6), 'Ruotsalaisuuden päivä, Kustaa Aadolfin päivä (liputuspäivä)',
     '/oppaat/pyhapaivat-2027/'),
    (date(2027, 11, 14), 'Isänpäivä (liputuspäivä)', '/oppaat/pyhapaivat-2027/'),
    (date(2027, 11, 20), 'Lapsen oikeuksien päivä (liputuspäivä)', '/oppaat/pyhapaivat-2027/'),
    (date(2027, 12, 6), 'Itsenäisyyspäivä (liputuspäivä)', '/oppaat/pyhapaivat-2027/'),
    (date(2027, 12, 8), 'Jean Sibeliuksen päivä, suomalaisen musiikin päivä (liputuspäivä)',
     '/oppaat/pyhapaivat-2027/'),
    (date(2027, 12, 24), 'Jouluaatto', '/oppaat/pyhapaivat-2027/'),
    (date(2027, 12, 25), 'Joulupäivä', '/oppaat/pyhapaivat-2027/'),
    (date(2027, 12, 26), 'Tapaninpäivä', '/oppaat/pyhapaivat-2027/'),
)

# Verified 2027 monthly Kela & pension payment dates mirrored from /oppaat/kelan-maksupaivat-2026-2027/.
# Each entry is (date, summary, guide path).
_KELA_2027_SCHEDULE = (
    # (month, yleinen_asumistuki/opintoraha/tyoelake, elakkeensaajan_asumistuki,
    #  kansanelake, elatustuki, takuuelake, lapsilisa)
    (1, 4, 4, 7, 8, 22, 26),
    (2, 1, 4, 5, 10, 22, 26),
    (3, 1, 4, 5, 10, 22, 25),
    (4, 1, 2, 7, 9, 22, 23),
    (5, 3, 4, 7, 10, 21, 26),
    (6, 1, 4, 7, 10, 22, 25),
    (7, 1, 2, 7, 9, 22, 23),
    (8, 2, 4, 6, 10, 20, 26),
    (9, 1, 3, 7, 10, 22, 24),
    (10, 1, 4, 7, 8, 22, 26),
    (11, 1, 4, 5, 10, 22, 26),
    (12, 1, 3, 7, 10, 22, 23),
)

_KELA_BENEFIT_LABELS = (
    ('asumistuki-opintoraha-tyoelake', 'Yleinen asumistuki, opintoraha ja työeläke (maksupäivä)'),
    ('elakkeensaajan-asumistuki', 'Eläkkeensaajan asumistuki (Kela, maksupäivä)'),
    ('kansanelake', 'Kansaneläke (Kela, maksupäivä)'),
    ('elatustuki', 'Elatustuki (Kela, maksupäivä)'),
    ('takuuelake', 'Takuueläke (Kela, maksupäivä)'),
    ('lapsilisa', 'Lapsilisä (Kela, maksupäivä)'),
)

KELA_EVENTS = tuple(
    (date(2027, month, day), label, KELA_GUIDE_PATH)
    for month, *days in _KELA_2027_SCHEDULE
    for day, (_slug, label) in zip(days, _KELA_BENEFIT_LABELS)
)

# The 2027 subscription keeps its existing URL and UIDs. The daily calendar
# also needs the remaining payments of the previous year.
KELA_2026_EVENTS = tuple(
    (date(2026, month, day), label, KELA_GUIDE_PATH)
    for month, days in ((11, (2, 4, 6, 10, 20, 26)), (12, (1, 4, 7, 10, 22, 23)))
    for day, (_slug, label) in zip(days, _KELA_BENEFIT_LABELS)
)

_KELA_UID_SLUGS = tuple(
    slug
    for _month, *days in _KELA_2027_SCHEDULE
    for _day, (slug, _label) in zip(days, _KELA_BENEFIT_LABELS)
)


def _fold(line):
    raw = line.encode('utf-8')
    out, cur = [], b''
    for ch in line:
        b = ch.encode('utf-8')
        if len(cur) + len(b) > (75 if not out else 74):
            out.append(cur)
            cur = b''
        cur += b
    out.append(cur)
    return '\r\n '.join(x.decode('utf-8') for x in out) if raw else line


def _esc(text):
    return text.replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,').replace('\n', '\\n')


def _build_ics(now, prodid, calname, caldesc, events, uid_tags=None):
    stamp = now.astimezone(timezone.utc).strftime('%Y%m%dT000000Z')
    lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:' + prodid,
             'CALSCALE:GREGORIAN', 'METHOD:PUBLISH', 'X-WR-CALNAME:' + _esc(calname),
             'X-WR-CALDESC:' + _esc(caldesc),
             'X-WR-TIMEZONE:Europe/Helsinki', 'REFRESH-INTERVAL;VALUE=DURATION:P1D',
             'X-PUBLISHED-TTL:P1D']
    seen_uids = {}
    for index, (day, summary, path) in enumerate(events):
        url = ORIGIN + path
        if uid_tags is not None:
            uid_base = f'{day:%Y%m%d}-kela-{uid_tags[index]}'
        else:
            uid_base = f'{day:%Y%m%d}-{path.strip("/").replace("/", "-")}'
        count = seen_uids.get(uid_base, 0) + 1
        seen_uids[uid_base] = count
        uid = f'{uid_base}@uutistenlukija.fi' if count == 1 else f'{uid_base}-{count}@uutistenlukija.fi'
        lines += ['BEGIN:VEVENT',
                  'UID:' + uid,
                  'DTSTAMP:' + stamp,
                  f'DTSTART;VALUE=DATE:{day:%Y%m%d}',
                  f'DTEND;VALUE=DATE:{day + timedelta(days=1):%Y%m%d}',
                  'SUMMARY:' + _esc(summary),
                  'DESCRIPTION:' + _esc('Lue lisää: ' + url),
                  'URL:' + url, 'TRANSP:TRANSPARENT', 'END:VEVENT']
    lines.append('END:VCALENDAR')
    return '\r\n'.join(_fold(l) for l in lines) + '\r\n'


def ics(now):
    return _build_ics(
        now,
        '-//Uutistenlukija//Suomen pyhapaivat//FI',
        'Suomen pyhäpäivät ja tärkeät päivät',
        'Arkipyhät, liputuspäivät, hiihtolomat, eduskuntavaalit ja veronpalautukset 2026–2027. '
        'Jokaisessa merkinnässä linkki Uutistenlukijan oppaaseen.',
        EVENTS,
    )


def kela_ics(now):
    return _build_ics(
        now,
        '-//Uutistenlukija//Kelan maksupaivat 2027//FI',
        'Kelan maksupäivät 2027',
        'Lapsilisä, yleinen asumistuki, opintoraha, työeläke, eläkkeensaajan asumistuki, '
        'kansaneläke, elatustuki ja takuueläke vuonna 2027. Jokaisessa merkinnässä linkki oppaaseen.',
        KELA_EVENTS,
        uid_tags=_KELA_UID_SLUGS,
    )
