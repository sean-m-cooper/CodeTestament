# Python 0.26.0 validation

One score changed across eight pinned projects. FastAPI's Async/Blocking
Usage fell from 10 to 9 and its mean moved from 8.9 to 8.8. The new
finding is on an error path. Django gained four paths to one call in
already affected functions. AnyIO gained two excluded worker callbacks.

## Source review

The [previous review](python-async-blocking.md) covered the calls that
0.25.0 recognized. We then checked for missing filesystem operations in
imports reached from async bodies and their synchronous helpers. This
targeted check cannot establish how many blocking operations remain
undetected.

| Project | Source in the pinned revision | Execution and scoring |
| --- | --- | --- |
| FastAPI | `fastapi/routing.py` lines 2172, 2089 and 2034 | The normal lookup runs in a worker. If the fallback file is missing or isn't a regular file, constructing the error message calls `os.path.realpath` synchronously through two helpers. One of 80 async functions now counts (1.25%). |
| Django | `django/contrib/sessions/backends/file.py` line 165 | Two routes through `aload` and one each through `acreate` and `asave` reach `tempfile.mkstemp`. Those three functions already reached other synchronous file operations. The total stays at six of 266 and the score stays at 8. |
| AnyIO | `src/anyio/_core/_tempfile.py` lines 564 and 599 | Both `mkstemp` and `mkdtemp` run in workers. One of 379 functions remains affected elsewhere and the score stays at 10. |

Like `Path.resolve`, `os.path.realpath` can inspect the filesystem to resolve
links. The static score treats conditional calls consistently with other
calls and makes no estimate of frequency or latency. The catalogue also
covers `TemporaryFile`, `NamedTemporaryFile` and `TemporaryDirectory`.
We left `SpooledTemporaryFile` construction out because storage can stay
in memory. We also left descriptor-based `os.fchmod` for separate review.
The AnyIO example at `src/anyio/_core/_sockets.py:938` operates on a socket.

| Measure | [0.25.0](python-0.25.0.md) | 0.26.0 |
| --- | ---: | ---: |
| Eligible production async functions | 1,163 | 1,163 |
| Affected functions | 7 | 8 |
| Distinct scored source calls | 14 | 16 |
| Scored paths | 33 | 38 |
| Excluded worker paths | 8 | 10 |
| Unresolved eager paths | 3,625 | 3,625 |
| Functions with unresolved eager paths | 849 | 849 |

The new scored paths reached calls whose imported names were already known.
Recognizing the two AnyIO callbacks reduced unresolved worker paths from
202 to 200.
Unknown targets still carry no penalty. Each affected function counts
once, regardless of the number of paths.

## Scorecards

A dash marks a skipped dimension. The mean uses scored dimensions only
and rounds half up to one decimal. C&D combines complexity and decomposition.

| Project | Architecture | C&D | Testing | Security | Error handling | Dependencies | Async | Maintainability | Docs | Mean (scored) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Requests | 8.3 | 8.2 | 9.7 | — | 10 | — | — | 6.9 | 7 | 8.4 (6/9) |
| Starlette | 9.2 | 8.3 | 9.9 | — | 10 | 10 | 10 | 7.1 | 7 | 8.9 (8/9) |
| HTTPie | 8.1 | 8.2 | 9.9 | 6 | 10 | — | — | 7.1 | 10 | 8.5 (7/9) |
| Django | 5.1 | 7.6 | 9.8 | 10 | 9 | — | 8 | 7.1 | 10 | 8.3 (8/9) |
| FastAPI | 7.4 | 7.4 | 10 | — | 10 | 10 | 9 | 6.7 | 10 | 8.8 (8/9) |
| HTTPX | 8.8 | 7.7 | 10 | 10 | 9 | — | 10 | 7.2 | 10 | 9.1 (8/9) |
| AnyIO | 7.5 | 8.5 | 9.2 | 10 | 9 | — | 10 | 7.5 | 4 | 8.2 (8/9) |
| aiohttp | 5.7 | 7.5 | 9.8 | — | 9 | — | 10 | 7.1 | 7 | 8.0 (7/9) |

## Reproduction

Use the [original selections](../../shared/calibration/corpus/python-selection.json)
and [async selections](../../shared/calibration/corpus/python-async-selection.json).
Install the local `codetestament@0.9.10` archive in an isolated directory.
The archive tested here had SHA-256
`99cf53a8bf0629a36c561ce1ec2c823f0a43c92be82c9f704fa177c0ed2ab3aa`.
Start a fresh gate baseline for `python-scoped-nine-v11`.

```sh
node --max-old-space-size=4096 analyzers/python/scorecard-corpus.mjs <dist> <clone-parent> <original-output> original
node --max-old-space-size=4096 analyzers/python/scorecard-corpus.mjs <dist> <clone-parent> <extended-output> extended
node --max-old-space-size=4096 analyzers/python/verify-async-corpus.mjs <dist> <original-output> <extended-output>
```

Use the installed `node_modules/codetestament/dist` directory for `<dist>`.
The original audit was `5166b75a-7ce1-430c-ac3f-941911069c2b` and the
extended audit was `696eb3b9-fb6b-49ec-8b56-68815ba294bf`.
Both runs used clean pinned revisions without executing project code.
We compared the inventories and source hashes, owner IDs, scoring ladder,
observations, unresolved eager paths and all dimension results. The verifier
matched the reviewed call sequences for each ruleset separately and
rejected a mixed set of v10 and v11 runs.

| Project | Implementation bodies | Run ID |
| --- | ---: | --- |
| Requests | 246 | b24934c2-1ebe-4695-aeb1-3a782fc2b412 |
| Starlette | 508 | 5392010a-c294-45a7-85c6-b6e262f6be1f |
| HTTPie | 464 | 8d1076b4-1a77-4df3-a919-0f8f49730c8e |
| Django | 9748 | 9f9dff32-cef3-4a7d-a121-49dc24426ab8 |
| FastAPI | 475 | 7169db65-ac98-4bd9-ace3-8502eb372502 |
| HTTPX | 447 | 43ad8f79-f1da-41de-9d88-0e4909b42c60 |
| AnyIO | 1029 | 9e8f0bc4-c6ce-48d2-aab8-754ef0c014cb |
| aiohttp | 1403 | 4e1b83fd-2f74-450e-b888-3453a238ffd5 |

On Windows, 286 Python unit tests, 83 installed CLI evidence tests,
25 installed skill checks, 21 plugin checks, 12 conformance and calibration
checks and four focused TypeScript tests passed. All 45 files in the
installed Python bundle matched the checkout. The installed reader also
validated 60 archived scorecards from 0.16.0 through 0.25.0 under their
original policies. The full TypeScript suite and cross-platform CI were
outside this run.
