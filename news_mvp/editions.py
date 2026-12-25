"""One front page. The two desk checks consume the same dated facts as a release."""
import json
import re
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone

from . import consequence, continuations
from .consequence import HELSINKI
from .editorial import timestamp


def slot(now):
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("Edition clock must be timezone aware")
    local = now.astimezone(HELSINKI)
    if local.time() < time(7):
        return None
    return datetime.combine(local.date(), time(16, 30) if local.time() >= time(16, 30)
                            else time(7), HELSINKI)


def notice(job, packet, now):
    """Only an actual, explained revision can change the displayed timestamp."""
    status = packet.get("article_status") or {}
    if (status.get("kind") in ("updated", "corrected") and str(status.get("note") or "").strip()
            and timestamp(job["created_at"]) < timestamp(status["at"]) <= now):
        return status
    return None


@dataclass(frozen=True)
class Edition:
    lead: str | None
    deadline: tuple | None
    change: tuple | None

    def order(self, items):
        """Keep the lead, one change and one local deadline inside the existing slice."""
        front = [self.lead]
        if self.change:
            front.append(self.change[0])
        if self.deadline:
            front.append(self.deadline[0])
        return sorted(items, key=lambda row: front.index(row[0]["id"])
                      if row[0]["id"] in front else len(front))


def choose(articles, now, width):
    """Input is chronological, approved and already free of duplicate/withdrawn rows."""
    boundary = slot(now)
    local_day = now.astimezone(HELSINKI).date()
    # Rolling through midnight keeps the previous afternoon until the morning check.
    if boundary is None:
        boundary = datetime.combine(local_day - timedelta(days=1), time(16, 30), HELSINKI)
    since = (boundary.replace(hour=7, minute=0) if boundary.hour == 16 else
             (boundary - timedelta(days=1)).replace(hour=16, minute=30))
    leads, deadlines, changes = [], [], []
    for position, (job, packet, draft, _) in enumerate(articles):
        created = timestamp(job["created_at"])
        if created > now:
            continue
        ident = job["id"]
        primary = (packet.get("sources") or [{}])[0]
        title = draft["title"]
        # A dated notice remains in the corrections register. An old sensitive
        # incident must not reappear in the promotional strip on that basis.
        if (consequence.hold(title + "\n" + primary.get("title", "")) or
                consequence.expired_transport(primary, now)):
            continue
        status = notice(job, packet, now)
        if status:
            changed = timestamp(status["at"])
            changes.append((changed >= since, status["kind"] == "corrected", changed, ident, status))
        if position >= width:
            continue
        subject = continuations.subject(packet, draft)
        step = consequence.milestone(primary, draft)
        if step and step.kind == "deadline" and step.day < local_day:
            continue
        importance = 0
        if step and step.kind == "deadline" and subject.places:
            deadlines.append((step.day, position, ident))
            importance = 5 if step.day > local_day + timedelta(days=1) else 7
        if ("inflation" in subject.issues and re.search(r"\d|kiiht|hidast|nous|lask", title, re.I)):
            importance = max(importance, 6)
        elif re.search(r"ohjauskork|lapsilisä|asumistuki|kansaneläk|kunnallisvero|kuntavero|"
                       r"kasvihuonekaasupäästö|sähkön hin|talousarvio|budjet|"
                       r"julkinen velka|julkisen velan|valtionvelka|valtionvelan|velkaantumis|"
                       r"alijäämä|työttömyy|bkt|bruttokansantuot|asuntojen hin|"
                       r"palkkakehity|ansiotaso|kauppatase|kuluttajien luottamus", title, re.I):
            importance = max(importance, 5)
        elif re.search(r"\b(?:eduskunta|valtioneuvosto|hallitus|eu)\b.*(?:sopi|päätti|hyväksyi)", title, re.I):
            importance = max(importance, 4)
        provider = (packet.get("publication_basis") or {}).get("provider")
        if not provider:
            url = str(primary.get("url") or "")
            if "ilmatieteenlaitos.fi/varoitukset" in url:
                provider = "fmi-warnings"
            elif "tie.digitraffic.fi/" in url:
                provider = "fintraffic-traffic"
        # 25 Dec 2026: a mild weather advisory led over "the missile was Russian".
        if consequence.state_incident(primary.get("title", ""), primary.get("text", "")):
            importance = max(importance, 8)
        if provider == "fmi-warnings":
            importance = max(importance, 7 if consequence.is_severe_fmi(primary, packet) else 2)
        elif provider == "fintraffic-traffic":
            age = now - consequence.transport_timestamp(primary, created)
            if consequence.is_major_traffic(primary) and age < timedelta(hours=3):
                importance = max(importance, 5)
            else:
                importance = max(importance, 2)
        if status:
            importance = max(importance, 6 if status["kind"] == "corrected" else 4)
        effective = timestamp(status["at"]) if status else created
        leads.append((effective, importance, -position, ident))
    # Measure recency from the newest usable evidence. A clock tick alone must
    # not promote an older, weaker report or pretend the day brought new facts.
    newest = max((row[0] for row in leads), default=None)
    pool = [(weight, effective, position, ident) for effective, weight, position, ident in leads
            if newest - effective <= timedelta(hours=36)]
    lead = max(pool)[-1] if pool else None
    deadline = None
    if deadlines:
        day, _, ident = min(deadlines)
        deadline = (ident, day.isoformat())
    change = None
    if changes:
        recent, _, changed, ident, status = max(changes)
        if recent or (newest and changed == newest):
            change = (ident, status)
    return Edition(lead, deadline, change)


