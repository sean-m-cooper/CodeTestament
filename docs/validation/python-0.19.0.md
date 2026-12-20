# Python 0.19.0 validation

The [0.18.0 review](python-0.18.0.md) identified gaps in async helper
tracing, README scoring and lockfile coverage. These results use the
[0.19.0 rules](../../analyzers/python/SCORING.md) in a locally installed
`codetestament@0.9.3` archive. The published skill defaults are unchanged.

## Paired scorecards

Each project used the same pinned revision, filters and implementation
count in both runs. A dash means unavailable. The mean includes scored
dimensions only, with half-up rounding to one decimal. Start a separate
baseline under `python-scoped-nine-v4`.

| Dimension | Requests | Starlette | HTTPie | Django |
| --- | ---: | ---: | ---: | ---: |
| Architecture | 7.0 | 9.2 | 7.7 | 5.0 |
| Complexity & Decomposition | 8.2 | 8.3 | 8.2 | 7.6 |
| Testing | 9.7 | 9.9 | 9.9 | 9.8 |
| Security | — | — | 6 | 10 |
| Error Handling | 10 | 10 | 10 | 9 |
| Dependency Management | — | 10 | — | — |
| Async/Blocking Usage | — | 10 | — | 10 |
| Maintainability | 6.9 | 7.1 | 7.1 | 7.1 |
| Documentation | 7 | 7 | 10 | 10 |
| Previous mean | 8.1 | 9.3 | 8.4 | 8.6 |
| **Current mean** | **8.1** | **8.9** | **8.4** | **8.6** |
| **Scored** | **6/9** | **8/9** | **7/9** | **8/9** |

## Async/Blocking Usage

With a single async body, calling a plain same-class helper containing
`time.sleep(1)` now scores 0, down from 10. Calling an equivalent module
function scores 0 as before. A direct `await asyncio.to_thread(time.sleep, 1)`
scores 10. An unknown `client.load()` also scores 10 under the catalogue
policy, with one explicitly unresolved body. That difference in evidence
matters even when the numbers coincide.

| Project | Production async bodies | Affected | Same-class helper links | Bodies with unresolved paths, previous → current |
| --- | ---: | ---: | ---: | ---: |
| Starlette | 135 | 0 | 20 | 129 → 129 |
| Django | 266 | 0 | 48 | 257 → 252 |

The 68 links came from 39 distinct async bodies, 15 in Starlette and 24 in
Django. Links count traversals, including repeated paths. Following a helper can
expose several more unresolved calls. For example, Starlette's unresolved
path count rose from 613 to 658 while the number of bodies containing an
unresolved path stayed constant. Across both projects, 381 of 401 async
bodies still had at least one unresolved path, down from 386. The counts
cannot establish how many calls block. Requests and HTTPie had no eligible
production async bodies.

In Django's `django/contrib/sessions/backends/file.py`, the analyzer now
links `SessionStore.adelete` at line 206 to `self.delete`. That implementation
calls `os.unlink` at line 201. The seven-API catalogue still excludes this
operation. A follow-up study should compare synchronous filesystem calls in
eager paths with deliberate thread offloads before adding deductions.

## Documentation

Starlette's README gives installation instructions at line 51. Its build
badge, test client and coverage claim no longer earn three additional
points for test guidance. Requests shows an interactive import at line 12
and also scores 7. HTTPie links installation and contribution guides at
lines 55 and 113. Django points to installation and contribution resources
in reStructuredText. Both score 10.

The controlled “test client” README dropped from 10 to 4. Adding a package
installation command earns 7. Including a contribution guide earns 10.
The report retains evidence kinds and line numbers. It does not check the
destination or run the instructions.

## Dependency Management

Starlette's `uv.lock` still supports one of two runtime declarations.
The second is conditional. The other projects do not supply a supported
lockfile or independently checkable reference. Across the four projects,
one of 20 runtime declarations was assessed. No advisory snapshot was used.

Two extra installed CLI checks exercise the new formats independently of
the four project scores.

- The [Poetry 2.2.1 manifest](https://github.com/python-poetry/poetry/blob/2.2.1/pyproject.toml)
  and [its lockfile](https://github.com/python-poetry/poetry/blob/2.2.1/poetry.lock)
  were paired with a minimal production function. The lock contained 78
  records. Twenty of 23 runtime requirements matched, three were conditional
  and no versions were checked against advisories. Dependency Management
  scored 10 for those 20 checks. This was a manifest check only.
- pip 25.3 generated a [PyPA lockfile](https://packaging.python.org/en/latest/specifications/pylock-toml/)
  offline from the packaged `packaging` 25.0 wheel. The constraint `>=25`
  scored 10. The same lock with `<25` scored 4. The local wheel URL stayed
  out of the evidence and the source received no PyPI advisory attribution.

## Replay

Use clean clones at the [pinned revisions](../../shared/calibration/corpus/python-selection.json).
Install the local archive in an isolated directory and run the following
from the repository root.

```sh
node --max-old-space-size=4096 analyzers/python/scorecard-corpus.mjs <install>/node_modules/codetestament/dist <clone-parent> <new-output-directory>
```

The runner checks clean checkouts, excludes Django's intentional syntax-error
fixture and validates each run and audit ID. The assessment does not execute
the target applications or their tests.

Archive SHA-256 `b00ef57cdb26dbd93bc1a7d8c61e5dfa76dbbec6ea13deeb7b10611d4612f57c`.
Audit `8f85e3fe-643d-479d-8619-c69f3cf3096f`.

| Project | Bodies | Run ID |
| --- | ---: | --- |
| Requests | 246 | `a770f81a-9a7d-41ea-a0be-6b00d3f2176c` |
| Starlette | 508 | `53ba9eec-0ef8-4492-b750-1ae3aa36e9ba` |
| HTTPie | 464 | `69269dc4-cc61-4620-a2e8-109b8a966eae` |
| Django | 9,748 | `40ba5af9-d875-4b60-b595-fa6a8e492f03` |

On Windows, 261 Python unit tests, 71 installed evidence checks, 25 skill
integration checks, 21 plugin checks and 10 shared calibration and
conformance checks passed. All 295 TypeScript tests passed on a standalone
rerun with two workers and a 45-second test timeout. An earlier run had a
worker reporting timeout. All 43 installed Python bundle files matched source.
The validator also replayed all 12 archived scorecards for 0.16.0, 0.17.0
and 0.18.0. This local Windows run did not cover other platforms.
