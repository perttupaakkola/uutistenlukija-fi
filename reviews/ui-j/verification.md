# Final verification

Implementation commit tested: `0e42758248b737c17964a14cf22f756ad79d22fd` (rebased onto local main).

Final complete discovery:

```text
Ran 1642 tests in 503.529s
FAILED (failures=15, errors=14)
```

Exact-case/symptom checker:

```text
1642 tests, exact baseline matched (15 failures, 14 errors)
```

Command: `env -u PYTHONPATH /home/pertt/.hermes/hermes-agent/venv/bin/python -B -m unittest discover -s tests -q`.
The known baseline is deliberately retained. The final log is
`/home/pertt/.hermes/audits/uutistenlukija/20261222-ui/fix-j-full-suite.log`.

Two full runs were needed, contrary to the intended once-only budget. The first
ran 1,642 tests in 513.115 s and ended at 17 failures / 14 errors. Its two extra
failures were expectations explicitly changed by this task: the old exact-byte
source-policy pin and the old 273-location minimum before the two municipality
merges. The pin was updated to the authorized configuration while retaining the
exact-hash assertion. The minimum became 271 with additional checks that the
same shops and source URLs remain under Oulu and Kuopio. Both files passed their
targeted tests before the final full rerun. No implementation code changed after
the browser verification. The original run is preserved as
`fix-j-full-suite-initial.log`; no result was hidden, spliced or inferred.

The existing ePressi rotation assertion and simulated new-admission policy digest
were also updated for the requested source-policy behavior, as documented in
`sports.md`. White-background/no-disclaimer tests and production provenance,
quality, rights, embargo, freshness and pixel-review gates remain intact.

UI evidence: 144 before/after route/width/theme cases, zero horizontal overflow;
selected phone targets at least 44 px, citations exactly 44×44 px. Separate final
asset checks cover pointer/Enter activation and eight successful print cases.
The original paired render retained 1,406 article prose/date blocks and the edited
guides' dates. Three publication statuses subsequently changed in the independent
production image batch; the frozen chart cohort prevents denominator drift.

Chart evidence: 40/127 vs 18/127 source-verified candidates, all 18 original v1
raster hashes preserved, complete compatibility test for the intermediate v1
population subtitle, and independent values in `chart-values.md`.

All scratch servers/browsers were closed and rendered scratch trees removed.
No deployment, publisher, refresh, outgoing message or production-state/policy
write was performed. Activation still requires the operator's normal approval.
