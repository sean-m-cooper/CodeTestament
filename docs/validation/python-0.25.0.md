# Python 0.25.0 validation

We traced 53 of 718 unresolved field paths to 28 distinct source calls
in the eight pinned projects. The new links reach 12 initializer
assignments and appear in 17 production async bodies. Every blocking
observation and score matched the [0.24.0 baseline](python-0.24.0.md).

## Why the counts differ

Each path begins in an async body and can pass through synchronous
helpers. Several paths can end at the same source call. The field
columns count unresolved eager member paths through at least one
intermediate attribute, such as `self._buffer.popleft()`. The broader
path columns include all unresolved eager calls. The last two columns
count production async bodies with at least one unresolved eager path.

| Project | Field paths before | Field paths after | Sites identified | Eager unknowns before | Eager unknowns after | Bodies before | Bodies after |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Requests | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Starlette | 34 | 31 | 3 | 471 | 468 | 109 | 109 |
| HTTPie | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Django | 27 | 27 | 0 | 357 | 357 | 132 | 132 |
| FastAPI | 9 | 9 | 0 | 366 | 366 | 70 | 70 |
| HTTPX | 16 | 16 | 0 | 125 | 125 | 31 | 31 |
| AnyIO | 258 | 254 | 4 | 944 | 940 | 293 | 292 |
| aiohttp | 374 | 328 | 21 | 1415 | 1369 | 215 | 215 |
| Total | 718 | 665 | 28 | 3678 | 3625 | 850 | 849 |

Across the corpus, distinct unresolved eager source calls fell from
3,069 to 3,041. Of 1,163 eligible async bodies, 7 still contain
a scored blocking observation. Unknowns carry no deduction.

All 53 newly identified paths were collection calls. They comprised
29 deque operations, nine defaultdict operations, eight set operations
and seven list operations. The other supported pattern, a selected helper
method on a locally constructed class, was verified in test fixtures.
It contributed no new paths in this corpus.

aiohttp accounts for 46 paths across 21 source calls. For example,
`StreamReader` creates its buffer with `collections.deque()`. Several
read methods reach the same `popleft()` through shared helpers. All
13 aiohttp bodies with new links retain at least one other eager unknown.
In AnyIO, `_SignalReceiver.__anext__` lost its last eager unknown.
This distinction explains why 53 fewer paths changed the body count by one.

## What limits field resolution

For each original terminal call we inspected the enclosing class and
its direct initializer assignments. These groups are mutually exclusive.

| Initializer evidence | Paths |
| --- | ---: |
| No local `__init__` | 96 |
| Initializer present without a direct assignment to the field | 181 |
| Multiple visible writes in the class | 74 |
| Assignment from an unchanged initializer parameter | 199 |
| Assignment from another name, including rebound parameters | 8 |
| Other expressions, including constructors, literals and factories | 160 |
| **Total** | **718** |

The [field rule](../../analyzers/python/ASYNC_SCORING.md) uses a single
direct assignment on a plain class. A constructor parameter can represent
many implementations. An annotation or a method name alone cannot resolve
the runtime target. Following additional fields would require new evidence,
especially for inherited state and caller-supplied dependencies.

## Scorecards

A dash marks insufficient applicable evidence. The mean excludes skipped
dimensions and rounds half up to one decimal. C&D combines method
complexity and decomposition.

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

## Reproduction

Use the [original selections](../../shared/calibration/corpus/python-selection.json)
and [additional selections](../../shared/calibration/corpus/python-async-selection.json).
Install the local `codetestament@0.9.9` archive in an isolated directory.
Its SHA-256 was `feebdf35c8559b3e78a4c0fa2a864c9275ebbc552f0a21b75ec38d0dea5d56ca`. Use a fresh gate baseline
for `python-scoped-nine-v10`.

```sh
node --max-old-space-size=4096 analyzers/python/scorecard-corpus.mjs <install>/node_modules/codetestament/dist <clone-parent> <new-output-directory>
```

We used separate output directories and the optional final argument
`original` (audit `6b33ce7e-5029-4558-a581-97ca0c3da9f1`) or
`extended` (audit `63b1d7fe-50d0-447f-ad7a-dcd2c1105443`).
The runner verifies clean revisions and fresh analysis without executing
project code. We compared inventories, source hashes, selection settings,
owner IDs, blocking observations, scoring ladders and dimension results.
We checked the assignment and call spans against the verified source
and matched the set of removed unknown paths by full call-ID sequence
to the new field traces.

| Project | Implementation bodies | Run ID |
| --- | ---: | ---: |
| Requests | 246 | d25c2919-f170-47fc-abac-d1db96c1a762 |
| Starlette | 508 | a5b9e5fe-61d7-41fc-9f7c-782065b07738 |
| HTTPie | 464 | fe83efe8-de14-45d0-b01b-780b2d992c3c |
| Django | 9748 | 418a3866-f3a8-4496-80b0-e0a34f6d70a9 |
| FastAPI | 475 | e7e0c06a-8192-4e68-9fc1-9e93e911730d |
| HTTPX | 447 | 7b95fd45-b999-40ba-8211-caf4d86ddab2 |
| AnyIO | 1029 | ec0981d4-8c41-4c64-bc3c-0ca4f66403e0 |
| aiohttp | 1403 | 0ceb69db-e8c5-49b8-8405-378cab1d573d |

On Windows, 281 Python unit tests, 82 installed CLI evidence tests,
25 installed skill checks, 21 plugin checks, 10 conformance and
calibration checks, and four focused TypeScript tests passed. All
45 files in the installed Python bundle matched the checkout.
The installed reader validated 52 archived scorecards from 0.16.0
through 0.24.0 under their original policies. The broader TypeScript
suite and cross-platform CI were outside this run.
