"""Conservative, offline selection from the primary capture. Never edit the packet."""
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from urllib.parse import unquote, urlsplit
from zoneinfo import ZoneInfo

from . import continuations
from .editorial import digest, timestamp


HELSINKI = ZoneInfo("Europe/Helsinki")
_MONTHS = "tammi helmi maalis huhti touko kesä heinä elo syys loka marras joulu".split()
_DATE = re.compile(r"(?<![\d.])(\d{1,2})\.\s*(?:(\d{1,2})\.\s*(20\d\d)|("
                   + "|".join(_MONTHS) + r")kuuta(?:\s+(20\d\d))?)(?!\d)", re.I)
_DEADLINE = re.compile(r"\b(?:kysely|vastausaika|vastata|kommentoi|haettavana|hakuaika|"
                       r"ilmoittautumi|lausuntoja|hakemukset|määräpäivä|määräaika)", re.I)
_LIMIT = re.compile(r"\b(?:asti|saakka|mennessä|viimeistään|päättyy|määräpäivä|määräaika)\b", re.I)
_RELEASE = re.compile(r"\b(?:julkaisee|julkaistaan|julkistetaan|julkistaa)\b", re.I)
_REVISION = re.compile(r"\b(?:tarken\w* tiedot|lopullise\w*|seuraava\w*|päivitet\w* tiedot)", re.I)
_RISK = re.compile(
    r"\bkadonn(?:ut|een|utta|eesta)\b.{0,60}\b(?:laps|alaikäi|tyttö|poika|\d+-vuotias)|"
    r"syöp[äa]|syövän|sairastu[i en]|diagnoosi|potilaskerto|itsemurh|"
    r"\beronsa jälkeen|joutui (?:talousvaikeuksiin|pulaan)|(?:asunnon|kodin) sähköt katkaist|"
    r"häätöuh|ulosotossa|kodittomaksi|velkakierte|maksuvaikeuks|perhetraged|"
    r"\b(?:epäil(?:l|y|t|e)|syytet|syyttää|väitet|väittää|rikosepäil|murha|henkiriko|"
    r"pahoinpit|raiskau|seksuaalirik|huhujen|vahvistamat|nimettöm\w* lähte|"
    r"yksityiseläm|haastattelussa kertoi|yhteistyössä \w*lehden)", re.I)
_ENDED = re.compile(r"\b(?:tilanne|häiriö|liikennehaitta|katko|vaara|keskeytys) (?:on )?"
                    r"(?:jo )?(?:ohi|päätty\w*|poistunut)|liikenne (?:on )?palautu\w* "
                    r"normaaliksi|liikenne sujuu (?:jälleen |taas )?normaalisti|"
                    r"\b(?:palvelu|tie) (?:on )?(?:jälleen|taas) (?:käytössä|avoinna)", re.I)
_BUS = re.compile(r"\b(?:\w*bussi|linja-auto)\w*\b", re.I)
_PIT = re.compile(r"(?:kaivant|kaivan[nm]|monttu|kuoppaan)", re.I)
_CHANGE = re.compile(r"muuttu|muutta|nouse|nousi|laski|laske|vähen|kasvoi|kallist|"
                     r"halpen|kiiht|hidast|lämpen|lämmenn|kaksinkertai|uusi[ta]|"
                     r"voimaan|hyväksy|vahvisti|sopi|yhteisymmärry|päätti|suljet|avata|"
                     r"avau|alkaa|päätty|peruu|katko|häiriö|poissa käytöstä|kysely|haettavana", re.I)
_COST = re.compile(r"inflaatio|kuluttajahinta|elinkustannus|ohjauskork|asumistuki|"
                   r"kansaneläk|lapsilisä|sähkön hin|lämmitysenergian hin|veroprosent", re.I)
_SERVICE = re.compile(r"kirjasto|terveysasem|päiväkoti|sähköis\w* palvel|joukkoliiken|"
                      r"bussilinj|junaliiken|junavuoro|liikennehäiriö|kiertotie|tietyö|"
                      r"käyttökatko|vedenjakelu|sähkökatko|palvelupiste|koulukuljetus", re.I)
