# Combined UI release, 22 December 2026

Branch `ui/g-integration` combines A, B, E, F and C, in that order, using normal merge commits. Local `main` already contains D at `1017d23ef`. E owns the 404 page. B's `listing_alerts` owns alert identity, including recommendations, thumbnails and shared latest JSON. D's complete FMI snapshot is the only warning source. No publisher, production refresh, deployment, policy write, model call or outgoing message was performed by G.

## Integrated behavior

The front retains the approved newspaper lead and latest rows, fresh sections, image-free alert rows, municipality strip and navy navigation. Footer service links now use balanced columns: **515.9 px** at 1366/1024, **593.5 px** at 768 and **609.1 px** on phones. Section rows fill their column with two-line summaries and larger headlines. Guide/market headings use sentence case. Six quick-city links fill the initial municipality strip. Delaying real header data by 1.4 seconds leaves its height unchanged at **220 px** desktop/tablet and **310 px** phone.

The shared header asset is **71,169 bytes**, below 80 KB. Oversized snapshots discard far-future forecast hours first, then omit the *whole* warning projection if necessary; no partial warning list may imply all-clear. Future warnings display onset and expiry. Missing/stale/malformed data is unavailable, rather than no warnings. Lucia and parcel promotions are absent on 22 December, using one exclusive Helsinki window rule.

Resolved roads leave current lists and recommendations of newer articles, while recommendations on older articles retain their publication-time view. The observed end notice is a separate, manifest-checked display projection. Draft/variant validation still uses the original signed packet; the integration regression rejects a tampered notice. The hosted consumer and canonical readback use the same path.

A's related thumbnails, B's section features and E's latest-story recovery rows use F's validated responsive candidates. Charts keep their whole plot with `contain`, including lead, section, related and 404 placements. The small latest asset also accepts real fractional-second publication timestamps. Optional, independently reviewed generic image-free articles retain their no-social-image contract; forced alerts use C's explicit publisher preview. Legacy local stock originals above the existing 4096 px validation bound retain their approved original fallback rather than weakening that bound.

CSS overlaps for 404, pager, footer, headings, old logo variants, removed reader controls and vertically capped tables were consolidated. Owner white-background and no-disclaimer tests are unchanged.

## Archive tradeoff and publication cost

Closed chronological batches hold 30 immutable rows and receive stable numbers from the oldest end. The newest root holds the open 1–30-row batch. Consequently the newest root can contain just one story, and its next link may go to batch 47. Following older links visits 47, 46, …, 2 in chronological order. A closed page offers **Uusimmat uutiset**, an oldest-page alias, its current number and up to two older batch numbers. It intentionally returns to the newest root rather than adding an adjacent newer-page link whenever another batch opens. This preserves existing page bytes, including at the batch boundary, and keeps phone navigation bounded. The front itself still uses the newest 30 candidates for its editorial selection.

The proof withholds then restores the newest genuine deployed Espoo row (**1,405 → 1,406 articles**) at the same clock, facts and captured evidence. It also permits one new 96-file media allowance after a simulated confirmed deployment; content/image validation is not mocked. Renderer output is followed by the existing pure packaging statements, stopping before receipt construction or any remote operation. Production SQLite remains `mode=ro`, with `mark_rendered` disabled.

**111 changed files; 98 newly created files; zero older article pages and zero existing archive pages changed.** The 111 comprise:

- 96 newly staged responsive JPEGs;
- 7 HTML files: the new article, front, Kotimaa first page, Tuoreimmat first page/new newest closed batch, Oma kunta first news list and Tänään first news list;
- 8 other files: two feeds, sitemap, search index, latest JSON, municipality JSON, redirect map and rendition progress.

The 98 new files are 96 media files, the article and the newly opened Tuoreimmat batch. Equivalent homepage archive copies are consolidated by the real packaging logic. The unchanged historical 1,406-story prose and publication/modification metadata comparison also passes. News releases preserve previous image alternatives on older HTML when only `srcset`/`sizes` availability changes; an explicit maintenance refresh may adopt them.

Evidence: `/home/pertt/.hermes/audits/uutistenlukija/20261222-ui/fix-g-cost.json`, `fix-g-artifact-retest.json`, `fix-g-bundle-verification.json`. All 1,406 article reading lists and candidate bindings and the complete archive/RSS traversal were validated. Across 1,552 HTML pages, all 1,458 unique local image/script/stylesheet references exist and versioned content addresses match.

