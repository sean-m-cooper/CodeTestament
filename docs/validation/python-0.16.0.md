# Python 0.16.0 development validation

The local npm 0.9.0 candidate uses [python-scoped-nine-v1](../../analyzers/python/SCORING.md).
The [pinned sample](../../shared/calibration/corpus/python-selection.json)
covers two libraries, a CLI and a large web framework. This exercise checks
evidence collection and scoring behavior. Four projects cannot establish
cross-language equivalence or predict defect rates.

## Replay

Install the local archive into a clean directory, then run the following from
the repository root with Node 20+, Python 3.12 and clean checkouts at the
pinned revisions. Use a new directory for each run.

```sh
node --max-old-space-size=4096 analyzers/python/scorecard-corpus.mjs <install>/node_modules/codetestament/dist <clone-parent> <new-output-directory>
```

The runner checks each revision and worktree before and after analysis, records
a separate run ID for each checkout and validates the evidence offline. It adds
`tests/**` to each production selection for static discovery. It installs no
target dependencies and runs no target code. Django's `django/test/**` stays
in production. The runner explicitly excludes only
`tests/test_runner_apps/tagged/tests_syntax_error.py` in Django, a fixture that
`tests/test_runner/test_discover_runner.py` expects to raise `SyntaxError`.
An earlier run including the fixture left Testing unavailable. The analyzer
does not silently ignore malformed test files.

## Observed results

Each mean uses only the scored dimensions and rounds half up to one decimal.
A dash means unavailable. All scores describe partial static assessments.

| Dimension | Requests | Starlette | HTTPie | Django |
| --- | ---: | ---: | ---: | ---: |
| Architecture | 7.0 | 9.2 | 7.7 | 5.0 |
| Complexity & Decomposition | 8.2 | 8.3 | 8.2 | 7.6 |
| Testing | 9.9 | 10 | 9.7 | 9.9 |
| Security | 10 | 10 | 6 | 10 |
| Error Handling | 10 | 10 | 10 | 9 |
| Dependency Management | 10 | 10 | — | 10 |
| Async/Blocking Usage | — | 10 | — | 10 |
| Maintainability | 6.9 | 7.1 | 7.1 | 7.1 |
| Documentation | 7 | 10 | 10 | 10 |
| **Mean** | **8.6** | **9.4** | **8.4** | **8.7** |
| **Scored** | **8/9** | **9/9** | **7/9** | **9/9** |

Requests and HTTPie had no eligible async bodies. HTTPie also lacked a
supported static `project.dependencies` list. The dependency scores cover
direct reference integrity only. No advisory service was queried.

- HTTPie's `httpie/internal/update_warnings.py:44` passes `verify=False` to
  `requests.get`. This explains its Security score. The catalogue is narrow
  and a clean result cannot establish application security.
- Django had 57 import hotspots across 708 eligible modules.
  `django/contrib/admin/options.py` had 38 distinct targets. The initial
  review led to excluding standard-library spellings from this measurement.
- Django had 1,267 handlers. The scorer set aside 75 unresolved cases and
  flagged 16 of the 1,192 eligible handlers. It honored 41 documented empty
  handlers and recognized 60 additional dispositions. For example,
  `django/contrib/sessions/backends/file.py:202` ignores an `OSError` during
  deletion. The finding invites a review of intent. It cannot tell whether
  best-effort cleanup is a business requirement.
- Static discovery found 16,306 Django cases, including 23 placeholders and
  five unconditional skips. These counts say nothing about test outcomes.

## Evidence identity

The common audit ID was `2a4b5bca-670d-4d0c-9d2a-5c8461355284`.

| Checkout | Revision | Bodies | Run ID |
| --- | --- | ---: | --- |
| Requests | `611c6162cbc4ac2020a2f91c7cfa4f3abf9bbb60` | 246 | `e4e72efb-e78c-4844-b510-2fde94f39b92` |
| Starlette | `96d5023c55b29224edb8d684868c49f681d079a9` | 508 | `932d9c7d-487a-459c-b2fc-738752fafcba` |
| HTTPie | `5b604c37c6c67e18e7c3e9aee6c88a8c22b98345` | 464 | `1ffcebb4-c725-4fe3-9855-67d1e4208c1d` |
| Django | `dab0a5c47f159eb58472110dcbc10bd4a9b01adb` | 9,748 | `a10d33dd-d52f-4fe4-9e68-6af3b1732944` |

The installed candidate collected all four runs. A subsequent guard skips
project collection when handler analysis has already failed. This was the
only change among the 196 packaged distribution files. The final archive
validated and replayed all four complete artifacts on Windows.
Its SHA-256 was `9cd23571fd6310f045e0de430ba8afb8b2b2525d829cc7f8896473cdb39feed0`.

## Regression checks

- 248 Python unit tests and 64 evidence tests against a clean offline install passed.
- 24 installed Python and Rust skill checks, 21 isolated plugin checks and 10
  shared conformance and calibration checks passed.
- All 295 TypeScript suite cases passed across runs. On this Windows host the
  single-worker suite reported worker communication timeouts despite passing
  assertions. A temporary local hook yielded between cases and 17 files passed.
  The remaining whole-package analysis exceeded its 15-second test limit.
  After increasing that integration timeout to 60 seconds, all 50 cases in its
  file passed separately. A single clean run of all 18 files remains unverified.