_ACTION = re.compile(r"vastaa kyselyyn|voivat kommentoida|hae (?:tukea|paikkaa)|ilmoittaudu|"
                     r"voi (?:hakea|lainata|käyttää|vastata)|haetaan|kiertotie|korvaava|"
                     r"vaihtoehtoi\w* (?:reitti|palvelu)|asioi |tarkista |varaa aika", re.I)
_COMPARISON = re.compile(r"vuosi(?:muutos|tasolla)|kuukausimuutos|vuoden takai|verrattuna|"
                         r"edellis\w* (?:vuoden|kuukauden)|ilman maankäyttö|vertailukaud", re.I)
_DECISION = re.compile(r"\b(?:eduskunta|valtioneuvosto|hallitus|presidentti)\b.{0,65}"
                       r"\b(?:hyväksyi|vahvisti|päätti|sääti)\b", re.I)


def hold(text):
    """Headlines are negative signals only, never evidence for publication."""
    if _RISK.search(text):
        return "sensitive-or-unverified"
    if _ENDED.search(text):
        return "ended-disruption"
    if _BUS.search(text) and _PIT.search(text) and not re.search(
            r"kiertotie|poikkeusreitti|suljettu|häiriö jatkuu", text, re.I):
        return "incident-without-current-effect"
    return ""


def _dates(text, published):
    for match in _DATE.finditer(text):
        day, month, year, name, long_year = match.groups()
        month = int(month) if month else 1 + _MONTHS.index(name.casefold())
        # A bare "17. joulukuuta" is usable only inside a dated December
        # report. Never silently roll a bare date over New Year.
        if not (year or long_year) and month != published.month:
            continue
        try:
            yield date(int(year or long_year or published.year), month, int(day)), match
        except ValueError:
            continue


@dataclass(frozen=True)
class Milestone:
    kind: str
    day: date

    @property
    def label(self):
        return {"deadline": "Määräpäivä", "revision": "Lähteen ilmoittama julkaisupäivä"}[self.kind]


def milestone(source, draft=None):
    """Require one unambiguous date in context, also in A-cited copy for display."""
    try:
        published = timestamp(source.get("published_at")).astimezone(HELSINKI).date()
    except (TypeError, ValueError):
        return None

    def find(text):
        found = set()
        for day, match in _dates(text, published):
            if day < published:
                continue
            before, after = text[max(0, match.start() - 140):match.start()], text[match.end():match.end() + 40]
            # Do not let a cue in an adjacent sentence or heading date an event.
            prefix = re.split(r"[\n!?]|\.(?=\s+[A-ZÅÄÖ])", before)[-1]
            suffix = re.split(r"[\n.!?]", after)[0]
            if _DEADLINE.search(prefix) and (_LIMIT.search(prefix + suffix)
                                             or re.search(r"\d{1,2}\.\s*[–-]\s*$", prefix)):
                found.add(Milestone("deadline", day))
            if _RELEASE.search(prefix) and _REVISION.search(prefix):
                found.add(Milestone("revision", day))
        return found

    candidates = find(source.get("text", ""))
    if len(candidates) != 1:
        return None
    if draft is not None:
        cited = set()
        for paragraph in draft.get("paragraphs", ()):
            if source.get("id") in paragraph.get("source_ids", ()):
                cited.update(find(paragraph["text"]))
        candidates &= cited
    return next(iter(candidates)) if len(candidates) == 1 else None


def _event_day(value):
    try:
        if len(value) == 10:
            return date.fromisoformat(value)
        return timestamp(value).astimezone(HELSINKI).date()
    except (TypeError, ValueError):
        return None


