The authored stylesheet lives in `static/styles/`. `news_mvp/styles.py:SOURCES`
is its explicit cascade order. The compiler strips comments and declaration
formatting; public pages load **one blocking, content-versioned `style.css`**.
Never edit generated assets. The initial theme script stays before that link;
14-day retention of old versioned assets remains in the hosting pipeline.

| Source | Responsibility |
| --- | --- |
| `00-tokens.css` | Shared palette, spacing, type and listing width |
| `01-base.css` | Document, semantic elements and shared utilities |
| `02-shell.css` | Header, navigation, header search and footer |
| `03-cards.css` | Front page, category feeds, cards and pagination |
| `04-article.css` | Article prose, media, sources and related stories |
| `05-guides.css` | Guide navigation, tables, disclosures and printing |
| `06-services.css` | Municipality, today, follow and train pages |
| `07-search.css` | Search results, empty/error states and 404 recovery |
| `08-consent.css` | Consent dialog and settings |

Add a component to its owning source, and extend `styles.owner()` when introducing
a new component prefix. Keep its responsive, dark and print states there too.
Reuse tokens; light `--bg` and `--portal-bg` stay literal `#fff` for the immutable
white-page guard. Change `--listing-max-width` to change search and ordinary
listing widths together. A component selector cannot be defined in another
section, or repeat a declaration under the same media conditions. No late
compatibility sheet, inline fix-up or `@import` is allowed. Flat selectors keep
the supported compiler grammar explicit.

The structure gate also refuses repeated fixed hex/RGB colours, including
equivalent decimal spellings such as `.08` and `0.08`.

A remaining `!important` needs a preceding, one-line `/* important: reason */`
inside its media block. Explain the competing rule, print mechanism, or retained
uncertainty. **Keep `guide-print-omit` and `guide-print-selected` rules outside
`@media print`**: Chromium's actual beforeprint path needs them there.

Check a change with:

```sh
python -B -m unittest discover -s tests -p test_stylesheet_structure.py
env -u PYTHONPATH nice /home/pertt/.hermes/hermes-agent/venv/bin/python -B ops/test.py
```

For shared CSS changes, use immutable old/new builds from the same frozen inputs
and clock with `ops/style_compare.py --old OLD/site --new NEW/site --output AUDIT`,
then the release reader check and its mutation/content proofs (READER-CHECK.md).
The comparator uses one reader browser slot, blocks external requests, checks
all five widths and both themes in screen/print, and uses real `Page.printToPDF`.
Its default content clock is the captured 23 December 2026 14:30 UTC clock;
`--quick`, `--only` and `--no-interactions` are diagnostic, incomplete runs.
Large individual controls use native full-document computed snapshots; smaller
controls use dependency-scoped CSSOM captures. For an interrupted full run, keep
its output immutable and use `--resume OLD-AUDIT/report.json --output NEW-AUDIT`
with an empty destination. Only checkpointed cases are reused; the report records
the original tool and checkpoint hashes separately from the resumed tool.
Pixel comparisons keep Chromium's real scrollbar gutter by scrolling overlapping
native viewports. Native cohort-state commands are queued in bounded batches;
every acknowledgement and browser error is checked while the normal same-origin
request boundary stays active. Raw differences are never thresholded: sparse lossless maps
retain every changed pixel, with before/after context previews. The command
refuses byte-level pixel differences even when computed styles match; investigate
them with same-CSS controls and record any verified browser raster variation.

Remove a selector only with captured-page and template/script evidence, including
empty/error/consent, article and print states. An absent captured match alone is
insufficient: retain uncertain dynamic prefixes and record them in the audit.
