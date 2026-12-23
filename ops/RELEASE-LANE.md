# Release lane (prepared; nothing installed)

The immutable release owns code, prompts, data, sources, config and the reviewed policy.
The timer resolves `current` once and holds a shared release lease until its process exits.
All imports resolve beneath that real path. Junavahti, front-page refreshers and article
state still use the absolute state/output paths captured from the untracked config.
`source_commit`, tracked-source uploads and clean-source checks use the release manifest,
not a Git checkout. Files/directories are read-only and startup verifies every byte.
The owner can still chmod files: this is operational immutability, not protection against
a malicious account owner. A changed release fails closed. Source archives keep all bytes for local integrity verification. Generated source uploads
exclude `ops/cutover/` (private caller preimages) and `ops/evidence/` (local operational
records), as well as the untracked config/policy. Both API and pack routes use that filter;
pack also enforces it at its own boundary.

`ops/ship.py BRANCH` prepares a candidate in a detached worktree, merges local **source**
`main`, tests, rehearses, builds a release and stops at `prepared`. Preparation leaves
main and current unchanged. `--execute` fast-forwards source main to the exact tested
commit under `source-writer.lock`, using `git merge --ff-only` in the checkout that owns
main. A dirty main checkout refuses with its path; no reset, stash or forced ref move is
used. Main movement creates a new candidate. Merge identities are deterministic and
retained in `refs/release-lane/candidates/`. GitHub's generated bundle main is separate.

Tests run once per exact candidate/lane and are cached in `test-evidence/`; state movement
never repeats them. A prepared attempt also reuses its full rehearsal evidence when its
commit/config/policy bindings still match. If unfinished state moved, only a delta
rehearsal runs: authorize, all in-flight owners/backfill children, and the complete dry
tick. It skips the initial full render and all browser views. A publication that genuinely
needs rendering during its replay still invokes the real renderer. The activation fence
includes approved policy bytes, config bytes, and unfinished IDs/statuses/bound policy
digests. Completed stories/refreshes and weather/snapshot timestamps cannot restart it.
The full snapshot independently retains its strict consistency checks. It also fences
the durable article-address table and preserves source modification times for address
migration. Versioned asset dependencies are copied as regular bounded snapshot files,
and browser routes come from address-bound store records. If editable config
changes during preparation, ship stops explicitly; restart with the new config identity.
This prevents new state/policy paths being paired with a snapshot of the old paths. No test, merge,
policy wait, rehearsal or browser check holds `controller.lock`.

`--execute` requires a verified previous release and enables activation, existing
site-refresh checkpoints, observation of a complete scheduled tick and live page checks.
`ship.lock` serializes attempts. Journals survive interruption, including source promotion
and rollback. `--retry 'reason'` creates a new attempt below `ships/IDENTITY/attempts/`,
preserving the old journal and selecting the new one through `latest.json`. Resolve an
active/ambiguous deployment or unfinished rollback before retrying it.

A failed activated release switches code/config/policy back immediately. Ship then adds
a source-main revert of exactly the failed release's diff atop the latest main, preserving
later commits. The diff starts at the preceding released source commit, so edits already
committed on main are covered too. A conflicting later edit is preserved; a durable
`refused/COMMIT.json` blocks further shipping until reconciliation. Rollback never resets
main or the publication DB. Retrying the refused feature explicitly re-applies that
feature in the new candidate; ordinary subsequent ships keep the revert. An idempotent
old-release refresh restores reader bytes after any outstanding deployment reconciles.

The next-tick gate refuses nonzero exits, malformed output, unknown statuses, top-level
errors, own-code exceptions, policy/authorization refusals and total loss of previously
working sources. Editorial filtering refusals and isolated source outages become notes.
`dispatched`, `deploying`, visibility/preparation/ref/dispatch retries and normal
ready/running/preparing/prepared checkpoints are accepted with notes: the scheduler tick
completed normally even though its story still waits for an outside service. Only `busy`
waits for another tick, because it proves no candidate code ran. A model/image provider
outage therefore cannot roll good code back by repeatedly returning a normal checkpoint. Private source-level health telemetry distinguishes
an empty healthy source from a failed source. The runner supplies an ephemeral observation
path; the publisher writes boolean health there without changing its public JSON or return
value. The runner includes it only in its private tick receipt and removes the sidecar. For the first switch, the activation fence records providers from real non-fixture
deployments in the preceding 48 hours, excluding known source outages. Later runner
receipts add direct discovery evidence. Pre-cutover log replay does not invent missing
source health telemetry. The runner inherits
stderr and emits stdout byte for byte, retaining the existing monitor's multiline JSON
and traceback signatures without adding provider diagnostics to receipts. If the controller
catches an own-code exception and the scheduler returns `ready`, the runner reads the job
error read-only and records only its exception class (or a policy-refusal marker). Additional raw
provider detail from stored job errors is never copied to stdout, stderr or the receipt.

