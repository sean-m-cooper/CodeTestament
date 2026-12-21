# Python 0.24.0 validation

The analyzer identified 345 more eager paths in eight pinned projects.
The number of production async bodies with at least one unresolved
eager path fell from 913 to 850 out of 1,163. Every scored blocking
observation matched the [0.23.0 baseline](python-0.23.0.md), including
its source, owner and call path. All nine dimensions retained their
prior scores and applicability in every project.

## Scorecards

Each score covers a limited static scope. A dash marks insufficient
applicable evidence. The mean excludes skipped dimensions and rounds
half up to one decimal. C&D combines method complexity and decomposition.

| Project | Architecture | C&D | Testing | Security | Error handling | Dependencies | Async | Maintainability | Docs | Mean (scored) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Requests | 8.3 | 8.2 | 9.7 | — | 10 | — | — | 6.9 | 7 | 8.4 (6/9) |
| Starlette | 9.2 | 8.3 | 9.9 | — | 10 | 10 | 10 | 7.1 | 7 | 8.9 (8/9) |
| HTTPie | 8.1 | 8.2 | 9.9 | 6 | 10 | — | — | 7.1 | 10 | 8.5 (7/9) |
| Django | 5.1 | 7.6 | 9.8 | 10 | 9 | — | 8 | 7.1 | 10 | 8.3 (8/9) |
| FastAPI | 7.4 | 7.4 | 10 | — | 10 | 10 | 10 | 6.7 | 10 | 8.9 (8/9) |
| HTTPX | 8.8 | 7.7 | 10 | 10 | 9 | — | 10 | 7.2 | 10 | 9.1 (8/9) |
| AnyIO | 7.5 | 8.5 | 9.2 | 10 | 9 | — | 10 | 7.5 | 4 | 8.2 (8/9) |
| aiohttp | 5.7 | 7.5 | 9.8 | — | 9 | — | 10 | 7.1 | 7 | 8.0 (7/9) |

## What changed

A path starts at a production async body and may pass through synchronous
helpers. A site counts the last source call once even when several paths
reach it. The body columns count async bodies with at least one unknown
eager path. Affected bodies contain a scored blocking observation. These
sets can overlap.

| Project | Affected / eligible | Paths before | Paths after | Sites before | Sites after | Bodies before | Bodies after |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Requests | — | 0 | 0 | 0 | 0 | 0 | 0 |
| Starlette | 0/135 | 489 | 471 | 476 | 459 | 110 | 109 |
| HTTPie | — | 0 | 0 | 0 | 0 | 0 | 0 |
| Django | 6/266 | 381 | 357 | 349 | 332 | 136 | 132 |
| FastAPI | 0/80 | 385 | 366 | 332 | 317 | 70 | 70 |
| HTTPX | 0/47 | 128 | 125 | 128 | 125 | 32 | 31 |
| AnyIO | 1/379 | 1131 | 944 | 940 | 777 | 347 | 293 |
| aiohttp | 0/256 | 1509 | 1415 | 1126 | 1059 | 218 | 215 |
| Total | 7/1163 | 4023 | 3678 | 3351 | 3069 | 913 | 850 |

The previous study proposed six narrow patterns. Matching complete
call-ID paths against the new evidence confirmed all 345 candidates.

| Pattern | Previously unresolved eager paths |
| --- | ---: |
| Method on a literal or directly constructed built-in | 101 |
| AnyIO relative worker dispatch | 85 |
| Method on a uniquely assigned local value | 74 |
| Class-qualified async method | 38 |
| Additional unshadowed built-in | 36 |
| Later module-level async function | 11 |

AnyIO accounts for 54 of the 63 bodies that no longer have an unresolved
eager path. Its 85 worker calls still leave 78 unresolved callbacks.
Six callbacks match blocking operations in worker context. One links
to a local helper. Argument expressions retain their original execution
context. The two scored AnyIO observations remain in one async body.

The [async policy](../../analyzers/python/ASYNC_SCORING.md) identifies
call targets separately from execution context. A built-in can still
invoke user code. A known thread dispatcher cannot establish how its
callback behaves. These counts measure the reach of static analysis.

## Remaining uncertainty

The 3,678 eager unknowns include 2,235 unresolved local targets, 586
ambiguous bindings, 447 calls through parameters, 328 dynamic expressions
and 82 paths stopped by analysis limits. Across all execution contexts
the unresolved total fell from 4,258 to 3,989. Thread callback unknowns
rose from 124 to 202 as dispatch became visible. Wrapper references held
at 99 and deferred generator paths fell from 12 to 10.

Of 982 unresolved `self` or `cls` member paths, 718 call through another
attribute, such as `self._buffer.popleft()` or `self._loop.create_future()`.
We counted attribute depth at each terminal source span after verifying
file hashes. A useful follow-up is to trace a single unambiguous field
assignment to a known constructor. Reassigned fields, injected objects
and runtime-specific event loop implementations need separate treatment.
The 718 paths describe a population to investigate, not a forecast.

## Reproduction

The [original selections](../../shared/calibration/corpus/python-selection.json)
and [additional selections](../../shared/calibration/corpus/python-async-selection.json)
pin the checkouts. We compared Git revisions, the file inventories and
source hashes, selection options, implementation counts, eligible owner IDs,
blocking ladders, scored observations and dimension results. The runner
checks clean worktrees and fresh evidence without running project code.
Start a fresh gate baseline under `python-scoped-nine-v9`.

Install the local `codetestament@0.9.8` archive in an isolated directory.
Its SHA-256 was `db2f56c6cf37066949eca84ac3c2bcac4aec0fdd34d85dc104781c4b3b81364d`.

```sh
node --max-old-space-size=4096 analyzers/python/scorecard-corpus.mjs <install>/node_modules/codetestament/dist <clone-parent> <new-output-directory>
```

We ran the two groups with separate output directories and the optional
final argument `original` (audit `86a33c5c-34e0-4746-8302-6d9ae9a93aa0`)
or `extended` (audit `2871064b-5fe3-46ba-b272-541b42e5bb84`).

| Project | Implementation bodies | Run ID |
| --- | ---: | ---: |
| Requests | 246 | 6acc4c0e-c099-4dd5-b37c-063ec4b5cc79 |
| Starlette | 508 | 3ee2ea52-fb45-49f9-8b4f-cc37df2a67ae |
| HTTPie | 464 | 43906432-8ff1-4ba9-bb48-75f8031f7339 |
| Django | 9748 | e174cb7c-0783-4ce0-b6f0-636e505c3180 |
| FastAPI | 475 | d1c3cde7-5196-48c4-9176-71b5a03a41a5 |
| HTTPX | 447 | 438395fd-3d4f-4498-a166-32850792637e |
| AnyIO | 1029 | 4f2570f9-468d-4257-99d5-3c0c89fdd8cc |
| aiohttp | 1403 | cb338da5-46d1-4ffa-9142-47ddc88577cf |

On Windows, 278 Python unit tests, 81 installed CLI evidence tests,
25 installed skill checks, 21 plugin checks and 10 conformance and
calibration checks passed. Two focused TypeScript tests timed out
with a five-second limit during concurrent testing. All four passed
serially with a 30-second limit. All 44 files in the installed Python
bundle matched the checkout. The installed reader validated 44 archived
scorecards from 0.16.0 through 0.23.0 under their original policies.
The broader TypeScript suite and cross-platform CI were outside this run.
