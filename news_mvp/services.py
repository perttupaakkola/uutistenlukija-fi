"""One ordered catalogue per build. Promotion windows are Helsinki time, end exclusive."""
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from . import avoimet_ovet, continuations, hiihtoloma, holiday_reference, junavahti, kunnallisvero, loppiainen, new_year_hours, utility_guides

HELSINKI = ZoneInfo("Europe/Helsinki")


@dataclass(frozen=True)
class Window:
    topic: str
    name: str
    summary: str
    start: str
    end: str
    priority: int
    lead_from: str = ""
    places: tuple[str, ...] = ()
    event_day: str = ""
    fades_from: str = ""  # Most of it is over: still current, but no longer among the first.

    def includes(self, local):
        return (datetime.fromisoformat(self.start).replace(tzinfo=HELSINKI) <= local
                < datetime.fromisoformat(self.end).replace(tzinfo=HELSINKI))

    def rank(self, local):
        if self.fades_from and local.date().isoformat() >= self.fades_from:
            return self.priority + 50
        return 0 if self.lead_from and local.date().isoformat() >= self.lead_from else self.priority


# These are discovery windows, never publication dates or a claim that a venue
# is open. The guide itself carries the exceptions, sessions and sources.
WINDOWS = {
    "/oppaat/joulumarkkinat-2026/": Window(
        "markets", "Joulumarkkinat 2026", "Joulutorit ja myyjäiset paikkakunnittain.",
        "2026-11-01", "2027-01-11", 10, fades_from="2026-12-27"),  # Vallila through 10 January
    "/oppaat/lucian-paiva-2026/": Window(
        "lucia", "Lucian päivän tapahtumat 2026", "Lucia-tilaisuuksien paikat ja päivät kunnittain.",
        "2026-12-01", "2026-12-14", 20, event_day="2026-12-13"),
    "/oppaat/joulu-2026/": Window(
        "hours", "Joulu 2026 ja kauppojen aukioloajat", "Kauppakeskusten ja myymälöiden poikkeusajat 24.–26.12.",
        "2026-12-01", "2026-12-27", 30, lead_from="2026-12-23",
        places=("Espoo", "Helsinki", "Hämeenlinna", "Joensuu", "Jyväskylä", "Kempele", "Kerava",
                "Kokkola", "Kouvola", "Kuopio", "Lahti", "Lappeenranta", "Lempäälä", "Oulu", "Pori",
                "Porvoo", "Raisio", "Rovaniemi", "Salo", "Tampere", "Turku", "Vaasa", "Vantaa")),
    "/oppaat/kunnallisvero-2027/": Window(
        "municipal-tax", "Kunnallisvero 2027", "Kuntien tuloveroprosentit, muutokset ja ladattava taulukko.",
        "2026-12-09", "2028-01-01", 50),
    "/oppaat/verokortti-2027/": Window(
        "tax-card", "Verokortti 2027", "Veroprosentti, tuloraja, asteikko ja palkansaajan maksut.",
        "2026-12-17", "2027-04-01", 62),
    "/oppaat/joulukuusen-kerays-2027/": Window(
        "tree-collection", "Joulukuusen keräys 2027", "Milloin kuusi haetaan ja mitä se maksaa, kunnittain.",
        "2026-12-24", "2027-02-01", 35),
    "/oppaat/avoimet-ovet-2027/": Window(
        "school-open-days", "Avoimet ovet 2027", "Lukioiden ja ammattikoulujen esittelypäivät kunnittain.",
        "2026-12-30", "2027-02-17", 33),
    "/oppaat/joulupaketit-2026/": Window(
        "parcels", "Joulupaketit 2026", "Viimeiset lähetyspäivät kuljetusyhtiöittäin.",
        "2026-12-01", "2026-12-19", 70),
    "/oppaat/kauneimmat-joululaulut-2026/": Window(
        "carols", "Kauneimmat Joululaulut 2026", "Tilaisuudet paikkakunnittain.",
        "2026-11-20", "2027-01-07", 80),
    "/oppaat/kelan-maksupaivat-2026-2027/": Window(
        "payments", "Kelan maksupäivät 2026–2027", "Lapsilisä, asumistuki ja eläkkeet kuukausittain.",
        "2026-10-16", "2028-01-01", 90),
    "/oppaat/pyhapaivat-2027/": Window(
        "holidays", "Arkipyhät 2027", "Pyhäpäivät ja pitkät viikonloput.",
        "2026-12-01", "2028-01-01", 100),
    "/oppaat/koulujen-loma-ajat-2026-2027/": Window(
        "school-break", "Hiihtoloma 2027", "Koulujen lomaviikot kunnittain ja ladattava taulukko.",
        "2027-01-12", "2027-03-13", 110),
    "/oppaat/laskettelukausi-2026-2027/": Window(
        "ski-season", "Laskettelukausi ja lumitilanne 2026–2027",
        "Rinteet, lumitilanne, ajokeli ja hiihtolomaviikot.",
        "2026-12-20", "2027-03-16", 115),
    "/oppaat/talvirenkaat-2026/": Window(
        "tyres", "Talvirenkaat 2026–2027", "Renkaanvaihto ja urasyvyys.",
        "2026-10-15", "2027-04-01", 120),
    "/oppaat/elakkeet-2027/": Window(
        "pensions", "Eläkkeet 2027", "Takuueläke, kansaneläke ja työeläke.",
        "2026-12-01", "2028-01-01", 130),
    "/oppaat/paasiainen-2027/": Window(
        "easter", "Pääsiäinen 2027", "Pitkäperjantai ja pääsiäispyhät.",
        "2027-02-01", "2027-03-30", 140, event_day="2027-03-29"),
    "/oppaat/eduskuntavaalit-2027/": Window(
        "elections", "Eduskuntavaalit 2027", "Vaalipäivä ja ennakkoäänestys.",
        "2027-01-01", "2027-04-19", 150, event_day="2027-04-18"),
    "/oppaat/kellojen-siirto-2026/": Window(
        "clock", "Kellojen siirto syksyllä 2026", "Talviaikaan siirtyminen 25.10.",
        "2026-10-08", "2026-10-26", 10, event_day="2026-10-25"),
    "/oppaat/halloween-tapahtumat-2026/": Window(
        "halloween", "Halloween-tapahtumat 2026", "Tapahtumien päivät ja paikat.",
        "2026-10-15", "2026-11-01", 20, event_day="2026-10-31"),
    "/oppaat/isanpaiva-2026/": Window(
        "fathers-day", "Isänpäivä 2026", "Tapahtumat ja brunssit.",
        "2026-10-25", "2026-11-09", 30, event_day="2026-11-08"),
    holiday_reference.PATH: Window(
        "autumn-break", "Syysloma 2026", "Maksutonta tekemistä lapsille ja perheille.",
        "2026-10-09", holiday_reference.EXPIRES.replace(tzinfo=None).isoformat(), 40),
}


