# Uutistenlukija — automated Finnish news site

One Python controller writes one Finnish article per tick from a reviewed official source,
an independent reviewer approves it, and one guarded executor deploys it to
uutistenlukija.fi (GitHub Actions → Cloudflare Pages). Steady state: the pipeline runs on
the VPS timer (`uutistenlukija-mvp.timer`). There are no owner-approval gates — review is
the in-pipeline chain below, and every decision is recorded in the plans docs.

## Sources (news-reviewed-v2)

- NASA MODIS image-of-the-day plus pinned official text sources in
  `sources/finnish-official.json` (Helsinki, Tilastokeskus, Kuntaliitto, ECB, Kuopio,
  Vantaa, Valtioneuvosto). Each provider pins its article-URL pattern, hosts, reuse
  terms (text hash; document hash for Kuopio) and licence — the licence is never
  defaulted.
- Discovery reads each provider's bounded index/RSS with 48-hour freshness, returns at
  most five recipes, admits one new source per tick, rotates providers after the last
  admitted provider, and reports per-provider source errors without suppressing others.
- Related-coverage search may add corroborating sources (B..N): best effort, never
  required, and never the sole basis of a claim.

## Provenance

- Text releases bind packet/source/rights hashes; before release, stored intake bytes
  must reproduce the reviewed source and rights, and live-page readback must match the
  reviewed text (reversible CDN e-mail obfuscation excepted).
- By default each new public article needs one relevant reviewed image. Verified licensed real
  imagery is attempted first; otherwise the complete draft grounds a clearly labelled AI
  illustration. Actual pixels are checked independently against the final article and
  bound by hash. Sensitive and named-person stories use safe objects, places or processes;
  generated illustrations contain no people, likenesses or invented documentary events.
  Official text permissions never imply permission to reuse the source's photography.
- Image-provider failures retain the saved draft for a later attempt. An image-only
  editorial rejection preserves the refused candidate and review in `image-rejections/`
  and retries imagery in the default mode. Unmarked missing images cannot be published.
- Archive image corrections preserve old job/publication records in
  `image_backfill_batches`. One guarded batch has one deployment anchor; every corrected
  article and exact image must pass immutable-release and live readback checks before
  the batch completes. Historical nullable image fields remain provenance, not permission
  to publish a new text-only page.
- Headlines target ≤60 characters: the writer is instructed, one bounded repair call
  fits over-long ones, and the reviewer checks the final draft.
- The public bundle includes RSS (`/rss.xml`), sitemap, canonical links, OG/Twitter/
  JSON-LD metadata, and an IndexNow key file; deploys ping IndexNow best-effort.

## Optional imagery

Install the controller, prompts, renderer and release consumer together. For the existing
`news-reviewed-v2` Hermes scheduler, set the top-level JSON boolean `"allow_text_only": true`
in its private `config.json`. The next tick reads it. Existing source-policy authorization
and freshness limits still apply. No database or policy migration is needed.

- Keep `"illustrations": true` (the default) for ranked selection. Exhausted candidates,
  an unusable concept or a solely image-related refusal lead to a separate text review.
  A corrected story is reviewed again against the corrected text.
- Set `"illustrations": false` **with** `"allow_text_only": true` to skip image lookup
  and generation for new eligible text stories. This does not disable editorial review.
  Image-dependent sources such as NASA MODIS retain the ranked image pipeline.
- Omit `allow_text_only` or set it to false to require images again. Finish pending
  reviews and preparations first. Already dispatched work can reconcile and deployed
  text stories remain renderable without automatic image backfill. No expired job is reopened.

The original null-image intake, source and rights captures must verify. The controller
marks the exact draft with `publication_variant.mode = "text-only-v1"` and the packet hash.
The reviewer must explicitly approve that variant and draft hash. Invalid or altered
attached media stop the attempt. The v5 receipt and deployment record bind the decision
in `text_only_review_sha256`. The older `text_only` field identifies the source policy
for illustrated stories too. A refresh retains schema 4 and its original anchor.

## Operations

- `ops/test.py` — complete offline suite in up to three memory-bounded processes; exits
  0 only for GREEN. See [test commands and resource limits](ops/TESTING.md).
