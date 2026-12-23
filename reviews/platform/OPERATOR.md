# Platform changes, 22 December 2026

No production publisher, live tick, site-refresh, deployment or production-state write was run by this worker. All renders used a read-only production SQLite connection and scratch output. Screenshots are in the audit's `shots/fix-f-*` files.

## Images and release budget

`b8be83bab` (14 December) introduced `responsive.py` for **homepage generated illustrations only**. All archive/category cards and all article heroes still used originals. Stock photographs, including Unsplash hotlinks, were deliberately excluded. `_renditions` also silently returned an empty set on missing Pillow, invalid size, non-RGB/EXIF/ICC images. The deployed receipt at source commit `0f4123985` contains zero responsive files; saved deployed homepage contains zero `srcset` attributes. Publisher journal records successful deployments at 18:28 and 19:23 on 22 December, with no rendition diagnostics. The configured service uses the Hermes Python 3.11 venv, which has Pillow 13.0.0. Its current lead JPEG is eligible and produces 640/800/1280 outputs of 25,480/41,528/117,196 bytes. A clean render of the unmodified branch with the same deployed IDs generates 26 `srcset` attributes. Consequently the missing deployed **homepage** outputs cannot be reproduced from the current source/runtime/data; it would be inaccurate to claim Pillow or image eligibility is proven to be the cause. The production/runtime mismatch needs operator readback after deployment. Missing Pillow now emits an actionable runtime warning rather than silently hiding the condition.

The new queue prepares up to **96 new files and 4 MiB per scheduled tick** (shared across public-render rebuilds; standalone refreshes receive one render allowance), with at most **64 image identities** advanced. New approved stories and the lead come first, then front-page and first-category-page thumbnails, then archive heroes. Existing content addresses persist across releases. One clean real-data render produced 96 files / 1,203,528 bytes; all 30 homepage, Kotimaa and Tuoreimmat images receive candidates in that first batch. No change to `BLOB_UPLOAD_WORKERS=4`. At most 96 extra image blobs join an ordinary release; images are not attached wholesale to the 1,400-page archive. A later tick resumes the remaining work after the previous batch has a recorded successful deployment. An on-bundle progress record is bound to the latest deployed publication/refresh/correction commits; retries reserve their allowance before writing and cannot accumulate thousands of unpublished images while an article is stuck. An article's image markup depends only on its image's available renditions, never on a changing recent-news list. Existing amendment/source-correction heroes retain their exact historical markup; their listing cards can still use the same smaller image bytes.

JPEG derivatives preserve the entire reviewed RGB image and proportions, without cropping or enlargement. Stock source/rights/alt and the original authoritative `src` remain unchanged. Unsplash's existing CDN receives width-only alternatives with photo/tracking/quality/fit parameters preserved. Only files actually present in the atomic release bundle enter `srcset`; originals remain the fallback until those files ship. The existing browser image-error handler retries the original once. The bundle checker binds derivatives to original content addresses and destination heroes and validates all candidate files. Article readback validates alternatives before applying the existing strict content/rights validator.

Measured locally on the full real-data build: 390×844, DPR 3, 1.6 Mbit/s, 150 ms, 4× CPU, cold cache, analytics declined, no scroll. Three runs:

| Page | Audit transfer / LCP | New transfer (median) | New LCP (median) |
| --- | --- | --- | --- |
| Homepage | 1,868 KB / 5.35 s | 339 KB | 1.932 s |
| Kotimaa | 5,025 KB / 1.17 s | 379 KB | 0.860 s |

These are local lab results on the shared machine, not live deployment proof. Gzip was enabled for local CSS/JS/JSON; directory index HTML was uncompressed. Largest generated 320 px rendition is 25,933 bytes. The single shared transparent logo is 11,160 bytes, replacing the eager 75,326 + 47,677 byte pair. Header and footer reuse that URL; dark surfaces recolour its silhouette with CSS. Light backgrounds measured exactly `rgb(255,255,255)` and dark backgrounds `rgb(16,18,20)` at 1366/1024/390/360, with scroll width equal to viewport width throughout. The synchronous head initializer resolves saved/system theme before styles and content. Render-blocking CSS was left in its established cascade: splitting critical rules across these overlapping sheets would need a separate page-by-page audit.

