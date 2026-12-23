# Worker J: prepared changes and review evidence

All work is local on `ui/j-next`. No publisher, refresh, deployment, outgoing
message, account mutation or production-state/policy write was run. Production
SQLite was opened read-only. Scratch images are not publication approvals.

## Results

| Item | Prepared result | Evidence |
|---|---|---|
| Sports | Seven exact ePressi federation names; news-only gate; one sports admission per rolling 24 h; normal five-story cap and ranking/reviews retained | `sports.md`, `epressi-dry-run.md`, `epressi-dry-run.json` |
| Read-only ePressi replay | 60 captured releases in 14 days: 23 source-eligible, 37 refused; only 5 eligible and within 48 h at the window end (2 sports candidates, 3 stored municipal jobs) | Complete per-release reasons and capture hashes in the replay/fixture manifest |
| Charts | 18/127 (14.2%) → 40/127 (31.5%), +22; 13 additional exact grammars, including monthly 15–74 unemployment for future matching headlines | `chart-values.md`, `chart-coverage.md`, captured fixtures and frozen cohort |
| Existing charts | All 18 original rasters retain their exact hashes through v1; the intermediate population-visible v1 variant also validates; new charts use v2 | Legacy hash test and complete old-source/raster/release-contract test |
| Private error report | Conditional task completed as a documented prerequisite: storage binding/account access is not available in the checkout, so no form was built | `private-error-report.md` gives the exact free KV binding/token steps |
| Tap targets | Remaining phone citations 27.4×20 → 44×44 px; Tänään calendar, guide and tools links 20 → 44 px; market source 15 → 44 px | Audit `fix-j-browser-matrix.json` and `fix-j-final-ui.json` |
| Print | Breadcrumb/share/context controls all compute `display:none` in print, both themes and all four widths | Final UI checks (8 print cases) |
| Stale guide wording | The 18 December deadline is now in the past tense; October-only tyre-booking advice removed | Actual guide readback/screenshots, existing guide tests |
| Municipality grouping | Haukipudas shop grouped under Oulu, Nilsiä under Kuopio; source shop names, hours and URLs retained | Original standalone sections 1 each → 0; store rows retained |

The Painiliitto error was an inaccurate diagnostic, not broken parsing: the
newsletter has 32,546 characters, exceeding the retained 12,000-character cap.
The refusal now names that limit and actual length.

## Verification

A complete real-data scratch render was made with `Store.mark_rendered` disabled.
The first before/after pair retained all 1,406 article prose blocks and all
publication/modification dates; edited guide dates also remained identical.
A later independent production image batch changed three publication statuses;
the final scratch render therefore contains 1,403 current deployed rows. No state
was restored to force those statuses. The chart benchmark uses its frozen original
127-story cohort and re-verifies every original source/rights capture.

Screenshots are in the shared audit's `shots/fix-j-*`: 9 routes × 4 widths
(1366/1024/390/360) × 2 themes × before/after = **144 cases**, all with zero
horizontal overflow. Selected phone controls have a minimum 44 px height.
Final built assets were separately checked in 16 article/Tänään cases with real
pointer hits at the enlarged citation corner, Enter activation and print media.
The changed guide passages and regrouped real shop row were also read back.
No font, colour, palette or visible button decoration was added for the tap fix.
Inline licence/category/prose links remain ordinary inline links.

All 22 new cohort rasters were opened and visually inspected in four contact
sheets and detail views: measure, population, period, signed zero, values, units
and source credit are present. Independent production pixel approval remains
required by the existing chart contract. No approval was fabricated.

Targeted ePressi, STT Info, selection, release-policy, chart and guide tests were
run. Existing tests changed only for the explicitly widened feed rotation,
in-memory simulated admissions using the new candidate source-policy digest,
the exact-byte source-policy pin, and the two explicitly merged locality groups;
original source/rights captures, archive exemptions and all validation assertions
remain. `test_white_background.py` and `test_no_disclaimers.py` are untouched.
The final full-suite result and the initial run’s two stale expectations are recorded in `verification.md` and the audit
status/log after completion.

## Policy approval before operator activation

The existing steady-state authorization must be reviewed against the current
`proposed_policy_v2()`; no policy file was approved or written here. Changes are
in `policy-changes.json`:

- `text_only_policy_sha256` → `a6b4628b523046f915d5ef608299e6f2f004d9df103c346a13bad52ab552a24b`
- New `statistics_chart_grammar_sha256` → `57ed43a18894e3d46c4f5ae0c88d137aad9c49402775ee50fb3eb7d19b1b4570`
- `statistics_chart_code_version` → `statfi-text-grammars-v2-render-v2`

The other branch's population subtitle and refusal logging lines are retained.
No existing article or guide date was advanced.

## Retest items left out and why

| Original not-fixed item | Remaining scope / reason |
|---|---|
| search:D6 | A fully functional no-JS query needs a server search projection; adding a dynamic search service is beyond this small static fix. Static recovery links remain. |
| tools:T15 | Sports intake addressed; foreign/science supply needs separate editorial source/selection work. No unrelated source admission was widened. |
| guides:M4 | The two named locality splits are repaired. Other unknown duplicates/localities need an independently checked inventory; no blind row merge or source-hour edit. |
| guides:M5 | Upcoming-first carol/session selection is a larger data/UI conversion, not a small safe repair. |
| guides:L7 | Original authored modification dates intentionally preserved; no fake freshness. |
| stories:M2 | Private storage binding/account prerequisite; see exact steps. No unusable form or invented contact address. |
| stories:M7 | www redirect needs the operator's Cloudflare hosting rule; no hosting mutation/deployment authorized. Existing platform instructions remain. |
| stories:M8 | Code/policy and dry run prepared. Actual sports publication still requires operator approval, merge and normal publishing. |
| stories:L1 | Minimal approved image information retained under the owner's no-boilerplate rule. |
| stories:L6 / quality:Q14 | All measured required standalone targets addressed; optional inline prose/category/licence links are not made into 44 px blocks. Do not claim all original 257 small links were changed. |
| quality:Q18 | Critical-CSS splitting across the established 267 KB cascade needs a full multi-page performance/style audit; unsafe as a small change. |

Other rows marked **not attempted**, rather than not fixed, retain their prior
limitations: social account activity, historical external links, Masku/Lahti cell
extraction, Excel/BOM behavior, Lieto recognition, native-device share behavior,
live hosting headers, exhaustive card empty-space thresholds, and non-text border
contrast. No unsupported verification claim is made for those areas.
