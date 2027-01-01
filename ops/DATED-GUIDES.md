# Dated guide copy

Inventory reviewed 23 December 2026. A calendar edition (including hours attached
to an explicit day/year) stays usable as historical reference. A relative promise
needs an exclusive expiry and a successor. `guide_dates.DatedFact` stores those
three values; `apply_dates(guide, now)` projects the same source dictionary before
HTML, FAQ/JSON-LD, metadata, Markdown and llms-full.txt consume it. Editorial input
is evidence-validated before changing tense. Expiry never modifies `updated`.
No clock is read inside this mechanism. Do not copy dates into another year.

For new copy, add `dated_facts=(DatedFact(value, Helsinki_instant, afterwards),)`
to the guide (or its existing `FACTS` entry). A successor may be empty, past tense,
or a known next occurrence. Dates are exclusive: at expiry the old copy is gone.
Keep the declaration close to the exact copy, and test the transition. A list
of published dates is sufficient for a next-occurrence projection; retain its
existing selector rather than introducing a second calendar algorithm.

## Guide inventory

| Guide slug(s) | Time-sensitive content and treatment |
| --- | --- |
| kellojen-siirto-2026 | Existing Helsinki edition rollover on 26 October. Statutory 2026–2030 dates are a named calendar, not a current next-date claim. |
| talvirenkaat-2026 | Recurring legal November–March condition; explicit 2026–27 examples are dated reference. No current weather/opening promise. |
| palovaroittimen-tarkistus, sahkokatko | Conditional instructions and durations; no absolute dated promise. |
| liputuspaivat-2026 | Named 2026 dates, recurring flag hours. Existing last-date notice/lead past tense. |
| influenssarokotus-2026, koronarokotus-2026 | Named regional 2026 campaign dates and appointment hours. Existing edition notice/archival lead; year-relative copy expires at New Year. Never infer that all vaccinations stopped. |
| pyhainpaiva-halloween-2026, halloween-tapahtumat-2026 | Existing event-end/lead rollover; year-relative municipal copy expires at New Year. Attributed local dates remain historical. |
| isanpaiva-2026, isanpaiva-tervehdykset-2026 | Existing 9 November archival lead. Next-year Father's Day is computed calendar reference. Quoted greeting examples saying today are reusable messages, not today's date. |
| pikkujoulut-2026 | Existing last-weekend notice/lead. Explicit 2026 weekend list is historical calendar. |
| koulujen-loma-ajat-2026-2027 | `hiihtoloma.py` + `data/hiihtoloma_2027.json`: municipal schedules, population counts and CSV; fixed reference rows. Two editions: until `START_ENDS` (11.1.2027) the first school day in January leads, after it the winter break. `services.SCHOOL_START` changes the front-page entrance on the same day. Wanhojen tanssit and penkkarit by town (`wanhat.py` + `data/wanhat_2027.json`) leave the guide after `wanhat.LAST_DAY` (25.2.2027). Spring enrolment of the adult education centres (`kansalaisopistot.py` + `data/kansalaisopistot_2027.json`) turns from "alkaa" to "on auki" minute by minute and leaves after `kansalaisopistot.LAST_DAY` (31.1.2027). |
| veronpalautus-2026 | Existing December payment lead rollover. Added separate September/October taxation-ending tense transitions used in both payment and residual-tax lists. |
| eduskuntavaalit-2027 | Explicit statutory election calendar. Advance voting (foreign/domestic) and election-day opening promise expire separately. The lead also becomes past tense after voting closes; no inferred next candidate list. |
| pyhapaivat-2027 | Explicit annual calendar/counts; week 52 ending claim expires after 2 January 2028. |
| adventti-2026, black-friday-2026 | Existing seasonal notices/lead tense; Cyber Monday now has its own 1 December expiry rather than expiring with Black Friday. Named next-year dates are calendar reference, not a rolling next claim. |
| elakkeet-2027 | Published 2027 figures and their effective date, annual historical comparison. The announced increase changes to past tense on 1 January; no projection of unpublished 2028 rates. Health-centre fees by county (`terveysmaksut.py` + `data/terveysmaksut_2027.json`): the March rise becomes past tense on 1 March. |
| kaamos-2026 | Explicit calculated 2026–27 sun dates/durations, not a live forecast; lead changes to past tense after the last listed polar night. |
| taysikuu-2026-2027 | Existing USNO next-instant selector from `data/moon_phases_2026_2027.json`; exact-instant boundary is exclusive. No next date after dataset ends. Each published full moon declares its expiry for the sweep. |
| kelan-maksupaivat-2026-2027 | Explicit December/January and annual schedule. `calendar_feed.py` owns published date rows, CSV/Dataset/ICS use those rows. No invented next-year payment schedule. Baby bonus by town (`vauvaraha.py` + `data/vauvaraha_2027.json`): the January application list becomes past tense on 1 February. |
| paasiainen-2027 | Existing seasonal notice; statutory calendar 2026–2031 stays dated reference. |
| joulu-2026 | Named Christmas/turn-of-year hours from `christmas_*.py`, holiday schedules and `boxing_day.py`. Existing section ordering cutoffs, notice; added school holiday end tense. Town hours stay attached to 24–26 December 2026. |
| itsenaisyyspaiva-2026 | Existing lead archival rollover. “Next working day” expires at start of 7 December; the same fact reaches the FAQ. Year-relative prose expires at New Year. |
| joulumarkkinat-2026, lucian-paiva-2026 | Existing session/day/time filtering for current/historical tables and local programmes. Individual ended-market lead claims now change to past tense. Lucia Helsinki lead ends at 19:00. Explicit individual opening hours stay historical reference. Year-relative copy expires at New Year. The markets of 2027 (`markkinat.py` + `data/markkinat_2027.json`) lead the Christmas market guide from 1.1.2027; each market leaves the list after its last day, the section after `markkinat.LAST_DAY` (13.12.2027). |
| laskettelukausi-2026-2027 | Opening-season/current-season lead expires after its December–January window. No official season closing day is assumed. Published opening dates stay historical. |
| joulupaketit-2026 | Existing staged December lead. The remaining Christmas-delivery enquiry expires on Christmas Day. Published deadlines stay in historical lists; no 2027 schedule is invented. |
| kauneimmat-joululaulut-2026 | 13 December busiest-day claim and 6 January season/count claim now expire separately; dated programmes/counts remain reference. |
| valityspalkkiot-2026 | Published 18 November 2026 sample/historical fees; no current/next opening promise. |
| uudenvuoden-ilotulitukset-2026 | `new_year.py` + `data/uusivuosi_2026.json`: reviewed programme revisions/actual session ends/cancellations. Existing current-table projection, service expiry and RSS preserve event dates; lead/metadata expire at the latest actual programme end. Year-relative 2026 prose now expires. |
| kunnallisvero-2027, verokortti-2027 | `kunnallisvero.py`, `verokortti.py`, `data/kuntavero_2027.json`: fixed published annual figures/downloads. Tax-card delivery and commencement copy now changes to past tense. No new figures. |

