Run the complete offline gate from the repository root:

```sh
ops/test.py
```

In another checkout, use its `ops/test.py`. Its shebang selects the installed
Python environment, clears inherited PYTHONPATH and disables bytecode writes.
The equivalent explicit command is:

```sh
env -u PYTHONPATH /home/pertt/.hermes/hermes-agent/venv/bin/python -B ops/test.py
```

The command discovers every `tests/test*.py` file. Up to three persistent processes share
bounded, exact-input guide projection caches. Unittest setup/cleanup runs for each
file; test files need to restore their patches and use temporary state. No release
approval, source validation or page-shell result is cached. Each file gets a
separate temporary HOME, XDG directories and TMPDIR under `.test-results/tmp/`.
The test runtime also applies to Python CLI children and blocks production paths
(including the production SQLite URI) and socket access.

The runner leaves one of the four server cores for other work. It checks host and
cgroup memory availability, budgets 384 MiB of address space per worker, and keeps
512 MiB available as a reserve (1,664 MiB required for three workers). Allocator arenas and thread stacks are bounded so
weather/upload concurrency tests fit that budget. Low starting memory, excessive
worker requests, memory pressure during a run, a worker crash or a file exceeding
180 seconds produce RED and exit 1. Node is required for the offline client tests;
its heap is bounded and its JIT is disabled for these DOM checks.
`--workers 1` can lower concurrency; unsafe worker counts are refused.

Passing runs end with `GREEN n tests, s seconds` and exit 0. Failed runs print the
tracebacks, end with `RED` and the failing test/subtest names, and exit 1. Per-file
times, test counts, skipped tests, failures and peak worker RSS are saved in
`.test-results/timings.json`; the next normal run schedules slow files first.
`--profile PATH` selects a separate timing artifact. These artifacts are ignored
by git. Caches are empty at the start of each command.
Skipped and expected-failure cases also fail this gate. A changed git revision,
source file or test inventory during execution invalidates the run.

Reproduce the clock and ordering checks:

```sh
ops/test.py
ops/test.py --clock-offset-days 10
ops/test.py --shuffle 20261223
```

The clock option shifts Python wall-clock APIs and JavaScript Date in CLI children,
including a year boundary. Filesystem timestamp reads and explicit `utime` writes
use the same virtual clock, preserving fresh/stale artifact ages. Explicit fixture
dates and monotonic timeouts stay intact. Shuffling changes file submission order reproducibly without
omitting files. Use `--workers 1 --shuffle SEED` to reproduce a precise serial file
order. The regular unittest discovery command remains available for diagnosis.
`ops/check_regression.py` now accepts only complete green discovery logs; its
historical 29-case inventory remains available with `--list` for provenance.

The release lane adds `ops/test_runtime/sitecustomize.py` before the existing runtime.
It executes the original clock/filesystem/network guard unchanged and permits Python
connections only to registered, live loopback fixture servers or the private Chromium
process's recorded debugging port. Chromium permits fixture GET/HEAD only; browser POSTs
and external images remain blocked. Its native process alone lifts the address-space
limit (like the Node launcher); Python keeps its 384 MiB cap. Private browser groups
have cancellation markers and a parent-death signal. Chromium's native socket TMPDIR
is short to fit UNIX socket limits; HOME/profile and all test data stay disposable.
Shipping uses one test worker on this busy server.

The rehearsal denial class also subclasses `PermissionError`. When the outer offline
hook refuses first, the adapter preserves that denial as the installed rehearsal's
`Blocked` type. Both hooks still refuse; no permission is added. Real rehearsal workers
run with a scrubbed environment and retain their own blocked-operation accounting.