The edit guard owns only `source-writer.lock`. Failed or dirty edits cannot change the
released publisher. Ship carries forward the old guard's reviewed digest derivation:
only `source_policy_sha256`, `text_only_policy_sha256`, `earnings_policy_sha256`,
`weekly_economy_policy_sha256`, and `explainer_policy_sha256` can be re-pinned, and only
with a `reviews/` record in the release range. Any other difference refuses. In particular,
a chart grammar digest outside those five keys needs an explicitly reviewed `--policy`
file. Authorization and rehearsal still run; derivation is not an approval bypass.
Old-policy stories wait up to 20 minutes, with one clear message. Generic legacy
`policy_sha256` bindings and backfill records are included; abandoned old uncommitted
stories outside the scheduler's 48-hour horizon take the existing safe rehearsal retirement
path. Policy lives inside each release; shared production policy is never re-pinned by ship.

## Content lane

The existing `data/` and guide-text lane remains. In `utility_guides.py`, `new_year.py`,
`christmas_hours.py` (when present) and `services.py`, short prose, dates and numbers in
literal guide data also qualify. AST structure, dictionary keys, executable expressions,
f-strings, routes, URLs and complete HTML tag/attribute structure remain exact. A prose
correction inside unchanged markup can qualify; changed markup or code takes the full lane.

The short lane runs guide/fact/lookup/holiday/service tests plus white-background,
light-surface and disclaimer tests, then authorize + full render + exact bundle contract,
then only the HTML pages whose actual output changed, at both widths and both themes.
The snapshot preserves prior HTML/progress and small responsive renditions in scratch;
large original media remains referenced read-only. Changed-page comparison ignores only
contract-validated `srcset`/`sizes` on images, so normal rendition backfill does not turn
a guide correction into thousands of browser views. Original image sources, alt text,
classes, style, text and all other markup stay exact in that comparison.
Overlapping test patterns are deduplicated. Current main's green-tests work is integrated;
both lanes require every selected test to pass. Inherited baseline failures, skips and
expected failures are never accepted as release evidence.


The content path retains the successful contract validation performed inside
`public_bundle`; it makes no subsequent output mutations. If the returned receipt/site
is not the validated one, the worker performs its own full validation. The full lane
retains its independent validation after the dry tick. Exact-input caches from
arch/green-tests cover guide projections/table markup, HTML parsing and text exports.
Headline token projection is also bounded and keyed by the complete title and matching
rules. Image lexical projections are bounded too and keyed by complete text, vocabulary
contents, token patterns, stop words and the people-preservation mode. They return
fresh mutable sets. Image admission, people refusal, pixel/provenance checks, ranking,
date/withdrawal checks, file reads and policy decisions still run. The uncached-output
fixture covers 495 translations and 500 text projections; rule mutations and warm
people refusals have independent tests.

Related cards reuse the originals already checked/materialized in that render, retaining
identical card markup and contract checks. The reuse ends with the render; a later render
still refuses changed source bytes. New tiny renditions use Pillow's Lanczos integer
pre-reduction (`reducing_gap=3`) to avoid filtering every original pixel at thumbnail
size. The entire frame/ratio, no-upscale rule, JPEG quality and content-address checks
remain; existing rendition bytes are retained. Pixel comparison against the former
filter and the native responsive/related-image contracts cover the optimization.

## Daily use

- Ship an edit: `bash /home/pertt/.local/share/uutistenlukija-engine/ship_change.sh SCRIPT` (the script edits,
  tests and commits in the edit folder), or `--deploy-only` for what is already in main. One background job.
- Ship a branch: `ship.py BRANCH --repo /home/pertt/work/uutistenlukija --config
  /home/pertt/work/uutistenlukija/config.json --execute` from `/home/pertt/.local/lib/uutistenlukija-release/`.
- Undo the live release: `release.py rollback` there (code at once), then `run_released.py site-refresh`.
- An edit that fails tests or rehearsal is taken out of main and kept under `refs/release-lane/withdrawn/`;
  a failed edit command leaves a patch in `uutistenlukija-releases/failed-edits/`.
- After a policy change has gone live, its policy replaces `steady-state-policy.json` (old copy in `policy-history/`).
- The tools in `.local/lib/uutistenlukija-release/` are copies of `ops/`. After changing them in the source, install
  the new copies while no ship runs; the publisher itself always comes from the released copy.