## Other tool and export surfaces

- `holiday_reference.py`: existing exclusive Helsinki expiry, archive title and
  discovery copy move together. No change.
- `site.clock_guide_html`: existing bounded October display window; no change.
  The `/oppaat/` directory uses service validity; the dated autumn trip text is
  already inside the holiday-reference expiry window.
- `services.py` / `editions.py`: published event ranges and live promotion windows
  already derive from clock and data. No change to article context or templates.
- `tanaan.py`: today heading, calendar, news window and highlights use supplied
  clock. `oma_kunta.py`, `current_alerts.py`, `junavahti.py`, `road_status.py` use
  current observations and explicit expiries; weather/warnings/trains are not
  fixed guide promises. No frozen snapshot is treated as tomorrow's new render.
- `calendar_feed.py`: fixed dated VEVENTs stay in downloads (including past ones).
  Only DTSTAMP varies with rendering; no future date extrapolation. Kela CSV,
  municipal tax CSV and school CSV are edition snapshots.
- `llms_exports.py`: Markdown/llms-full use projected guide copy; upcoming entries
  are filtered to their supplied-clock window. JSON-LD events keep true historical
  dates/status; FAQ/WebPage/Dataset descriptions use the projected dictionary.
- Remaining `data/*.json` files are earnings/index/inspection/archive measurement
  records, not guide promises. No changes to their figures or dates.

## Gate

`tests/test_dated_guides.py` renders every utility guide and the separate holiday reference at the real clock, +1/+7/+30/+90/
+365 days, and one minute before, exactly at, and one minute after each declared
expiry in the next 60 days. It also checks fixed Helsinki/year boundaries.
`ops/guide_date_check.py` reads actual blocks, meta description and JSON-LD,
reuses reader-check date rules and rejects undeclared dated relative/deadline
assertions even when their date is still future. Calendar data, publication
citations, conditional rules and quoted greetings are not current promises.
Three new-guide mutations cover lead, metadata and a future FAQ deadline.
This is a language-pattern gate, not a proof of arbitrary natural-language facts;
reviewers still need to declare differently worded dated promises.
