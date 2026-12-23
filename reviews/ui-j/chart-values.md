# Chart grammar extension: operator review

Frozen cohort: 127 deployed Statistics Finland stories (the same 22 December audit cohort). Before: **18/127 (14.2%)**. After exact source/rights verification and raster fit: **40/127 (31.5%)**, an increase of 22. These are preparation candidates, not activated archive images. No production image, publication or approval was changed.

## Frequent unsupported types before this change

Counts refer to mutually distinct story IDs in the frozen cohort; “after” counts only newly supported cases in that family. Other sparse types stay refused.

| Release type | Unsupported before | Supported by new grammars |
|---|---:|---:|
| Production / industrial turnover / orders | 6 | 0 |
| Wages / labour costs | 5 | 2 |
| Foreign trade / current account | 5 | 1 |
| Construction costs | 4 | 0 |
| Bankruptcies | 3 | 3 |
| Building permits | 3 | 3 |
| Trade turnover (incl. retail in source) | 3 | 3 |
| GDP | 3 | 1 |
| Population estimate | 3 | 2 |
| Agricultural producer prices | 3 | 0 |
| Construction turnover | 2 | 2 |
| Service turnover | 2 | 2 |
| House prices | 2 | 1 |
| Employment / unemployment 15–74 | 2 | 2 |

## Independent value table

Values below were separately transcribed into the `expected` arrays in `tests/fixtures/statfi_charts/additional-releases.json`, then compared against extraction output. Quotes are exact captured source spans. A minus sign derived from prose (“väheni/laskivat”) is a calculation and its plotted label carries “(laskettu)”; absolute-count subtraction is labelled the same way. All other plotted values occur literally in the quoted source, including grouped integers.