Guide snippets and missing social titles are now bounded, and category/latest archives have their own descriptions rather than reusing the homepage description (Q23). Visible guide titles, prose and dates are unchanged.

## Hosting and archive rules

Physical versioned CSS/JS URLs and responsive/content-addressed JPEGs receive one-year immutable caching; unversioned HTML, JSON and feeds revalidate. Specific `_headers` rules detach the broad cache header before setting their own value, as required by [Cloudflare's header rules](https://developers.cloudflare.com/pages/configuration/headers/). This avoids conflicting `max-age=0` and immutable directives. Private previews keep their existing asset URLs. Old unversioned files remain in the bundle for historic contracts.

**www requires an operator hosting change.** Cloudflare Pages explicitly does **not** support domain-level rules in `_redirects` ([Pages redirect support](https://developers.cloudflare.com/pages/configuration/redirects/)). No invalid host rule was added and no DNS/hosting setting was touched. In the Cloudflare zone `uutistenlukija.fi`, create a Single Redirect rule: expression `http.host eq "www.uutistenlukija.fi"`; dynamic target `concat("https://uutistenlukija.fi", http.request.uri.path)`; status **301**; **preserve query string** enabled. Keep the existing proxied www DNS record and working TLS/custom-domain binding. If www is DNS-only, the operator must proxy its record before this zone rule can apply. Verify `/`, a category, an article and `/?q=test` with `curl -I`, then follow with `curl -IL --max-redirs 3`: one host redirect to the identical apex path/query, final 200, no loop. Do not remove the www TLS binding before verifying HTTPS redirect service.

Archive pagers now have first, last and two neighboring page numbers on either side. `viimeinen/` is a stable 302 alias generated into the existing `_redirects` file; only that mapping changes when the last page grows. Middle-page HTML does not include global totals or last-page numbers. A regression test compares page 8 at 47 vs 48 pages and 1400 vs 1401 stories and requires identical markup. Prev/next remain real bounded links. This works without JavaScript.

## Explainer correction command — prepared, not run

New explainers require at least two actually cited sources including A. Both primary and supplementary collection candidates pass deterministic and model relevance checks, with the supplementary decisions retained in the captured packet and checked again at first publication; first review and first publication enforce the cited minimum. The source-list projection, counts, reuse blocks and JSON-LD omit unused sources while preserving original citation numbers (`li value` preserves numbering across gaps). Stored packet, draft, review, prose and publication/modification dates are untouched.

`explainer-source-cleanup.json` is a read-only, digest-bound inventory. The current deployed database has **13** affected explainers, rather than the audit's 12; the report includes the full superset and exact routes. Two would retain only A and need an operator editorial decision:

- `d78308af86761acd4ca657f0af931dae1ce10755c36647fbd5c103978519f2dc` — Autot kasvaneet, parkkiruudut eivät – ahtaus ärsyttää.
- `5dd06bfaf4af1807fd950480f89fca8d5977b190e9d7cf625ea0b62de178305d` — K-Auto vaatii salassapitosopimuksen ID. Cross -koeajolle.

Regenerate the inventory read-only after merge:

```sh
env -u PYTHONPATH /home/pertt/.hermes/hermes-agent/venv/bin/python -B \
  -m news_mvp.explainer_source_cleanup \
  --database /home/pertt/.local/share/uutistenlukija/jobs.sqlite
```

The pinned `correction_release` manuscript path accepts only its previously reviewed Yle cohort and adds a correction timestamp; the explainer IDs are outside that cohort. Using it directly would either be refused or violate the unchanged-dates requirement. The publication command for this source-list-only correction is the **existing guarded site-refresh path**, preserving the immutable article anchor and original dates, rather than creating a manuscript correction notice with a new modified date:

```sh
env -u PYTHONPATH /home/pertt/.hermes/hermes-agent/venv/bin/python -B \
  -m news_mvp site-refresh --config /home/pertt/work/uutistenlukija/config.json
```

This command is **not executed**. The stricter explainer policy changes its digest. Before enabling the merged build, the operator must explicitly approve the revised `explainer_policy_sha256` from `news_mvp.explainers.policy_digest()` in the existing steady-state policy workflow; otherwise authorization correctly refuses publication. No policy/state file was changed here. The approved text and stored source evidence do not need rewriting for a display-only source cleanup. After the guarded refresh, compare every report route's paragraphs and `datePublished`/`dateModified` against the predecessor and inspect its remaining source IDs. The two one-source exceptions must not be presented as newly conforming two-source explainers.

## Free error reporting options

A private, anonymous first-party form can post to a small endpoint on the operator's existing server and put reports in a local queue for review; a honeypot, rate limits and a length limit avoid needing a paid anti-spam service. Another no-additional-cost option is an anonymous hosted form in an existing free operator account, linked from the corrections page after reviewing its privacy settings; it need not embed third-party scripts. A private social-message route is also possible but still excludes readers without that account. The first-party form is the most inclusive option, but the operator must select its endpoint and retention policy before it is added. No email address, service subscription, form, or public message was created.

## Urheilu investigation (under one hour, no source changes)

The page is not losing new sports jobs: the database contains **zero** Urheilu drafts admitted after 5 December (latest stored created_at 4 December UTC / published 5 December local in the audit). The configured 24 source families are predominantly public bodies, data and press-wire directories, with no dedicated sports federation intake. Recent sports releases **are discovered and then refused**: ePressi swimming records from Suomen Uimaliitto, skiing records from Ski Sport Finland ry (18–20 December), and shooting from Suomen Ampumaurheiluliitto fail `association or foundation`. A Painiliitto notice fails `Missing substantive ePressi release text`. The two `urheilun-kulttuurin-ja-elinvoiman-palkittavat-2026-valittu` municipal records are held with score 0 / `below-threshold` (no public audience, dated change, supported addition or reader action). There is no evidence in these records of a sports-wide fetch outage; source eligibility and reader-value selection explain the stale category. Source families, rights rules and admission thresholds were not changed.

## Verification

Existing assertions were updated only for the requested single-logo output, physical content version URLs, article/hotlink srcsets, default social image and two-cited-source fixture. The original logo-art tests still check the untouched archival PNGs. `test_white_background.py` and `test_no_disclaimers.py` were not changed. New tests cover file/byte budgets, resume and idempotence, original fallback, source-number gaps, two cited sources, complete social defaults, early theme initialization and stable middle-archive markup. Full-suite result and final review notes follow in the worker summary.

The final real-data reference check verified all responsive URLs in 3,121 rendered files and compared all **1,406 article prose blocks and publication/modification date pairs** against the unchanged renderer's output: all were identical. Additional throttled first-paint checks covered homepage and an article with saved dark/system light, saved light/system dark, and system dark/no saved choice. Theme resolution occurred at 182–224 ms, before first contentful paint at 884–1,032 ms; every first-content-paint observation had the expected theme. Archive links measured at least 44 px at 360 px in both themes, and the last-page alias followed 302 to the correct Kotimaa page 32 and 200. Exact observations are in `theme-and-pager-checks.json` and `mobile-metrics.json`.

The final archive sweep also found legacy local JPEGs without recorded dimensions. Their intrinsic width and height are now read from the verified release JPEG in the render view only, including related thumbnails; the signed image records are unchanged. The final sweep found complete OG metadata on all **633 indexable pages** and **zero editorial images missing width/height**. All 1,406 prose/date comparisons still match.
