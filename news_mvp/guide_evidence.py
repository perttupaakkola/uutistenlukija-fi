"""Public evidence review for hand-authored guides, before any projection."""
from datetime import datetime, timezone
from functools import lru_cache
import html
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from .editorial import digest
from .source_policy import (DISTRIBUTORS, OUTLETS, PUBLIC_ISSUERS, domain_of,
                            host, reject_wire, sttinfo_id)


@lru_cache(maxsize=1)
def approved():
    return json.loads((Path(__file__).parent.parent / "sources/guide-evidence.json").read_text())


def reviewed_links(guide):
    """Fingerprint the actual linked item, not the whole guide or the build clock."""
    from .utility_guides import GUIDE_PATHS
    if guide["path"] == GUIDE_PATHS[31]:
        # Typed programmes have explicit sources. The same reviewed item hash
        # and outlet list still apply, without parsing a generated list.
        for event in guide["events"]:
            for source in event["sources"]:
                name = host(source["url"])
                if domain_of(name, DISTRIBUTORS):
                    raise ValueError("Unverified distributor in guide")
                if domain_of(name, OUTLETS):
                    yield {"guide": guide["path"], "url": source["url"], "credit": source["credit"],
                           "item_sha256": digest(html.unescape("<li>" + event["html"] + "</li>"))}
        return
    for _, fragment in guide["sections"]:
        reject_wire(re.sub(r"<[^>]*>", " ", fragment))
        for match in re.finditer(r"""<a\b[^>]*?\bhref\s*=\s*["']([^"']+)["'][^>]*>(.*?)</a>""",
                                 fragment, re.I | re.S):
            url = html.unescape(match[1])
            if not urlsplit(url).netloc:
                continue
            name = (urlsplit(url).hostname or "").lower().rstrip(".")
            if not domain_of(name, (*DISTRIBUTORS, *OUTLETS)):
                continue
            name = host(url)
            if domain_of(name, DISTRIBUTORS):
                if name != "sttinfo.fi":
                    raise ValueError("Unverified distributor in guide")
                issuer = {"Oma Häme": "Oma Häme",
                          "Vaasan kaupunki": "Vaasan kaupunki - Vasa stad"}.get(match[2])
                if not issuer or issuer not in PUBLIC_ISSUERS.values():
                    raise ValueError("Unverified guide issuer")
                sttinfo_id(url, url, issuer)
            start = fragment.rfind("<li>", 0, match.start())
            end = fragment.find("</li>", match.end())
            item = fragment[start:end+5] if start >= 0 and end >= 0 else fragment
            yield {"guide": guide["path"], "url": url, "credit": html.unescape(match[2]),
                   "item_sha256": digest(html.unescape(item))}


def validate_guide(guide, now=None):
    """`now` is the clock the guide was built for: an item reviewed later is not in that edition yet."""
    if domain_of(host(guide["source"]), (*DISTRIBUTORS, *OUTLETS)):
        raise ValueError("Guide requires independent primary evidence")
    reject_wire(guide["title"] + " " + guide["answer"] + " " + guide["source_label"])
    built = now or datetime.now(timezone.utc)
    expected = [{key: value for key, value in item.items() if key != "reviewed_at"}
                for item in approved() if item["guide"] == guide["path"]
                and ("reviewed_at" not in item or datetime.fromisoformat(item["reviewed_at"]) <= built)]
    # Check losses as well as additions. A deleted anchor must not leave the fact behind.
    if sorted(map(digest, reviewed_links(guide))) != sorted(map(digest, expected)):
        raise ValueError("Changed or unreviewed guide evidence: " + guide["path"])
