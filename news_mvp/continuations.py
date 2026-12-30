"""Conservative issue and locality tags for reviewed Finnish headlines."""
import re
from dataclasses import dataclass
from datetime import timedelta

from . import utility_guides
from .editorial import timestamp

# Explicit subjects only. Publisher, desk, trend verbs, numbers and a shared
# place can never make an unrelated pair eligible.
_ISSUES = {
    "inflation": r"\b(?:inflaatio|kuluttajahintaindeksi|ykhi\b)",
    "energy-imports": r"\benergiatuon(?:ti|ni)",
    "bankruptcies": r"\bkonkurss(?:ien|it|ihakemu)",
    "mobile-5g": r"\b5g[- ]verk",
    # Reports of one airspace incident follow each other for days under different headlines.
    "airspace": r"\balueloukkau|\baluetta loukka|\bilmatila\w* loukka|\bloukan\w+ \w*\s?ilmatila|"
                r"\bampu(?:i|ivat) alas\b|\balas ammut|"
                r"\w*ohju(?:s|ks)(?!puolust|harjoi)\w*\b.*\b(?:suome|pyhäjärv|räjäyt|raivat)|"
                r"\b(?:suome|pyhäjärv)\w*\b.*ohju(?:s|ks)(?!puolust|harjoi)",
    "pihlajasaari": r"\bpihlajasaar\w* (?:kehittämi|laituri)",
}
_SERVICES = {
    "markets": r"\b(?:joulu(?:markkin|tor|myyjäis)|tuomaan markkin)",
    "lucia": r"\blucia(?:n)?(?:\b|kulkue|juhla)",
    "new-year": r"\b(?:uuden\s?vuoden|uusivuosi).*\b(?:ilotulitu|juhl|valotaide|ohjelm)|"
                r"\bilotulitu.*\b(?:uutena\s?vuotena|uuden\s?vuoden)",
    "municipal-tax": r"\b(?:kunnallisvero|kuntavero|(?:kunnan|kuntien) tuloveroprosent)",
    "tax-card": r"\b(?:(?:muutos)?verokort\w*|tuloveroasteik\w*|työttömyysvakuutusmaksu\w*)",
    "parcels": r"\bjoulu(?:paket|post|lähety)",
    "carols": r"\bkauneim\w* joululaulu",
    "payments": r"\bkelan?\b.*\b(?:maksupäiv|maksuaika)",
    "tyres": r"\b(?:talvirenka|talvirenga|renkaanvaih)",
    "school-break": r"\b(?:hiihtolom|talvilom)",
    "clock": r"\b(?:kellojen siir|talviaika)",
    "elections": r"\beduskuntavaal",
    "pensions": r"\b(?:takuueläk|kansaneläk|työeläk)",
    "library": r"\bkirjasto",
}
_LOCAL = {"library", "markets", "lucia", "new-year", "carols", "hours", "school-break"}
_PLACES = {town.casefold(): town for town in utility_guides._TOWN_LOCATIVES}
_PLACES.update({form.casefold(): town for town, form in utility_guides._TOWN_LOCATIVES.items()})
_PLACES.update({town.casefold() + "n": town for town in utility_guides._TOWN_LOCATIVES})
_PLACES.update({"helsingin": "Helsinki", "turun": "Turku", "vihdin": "Vihti",
                "tampereen": "Tampere", "lahden": "Lahti", "joensuun": "Joensuu",
                "jyväskylän": "Jyväskylä", "vantaan": "Vantaa", "liedon": "Lieto"})


@dataclass(frozen=True)
class Subject:
    title: str
    issues: frozenset
    services: frozenset
    places: frozenset
    years: frozenset


def _places(text):
    return {_PLACES[word] for word in re.findall(r"[\w-]+", text.casefold()) if word in _PLACES}


EVENTS = frozenset({"airspace", "breach"})


def _events(packet):
    """The story picker's own reading of the source, so that links need no known headline word.

    On 30 Dec 2026 "Venäjä myönsi vastuunsa risteilyohjuksesta" led to a car chase ("myönsi") and to none
    of the six earlier reports of the missile: its headline had no word pair the list above knows.
    """
    from . import consequence  # consequence imports this module
    primary = (packet.get("sources") or [{}])[0]
    found = set()
    if consequence.state_incident(str(primary.get("title") or ""), str(primary.get("text") or "")):
        found.add("airspace")
    if consequence.breach_story(packet):
        found.add("breach")
    return found


def subject(packet, draft):
    title = str(draft.get("title") or "").casefold()
    places = _places(title)
    sources = packet.get("sources") or []
    publisher = str(sources[0].get("publisher") or "") if sources else ""
    municipal = re.search(r"\b(?:kaupunki|kunta|municipality)\b", publisher, re.I)
    if not places and municipal:
        places = _places(publisher)
    issues = {key for key, pattern in _ISSUES.items() if re.search(pattern, title)}
    if "inflation" in issues and re.search(r"\b(?:euroalue|eu:n|yhdysval|ruots|saks|britanni)", title):
        issues.remove("inflation")
    # Explicit, editor-assigned issue IDs can connect differently worded reports.
    issue_id = packet.get("issue_id")
    if isinstance(issue_id, str) and issue_id.strip():
        issues.add("issue:" + issue_id.strip())
    issues |= _events(packet)
    topics = {key for key, pattern in _SERVICES.items() if re.search(pattern, title)}
    if re.search(r"\bjoulu|tapaninpäiv", title) and re.search(r"\baukiolo|\bauki\b|\bkiinni\b", title):
        topics.add("hours")
    if (re.search(r"\b(?:lähi|kauko|matkustaja)?jun(?:a|i)|\brautatie", title)
            and re.search(r"täsmällis|myöhäs|peruu|viiväs|viive|häiriö", title)):
        topics.add("rail")
    if "library" in topics and re.search(r"\b(?:remont|peruskorja)", title) and not places and municipal:
        issues.add("library-renovation:" + publisher.casefold())
    if str(draft.get("category") or "").casefold() in {"maailma", "ulkomaat"}:
        topics.clear()
        issues &= {issue for issue in issues if issue.startswith("issue:")}
    return Subject(" ".join(re.findall(r"[\w]+", title)), frozenset(issues), frozenset(topics),
                   frozenset(places), frozenset(re.findall(r"\b20\d\d\b", title)))


def score(left, right):
    if not left.title or not right.title or left.title == right.title:
        return 0
    if left.issues & right.issues:
        return 10
    if not left.services & right.services or not left.places & right.places:
        return 0
    if left.years and right.years and not left.years & right.years:
        return 0
    return 8


def match_service(subject, current):
    for entry in current:
        if not entry.current or entry.topic not in subject.services:
            continue
        if entry.topic in _LOCAL and not subject.places:
            continue
        if entry.places and subject.places and not subject.places.intersection(entry.places):
            continue
        if subject.years and not any(year in entry.name + entry.summary for year in subject.years):
            continue
        return entry
    return None


def recent_reports(articles, subjects, now, article_path):
    """Newest eligible reports only. Input already excludes duplicates and withdrawals."""
    reports = {}
    for job, _packet, draft, _review in articles:
        if not timedelta(0) <= now - timestamp(job["created_at"]) <= timedelta(days=30):
            continue
        subject = subjects[job["id"]]
        for topic in subject.services:
            reports.setdefault(topic, []).append((subject, "/" + article_path(job), draft["title"]))
    return reports


def report_links(reports, topic, service=None):
    return [(path, title) for subject, path, title in reports.get(topic, ())
            if service is None or match_service(subject, (service,))][:2]
