# Python 0.23.0 validation

Eight projects were analyzed with the local `codetestament@0.9.7` archive.
Each run used the same revision, source selection and implementation count
as its [0.22.0 baseline](python-0.22.0.md). This is a paired policy study.
Use a fresh baseline for scorecard gates under `python-scoped-nine-v8`.

## Scorecards

Each dimension measures a limited static scope. A dash indicates insufficient
applicable evidence. The mean excludes skipped dimensions and rounds half up
to one decimal. C&D combines method complexity and decomposition.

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

## Relative imports

A direct relative import can now identify a unique, undecorated function
in selected code. Synchronous helpers extend the path up to the existing
depth limit. Async targets keep their own observations. The reader checks
the import spelling, level, target owner and path. Re-exports, shadowing
and unresolved constructor dispatch remain outside this rule.

Both path columns count eager unresolved paths. Both body columns count
distinct production async bodies with at least one such path. The final
two columns count relative function links across all execution contexts.

| Project | Affected / eligible | Paths before | Paths after | Bodies before | Bodies after | Sync links | Async links |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Requests | — | 0 | 0 | 0 | 0 | 0 | 0 |
| Starlette | 0/135 | 489 | 489 | 110 | 110 | 0 | 0 |
| HTTPie | — | 0 | 0 | 0 | 0 | 0 | 0 |
| Django | 6/266 | 381 | 381 | 136 | 136 | 0 | 0 |
| FastAPI | 0/80 | 385 | 385 | 70 | 70 | 0 | 0 |
| HTTPX | 0/47 | 128 | 128 | 32 | 32 | 0 | 0 |
| AnyIO | 1/379 | 1120 | 1131 | 350 | 347 | 47 | 55 |
| aiohttp | 0/256 | 1477 | 1509 | 218 | 218 | 37 | 0 |

Among the 282 direct call sites identified by the previous study as
relative-import candidates, 128 now link to functions. Eleven additional
links came from calls inside helpers. AnyIO accounted for 102 links,
including 25 calls to `checkpoint` and 23 to `get_async_backend`.
aiohttp accounted for 37, including eight calls each to `set_exception`
and `ceil_timeout`.

Across both projects, 139 previously unresolved eager paths gained targets.
Walking the synchronous implementations exposed 182 additional unknowns.
The total rose by 43 paths even as the number of bodies with eager unknowns
fell by three. Each eligible async body's blocking observations matched
the previous evidence. The async ladder and scores held steady. Across the eight projects,
913 of 1,163 eligible async bodies still have at least one eager unknown.
Seven bodies contain scored signals. These groups can overlap.

## README evidence

In aiohttp's `README.rst`, line 56 imports the package inside an indented
`.. code-block:: python` example. Recognizing this example raises
Documentation from 4 to 7. The parser keeps the first supporting line,
skips options and stops at dedent. It does not run the example.
AnyIO retains 4 because its general documentation link supplies
neither a recognized usage example nor specific contributor guidance.

## Architecture study

The [policy](../../analyzers/python/SCORING.md) counts distinct import
targets within project roots and one per outside top-level import name.
The raw import measurements stayed identical. We independently recomputed
the grouping, peak and hotspot count from those measurements. Both policies
apply the same threshold of more than ten and the same formula for hotspot
prevalence and peak severity.

| Project | Hotspots before | Hotspots after | Peak before | Peak after | Architecture before | Architecture after | Mean before | Mean after |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Requests | 3 | 2 | 15 | 12 | 7 | 8.3 | 8.1 | 8.4 |
| Starlette | 1 | 1 | 12 | 12 | 9.2 | 9.2 | 8.9 | 8.9 |
| HTTPie | 4 | 3 | 18 | 17 | 7.7 | 8.1 | 8.4 | 8.5 |
| Django | 57 | 56 | 38 | 38 | 5 | 5.1 | 8.3 | 8.3 |
| FastAPI | 6 | 4 | 31 | 18 | 4.5 | 7.4 | 8.6 | 8.9 |
| HTTPX | 2 | 1 | 13 | 13 | 8.3 | 8.8 | 9.0 | 9.1 |
| AnyIO | 3 | 3 | 22 | 18 | 6.7 | 7.5 | 8.1 | 8.2 |
| aiohttp | 12 | 12 | 17 | 17 | 5.7 | 5.7 | 7.6 | 8.0 |

- **FastAPI** has the largest change. In `routing.py`, 13 FastAPI targets
  and 18 outside import spellings originally contributed 31. The latter
  come from four roots (`annotated_doc`, `anyio`, `starlette` and
  `typing_extensions`), bringing the count to 17. The peak moves to
  `applications.py` with 18. Four modules still have findings.
- **HTTPX** keeps its peak of 13 in `_client.py`. Its score improves
  because only one of its two previous hotspots remains above ten.
- **Django** retains the peak of 38 in `django/contrib/admin/options.py`.
  Its dependencies are all under the project root. The analyzer gives
  orchestration modules the same treatment as other implementations.

This boundary is an inference from file paths, including conventional
`src/` layouts. An outside root may cover omitted project code or multiple
distributions. Different submodules in one library can carry very different
maintenance costs. Review the original import list and `architecture.importReview`
before making a refactoring decision.

## Reproduction

The [original selections](../../shared/calibration/corpus/python-selection.json)
and [additional selections](../../shared/calibration/corpus/python-async-selection.json)
pin each checkout. Use an isolated install of the local archive with SHA-256
`446416eb8f5f9bbeeefd3e69f8ce6ef63d00f2e00784384c3c16ea817a0bb552`.

```sh
node --max-old-space-size=4096 analyzers/python/scorecard-corpus.mjs <install>/node_modules/codetestament/dist <clone-parent> <new-output-directory>
```

The runner verifies clean checkouts and fresh evidence without executing
target code. We ran the two groups separately using the optional final
argument `original` (audit `6df80255-a7f9-48b6-8afc-b21eca73a111`) or
`extended` (audit `bb39e9ac-8eaf-478c-a30e-5546be6a09db`).

| Project | Implementation bodies | Run ID |
| --- | ---: | --- |
| Requests | 246 | 174db503-afa0-47d5-9701-e4aed6fd65ff |
| Starlette | 508 | 119174b5-452a-44ae-87c1-84f0b8f297b0 |
| HTTPie | 464 | b4abc4d0-3b7e-4319-9d99-4e58e2edb2b5 |
| Django | 9748 | 00fed7f5-22f2-46c0-a49b-d2402fb1d78d |
| FastAPI | 475 | d02fae75-0e0c-4154-b1e3-aa2c68a93753 |
| HTTPX | 447 | 907e6db5-0905-43d2-bd88-bb08574f2fea |
| AnyIO | 1029 | af3da1e2-dce3-4b0b-99a7-582ec73ff33d |
| aiohttp | 1403 | 35d13713-2292-446f-b520-28cab1de3cb8 |

On Windows, 276 Python unit tests, 78 installed CLI evidence tests, 25
skill checks, 21 plugin checks, 10 conformance and calibration checks
and four focused TypeScript tests passed. The installed bundle matched
all 44 Python files. The reader validated 36 prior scorecards under their
original policies. The broader TypeScript suite and cross-platform CI
were outside this run.