# From 27 December the same guide opens with the New Year hours, so its entrances say so.
NEW_YEAR_SHOPS = Window(
    "hours", "Kauppojen aukioloajat uutenavuotena",
    "Ruokakaupat ja kauppakeskukset 31.12.2026 ja 1.1.2027 paikkakunnittain.",
    "2026-12-27", new_year_hours.SHOWN_UNTIL[:19], 5, places=tuple(new_year_hours.shop_towns()))


EPIPHANY = Window(
    "epiphany", "Loppiaisen tapahtumat 6.1.2027",
    "Loppiaistulet, tanssit, konsertit ja kauppojen aukiolo paikkakunnittain.",
    "2027-01-02", loppiainen.OVER_FROM[:19], 5, places=tuple(sorted(loppiainen.towns())))


SCHOOL_START = Window(
    "school-break", "Koulut alkavat 4.–11.1.2027",
    "Joululoman jälkeinen ensimmäinen koulupäivä ja hiihtolomaviikko kunnittain.",
    "2026-12-28", "2027-01-12", 38)


def _window(path, local):
    if path == "/oppaat/koulujen-loma-ajat-2026-2027/" and SCHOOL_START.includes(local):
        return SCHOOL_START
    if path == "/oppaat/joulu-2026/":
        for window in (NEW_YEAR_SHOPS, EPIPHANY):
            if window.includes(local):
                return window
    return WINDOWS.get(path)


@dataclass(frozen=True)
class Service:
    path: str
    name: str
    summary: str
    updated: str
    window: Window | None
    places: tuple[str, ...]
    current: bool
    evidence: str

    @property
    def topic(self):
        return self.window.topic if self.window else None

    def search_row(self):
        # No guide body, source material, downloads or artificial published time.
        return {"path": self.path, "title": self.name, "summary": self.summary,
                "current": self.current, "places": self.places}


def _guide_entry(guide, local, events):
    path = guide["path"]
    window = (Window("new-year", priority=40, **guide["service"])
              if path == utility_guides.GUIDE_PATHS[31] else _window(path, local))
    current = bool(window and window.includes(local))
    places = {row["town"] for row in events}
    # A town with no dates left must not trigger a current local recommendation.
    # This is the last listed date, not the set of individual opening days.
    if current and "event_sections" in guide:
        if window.topic == "new-year":
            places = {row["town"] for row in events
                      if row["status"] != "cancelled" and local < row["expires_at"]}
        else:
            places = {row["town"] for row in events
                      if (row.get("endDate") or row.get("startDate", "")) >= local.date().isoformat()}
        current = bool(places)
    if window and window.topic == "municipal-tax":
        places = {row["kunta"] for row in kunnallisvero.load_data()}
    if window and window.topic == "school-break":
        places = set(hiihtoloma.places())
    if window:
        places.update(window.places)
    return Service(path, window.name if window else guide["title"],
                   window.summary if window else guide["description"][:320], guide["updated"],
                   window, tuple(sorted(places)), current, "reviewed-guide")