def event_key(packet):
    """Never use an issuer, fetch day or a shared place alone as event identity."""
    source = (packet.get("sources") or [{}])[0]
    title = source.get("title", "")
    text = source.get("text", "")
    subject = continuations.subject(packet, {"title": title})
    places = subject.places
    if isinstance(packet.get("place"), str) and packet["place"].strip():
        places = {packet["place"].strip()}
    issue = packet.get("issue_id")
    day = _event_day(packet.get("effective_date") or source.get("effective_date"))
    published = _event_day(source.get("published_at"))
    if _BUS.search(title) and _PIT.search(title):
        issue = "bus-worksite-pit"
        if not day and published:
            dates = {d for d, _ in _dates(title, published)}
            if not dates:
                dates = {d for d, _ in _dates(text[:360], published)}
            if len(dates) == 1:
                day = dates.pop()
            elif not dates:
                # A past-tense report that names the incident weekday, e.g.
                # the second Vantaa report on Saturday. Never use an undated
                # report's publication day as an unconditional event date.
                weekdays = ("maanantaina", "tiistaina", "keskiviikkona", "torstaina",
                            "perjantaina", "lauantaina", "sunnuntaina")
                when = [i for i, word in enumerate(weekdays) if word in text[:360].casefold()]
                if len(when) == 1 and re.search(r"suistui|ajautui|putosi", title, re.I):
                    delta = (published.weekday() - when[0]) % 7
                    if delta <= 2:
                        day = published - timedelta(days=delta)
    elif "inflation" in subject.issues and not issue:
        period = re.search(r"\b(" + "|".join(_MONTHS) + r")kuu(?:ssa|n)?\s+(20\d\d)\b", title, re.I)
        if period:
            issue = "consumer-price-index"
            places = {"Suomi"}
            day = date(int(period[2]), _MONTHS.index(period[1].casefold()) + 1, 1)
    elif not issue:
        for name, pattern in (("urban-park-survey", r"kaupunkipuisto\w*.*kysely|kysely.*kaupunkipuisto"),
                              ("municipal-tax", r"kunnallisvero|kuntavero"),
                              ("school-transport", r"koulukuljetu"),
                              ("water-outage", r"vesikatko|vedenjakelu\w* keskey")):
            if re.search(pattern, title, re.I):
                issue = name
                break
    if issue and not day and published:
        step = milestone(source)
        dates = {d for d, _ in _dates(title, published)}
        if step and step.kind == "deadline":
            day = step.day
        elif len(dates) == 1:
            day = dates.pop()
    if not isinstance(issue, str) or not issue.strip() or len(places) != 1 or not day:
        return None
    return (next(iter(places)).casefold(), issue.strip().casefold(), day.isoformat())


def preview(recipe):
    """Order the bounded feed pool before collection. Ties keep provider rotation."""
    title = recipe.get("_headline") or recipe.get("title") or unquote(
        urlsplit(recipe["url"]).path).replace("-", " ")
    provider = recipe.get("provider")
    if provider in ("fmi-warnings", "fintraffic-traffic"):
        return 4
    if _COST.search(title) or _DEADLINE.search(title) or _DECISION.search(title):
        return 3
    if provider in ("stat", "weekly-economy", "earnings") or _SERVICE.search(title):
        return 2
    return 0 if recipe.get("family") == "nasa-modis" else 1


@dataclass(frozen=True)
class Decision:
    audience: tuple[int, str]
    pressure: tuple[int, str]
    addition: tuple[int, str]
    action: tuple[int, str]
    consequence: str
    follow_up: str
    event: tuple | None
    rejection: str = ""

    @property
    def total(self):
        return sum(item[0] for item in (self.audience, self.pressure, self.addition, self.action))

    @property
    def eligible(self):
        return not self.rejection and bool(self.consequence and self.addition[0] and self.total >= 5)


def evidence(packet):
    """Collector and ingest still enforce full freshness, source and reuse policy."""
    from .source_policy import check_sources
    try:
        check_sources(packet)
        basis = packet.get("publication_basis") or {}
        policy = basis.get("policy")
        if packet.get("fixture") is not False or packet.get("private_only") or not basis.get("source_sha256"):
            return False
        if policy == "explainer-sources-v2":
            return packet.get("kind") == "explainer" and packet["sources"][0].get("primary_type") == "official_document"
        if policy not in ("official-text-v1", "earnings-text-v1", "weekly-economy-text-v1"):
            return False
        source = packet["sources"] if policy == "weekly-economy-text-v1" else packet["sources"][0]
        return basis.get("source_fields_sha256") == digest(source)
    except (TypeError, ValueError, KeyError, IndexError):
        return False


