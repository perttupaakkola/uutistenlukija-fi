"""Publication-anchored reading links and a small shared latest-news feed."""
import json
from functools import lru_cache
import re
from datetime import timedelta

from . import consequence, continuations, listing_alerts
from .editorial import timestamp

LATEST_FILE = "latest-stories.json"
SCRIPT_FILE = "article-news.js"
LATEST_LIMIT = 10  # Five visible rows after excluding this story and three reading links.
GUIDE_NEWS_LIMIT = 5
GUIDE_NEWS_AGE = timedelta(days=7)
_STOP = frozenset((
    "ja sekä tai on ovat oli ole ei joka kun kuin myös nyt uusi uuden mukaan kertoo sai saa "
    "suomen suomi vuonna vuoden uutinen uutiset kasvaa kasvoi nousee nousi laskee laski "
    "alkaa alkoi avataan avattiin lisääntyy lisääntyivät muuttuu muuttui nuorten lasten "
    "asukkaiden ihmisten kaikkien tänään huomenna eilen ensi viime kuluvan aikana"
).split())
_GENERIC = re.compile(r"(?:prosent\w*|euro\w*|milj\w*|tuhat\w*|"
                      r"(?:tammi|helmi|maalis|huhti|touko|kesä|heinä|elo|syys|loka|marras|joulu)kuu\w*)$")


def alert_kind(packet, draft):
    return {"Sää": "weather", "Liikenne": "traffic"}.get(listing_alerts.label({"packet": packet}), "")


def expired_alert(job, packet, draft, anchor):
    if listing_alerts.resolved(packet, anchor):
        return True
    kind = alert_kind(packet, draft)
    if not kind:
        return False
    primary = (packet.get("sources") or [{}])[0]
    if consequence.expired_transport(primary, anchor):
        return True
    if re.search(r"(?:Ilmoitettu päättymisaika: |–)\d+\.\d+\.20\d\d klo \d\d\.\d\d \(Suomen aika\)", primary.get("text", "")):
        return False
    # CAP captures include every warning's explicit end time in Finnish. The
    # transport helper understands those too; an undated warning gets a bounded TTL.
    age = anchor - consequence.transport_timestamp(primary, timestamp(job["created_at"]))
    return age > timedelta(hours=24 if kind == "weather" else 4)


def terms(draft):
    # A full archive compares each headline with every other headline. Cache only
    # its immutable token projection, keyed by complete title and matching rules.
    return _title_terms(draft.get("title", ""), _STOP, _GENERIC)


@lru_cache(maxsize=4096)
def _title_terms(title, stop, generic):
    # Reviewed headlines only: generic newsroom words and numbers are not topics.
    words = re.findall(r"[^\W\d_]+", title)
    return frozenset(word.casefold() for word in words
                     if (len(word) >= 5 or (len(word) >= 2 and word.isupper())
                         or word.casefold() in {"kela", "nato"})
                     and word.casefold() not in stop and not generic.fullmatch(word.casefold()))


def rank(job, packet, draft, articles, subjects, title_key, excluded=()):
    """Never consult newer rows or the render clock when choosing reading links.

    Reports of the same serious event within 30 days come first. Then locality wins,
    then explicit topics/entities, then the desk. Within each tier
    prefer the preceding 30 days. Unrelated archive rows only supply a two-link
    minimum; they never fill all three slots. Withdrawal/correction is an explicit
    editorial change and may remove an otherwise stable recommendation.
    """
    anchor = timestamp(job["created_at"])
    current = subjects[job["id"]]
    current_terms = terms(draft)
    current_kind = alert_kind(packet, draft)
    candidates = []
    for candidate_job, candidate_packet, candidate_draft, _ in articles:
        created = timestamp(candidate_job["created_at"])
        if candidate_job["id"] == job["id"] or candidate_job["id"] in excluded or created >= anchor:
            continue
        if (candidate_packet.get("article_status") or {}).get("kind") == "withdrawn":
            continue
        if listing_alerts.resolved(candidate_packet, anchor):
            continue
        if (alert_kind(candidate_packet, candidate_draft) != current_kind
                and expired_alert(candidate_job, candidate_packet, candidate_draft, anchor)):
            continue
        other = subjects[candidate_job["id"]]
        shared = len(current_terms & terms(candidate_draft))
        topic = bool(current.issues & other.issues or current.services & other.services or shared)
        recent = anchor - created <= timedelta(days=30)
        event = recent and current.issues & other.issues & continuations.EVENTS
        tier = (4 if event else 3 if current.places & other.places else 2 if topic else
                1 if draft.get("category", "").casefold() == candidate_draft.get("category", "").casefold() else 0)
        candidates.append((tier, recent, shared, created,
                           candidate_job["id"], candidate_job, candidate_draft))
    candidates.sort(key=lambda row: (row[0], row[1], row[2], row[3], row[4]), reverse=True)
    seen = {title_key(draft)}
    selected = []
    for tier, _recent, _shared, _created, _ident, candidate_job, candidate_draft in candidates:
        key = title_key(candidate_draft)
        if key in seen or (tier == 0 and len(selected) >= 2):
            continue
        seen.add(key)
        selected.append((tier, len(selected), candidate_job, candidate_draft))
        if len(selected) == 3:
            break
    return selected


def guide_news(articles, article_path, title_key, now):
    """Newest stories for the lists in season: most readers land there, and no guide led on to the news.

    Weather and traffic notices stay out: they expire within hours, a guide page is read for days.
    Plain links in the page, because a reader without scripts and a search engine see only those.
    """
    rows, seen = [], set()
    for job, packet, draft, _ in sorted(articles, key=lambda row: (timestamp(row[0]["created_at"]), row[0]["id"]), reverse=True):
        created, key = timestamp(job["created_at"]), title_key(draft)
        if created > now:
            continue
        if now - created > GUIDE_NEWS_AGE or len(rows) == GUIDE_NEWS_LIMIT:
            break
        if (key in seen or (packet.get("article_status") or {}).get("kind") == "withdrawn"
                or alert_kind(packet, draft)):
            continue
        seen.add(key)
        rows.append(("/" + article_path(job), draft["title"]))
    return tuple(rows)


def latest_data(articles, article_path, category_display, title_key, now, thumbnails=None):
    rows, seen = [], set()
    for job, packet, draft, _ in sorted(articles, key=lambda row: (timestamp(row[0]["created_at"]), row[0]["id"]), reverse=True):
        key = title_key(draft)
        if (key in seen or (packet.get("article_status") or {}).get("kind") == "withdrawn"
                or timestamp(job["created_at"]) > now or expired_alert(job, packet, draft, now)):
            continue
        seen.add(key)
        rows.append({"title": draft["title"], "url": "/" + article_path(job),
                     "date": job["created_at"], "category": listing_alerts.label({"packet": packet}) or category_display(draft["category"])})
        if thumbnails and rows[-1]["url"] in thumbnails and not alert_kind(packet, draft):
            rows[-1]["thumbnail"] = thumbnails[rows[-1]["url"]]
        if len(rows) == LATEST_LIMIT:
            break
    return json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