def catalogue(now, guides, events, train_day=None):
    """Include only canonical guide records and a successfully built, dated train page."""
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("Aware current time required")
    local = now.astimezone(HELSINKI)
    entries = []
    for guide in guides:
        if guide["path"] not in utility_guides.GUIDE_PATHS:
            raise ValueError("Unknown guide route")
        entries.append(_guide_entry(guide, local, events.get(guide["path"], ())))
    holiday = WINDOWS[holiday_reference.PATH]
    entries.append(Service(holiday_reference.PATH, holiday.name, holiday.summary, "2026-10-18",
                           holiday, (), holiday.includes(local), "reviewed-guide"))
    if train_day is not None and train_day < local.date():
        # A retained day stays findable under its actual date. Only the most
        # recent complete calendar day qualifies for a current slot.
        day = f"{train_day.day}.{train_day.month}.{train_day.year}"
        window = Window("rail", f"Junavahti: junien täsmällisyys {day}",
                        f"Myöhästymiset ja peruutukset lähtöpäivän {day} mukaan.",
                        (train_day + timedelta(days=1)).isoformat(),
                        (train_day + timedelta(days=2)).isoformat(), 60)
        entries.append(Service(junavahti.PATH, window.name, window.summary, train_day.isoformat(),
                               window, (), window.includes(local), "built-snapshot"))
    entries.sort(key=lambda item: (not item.current, item.window.rank(local) if item.current else 0))
    result = {item.path: item for item in entries}
    if len(result) != len(entries):
        raise ValueError("Duplicate service route")
    return result


def current(catalogue):
    return [entry for entry in catalogue.values() if entry.current]


# A window this short is a season; longer ones are standing references that need a reviewed link.
SEASON_DAYS = 100
SEASON_LINKS = 4


def in_season(entry):
    window = entry.window
    if not window:
        return False
    length = datetime.fromisoformat(window.end).date() - datetime.fromisoformat(window.start).date()
    return entry.current and entry.evidence == "reviewed-guide" and length <= timedelta(days=SEASON_DAYS)


def season_links(path, catalogue, taken):
    """This season's lists, best first, so a new list is linked from every guide on its first day."""
    return [(entry.path, entry.name) for entry in current(catalogue)
            if in_season(entry) and entry.path != path and entry.path not in taken][:SEASON_LINKS]


def town_links(path, catalogue, now):
    """What else this season's guides hold for one town: {town: ((href, label), ...)}, straight to its own place there.

    30 Dec 2026: every visitor of the week landed on the New Year list, and on a phone its first link to
    another page came 175 screens down.
    """
    result = {}

    def add(target, label, towns, anchor):
        entry = catalogue.get(target)
        if entry and entry.current and target != path:
            for town in towns:
                result.setdefault(town, []).append((f"{target}#{anchor(town)}", label))

    christmas, schools = catalogue.get("/oppaat/joulu-2026/"), "/oppaat/koulujen-loma-ajat-2026-2027/"
    if christmas and christmas.window is NEW_YEAR_SHOPS:
        add(christmas.path, "Kauppojen aukioloajat 31.12. ja 1.1.", new_year_hours.shop_towns(), utility_guides._anchor)
    elif christmas and christmas.window is EPIPHANY:
        add(christmas.path, "Loppiaisen tapahtumat 6.1.", sorted(loppiainen.towns()), utility_guides._anchor)
    started = schools in catalogue and catalogue[schools].window is not SCHOOL_START
    add(schools, "Hiihtoloma 2027" if started else "Koulujen alku tammikuussa ja hiihtoloma",
        hiihtoloma.places(), hiihtoloma._anchor)
    add("/oppaat/avoimet-ovet-2027/", "Lukioiden ja ammattikoulujen avoimet ovet",
        avoimet_ovet.upcoming_towns(now.astimezone(HELSINKI).date()), avoimet_ovet.anchor)
    return {town: tuple(links) for town, links in result.items()}


def guide_links(guide, catalogue, reports):
    """Reviewed cross-links without expired seasonal shortcuts, then the lists in season now."""
    entry = catalogue[guide["path"]]
    links = continuations.report_links(reports, entry.topic, entry)
    for path, label in guide["related"]:
        target = catalogue.get(path)
        if target:
            if target.current or path in {"/oppaat/sahkokatko/", "/oppaat/palovaroittimen-tarkistus/"}:
                links.append((path, target.name))
        elif path == "/oppaat/#oppaat-junamatka-title":
            continue
        elif path.startswith(("/categories/", "/oppaat/#")):
            links.append((path, label))
    links.extend(season_links(guide["path"], catalogue, {path for path, _ in links}))
    return tuple(links)
