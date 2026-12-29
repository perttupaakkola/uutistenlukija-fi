# Reader checks

The release question is **does this candidate make the reader experience worse?**
The nightly question is **what faults remain across the live site?** They have
separate decisions. Neither invokes the publisher or writes checked site files.

## Release hook

```python
from ops.reader_check import check_release
receipt = check_release(candidate_build, evidence_directory,
                        old=current_live_build_or_url,
                        now=content_clock, cache=scratch_cache)
# Refuse rehearsal if receipt['ok'] is false. Retain the report and crops.
```

```sh
nice -n 15 env -u PYTHONPATH /home/pertt/.hermes/hermes-agent/venv/bin/python -B \
  ops/reader_check.py /scratch/candidate --mode release --old /scratch/live \
  --now 2026-12-23T14:30:00+00:00 --cache /scratch/reader-cache \
  --output /scratch/reader-evidence
```

The caller supplies the current immutable live build or live HTTP origin. A
missing/unmeasurable baseline refuses; there is no fallback to a dated waiver.
Both browsers use the caller's exact content clock, including controls, reload,
Back, weather and dates. Use the same clock when building the candidate.

A finding key is `(rule, page type, component, width, theme, medium, UI state)`.
Components use the nearest stable class and landmark/tag path, excluding ids,
counts, text and nth-of-type. Evidence retains concrete selectors and samples.
New keys refuse. Existing keys refuse when the affected share of that component
rises by 10 percentage points or 25% relative, or contrast drops by more than
0.1. Same-route baselines take precedence over other representatives of a type.
One-line versus wrapped headlines can change target counts without a CSS change:
existing small-target components compare the actual min-size, font, line-height,
padding, border and display contract. A changed contract with a smaller limiting target dimension or
a clearly increased failure share refuses; an unchanged contract remains a nightly defect even if more short titles expose it.

**Severe, cannot be accepted by a reason**, refused unless the live build has the same fault
on the same page to at least the same extent (then reported as `already_live`; nightly alerts): missing/empty main content,
sideways overflow, script errors, broken/unsettled images, broken controls,
unapproved nonwhite light surfaces, expired current promises/promotions/roads,
wrong explicit today/tomorrow or weekday/calendar promises,
unsupported all-clear warning claims, unreachable tables (including lost print
data in modes that check print), or unreadable main
content. Unreadable means at least 30% and 80 characters of essential main text
hidden. Town shop hours that a guide leaves off paper do not count while the printed page
says how to print one town. A picture is unsettled only if it is still loading after the
page's own requests have finished and eight seconds have passed. Optional card decks with readable story targets remain hidden-text
findings, but are not evidence that the whole index is unreadable. Hidden cards
and hidden article bodies still count. Route, coverage and checker failures
always refuse. `ops/rehearse.py` runs this check in every full rehearsal and retries checker trouble once.

Release checks discover all required types. They render 390 light, 390 dark,
1366 light and 320 light for tables. One representative per type is mandatory;
changed HTML shells are included, and table/picker capabilities are covered.
Shared CSS/JS edits check one representative per logical executable module and
page type, plus table/picker capabilities. A page with an additional changed
module is included. This avoids repeating a shared stylesheet on every guide.
Repeated content rows do not create new shells. Every skip and reason appears in
`report.json`. Shared CSS/JS changes invalidate the affected module coverage. Missing or
external executable dependencies prevent skipping. Renderer changes are assessed
through their generated HTML and assets. Print and the complete unmodified page
set belong to nightly. There is one measurement per release page/variant after
controls. Every table is measured; native wheel/keyboard checks share a single
representative per identical table structure and overflow configuration on that
page. Native disclosures check the first and last control of each class/open-state
template on release, recording found/checked counts; custom disclosures retain
all checks. Nightly tests every native disclosure and every overflowing table.
The large Christmas guide is measured once per release width/theme.

The target is 180 seconds including baseline, discovery and cache validation; the limit is
540 because the server is shared. Overruns of the limit refuse with `release-timeout`; they never approve incomplete coverage.
The cache is optional and outside builds/production. Local live builds cache by
streamed hash of **all bundle bytes**, exact clock, selected cases, Chromium,
rules, harness, design and policy. Complete page/variant cohorts share a pool:
when a change expands coverage, already measured live pages are reused and only
the missing pages are rendered. Incomplete or duplicate variant cohorts rescan. A corrupt/missing entry causes measurement.
HTTP live origins are deliberately uncached without an immutable complete build
identifier. No mutable URL, rounded clock or content-only hash approves a cache.