## First rollout and tick estimates

The complete prepared bundle has **1,552 HTML pages**, all changing once for this combined layout (**1,406 articles**). Against the current deployed D receipt, **1,696 files** differ and **98 media files** are new: 96 renditions (**1,560,277 bytes**), the compact logo and the default alert/chart preview. The deployed receipt already has **51** responsive files, so the first rollout has **147**, not the zero-file starting point from F's earlier investigation.

Existing limits remain four upload workers, 240 blob posts/minute normally and 75 after limiting, a 24-minute preparation budget, and a 15-minute *inactive interval after the preceding service finishes*. The raw upload allowance for 1,696 changed files is **7.07 minutes normally / 22.61 minutes after limiting**, before rendering, verification, tree/commit and deployment overhead. One normal tick is plausible. At the limited rate, preparation will likely checkpoint into two or more ticks rather than blocking indefinitely; two full 24-minute windows plus the inactive interval would already be about 63 minutes. These are capacity estimates, not measured deployments or promised completion times.

Each preparation adds at most **96 files / 4 MiB / 64 image identities**, shared across rebuilds within the tick. New approved stories, lead and first-list thumbnails have priority. Retries reserve the allowance before writes and cannot accumulate an unlimited unpublished queue. Progress resumes only after a recorded successful deployment. Ordinary publication does not rewrite older HTML merely to expose prepared alternatives.

The eligible local inventory is **1,226 originals / 5,779 possible renditions / 405,744,691 bytes**. Eighty-eight oversized originals retain fallback. After the first rollout, **5,632 files / 403,469,212 bytes** remain: at least **97 further eligible deployment ticks** by the byte limit alone. Packing and priority overhead suggest roughly 110–130 ticks, but that is an estimate, not a simulated full queue. Ninety-seven 15-minute idle intervals alone are 24.25 hours; actual render/upload/confirmation time is additional. **An otherwise idle tick does not automatically force a rendition refresh.** Progress depends on real bundle preparations or an operator refresh, so calendar completion can be much longer at the normal news rate. No new scheduler was installed.

## Browser and speed evidence

All **170 required route/width/theme cases** were captured at 1366, 1024, 768, 390 and 360 in light and dark. There is no horizontal page overflow, broken image or application script exception. Scanned ordinary-text contrast is at least **4.99:1**. Actual bright-photo background pixels at 1024 give minimum **5.84:1 light / 5.63:1 dark**. The light surfaces are white. The 41 pointer/keyboard cases cover menu outside/Escape/focus/scroll lock, search, theme, consent/current choice/privacy access, municipality ambiguity/history/save/remove, scrolling tables, search 20→40 and Back, and disclosures. Six additional throttled FCP observations use the correct saved/system theme. Final 404 rows show five genuine latest items, with 58–61 px inputs.

Screenshots are `shots/fix-g-<page>-<width>-<theme>.png` in the audit directory, with additional component/detail captures. Contact sheets and native phone/desktop details were opened and inspected. Chart and image-free-alert variants use real captured data with a **synthetic review boundary solely for layout testing**. They confer no publication authority and do not replace production archive media. Operator C chart review/backfill remains required. Existing alert image receipts are not retroactively cleared by a layout refresh; the image-free alert variant demonstrates the new provider-scoped publication path.

The paired speed runs use the quality audit's method: Chromium, 390×844, DPR 3, 1.6 Mbps, 150 ms, 4× CPU, cold cache, analytics declined, no scroll, median of three. Local text responses use Brotli, including directory HTML. Both versions use the same frozen data and server. The shared machine can affect timings.

| Page | Scratch main before | Integrated after | Original live audit, for context |
|---|---|---|---|
| Home transfer / LCP | 880.6 KB / 2.800 s | **479.6 KB / 2.020 s** | 1,868 KB / 5.35 s |
| Kotimaa transfer / LCP | 4,780.3 KB / 1.004 s | **236.0 KB / 0.780 s** | 5,025 KB / 1.17 s |