| Cohort ID / source | Measure / population / period | Independent values in plotted order | Derivation |
|---|---|---|---|
| 1 · [Vireille pantujen konkurssien määrä kasvoi elokuussa](https://stat.fi/fi/julkaisu/cmg6752qaz21m07w7mpgw3911) | Vireille pannut konkurssit; Suomi · konkurssihakemukset; elokuu 2025 ja elokuu 2026 | elokuu 2025 (laskettu) = 274 kpl; elokuu 2026 = 296 kpl | elokuu 2025 (laskettu): {"operation": "subtract", "current": "296", "change": "22"} |
| 7 · [Tilastokeskus: säästämisaste 4 %, bkt kasvoi 0,3 %](https://stat.fi/fi/julkaisu/cmfqkkrau00yk07w0iqb8eo43) | Bruttokansantuotteen kasvu; Suomi · kausitasoitettu volyymi · neljännesmuutos; tammi–kesäkuu 2026 | tammi–maaliskuu 2026 = 0.7 %; huhti–kesäkuu 2026 = 0.3 % | Quoted directly |
| 10 · [Rakentamisluvat kasvoivat 16 % heinäkuussa 2026](https://stat.fi/fi/julkaisu/cmfxl3r1c93r607utiggoy8os) | Rakentamislupien kuutiomäärä; Suomi · 12 kuukauden vuosisummat; heinäkuu 2026, vuosimuutos | Yhteensä = 16 %; Asuinrakennukset (laskettu) = -12 %; Muut rakennukset = 22 % | Asuinrakennukset (laskettu): {"operation": "negate", "current": "12"} |
| 12 · [Tilastokeskus: työllisiä 34 000 enemmän kuin vuosi sitten](https://stat.fi/fi/julkaisu/cmfp96le0a4mm07vyv0oyqv4n) | Työllisten määrä (15–74 v.); Suomi · 15–74-vuotias väestö; elokuu 2025 ja elokuu 2026 | elokuu 2025 (laskettu) = 2594000 henkilöä; elokuu 2026 = 2628000 henkilöä | elokuu 2025 (laskettu): {"operation": "subtract", "current": "2628000", "change": "34000"} |
| 26 · [Kaupan liikevaihto kasvoi elokuussa 7,9 prosenttia](https://stat.fi/fi/julkaisu/cmg54g7xppmju07w7x4436t20) | Kaupan vuosimuutos; Suomi · koko kauppa · työpäiväkorjattu; elokuu 2026 | Liikevaihto = 7.9 %; Myynnin määrä = 4.6 % | Quoted directly |
| 29 · [Palkkasumma kasvoi elokuussa 3,4 prosenttia vuodessa](https://stat.fi/fi/julkaisu/cmfy1n3u9hky607ut9exmbu9i) | Palkkasumman vuosimuutos; Suomi · työpäiväkorjattu palkkasumma; elokuu 2026 | Koko talous = 3.4 %; Yksityinen sektori = 3.7 %; Julkinen sektori = 2.2 % | Quoted directly |
| 39 · [Rakentamisen liikevaihto kasvoi elokuussa 13,4 prosenttia](https://stat.fi/fi/julkaisu/cmg0qjycpawd907upsaz3xyay) | Rakentamisen vuosimuutos; Suomi · rakennusyritykset · työpäiväkorjattu; elokuu 2026 | Liikevaihto = 13.4 %; Myynnin määrä = 12.8 % | Quoted directly |
| 49 · [Rakentamislupien kuutiomäärä kasvoi 19 prosenttia](https://stat.fi/fi/julkaisu/cmfxlb8z094ck07w33f2j03gr) | Rakentamislupien kuutiomäärä; Suomi · 12 kuukauden vuosisummat; elokuu 2026, vuosimuutos | Yhteensä = 19 %; Asuinrakennukset (laskettu) = -15 %; Muut rakennukset = 27 % | Asuinrakennukset (laskettu): {"operation": "negate", "current": "15"} |
| 50 · [Konkursseja haettiin syyskuussa 344, vuodentakaista enemmän](https://stat.fi/fi/julkaisu/cmg679hlkyip707w022qj7v4z) | Vireille pannut konkurssit; Suomi · konkurssihakemukset; syyskuu 2025 ja syyskuu 2026 | syyskuu 2025 (laskettu) = 289 kpl; syyskuu 2026 = 344 kpl | syyskuu 2025 (laskettu): {"operation": "subtract", "current": "344", "change": "55"} |
| 53 · [Työttömyysaste nousi 9,8 prosenttiin heinä–syyskuussa](https://stat.fi/fi/julkaisu/cmfpal7lkaquc07vyulzqf7js) | Työttömyysaste (15–74 v.); Suomi · 15–74-vuotiaiden työvoima · kausitasoittamaton; heinä–syyskuu 2025 ja 2026 | heinä–syyskuu 2025 = 9.2 %; heinä–syyskuu 2026 = 9.8 % | Quoted directly |
| 54 · [Suomen väkiluku kasvoi 9 205 hengellä tammi–syyskuussa](https://stat.fi/fi/julkaisu/cmf2d8lm81hry08uk32sqofrw) | Syntyneet ja kuolleet; Suomi · väestön ennakkotiedot; tammi–syyskuu 2026 | Syntyneet = 36323 henkilöä; Kuolleet = 43990 henkilöä | Quoted directly |
| 60 · [Vanhojen asuntojen hintojen lasku hidastui syyskuussa](https://stat.fi/fi/julkaisu/cmetmj9sykvou07ue7xmpevy4) | Vanhojen osakeasuntojen hinnat; Suomi · hintojen vuosimuutos (ennakko); syyskuu 2026 | Koko maa (laskettu) = -2.2 %; Kuusi suurinta kaupunkia (laskettu) = -1.8 %; Muu Suomi (laskettu) = -2.9 % | Koko maa (laskettu): {"operation": "negate", "current": "2,2"}; Kuusi suurinta kaupunkia (laskettu): {"operation": "negate", "current": "1,8"}; Muu Suomi (laskettu): {"operation": "negate", "current": "2,9"} |
| 64 · [Kaupan liikevaihto nousi syyskuussa 8,9 prosenttia](https://stat.fi/fi/julkaisu/cmg54n4j8p93v07w0imrqfacw) | Kaupan vuosimuutos; Suomi · koko kauppa · työpäiväkorjattu; syyskuu 2026 | Liikevaihto = 8.9 %; Myynnin määrä = 4.8 % | Quoted directly |
| 65 · [Palvelualojen liikevaihto nousi syyskuussa 6,9 prosenttia](https://stat.fi/fi/julkaisu/cmg0n4vx39qff07t7a1jmzzth) | Palvelualojen vuosimuutos; Suomi · palvelualat ilman kauppaa · työpäiväkorjattu; syyskuu 2026 | Liikevaihto = 6.9 %; Tuotannon määrä = 3.5 % | Quoted directly |
| 68 · [Palkkasumma kasvoi syyskuussa 2,0 prosentilla vuodessa](https://stat.fi/fi/julkaisu/cmfy1pi2qhlor07utal6n6evw) | Palkkasumman vuosimuutos; Suomi · työpäiväkorjattu palkkasumma; syyskuu 2026 | Koko talous = 2.0 %; Yksityinen sektori = 2.2 %; Julkinen sektori = 3.1 % | Quoted directly |
| 72 · [Rakentamisen liikevaihto kasvoi syyskuussa 13,2 prosentilla](https://stat.fi/fi/julkaisu/cmg0qmciwaxrs07uptm8o6hsb) | Rakentamisen vuosimuutos; Suomi · rakennusyritykset · työpäiväkorjattu; syyskuu 2026 | Liikevaihto = 13.2 %; Myynnin määrä = 12.6 % | Quoted directly |
| 77 · [Palveluiden vienti kasvoi 12 prosentilla heinä–syyskuussa](https://stat.fi/fi/julkaisu/cmfpbsfbxb99s08urcfk91bfw) | Palveluiden ulkomaankauppa; Suomi · palveluiden arvon vuosimuutos; heinä–syyskuu 2026 | Vienti = 12 %; Tuonti = 11 % | Quoted directly |
| 86 · [Rakentamislupien kuutiomäärä kasvoi 27 prosenttia](https://stat.fi/fi/julkaisu/cmfxljswp9bg907ut10cvrlsv) | Rakentamislupien kuutiomäärä; Suomi · 12 kuukauden vuosisummat; syyskuu 2026, vuosimuutos | Yhteensä = 27 %; Asuinrakennukset (laskettu) = -12 %; Muut rakennukset = 37 % | Asuinrakennukset (laskettu): {"operation": "negate", "current": "12"} |
| 87 · [Konkursseja 364 lokakuussa, 16 enemmän kuin vuotta aiemmin](https://stat.fi/fi/julkaisu/cmg67f13vz66207w770svo4jx) | Vireille pannut konkurssit; Suomi · konkurssihakemukset; lokakuu 2025 ja lokakuu 2026 | lokakuu 2025 (laskettu) = 348 kpl; lokakuu 2026 = 364 kpl | lokakuu 2025 (laskettu): {"operation": "subtract", "current": "364", "change": "16"} |
| 95 · [Suomen väkiluku kasvoi tammi-lokakuussa 11 129 hengellä](https://stat.fi/fi/julkaisu/cmf2jibut4kxo08ukfgs63g7p) | Syntyneet ja kuolleet; Suomi · väestön ennakkotiedot; tammi–lokakuu 2026 | Syntyneet = 40285 henkilöä; Kuolleet = 48935 henkilöä | Quoted directly |
| 102 · [Kaupan liikevaihto kasvoi 7,9 prosenttia lokakuussa](https://stat.fi/fi/julkaisu/cmg54u471pbta07w056sutd9i) | Kaupan vuosimuutos; Suomi · koko kauppa · työpäiväkorjattu; lokakuu 2026 | Liikevaihto = 7.9 %; Myynnin määrä = 3.4 % | Quoted directly |
| 104 · [Palvelualojen liikevaihto kasvoi lokakuussa 7,4 prosenttia](https://stat.fi/fi/julkaisu/cmg0n7r0j9r4207t7cqiqyqjr) | Palvelualojen vuosimuutos; Suomi · palvelualat ilman kauppaa · työpäiväkorjattu; lokakuu 2026 | Liikevaihto = 7.4 %; Tuotannon määrä = 3.5 % | Quoted directly |

## Deliberate refusals / compatibility

October wages (ID 109) states public-sector annual growth as 4.3% in its bullets and 4.0% in its prose: refused. GDP IDs 63 and 98 do not give two comparable quarterly levels/growth rates in supported prose: refused. Quarterly and monthly growth, nominal turnover and price-adjusted volume, raw age-specific rates and nearby trend rates are never substituted. The building-permit comparison is explicitly of 12-month rolling sums, not single-month permits. The population chart compares same-period births and deaths, not a population stock against a flow.

The new renderer prints measure, population and period. It draws signed changes around a shared zero; figures and the unit remain visible. Legacy version `statfi-text-grammars-v1-render-v1` remains supported. All 18 original rasters match their saved SHA-256 values byte for byte through that version. New charts use `statfi-text-grammars-v2-render-v2`, including the other worker’s population-visible nationwide subtitle. New grammar/raster code is separately bound by `statistics_chart_grammar_sha256` in the proposed steady-state policy. The other branch’s subtitle and refusal logging lines were not edited.

The full per-story acceptance/refusal list and exact source evidence are in `chart-coverage.md` and the scratch audit results. Independent pixel approval is still required by the existing prepare/activation contract. No fake pixel approval or backfill command was generated.


Reproduce the exact cohort (rather than a changing publication-status query):

```sh
env -u PYTHONPATH /home/pertt/.hermes/hermes-agent/venv/bin/python -B \
  ops/audit_statfi_charts.py --state /home/pertt/.local/share/uutistenlukija \
  --cohort tests/fixtures/statfi_charts/cohort-20261222.json.gz \
  --scratch /tmp/statfi-j-review --report /tmp/statfi-j-review.md
```

The original query returned 127 deployed stories. During this task, an existing
production image batch moved three of them to `backfill_prepared` / `preparing`,
so a new live-status query temporarily returned 124 (37 supported). The frozen
cohort prevents that unrelated state change from distorting before/after coverage.
The compressed snapshot SHA-256 is
`e30e4125369b3b400fda2f4ae1bcbb3bb667ef4acb70dcc9f765a8acf56a883e`.
Every frozen packet still passes the original source/rights intake verification.
No production state was restored or changed by this audit.

The old v1 tag was briefly used on main for the population-visible subtitle too.
Local pixel validation accepts exactly the original v1 raster or that known
intermediate deterministic variant, with all source, raster-hash and independent
pixel-review bindings intact. New admissions use v2; a new grammar cannot be
relabelled as v1. The source/provenance group remains immutable in either case.
