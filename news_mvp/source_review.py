"""Read-only, version-bound source review. No store, repair or publication commands."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess

from . import source_policy as policy
from .amendment_review import _private_text_validation
from .editorial import digest, validate_review
from .intake import _manuscript_candidate
from .site import article_path

CASES = Path(__file__).resolve().parents[1] / "reviews/source-policy/cases.json"
QUERY = """
SELECT j.id, j.status, j.created_at, j.source_url, j.story_key, j.packet, j.draft, j.review,
       p.packet_sha, p.draft_sha, p.status AS publication_status
FROM jobs j JOIN publications p ON p.job_id = j.id
WHERE p.status = 'deployed' AND j.created_at < '2026-12-14T11:55:00'
AND (j.packet LIKE '%yle.fi/%' OR j.packet LIKE '%sttinfo.fi/%' OR j.id LIKE 'a35ad754e74d%')
ORDER BY j.created_at, j.id
"""


def load_rows(path):
    result = subprocess.run(["sqlite3", "-readonly", "-json", str(Path(path).resolve(strict=True)), QUERY],
                            check=True, capture_output=True, text=True)
    return json.loads(result.stdout or "[]")


def bound(row, case):
    packet, draft, review = (json.loads(row[k]) for k in ("packet", "draft", "review"))
    if (row["id"] != digest(packet["story_key"]) or
            row["status"] != "rendered" or row["publication_status"] != "deployed" or
            row["created_at"] != case["created_at"] or
            row["story_key"] != packet["story_key"] or row["source_url"] != packet["sources"][0]["url"] or
            row["packet_sha"] != case["packet_sha"] or digest(packet) != row["packet_sha"] or
            row["draft_sha"] != case["draft_sha"] or digest(draft) != row["draft_sha"] or
            digest(review) != case["review_sha"] or not validate_review(review, draft)["approved"]):
        raise ValueError("Stale or unapproved predecessor " + row["id"])
    return packet, draft


def positions(draft, sid):
    return [i for i, p in enumerate(draft["paragraphs"], 1) if sid in p["source_ids"]]


def preflight(row, cases):
    """One private review input. Never synthesise a capture, vote, timestamp or release."""
    case = cases[row["id"]]
    packet, draft = bound(row, case)
    sources = packet["sources"]
    result = {
        "schema": "source-correction-review-input-v1", "private_only": True,
        "predecessor": {"job_id": row["id"], "route": "/" + article_path(row),
                        **{k: case[k] for k in ("created_at", "packet_sha", "draft_sha", "review_sha")}},
        "decision": case.get("decision", case.get("issuer_decision")), "reason": case.get("reason"),
        "case_sha256": digest(case), "policy_sha256": policy.decision_digest(),
        "screen_before": policy.screen(sources, draft),
        "sources": [{"id": s["id"], "url": s["url"], "sha256": digest(s),
                     "previous_paragraphs": positions(draft, s["id"])} for s in sources],
    }
    if "proposal" not in case:
        if result["decision"] in {"rewrite", "attribute", "clarify"}:
            raise ValueError("Missing proposed manuscript")
        if result["decision"] == "recapture":
            # A here means a NEW capture. Do not silently substitute it for
            # the unapproved distributor or attach the predecessor's vote.
            lead = case["lead_url"]
            primary = policy.check_search_url(lead)
            new = _manuscript_candidate(case["recapture_draft"])
            if (policy.domain_of(primary, policy.OUTLETS) or new["category"] != draft["category"]
                    or any(p["source_ids"] != ["A"] for p in new["paragraphs"])):
                raise ValueError("Invalid recapture lead")
            _private_text_validation(new, [{"id": "A", "capture_source": {}}])
            result["new_capture_required"] = {
                "url": lead, "unverified_manuscript": new, "manuscript_sha256": digest(new)}
        return result

    candidate = _manuscript_candidate(case["proposal"])
    note = case["public_note"]
    if (case["decision"] not in {"rewrite", "attribute", "clarify"} or
            candidate["category"] != draft["category"] or len(candidate["title"]) > 60 or
            not isinstance(note, str) or not note.strip() or len(note) > 600 or
            candidate["paragraphs"] == draft["paragraphs"]):
        raise ValueError("Invalid source correction")
    retained = [s for s in sources if positions(candidate, s["id"])]
    if not retained or retained[0]["id"] != "A" or sources[0] != retained[0]:
        raise ValueError("No retained primary")
    _private_text_validation(candidate, [{"id": s["id"], "capture_source": s} for s in retained])
    # Original packet hashes stay intact. Historical bindings are not new admission tickets.
    # Validate the original identity separately. This projection has no new reuse grant.
    policy.check_sources({"sources": sources[:1]})
    for source in retained[1:]:
        if (policy.check_search_url(source["url"]) != source["publisher"] or
                source.get("related") is not True):
            raise ValueError("Invalid secondary source")
    issues = policy.screen(retained, candidate)
    comparison = policy.screen(sources, candidate)
    if issues or any(code.startswith(("close:", "order:")) for code in comparison):
        raise ValueError("Proposed correction needs source review " + str(issues or comparison))
    result.update({
        "manuscript": candidate, "manuscript_sha256": digest(candidate), "proposed_notice": note,
        "retained": {s["id"]: positions(candidate, s["id"]) for s in retained},
        "comparison_with_original_packet": comparison,
        "changes": {"title": candidate["title"] != draft["title"], "summary": candidate["summary"] != draft["summary"],
                    "paragraphs_before": len(draft["paragraphs"]), "paragraphs_after": len(candidate["paragraphs"])},
        "required": ["verify original captures and applicable rights", "independent text and notice review",
                     "fresh media decision for exact new version", "approved stable-route amendment publication"],
    })
    return result


def _link(s):
    return "[" + s["id"] + "](" + s["url"].replace(")", "%29") + ")"


def report(rows, cases):
    if len(rows) != len(cases) or {r["id"] for r in rows} != set(cases):
        raise ValueError("Cohort drift. Reconcile this snapshot before proceeding.")
    yl, releases, others = [], [], []
    counts, matches = Counter(), Counter()
    for row in rows:
        case = cases[row["id"]]
        result = preflight(row, cases)
        packet, draft = bound(row, case)
        sources = packet["sources"]
        first = sources[0]
        job = "[`" + row["id"][:12] + "`](https://uutistenlukija.fi" + result["predecessor"]["route"] + ")"
        yle = [s for s in sources if policy.domain_of(policy.host(s["url"]), ("yle.fi",))]
        if yle:
            if len(yle) != 1:
                raise ValueError("Unexpected Yle evidence count")
            refs = positions(draft, yle[0]["id"])
            counts["references"] += len(refs)
            counts["cited"] += int(bool(refs))
            counts[("cited-" if refs else "unused-") + case["decision"]] += 1
            findings = result["screen_before"]
            matches.update({code.split(":")[0] for code in findings})
            counts["flagged"] += int(bool(findings))
            evidence = " ".join(_link(s) for s in sources)
            yl.append(" | ".join([job, evidence, yle[0]["id"] + " → " + (",".join(map(str, refs)) or "–"),
                                  ", ".join(findings) or "–", case["decision"], case["reason"]]))
        if policy.host(first["url"]) == "sttinfo.fi":
            issuer = first["publisher"].removesuffix(" / STT Info")
            allowed = policy.PUBLIC_ISSUERS.get(case["issuer_id"]) == issuer
            if allowed != (case["issuer_decision"] == "confirm-release"):
                raise ValueError("Changed issuer status")
            releases.append(" | ".join([job, _link(first), case["issuer_id"], issuer, case["issuer_decision"]]))
        elif not yle:
            others.append(f'{job} · {_link(first)} · {case["decision"]} · {case["reason"]}')
    return "\n".join([
        "# Source review · 14 December 2026", "",
        f'{len(yl)} deployed packets contain Yle. {counts["cited"]} cite it in {counts["references"]} paragraphs. '
        f'Of these, {counts["cited-keep"]} need no change, {counts["cited-rewrite"]} have primary-based replacements '
        f'and {counts["cited-attribute"]} needs explicit attribution. Of the seven uncited hits, '
        f'{counts["unused-unused"]} require no edit and {counts["unused-rewrite"]} needs a rewrite for other reporting.', "",
        "These are editorial proposals for individual review. No approvals, removals or publication changes. "
        "Each short ID links to its predecessor. [Cases](cases.json) keys each decision, manuscript and draft notice "
        "by full ID, original publication time and exact packet, draft and review hashes. "
        "The sample uses deployed publication rows, created before 11:55 UTC, including packet-only mentions. "
        "Reproduce with the read-only command in [the handoff](README.md).", "",
        f'{counts["flagged"]} of {len(yl)} packets triggered at least one prospective check. '
        "Packets by signal, with overlaps, are " + ", ".join(f"{key} {n}" for key, n in sorted(matches.items())) + ".", "",
        "A is the primary. Other letters link to their stored destinations. Positions count body paragraphs from 1. "
        "Lead and share flag secondary citations in the opening or at least half the words, including mixed citations. "
        "Credit, missing and link flag attribution or citation gaps. Core and no-A compare the heading, summary and lead "
        "against primary vocabulary and secondary-only details. Close checks distinctive matching runs or clusters of triples. "
        "Order checks sequences of distinctive phrases, repeat and scope flag more than a single short attributed fact. "
        "Wire is a lexical alert including incidental references. Each decision also considers who supplied the angle, "
        "whether the primary supports the facts, wording, sequence and actual bylines. "
        "Extra citations to primary-supported facts can trip stricter new gates. No mechanical score proves copying or independence.", "",
        "Job | Evidence | Yle → paragraphs | Signals | Decision | Basis and proposed change",
        "---|---|---|---|---|---", *yl, "",
        "For Oodi the original title also shares terms with discarded search hit D. A itself states the threat proved "
        "unfounded and police detained a man. The replacement cites A for those facts and separately links B and C.", "",
        "## Other flagged source credit", "", *others, "",
        "## STT Info", "",
        f'{len(releases)} deployed primaries, including an overlap with the Yle sample. '
        "IDs identify checked issuer profiles. Legacy URLs lack publisherId. Confirm exact release capture, canonical ID, "
        "grant and exclusions individually before future use. See [issuer evidence and two holds](issuers.md).", "",
        "Job | Original | Profile | Issuer | Next review", "---|---|---|---|---", *releases, "",
        "The [guide review](guides.md) covers the separate hand-written material.", ""])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("--job", help="One full predecessor ID for private review")
    args = parser.parse_args()
    cases = json.loads(CASES.read_text())
    rows = load_rows(args.database)
    if args.job is None:
        print(report(rows, cases), end="")
        return
    selected = [row for row in rows if row["id"] == args.job and args.job in cases]
    if len(selected) != 1:
        parser.error("Expected one exact reviewed predecessor ID")
    print(json.dumps(preflight(selected[0], cases), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
