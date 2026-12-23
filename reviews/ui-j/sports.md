# Sports intake policy

The exception belongs only to `epressi`. The exact observed issuer names are
Suomen Uimaliitto, Ski Sport Finland ry, Suomen Ampumaurheiluliitto, Suomen
Painiliitto, Suomen Nyrkkeilyliitto, Suomen Suunnistusliitto and Suomen
frisbeegolfliitto. Each occurs as the actual publisher of at least one captured
release in `tests/fixtures/epressi_sports/captures.json`; no “liitto” pattern grants
eligibility. A known issuer's newsletter, previews, marketing and partner releases
still fail the news gate. Clubs, leagues, organisers, foundations, lobby bodies
and companies get no exception. STT Info retains its verified-public-issuer gate.

The ePressi rotation is now two municipal feeds, one general feed and one sports
feed each hour, still exactly one feed plus at most one rotating release per tick.
The provider's two-fetch budget, 48-hour source ceiling, 12,000-character ceiling,
restriction/embargo checks, image exclusion and attribution are preserved.

A source-eligible sports packet receives the existing threshold of 5 only for a
completed national/international result, selection, record, competition award or
broad adopted decision. That is a normal candidate, not an approved story. Normal
writer, fact check, reviewer and quality rating still apply. The private scoring
notes do not invent a reader action. Stronger domestic/economic candidates rank
first, and a tied ordinary packet wins over sports. A cap at both selection and
controller admission permits at most one sports slot in a rolling 24 hours,
including unsuccessful jobs/retries. This stricter window also prevents a
midnight burst. The existing overall daily five-story limit is unchanged.

Both writer and reviewer require only the name, competition class and result
needed to explain a junior/minor result; they refuse extra personal information.
The deterministic source gate additionally declines health, address, birth-date,
school and family material. No athlete images enter this text-only route.

The Painiliitto notice is **not a parsing fault**: the exact `news-body` parses to
32,546 characters. The old diagnostic conflated too-short and too-long text as
“Missing substantive ePressi release text”. It now reports the actual length and
12,000-character limit. The limit is preserved. Its mixed club newsletter would
also fail the news-only rule even if it were shorter.

The read-only replay is in `epressi-dry-run.md` and `.json`. Regenerate offline:

```sh
env -u PYTHONPATH /home/pertt/.hermes/hermes-agent/venv/bin/python -B \
  ops/audit_epressi_sports.py \
  --captures tests/fixtures/epressi_sports/captures.json \
  --database /home/pertt/.local/share/uutistenlukija/jobs.sqlite \
  --now 2026-12-23T01:00:00+00:00 --output /tmp/epressi-dry-run
```

The database connection uses `mode=ro`. “Kept” never means publication approved:
most historical candidates are now stale, and stored admissions and normal
exclusions still apply. No model calls, admission, publisher, state/policy write,
quarantine clearing or deployment was performed. The corpus is limited to stored
or still-fetchable releases; removed releases cannot be recovered from this audit.

Validation: the ePressi rotation assertion was updated for the explicitly requested
sports feed slot (2 municipal : 1 general : 1 sports; still two fetches). The
StatFi admission tests now bind their **in-memory simulated new admission** to the
current candidate official-source policy digest. No captured source/rights data, on-disk
historical policy digest, archive exemption, validation assertion, white-background
or no-disclaimer test was weakened. This is necessary because the approved sports
exception intentionally changes the shared text-only policy digest.