def assess(packet, now, events=()):
    """Reasons are private commissioning notes. Evidence may only come from A."""
    primary = (packet.get("sources") or [{}])[0]
    basis = packet.get("publication_basis") or {}
    title = primary.get("title", "")
    text = title + "\n" + primary.get("text", "")
    key = event_key(packet)
    step = milestone(primary)
    local_day = now.astimezone(HELSINKI).date()
    delay = (step.day - local_day).days if step else None
    deadline = step and step.kind == "deadline"
    danger = hold(basis.get("topic_title", "")) or hold(text)
    if key and key in events:
        danger = "duplicate-event"
    elif packet.get("kind") == "explainer" and (
            not primary.get("published_at") or now - timestamp(primary["published_at"]) > timedelta(hours=48)):
        danger = "no-new-primary-consequence"
    elif deadline and delay < 0:
        danger = "expired-deadline"
    elif not danger and not evidence(packet):
        danger = "unverified-primary"
    audience = (0, "No defined public audience")
    pressure = (0, "No dated change")
    addition = (0, "No supported comparison or service detail")
    action = (0, "No evidenced reader action")
    consequence = ""
    if not danger:
        structured = basis.get("provider") in ("fmi-warnings", "fintraffic-traffic")
        money = _COST.search(title)
        comparison = _COMPARISON.search(text) and len(re.findall(r"\d+[,.]?\d*\s*(?:%|euro|milj)", text)) >= 2
        if structured:
            audience = (2, "Travellers in the affected areas")
            pressure = (2, "Active or approaching disruption")
            addition = (2, "Pair affected area with the effective interval")
            action = (1, "Check the affected route or time")
            consequence = "Travel conditions or access change"
            if expired_transport(primary, now):
                danger = "expired-disruption"
        elif deadline and _ACTION.search(text):
            audience = (1, "Eligible applicants or local participants")
            pressure = (2 if delay <= 3 else 1, "Dated closing window")
            addition = (2, "Put the verified action route beside the closing date")
            action = (2, "Respond or apply using the primary source")
            consequence = "A participation or application window closes"
        elif packet.get("weekly_economy") or (packet.get("earnings_baseline") or {}).get("available"):
            audience = (1, "Readers of the economy series")
            pressure = (1, "New reporting period")
            addition = (2, "Show the reproducible change against the historical baseline")
            action = (1, "Compare periods and assumptions")
            consequence = "A new period changes the measured comparison"
        elif (comparison or basis.get("primary_data")) and (_CHANGE.search(text) or money):
            audience = (2, "Households or national series") if money or basis.get("provider") == "stat" else (1, "Local comparison")
            pressure = (1, "New measured change")
            addition = (2, "Compare like units and separate periods or coverage boundaries")
            if money:
                action = (1, "Compare the affected costs")
            consequence = "A measured cost or public indicator changes"
        elif _SERVICE.search(title) and _CHANGE.search(title):
            audience = (1, "Users of the named service")
            pressure = (2, "Service interrupted") if re.search(r"katko|häiriö|poissa käytöstä|suljettu", title, re.I) else (1, "Service access changes")
            if _ACTION.search(text):
                addition = (1, "Explain what users can do at the changed service")
                action = (2, "Use the specified service or alternative")
            consequence = "A local service changes access"
        elif _DECISION.search(text) and re.search(r"voimaan", text, re.I) and _DATE.search(text):
            audience = (2, "National decision with a legal consequence")
            pressure = (1, "Adopted measure")
            addition = (2, "Separate adoption and commencement for the affected group")
            consequence = "National public-interest decision, no immediate personal action required"
    follow_up = (f"{step.kind} {step.day.isoformat()}" if step else
                 "No unambiguous primary-source deadline or scheduled revision")
    return Decision(audience, pressure, addition, action, consequence, follow_up, key, danger)


def expired_transport(source, now):
    """Use only the collector's explicit Finnish times, never the fetch clock."""
    ends = re.findall(r"(?:Ilmoitettu päättymisaika: |–)(\d+\.\d+\.20\d\d klo \d\d\.\d\d) \(Suomen aika\)",
                      source.get("text", ""))
    try:
        return bool(ends) and all(datetime.strptime(end, "%d.%m.%Y klo %H.%M").replace(
            tzinfo=HELSINKI, fold=0).astimezone(timezone.utc) <= now for end in ends)
    except ValueError:
        return True
