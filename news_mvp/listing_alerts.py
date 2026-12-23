"""Shared provider labels for brief weather and traffic notices in reader lists."""
import json


def packet(job):
    value = job.get("packet") or {}
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return {}
    # Search/list projections can deliberately omit the private source packet.
    return value if isinstance(value, dict) else {}


def label(job):
    value = packet(job)
    primary = (value.get("sources") or [{}])[0]
    provider = (value.get("publication_basis") or {}).get("provider")
    url = str(primary.get("url") or job.get("source_url") or "")
    if (provider == "fmi-warnings" or str(value.get("story_key") or "").startswith("fmi-warning:")
            or "ilmatieteenlaitos.fi/varoitukset" in url):
        return "Sää"
    if provider in {"fintraffic", "fintraffic-traffic"} or "tie.digitraffic.fi/" in url:
        return "Liikenne"
    return ""


def resolved(value, anchor=None):
    """D's observed end notice is authoritative, from its observation onward."""
    status = value.get("article_status") or {}
    if label({"packet": value}) != "Liikenne" or status.get("kind") != "updated":
        return False
    if not str(status.get("note", "")).startswith(("Tilanne ohi ", "Tiedote peruttu ", "Liikennetiedote päättynyt ")):
        return False
    if anchor is None:
        return True
    from .editorial import timestamp
    return timestamp(status["at"]) <= anchor