- First installation and its undo: `uutistenlukija-engine/release_lane_switch.sh on|off`.

## Rehearsal contract and limits

`ops/rehearse.py COMMIT [--policy REVIEWED.json] --receipt FILE` uses the SQLite backup
API from a read-only connection and fences DB/policy/snapshots before and after copying.
It copies bounded provenance, state JSON and recorded HTML; media binaries are referenced
read-only. A changed snapshot refuses with an exact retry reason. Scratch has a 4 GiB
budget, a 2 GiB input cap, a 20-minute worker deadline and no inherited credentials.
Normal exits, exceptions, Ctrl-C and SIGTERM clean up the temporary directory and child.
A machine crash/SIGKILL can leave an orphan directory under the scratch temp root; inspect
process ownership before deleting those, rather than pruning another live rehearsal.

The worker blocks socket connections/DNS, subprocesses and writes outside scratch using
Python audit hooks, resolves write destinations through symlinks, and blocks Hermes model
calls. This is an accidental-side-effect guard, not a sandbox for hostile Python/native
code. Only reviewed repository commits should be rehearsed. A saved ready story without
model output refuses explicitly; the harness does not fabricate an editorial approval.
Browser requests allow same-origin GET/HEAD and image GETs from the existing approved
Unsplash/Pexels/Commons CDNs; POSTs and other third-party requests are blocked before
transmission. These legacy remote images have no local frozen bytes, so their availability
is measured at rehearsal time. A missing remote image remains a failure, never a placeholder.
Discovery and refresh use frozen inputs, not new remote intake. All in-flight rows are
examined, with backfill children validated under their anchor. Controlled one-time
retirement of uncommitted stale/policy-changed jobs is recorded; committed stories cannot
take that exemption. Missing recorded deployment artifacts wait up to 20 minutes, with one
message, then fail closed with the unresolved commit if still stuck. The current
publisher owns reconciliation; rehearsal never dispatches or invents an artifact.

The full public renderer, release contract, scheduler, publication and deployment
readback validators remain real. Only external transport is replayed. Browser checks use
the installed Chromium at 1366/390, light/dark, for the explicit route inventory, every
image, overflow, background, runtime errors and interactive menu/search/municipality
controls. Content-only data/prose changes use guide/fact/lookup tests and the render/
contract/browser checks. Executable guide changes stay in the full lane.

Historical demonstration:

```sh
env -u PYTHONPATH /home/pertt/.hermes/hermes-agent/venv/bin/python -B ops/rehearse.py 920931f42 --historical-chart --receipt /tmp/historical.json
```

Expected exit 1: `historical chart reconciliation: ValueError: Missing exact text-only
policy`. The 23 Dec three-chart batch is reconstructed from its retained real records,
with a scenario-only approval for the changed policy. This is clearly marked historical
and never accepted by the release/ship gates. Evidence is under `ops/evidence/`.

## Faster delivery and previews

`UUTIS_DELIVERY_TRANSPORT` defaults to `github-api`. `git-pack` enables the prepared
one-pack candidate-ref upload while retaining the existing non-forced main update,
workflow receipt binding and live readback. First use needs a writable GitHub credential
already used by `gh`, sufficient disk for a bare mirror and a separately authorized
canary trial. No Cloudflare server secret is needed. The candidate ref is never a
production ref; retain/reap these refs by policy after confirmed publication.
The full public pack does not include credentials or untracked release config/policy.

`direct` is a standalone, off-by-default adapter, not an installed publisher replacement.
It preserves the exact-bundle gate and full live-byte readback but needs the same durable
deployment artifact binding as the GitHub workflow before production adoption. Provision
only **Account / Cloudflare Pages / Edit**, scoped to the one account. No DNS, zone, Workers
or account-wide administration grant is needed. Pages API tokens currently scope this
permission to an account rather than one project. The existing token remains exclusively
in GitHub secrets. Do not extract it to the server.

Recommend a git-pack canary first: it removes per-file API requests and retains the
already-working secret/receipt path. Direct upload should be a later measured trial,
after token provisioning and durable canonical-deployment binding are implemented.
Prewarm the pack adapter's bare cache outside the publisher lock before the canary;
its initial shallow fetch may otherwise transfer the existing large public bundle.
Local pack sizes/times are measured; upload/deployment latency is deliberately `null`
in the dry-run data. Wrangler deduplicates by content hash, but changed HTML still needs
uploading when asset URLs embedded in every page change. Neither transport eliminates
rendering, Cloudflare deployment or readback time.

