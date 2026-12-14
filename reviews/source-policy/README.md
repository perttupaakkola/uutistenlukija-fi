# Source gate and correction review

See [the cohort report](report.md), [issuer decisions](issuers.md) and [guide evidence](guides.md). All records in this folder are private editorial inputs. Keep them out of the web output. The two recapture drafts have no eligible packet yet. The 40 other drafts are bound to their exact predecessors.

## Reproduce privately

Run from the integrated repository root with the approved interpreter and the SQLite CLI. Both commands use fixed SELECT text through `sqlite3 -readonly`. They print to standard output. The first must match the checked-in report byte for byte for this cohort. The second accepts exactly one full job ID and returns a private review input. It will never submit or activate it.

```bash
PY=/home/pertt/.hermes/hermes-agent/venv/bin/python
DB=/home/pertt/.local/share/uutistenlukija/jobs.sqlite
env -u PYTHONPATH "$PY" -B -m news_mvp.source_review "$DB" | cmp - reviews/source-policy/report.md
env -u PYTHONPATH "$PY" -B -m news_mvp.source_review "$DB" --job b153771ef67109639152724dafa23cd207f99e9778b1948aaea2b1673eaa39d8
```

The report and the Oodi command were exercised against the read-only snapshot. Cohort drift, a changed publication status, predecessor bytes, identity, creation time, original approval or hashes stop validation. The manuscript goes through the existing strict manuscript shape and amendment text validation, including known citations. The source screen checks retained evidence and compares wording and sequence with all original hits, including omitted ones. The old review cannot approve the changed text. Public change notes are suggestions. Verify their accuracy and tense at the eventual decision time. Do not copy the report, case file or private preflight output into generated pages.

## Correction operator steps

1. Examine one exact predecessor, its original packet, independent primary, applicable reuse permission and relevant raw capture bytes. Reconcile any drift before starting. The read-only comparison checks the stored packets, not every original upstream page. Reconsider sensitive, expired or changed details with an editor. The original article date is substantive context for the proposed copy.
2. Keep the existing amendment and publication fences. The current preparation pilot requires one Vantaa source per capture and unchanged title, category and paragraph count. It cannot consume these general source replacements. The publisher separately refuses amendment version ownership. This delivery deliberately stops before those boundaries. A separately authorised extension to the reviewed correction path must accept the relevant evidence and changes while enforcing predecessor identity. Never use rejected-draft revision, edit a deployed row, replace a slug or inject a renderer override.
3. For each eligible revision bind the new manuscript, sources, current permission evidence, actual diff, final dated notice and stable canonical to the exact predecessor. Have an independent reviewer check every claim, source relationship and wording. Obtain a fresh media decision for the final article, including a new exact-draft pixel review if retaining an image. Withhold where permissions or support remain unclear. Use an individual reviewed withdrawal only if justified.
4. Preserve job ID, original route even for a changed headline, publication time and prior evidence. Record the actual correction time, show the reviewed notice on the story and dated corrections list, and verify article, sources, credit, canonical, search, feed and sitemap together. Reconcile unknown outcomes under the normal writer lock. No bulk operation is included.

## Activating related coverage

Before deploying this version compare the output of `news_mvp.authorization.proposed_policy_v2()` with the current steady-state policy. The changed fields are `source_policy_sha256` and `explainer_policy_sha256`. Keep the old release in service until Hermes approves the exact new policy under its existing process. Never copy a previous review reference onto changed permissions. Verify queued, unreleased multi-source and legacy distributor packets individually. They need a fresh intake to supply new evidence.

After approval run the source policy tests and the read-only reproduction above. Apply only the top-level JSON merge patch `{"related_sources": true}` to the operator-managed configuration. Keep `explainers.enabled` false. Check new packets for source A, bound related evidence, one short named fact per newsroom and working links. If a link, attribution or policy check fails, set `related_sources` false again and inspect the quarantined input. The deterministic checks cannot independently prove the provenance of unmarked wire copy. Review the actual byline, angle and meaning against the primary. Do not treat agency matches as an automatic order to withdraw.

The report route is `/korjaukset/#ilmoita`. Check the existing site Bluesky profile for replies. No verified site email was found. Ask readers to leave out private information.
