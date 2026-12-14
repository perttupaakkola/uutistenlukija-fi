# Individual source corrections

This procedure covers the 37 rewrites and the Oodi attribution in the original Yle citation review. The previous amendment pilot, unaffected articles and unlisted URLs are outside this procedure. The original cases and production rows remain intact. Each link continues to use the original headline slug, including where the wording has changed. A retained URL can still contain an obsolete phrase or a detail removed from the new copy.

## What was reviewed

[decisions.json](decisions.json) identifies the original case, captured intake, independent assessment, final view, original route, media and disposition. It contains hashes and review metadata only. The operator also needs the matching private folder. The first-pass proposals in [cases.json](cases.json) are historical. The final manuscripts and notices live inside the assessed private records. Do not copy those folders into Git, a public directory or a release attachment.

Each view binds the deployed job, publication, packet, evidence, retained sources, final copy and public notice. The archived grants must still reproduce the approved provider policy. Oodi also requires its captured Yle and IS pages. Only the exact reviewed IS document can have a different ticker, with unchanged reporting and publication time. The historical classifier and image-selection records stay attached to their original context. The new assessment binds the actual pixels to the revised article. The five omissions require the independent text-only decision and the operator's separate configuration switch. Check both changed external photo responses again at release. Any new pixel change requires review.

Vantaa case `f7ba9ee3717d` is held until the owner can establish reuse permission for the specific sauna report. Require a reviewed decision change in source control before enabling it. Check the original terms again if the site's commercial use or a provider's grant changes. Kuopio corrections use the city's [own terms](https://www.kuopio.fi/app/uploads/2023/04/avoin-data-kayttoehdot-kuopion-kaupunki.pdf) and date. The Oulu correction links to the city's [site terms for news](https://www.ouka.fi/yhteystiedot-ja-palaute/tietoa-sivustosta).

## Read-only comparison

Work privately from the merged repository. Use one full ID from the desk handoff. Set `PY` to the approved interpreter, `CONFIG` to the absolute operator configuration, `STATE` to the existing state directory, and `EVIDENCE` to that ID's private directory. The read-only command uses the SQLite CLI. Its output includes private material.

```sh
env -u PYTHONPATH "$PY" -B -m news_mvp.reviewed_correction --database "$STATE/jobs.sqlite" --job "$JOB" --evidence "$EVIDENCE"
```

Compare the exact view with the original page and the two independent review fields in the assessment file. For a final media follow-up, read both reports. Confirm the attribution, actual photo, licence, scope of any removed details and wording of the notice. The operator's separate `prepare` action prints the predecessor and the reviewed view under the normal controller lock. It opens the ordinary application database. Use the command above for read-only inspection.

Before releasing any correction, reconcile the three public unlisted URLs individually. The release guard refuses loss of an article from the prior manifest. Verify the currently deployed release has complete deployment evidence. Check that the ordinary publication, refresh and image queues are settled and the approved checkout is clean.

## Operator only

The following operations access production. Select exactly one job and one matching reviewed view digest. Entering `execute` with that digest is the operator's affirmative approval for that exact version. It records the current decision time, which also dates the visible notice. Never derive a list of approvals, use a loop or run multiple corrections concurrently. The writer reserves a single immutable version and builds in separate staging. It refuses to release a second story until the first is reconciled.

```sh
env -u PYTHONPATH "$PY" -B -m news_mvp.correction_release execute --config "$CONFIG" --job "$JOB" --evidence "$EVIDENCE" --view-sha256 "$VIEW_SHA256"
```

Record the returned version. If interrupted, use `status` for the same job. Reconcile only the known version after the deployment settles.

```sh
env -u PYTHONPATH "$PY" -B -m news_mvp.correction_release status --config "$CONFIG" --job "$JOB"
env -u PYTHONPATH "$PY" -B -m news_mvp.correction_release reconcile --config "$CONFIG" --job "$JOB" --version "$VERSION"
```

A resolved success requires the exact parent, remote release, deployment artifact and canonical live bytes. Check the original URL, publication time, dated notice, corrections register, search, feed and sitemap. A noindex article must stay out of the sitemap. The next normal build reconstructs the approved version from the immutable inputs. Confirm the first such build also retains it. Keep the captured intake, private evidence and local media available.

If preparation failed before a ref update, reconciliation can abandon the private attempt. A lost dispatch acknowledgement never authorizes another dispatch. If the branch head or deployment proof is ambiguous, stop and inspect the recorded version, remote head and runs. Do not clear the row or retry publication on speculation. If a rollback is warranted, the operator may restore the exact prior tree in a forward commit only while this correction is still the head and its deployment attempt has settled. Reconcile that same version afterwards.

```sh
env -u PYTHONPATH "$PY" -B -m news_mvp.correction_release rollback --config "$CONFIG" --job "$JOB" --version "$VERSION"
```

No command in this procedure changes feature switches, grants rights, substitutes for the independent review or enrolls additional articles.