The existing production workflow cannot deploy a preview unchanged: its job explicitly
requires main and the shell script fixes `--branch=main`. Prepared `ops/preview.yml` can
use the **existing** account secret for a same-repository branch containing an exact
`public/` + `release/release.json` bundle. Both transports copy this workflow to the
generated repo when next enabled/used. Install it on the default branch before manual
workflow discovery, then dispatch on a trusted non-main bundle branch. It deploys to
`preview-<24 hex SHA256 chars of branch name>.uutistenlukija-fi.pages.dev`, checks the
Cloudflare `X-Robots-Tag: noindex` header and records the address in the job summary.
No preview was deployed. Noindex is not access control; use Cloudflare Access separately
if the content must be private. The preview keeps exact bundle bytes unchanged.

References checked 23 Dec 2026:

- [Cloudflare preview deployments and noindex](https://developers.cloudflare.com/pages/platform/preview-deployments/)
- [Direct Upload CI token permissions](https://developers.cloudflare.com/pages/how-to/use-direct-upload-with-continuous-integration/)

Dry-run reproduction: save recursive GitHub tree JSON for both exact commit IDs named in
the measurement receipts, then run `ops/measure_delivery.py BEFORE.json AFTER.json
--local-site STATE/live-site --output REPORT.json`. It only reads GitHub data, verifies
every historical blob, constructs a local Git pack and deletes temporary bytes.

## Review evidence and interface compatibility

`rehearse(repo, commit, config, ...)` and its existing CLI defaults remain compatible with
arch/reader-check. New optional arguments are `delta=False`, `changed_pages=None`, and
`wait_timeout=1200`; new CLI switches are `--delta` and `--wait-timeout`. Existing full
receipts retain `ok`, `commit`, `worker.pages`, `browser`, config/policy hashes and state
fingerprint. A delta receipt deliberately has no browser report/pages; ship retains the
bound full evidence when recording it. Light views require white; dark views require a
dark background and no visible white element exceeding 5% of the viewport, with width
>120px and height >80px. Real image content is excluded from that box check.

`ops/replay_release.py` parses both retained journal formats, reports each tick's gate
decision and every literal source status, classifies the last 60 first-parent main commits,
and simulates a ship starting at every retained tick and every minute between them.
The simulation conservatively treats every non-busy tick as an unfinished-state change;
it uses real event timing, not invented historical database snapshots. Earlier missing
history and timing assumptions are explicit. Measurements and complete receipts are in
`ops/evidence/review-*.json`; final numbers and remaining blockers are in RESULT.md.

To reproduce the short-lane preparation benchmark (a synthetic guide date change in a
private shared clone, never activated), run `nice -n 15 env -u PYTHONPATH
/home/pertt/.hermes/hermes-agent/venv/bin/python -B ops/benchmark_content.py`.
It retains the result and selected test log under `ops/evidence/` and cleans its clone,
read-only state snapshot and prepared release. The synthetic date is never published.

## Review completion (23 Dec 2026)

Executable code `7a73044bbdf1b5f4d36cc0061c57f4fbfca9c792` includes current main
`330d5db15ce0c8c7707de353f6ab475716912d9f`. Strict suite: 1,816 tests, 222 files,
one worker, 332.28 seconds, no failures/skips/baseline allowance and an unchanged source
fingerprint. Full real-state rehearsal: 219.488 seconds, 5,779 files, three contract
checks, an offline tick and all 56 browser views passed. Delta: 24.599 seconds.

The date correction reached prepared in 156.196 seconds (2m36.2s), with 153 green
selected tests, native render/contract and four views of its one changed guide. It was
synthetic and never activated. The full 177-file shell-CLI mirror test restored exact
bytes/modes in 0.503 seconds. Every prepared payload hash matches, and installed-tool
payloads match their source files.

The replay covers every retained tick: 80 total, 67 accept, 11 busy/wait and only the
two real policy crashes refuse. The requested 48-hour query retains 21.489 hours.
The conservative state-churn simulation covers 1,368 launch times, one suite each:
median 9.196 min, worst 10.016 min, at most three rehearsals. Genuine stuck artifact
intervals/policy failures remain refusals and are listed separately. It does not
invent absent history or intra-tick database mutations.

See [evidence/REVIEW.md](evidence/REVIEW.md) for all status decisions, refused ticks,
model assumptions and the full 60-commit classification. RESULT.md contains the
cut-over readiness decision, enforced prerequisites and remaining operator steps.
No production deployment, publisher run, unit installation or engine/source/state
write was performed by this worker.