def check(store, now, train_day, *, state=None):
    """Record the first available locked tick per slot, never backdate a missed check.

    The scheduler can be full. Read only deployed evidence, without discovery,
    models, requests or a second dispatch. New facts already travel on their
    article, correction, guide or train release, including between checks.
    """
    when = slot(now)
    if not when:
        return
    with store.db:
        store.db.execute("""CREATE TABLE IF NOT EXISTS edition_checks (
            slot TEXT PRIMARY KEY, checked_at TEXT NOT NULL, evidence TEXT NOT NULL)""")
    if store.db.execute("SELECT 1 FROM edition_checks WHERE slot=?", (when.isoformat(),)).fetchone():
        return
    from .site import PAGE_SIZE, duplicate_story_ids
    # The correction owner keeps original jobs immutable. Read only the
    # verified deployed view, once per slot, when that feature is installed.
    reader = getattr(store, "published_corrections", None)
    corrections = reader(state) if state is not None and reader is not None else {}
    rows = store.db.execute(
        "SELECT j.id,j.created_at,j.packet,j.draft FROM jobs j JOIN publications p ON j.id=p.job_id "
        "WHERE p.status='deployed' AND j.status IN ('approved','rendered') "
        "AND j.draft IS NOT NULL AND j.review IS NOT NULL "
        "ORDER BY julianday(j.created_at) DESC,j.id DESC")
    articles = []
    due, unresolved = [], []
    for row in rows:
        packet = json.loads(row["packet"])
        draft = json.loads(row["draft"])
        if row["id"] in corrections:
            packet, draft = corrections[row["id"]]
        if "final_review_input" in packet:
            source = packet["final_review_input"]["source_packet"]
            packet = {"article_status": source["public_metadata"]["notice"],
                      "sources": [dict(c["capture_source"], id=c["id"])
                                  for c in source["preparation"]["citations"]]}
        if packet.get("fixture") is True or (packet.get("article_status") or {}).get("kind") == "withdrawn":
            continue
        step = consequence.milestone((packet.get("sources") or [{}])[0], draft)
        if step and step.day <= when.date() and step.kind == "revision":
            # A correction can fix a spelling or the original number. A new
            # timestamp alone cannot certify retrieval of the promised data.
            # Keep the item visible while the reviewed text still cites it.
            (due if step.day == when.date() else unresolved).append([row["id"], step.day.isoformat()])
        if len(articles) < PAGE_SIZE * 2 or packet.get("article_status"):
            articles.append((dict(row), packet, draft, None))
    duplicate = duplicate_story_ids(articles)
    edition = choose([a for a in articles if a[0]["id"] not in duplicate], now, PAGE_SIZE)
    train = (train_day or {}).get("date")
    evidence = {"lead": edition.lead, "deadline": edition.deadline,
                "change": edition.change[0] if edition.change else None,
                "train_date": train if train == (when.date() - timedelta(days=1)).isoformat() else None,
                "due_revisions": due, "unresolved_revisions": unresolved}
    with store.db:
        store.db.execute("INSERT INTO edition_checks VALUES (?,?,?)",
                         (when.isoformat(), now.astimezone(timezone.utc).isoformat(), json.dumps(evidence)))