- `python3 -B -m unittest discover -s tests` — serial diagnostic discovery.
- `python3 -B -m news_mvp.hosting SITE --project` — offline final-bundle capacity
  check and one-year file projection. The same guard runs in the release consumer,
  after archive redirects are added: warnings start at 80% of Pages limits and
  builds stop at 95% (1,900 redirects, 19,000 files, 23.75 MiB per file, 95 header
  rules). Total bytes are reported; Pages documents no aggregate byte ceiling.
  Limits: [Pages platform](https://developers.cloudflare.com/pages/platform/limits/),
  [redirects](https://developers.cloudflare.com/pages/configuration/redirects/),
  [headers](https://developers.cloudflare.com/pages/configuration/headers/).
- `python3 -B ops/hosting_audit.py SITE` — read-only destination check for all
  1,409 frozen hash aliases, five new-article replays, rendition references and
  the file projection. New articles use their readable canonical address only.
  Historical alias changes require explicit review of `frozen_hash_aliases.json`
  and its inventory pin; they are never inferred from new jobs.
- Public builds retain versioned scripts/styles and old image renditions used by
  current or previous pages, plus dependencies seen within 14 days. Cleanup only
  removes renderer-owned derived assets. New local pictures have 320px thumbnails
  and 800/1280px lead/hero renditions; existing 160/640px files remain offered.
  New and front-page pictures precede archive thumbnail backfill. The total
  rendition ceiling is 7,300, including cached retirement dependencies. At 320
  slots of headroom, oldest archive extra sizes stop being offered; their bytes
  remain through the previous release and 14-day cache window before deletion.
- Article routes are write-once in `jobs.sqlite.article_addresses`, in the same
  transaction as publication admission. Historical frozen targets take precedence.
  Migration uses deployed publication identities and exact live canonicals for
  stories published after the freeze. Address metadata does not change reviewed
  job bytes or existing correction evidence.
- Release receipts expose capacity usage/warnings, omitted historical aliases and
  missing previous assets under the stable `hosting` key. The consumer verifies
  capacity against the final bundle; missing current dependencies still fail.
- `python3 -B -m news_mvp live-tick --config config.json` — one scheduled tick.
- `python3 -B -m news_mvp requeue-failed --config config.json [--job ID]` — reset failed
  publications for retry (fixed-bug recovery); the normal publish path re-validates
  everything before anything reaches the public site.
- Pending-publication priority: each tick reconciles at most one nonterminal publication
  before any new admission; multiple pending rows or unknown commit outcomes stop for
  operator review instead of guessing.
- State lives in `/home/pertt/.local/share/uutistenlukija` (`jobs.sqlite`, `media/`,
  `learning/`).
- Prefer `UUTIS_IMAGE_PROVIDER=codex-oauth` with the existing ChatGPT-authenticated Codex
  CLI. This uses one ephemeral, read-only `gpt-6-astra`/`xhigh` image-only invocation;
  no API key, publishing tools, shell, apps or paid image fallback is passed to it.
  Set `UUTIS_CODEX_BINARY` when the installed executable is outside the normal PATH.
  Exact fresh native image bytes, prompt, invocation events and receipts are retained
  under `codex-image-requests/`; prose success alone is refused. Cached output survives
  reviewer outages, completed interrupted requests reconcile without regeneration,
  and failures back off while publication remains image-pending. The documented
  built-in image model is `gpt-image-2`; receipts distinguish this from returned model
  telemetry. The existing independent pixel reviewer remains separately configured.
  The preserved alternative settings are `UUTIS_IMAGE_PROVIDER=google` and
  `UUTIS_VISION_PROVIDER=google`. These select Google
  `gemini-3.1-flash-image` and the separate `gemini-2.5-flash` pixel reviewer. Selecting
  image provider `kie` uses its `nano-banana-2` task API; the default remains OpenAI when unset.
  Existing host-only project credentials supply `KIE_API_KEY`; Google reads the existing
  `GOOGLE_API_KEY`/`GEMINI_API_KEY` or the host's Hermes environment file. Credentials
  never enter source, public assets, receipts or request diagnostics. The licensed-real
  provider order remains Pexels, Unsplash, Wikimedia Commons, then Google image search.
  `image-provider-requests/` retains task identities and exact cached pixels, so a pending
  task or temporary review outage resumes without another paid generation. Explicitly
  rejected pixels require a fresh task. `image-provider-attempts/` records request hosts,
  HTTP outcomes and the accepted image hash without request queries or response bodies.
  Licensed candidates that miss a proposed composition detail can reach the mandatory
  exact-pixel review against the full final article. For example, a relevant medicine
  photograph need not also contain a calculator. This path cannot override forbidden
  visible subjects, missing rights, duplicate pixels or a failed/unavailable review.
  The accepted relevance receipt records the original composition refusal and the
  independent article review; standalone provider calls retain the strict search gate.
  Pexels selections read the identified photo's explicit licence metadata: ordinary
  Pexels grants and legacy CC0 grants retain their distinct names and links. Public
  page requests use the existing Jina Reader route if direct access is unavailable;
  no API key is sent to either page route. Exact photo, author and image-path matches
  are required. Unknown/conflicting grants and rate limits fail closed. Hashed public
  response bytes and a one-day verified cache are retained under `pexels-rights/`.
  Helsinki's main news photograph is also eligible under its separate, explicit
  HRI image grant. This permits reuse only with the related news, with city/source
  and creator credit; it is not labelled with the feed's text CC licence. The
  exact source page, main-photo URL/credit, original pixels and image grant are
  hashed. Publication must cite that same Helsinki source. Missing/conflicting
  credits, ambiguous main photos, login pages, mismatched sources and failed
  pixel reviews fail closed before the ordinary stock-provider/AI sequence.

## Front-page snapshots

Generated-image accessibility uses `AI-generoitu kuva: ` followed by a useful,
reviewed Finnish description of the actual pixels. The small article-only caption
is `AI-generoitu kuva. Ei valokuva tapahtumasta.` The rights section uses `AI-kuvitus`
and `/ai-kuvat/`; generator details stay in internal provenance. Listing images have
no generated-image badge, overlay or disclosure. The validator checks all current
generated metadata, not only the visible alt. Archive wording corrections retain
the original image record in batch history, preserve image bytes and prompt hashes,
and require exact-image plus unchanged-text archive approval before activation.

Real-image selection still comes first. Commons searches reserve their bounded
window for raster files; an explicit historical HTTP Creative Commons identifier
is canonicalized only to the same official HTTPS grant. Missing or conflicting
rights never become permission. New Commons records retain the work title and a
JPEG reproduction notice in the article's existing rights section. A historical
failed publication can enter image-only archive correction only when a later
successful, locally reconciled release and Pages receipt bind its exact canonical
HTML and image bytes on the live host. Its failed history remains in the batch;
no old dispatch is replayed.

The existing live controller refreshes four MET Norway location forecasts and ECB daily
EUR reference rates when `frontpage_snapshots` is enabled in the local config. Data is
cached in state `frontpage-data.json` (weather: one hour; currencies: six hours), then
embedded in the normal static release. Requests have an identifying User-Agent, an
8-second timeout and a size limit; upstream failures preserve the last snapshot. There
is no client API key, third-party page-load request or additional service. The browser
selects the nearest forecast hour and suppresses forecasts older than 18 hours or rates
older than seven days; source/model timestamps and the forecast/reference-rate labels
stay visible. Provider outages do not stop article publication.

Junavahti at `/junavahti/` requests the previous Finnish departure date from
Fintraffic Digitraffic. Only a measured arrival at the scheduled terminal counts,
including on overnight trains. Both passenger categories use a delay under five
minutes for punctuality. A partial cancellation counts as a run. A cancelled
terminal or missing delay leaves a gap in its denominator. Full cancellations
are separate. The public page, guide link, Dataset and CSV use the data date.
The history export keeps 60 calendar days of category and directional route
counts. The chart excludes entries marked `last-observed-v1` from the new series.

The live snapshot tick, `site-refresh` and non-fixture `render` share the controller
lock and hourly retry budget in state `junavahti/attempts.json` (24 attempts per
requested day). Unfinished overnight trips, invalid days and outages retain
`day.json` and `history.json`. Local rendering uses only that cache. The existing
steady-state news scheduler with `frontpage_snapshots` enabled can request a
guarded site refresh after reconciliation and due jobs, even at the article cap.
The normalized CSV and history hashes identify changes independently of fetch
times. The deployed commit's artifact supplies the exact HTML, CSV and history
hashes for readback. A verified article or refresh updates `junavahti/published.json`
so the next tick can skip an unchanged product. No fetched data belongs in Git.

The newest story always occupies the original dark overlaid lead. The layout and CSS
retain baseline `3b55192d7818214090f350fe7a210ddd84a05284`: weather uses the compact header
surface, markets use the existing panel after the newsletter, and RSS uses the existing
newsletter/footer/feed metadata. There is no extra shortcut row or older-story promotion.
The original mobile ordering and visibility rules remain intact. Known image exclusions
and accurate alt corrections preserve the original source records; excluded imagery
requires replacement before a public release can render.
