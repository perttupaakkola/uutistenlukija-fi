# Captured Statistics Finland chart cases

`releases.json` contains the captured source packets and article text for all 18
supported cases in the read-only 22 December 2026 audit of 127 published stories.
Existing images are removed. Original source URLs, capture hashes, release periods
and CC BY 4.0 rights evidence are retained. The source and article texts are used as
offline test evidence; this file is never a publication input or approval.

The `expected` arrays were separately transcribed from the source text (including
the explicitly marked youth-rate subtraction). They exercise every plotted number.
Source: Tilastokeskus, https://stat.fi/fi/tietoa-meista/tutustu-tilastokeskukseen/lainsaadanto/kayttoehdot
Licence: https://creativecommons.org/licenses/by/4.0/

`additional-releases.json` holds 22 newly supported published cases plus three
explicit refusals (ambiguous/inadequate GDP comparisons and conflicting October
wage-sector figures). Its expected values were independently transcribed from the
captured prose. These are preparation/test evidence only. The monthly 15–74 raw
unemployment grammar is tested against the actual November labour release with a
source-based test headline; it does not add a published story to coverage counts.

`legacy-raster-sha256.json` records the 18 supported rasters before extending the
grammars, using the existing VERSION and rendering environment. The extension
must match all of them byte for byte. Historical capture/source/rights evidence
in `releases.json` remains unchanged.


`cohort-20261222.json.gz` freezes the 127 initially deployed job rows (only ID,
source URL, packet and draft) for a reproducible read-only audit. It retains their
historical source/provenance exactly. A concurrent production image batch changed
three publication statuses during this worker's task; this snapshot prevents that
from changing the denominator. The audit still verifies each packet against its
original immutable source/rights capture. New charts use v2 while v1 rasters,
including the short-lived population-subtitle variant, remain validated.