Home FCP is 1.168 → 0.972 s; Kotimaa 1.004 → 0.780 s. The paired before is the current D renderer, not a claim that the earlier live audit was reproducible byte-for-byte. The compact logo is 11,160 bytes. Blocking CSS remains 45,385 Brotli bytes and is explicitly unresolved.

`retest.md` covers **all 111 original defects: 87 fixed in scratch, 14 not fixed, 10 not attempted with reasons**. Remaining items include private error reporting, www hosting, stale section supply, several historical guide details, no-JS query/header limitations, optional small inline targets, CSS size and article controls in print. External historical URLs, social activity, Excel, real devices and other engines were not newly tested. No external freshness claim is inferred from old source captures.

## Regression and operator handoff

**Final complete suite: 1,611 tests in 503.990 seconds; FAILED (failures=15, errors=14).** `ops/check_regression.py --minimum 1611` confirms the exact known cases and symptoms. The nine cross-branch integration tests pass. Focused integration coverage includes signed road status, shared alert identity, responsive related/feature bindings, legacy oversized fallback, fixed header size, immutable older article HTML, and stable archive growth at a batch boundary. Existing assertions changed only for the task's single-logo layout, responsive thumbnails, archive slicing/navigation, guide groups/contents, approved discretionary hyphens and reordered tax columns. New Year event facts, original links and 52 town anchors keep their exact frozen digests; only approved UI markup and two editorial anchors change its body digest. The losing A 404 assertion was removed as directed. The three historical curated-reference failures remain part of the baseline.

**Operator approval of a new steady-state policy is required before enabling this build.** The semantic changes are:

- `image_free_providers = ["fmi-warnings", "fintraffic-traffic"]`;
- `statistics_chart_kind = "statfi-data-chart-v1"`;
- `statistics_chart_code_version = "statfi-text-grammars-v1-render-v1"`;
- `explainer_policy_sha256`: `e06c9e779ebd4581967a04a4822072dee56e54eabdfd25e8566dba68e188a458` → `bbf33a3bbd91bbeda69f6ea06d7047ce494286e994f124381d4f53af1571eb3e`.

The proposal stays disabled/unapproved until Hermes uses the normal approval process; G did not edit the existing production policy. Readback also has the additive manifest-bound road display projection described above.

C's commands are prepared, **not run** (full details in [STATFI_CHARTS.md](../../ops/STATFI_CHARTS.md)):

```sh
env -u PYTHONPATH /home/pertt/.hermes/hermes-agent/venv/bin/python -B ops/audit_statfi_charts.py --state /home/pertt/.local/share/uutistenlukija --scratch /tmp/statfi-chart-audit --report /tmp/statfi-chart-audit.md
env -u PYTHONPATH /home/pertt/.hermes/hermes-agent/venv/bin/python -B ops/statfi_chart_backfill.py prepare --config config.json --output /tmp/statfi-backfill-01 --limit 3 --ids faef16e65b7b013394d329a4552f05b85074844ab3e8940bf19dcfdb6d38ed9a
env -u PYTHONPATH /home/pertt/.hermes/hermes-agent/venv/bin/python -B ops/statfi_chart_backfill.py activate --config config.json --prepared /tmp/statfi-backfill-01
```

Recheck IDs, review the independent pixel/archive decisions and exact preparation commit, approve policy, keep the publisher idle for activation, and deploy/verify each batch of at most three before starting another.

F's commands are prepared, **not run** (details in [OPERATOR.md](../platform/OPERATOR.md)):

```sh
env -u PYTHONPATH /home/pertt/.hermes/hermes-agent/venv/bin/python -B -m news_mvp.explainer_source_cleanup --database /home/pertt/.local/share/uutistenlukija/jobs.sqlite
env -u PYTHONPATH /home/pertt/.hermes/hermes-agent/venv/bin/python -B -m news_mvp site-refresh --config /home/pertt/work/uutistenlukija/config.json
```

The source inventory covers 13 affected explainers; two one-source exceptions require an editorial decision and must not be presented as newly conforming two-source work. The guarded display refresh preserves original prose/dates. The www zone redirect and production header/rendition readback remain operator actions.

Final handoff preserves scripts, frozen public facts, measurement JSON, screenshots and logs in the audit directory. Scratch renders and browser/server processes were cleaned up. No production state or policy was changed by G.