Within a release browser, HTTP asset caching is enabled for the immutable input
bundles, so fonts/images are reused across viewport variants. Old and candidate
bundles have separate origins; changed same-path assets cannot share a cache
entry. Inputs must remain immutable for the duration of a check. Diagnostic
fixtures keep HTTP caching disabled. The 16-case mutation proof uses independent
sound/faulty origins, caching enabled within each pair, and clears between pairs
to emulate the fresh browser used by each release call.

## Reviewed design and rules

`reader_design.json` is the small reviewed design file. Exceptions require a
component selector, rule and reason, with exact approved paint where applicable:
dark footer, photo labels, small amber badge, navy pills/actions and the headline-only
warning rows in story lists. Approved elements do not count as opportunities. They do not
waive contrast for solid surfaces, dark cream boxes or unreviewed content boxes.
Responsive duplicates require visible identical text or a visible matching link
target on the same page. Only short (at most four lines) card summaries using a
real line clamp are exempt from clipped-text. Other clipping still refuses.
Table/list data links use WCAG 2.2 24 px or nonintersecting 24 px spacing circles;
buttons, forms, search, menus and standalone navigation retain 44 px. Tap size is
measured on screen only: paper has no pointer, and printed web addresses stretch links.

Unknown paint still reports contrast/surface uncertainty. Measurements cover
rendered fragments, backgrounds, contrast, overflow, images, dates, counts and
native controls. They cannot establish semantic truth absent from page/source
data. Print is Chromium print media, not physical pagination. Source checking is
bounded to eight public hosts (hard maximum twelve) and bounded safe redirects.

## Nightly and visual comparison

```sh
nice -n 15 env -u PYTHONPATH /home/pertt/.hermes/hermes-agent/venv/bin/python -B \
  ops/reader_check.py https://uutistenlukija.fi --mode nightly \
  --previous /scratch/yesterday/report.json --output /scratch/tonight
```

Nightly uses tomorrow's clock and the complete matrix: all guides with tables or
pickers, categories, information/archive pages, both municipality/search states,
1366/390, 320 for tables, both themes, and print for table guides. It always exits
0 and has `ok: true`, including when the measurement fails; consumers inspect
`complete` and `alerts`. It never grants release approval. `components` sort
remaining faults by unique affected page count, a reach proxy rather than an
invented traffic estimate. Alerts contain only severe faults and component
keys absent from the previous nightly. First run establishes a baseline and
alerts for its initial inventory. A broken/missing supplied prior report alerts.
The commented cron entry is prepared only and must not be installed by a worker.

`--mode compare --old /scratch/before --declaration ops/reader_changes.json`
retains the independent pixel/declaration check and the same component
regression decision for measured faults. It compares quarter-resolution
full-height header/main/footer tiles; undeclared types refuse, and `all` requires
listing every changed screenshot identifier. This explicit design review mode is
separate from release regression decisions and is not run on content-only pairs.

## Validation and evidence

Run the complete offline application gate with `ops/test.py`. It includes the rendered
rule tests in `ops/reader_browser_fixtures.py` (through `tests/test_reader_rules_in_browser.py`),
but not the hook tests that compare two sites. Those and the two proofs run separately:

```sh
nice -n 15 env -u PYTHONPATH /home/pertt/.hermes/hermes-agent/venv/bin/python -B \
  -m unittest ops.reader_browser_fixtures
nice -n 15 env -u PYTHONPATH /home/pertt/.hermes/hermes-agent/venv/bin/python -B \
  ops/reader_check_proof.py /scratch/site --output /scratch/mutations
nice -n 15 env -u PYTHONPATH /home/pertt/.hermes/hermes-agent/venv/bin/python -B \
  ops/reader_content_proof.py --source /scratch/site --database /scratch/jobs.sqlite \
  --snapshot /scratch/snapshot.json --output /scratch/content-pairs
```

The mutation proof requires **16/16** expected-rule component regressions, changed
bytes and restoration. Content proof replays captured deployed inventories with
identical pure templates on both sides, across all affected release variants.
Artifacts, screenshots, full JSON and private captured inputs belong under
`/home/pertt/.hermes/audits/uutistenlukija/`, never the uploaded source tree.
`RESULT.md` is an uncommitted report of actual runs, remaining real faults and
links to durable pictures. The obsolete dated allow-list and bundled evidence
have been deleted, without rewriting shared branch history.

## Memory

Chromium keeps a process for each of the last pages it left, for an instant Back. The check visits hundreds of
pages, so its browser starts with that off and collects garbage before each page (`tests/test_reader_browser_memory.py`).
The search Back step needs it on, because a wrong word in the search box shows only on an instantly restored page:
it runs in its own short browser. If mutation proof `search D5` is MISSED, that step has lost the instant Back.
