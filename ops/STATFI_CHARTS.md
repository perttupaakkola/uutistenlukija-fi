# Statistics charts and image-free alerts

`news_mvp.statfi_charts` supplies `kind=statfi-data-chart-v1` before the ordinary
article imagery classifier. Six narrowly defined release-text grammars identify
CPI, preliminary HICP, industrial producer prices, agricultural purchase prices,
consumer confidence, and the youth unemployment comparison. Unsupported or
ambiguous text falls back to the existing imagery path. No PxWeb table is guessed.
The generation classifier, prompt builder and pixel-review instructions prohibit
invented charts, graphs, bars and curves.

Each chart records the source URL, original HTML hash, captured text and its hash,
rights capture hashes, exact reuse grant, extracted series with source quotations,
headline and code version. Local preparation re-extracts the numbers and re-renders the
1200×630 JPEG. The portable release consumer re-extracts the numbers and checks
the exact reviewed raster hash, strict number-list alternative and credits. It
needs neither Pillow nor local fonts; actual file bytes remain bound by the
existing release manifest and canonical readback.
Homepage chart cards keep the complete figure above the headline; chart thumbnails
use contain rather than a photographic crop. A separate pixel review must approve
all chart numbers and labels; ordinary article
review still applies. Intake reconstruction, release receipts, hosted deployment
records and canonical readback retain the complete `data_chart` binding. Legacy
source exports in `source_charts.py` keep their existing separate checks.

`fmi-warnings` and `fintraffic-traffic` are the explicit image-free provider list in
`text_only.py`. Both skip imagery entirely, including retries, text revisions and
legacy missing-image backfill. They retain the existing immutable text-only intake
and independent review contract. `allow_text_only` remains false by default; the
provider exception does not enable other sources. Alert social metadata uses the
site wordmark preview; JSON-LD and RSS do not claim an article image.

## Operator approval required

`authorization.proposed_policy_v2()` adds `image_free_providers`,
`statistics_chart_kind` and `statistics_chart_code_version`. The existing production
policy deliberately fails equality until the operator explicitly reviews and approves
those additions through the normal policy process. This work does not update the
production policy, run the publisher or deploy.

## Read-only inventory

Run from the checkout, substituting a new scratch directory:

```sh
env -u PYTHONPATH /home/pertt/.hermes/hermes-agent/venv/bin/python -B \
  ops/audit_statfi_charts.py \
  --state /home/pertt/.local/share/uutistenlukija \
  --scratch /tmp/statfi-chart-audit \
  --report /tmp/statfi-chart-audit.md
```

This opens SQLite with `mode=ro`, reconstructs every published Statistics Finland
story's captured source/rights evidence and renders supported charts only in scratch.
It performs no model calls. The 22 December audit found 18/127 extractable stories
(14.2%); seven of those currently have AI images. Extraction coverage does not claim
that the independent automated pixel or archive image review has run.

## Image-only backfill: prepare, review, activate

The following commands are **prepared for the operator and have not been run**.
Use one to three full job IDs from the inventory. Example includes the youth story:

```sh
env -u PYTHONPATH /home/pertt/.hermes/hermes-agent/venv/bin/python -B \
  ops/statfi_chart_backfill.py prepare --config config.json \
  --output /tmp/statfi-backfill-01 --limit 3 \
  --ids faef16e65b7b013394d329a4552f05b85074844ab3e8940bf19dcfdb6d38ed9a
```

Recheck the full ID in the current inventory before preparing. Preparation reads the deployed
predecessor through read-only SQLite, verifies its original capture, renders the
chart, calls the existing independent pixel reviewer and `call_archive_review`,
and saves exact image-only replacements plus the prior packet/draft identities in
`manifest.json`. Its model diagnostics and media are in scratch. It cannot change
production state or publish. A refusal aborts preparation.

Inspect the manifest, images and both reviews. After approving the new steady-state
policy and with the ordinary publisher idle, the operator may explicitly activate:

```sh
env -u PYTHONPATH /home/pertt/.hermes/hermes-agent/venv/bin/python -B \
  ops/statfi_chart_backfill.py activate --config config.json \
  --prepared /tmp/statfi-backfill-01
```

Activation requires the exact preparation commit, obtains `controller.lock`, runs
the existing authorization guard and uses `backfill.install`. That path checks the
unchanged article text and original publication time, original approval, source
capture, image review and media bytes. It creates one bounded existing backfill
batch. Deployment is left to the normal operator publishing path; never start the
next batch before the previous batch is deployed and verified. Keep `created_at`,
article content and source dates unchanged.
