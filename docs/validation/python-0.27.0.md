# Python 0.27.0 validation

No dimension changed across the eight pinned projects. The new catalogue
identifies synchronous HTTP and PostgreSQL operations when the source
establishes the imported API or local client construction. The corpus is
a useful check for false positives. Its selected production async code
gave us no positive examples of these operations, so we tested those
separately with a controlled fixture.

## What changed

The analyzer follows [Requests](https://requests.readthedocs.io/en/latest/user/advanced/#blocking-or-non-blocking)
and [HTTPX](https://www.python-httpx.org/api/) module calls, synchronous
sessions and clients. It distinguishes [Psycopg 3 synchronous and async
interfaces](https://www.psycopg.org/psycopg3/docs/advanced/async.html) and
recognizes default-mode [Psycopg 2 connections](https://www.psycopg.org/docs/module.html#psycopg2.connect).
See the [catalogue and restrictions](../../analyzers/python/ASYNC_SCORING.md)
for the supported operations. No database, network or runtime timing
measurement was involved.

A method name alone would misclassify common calls in these projects.
For example, AnyIO uses `connect` on sockets and Starlette uses `send`
on message streams. A client supplied by a caller can have several
implementations. We leave those receivers unresolved when the selected
source lacks a supported binding. A custom transport can also handle a
synchronous call locally. Treat a finding as a reason to inspect the
execution context.

## Paired client check

We ran the same [installed CLI fixture](../../analyzers/python/tests/evidence.test.mjs)
under 0.26.0 and 0.27.0. The test named `installed client rules` contains
two eligible async functions. One calls `httpx.Client.get` directly and
reaches `psycopg.connect` and `Connection.execute` through a local helper.
It already dispatches two HTTP callbacks to workers. The other function
uses async clients and an explicit Psycopg 2 mode option.

For the second variant we changed `client.get(url)` to
`await asyncio.to_thread(client.get, url)` and `save()` at the call site to
`await asyncio.to_thread(save)`. The analyzer read the source without
importing the libraries. The fixture measures recognition and accounting.

| Variant | Version | Affected functions | Scored paths | Excluded worker paths | Unresolved worker paths |
| --- | --- | ---: | ---: | ---: | ---: |
| Direct | 0.26.0 | 0/2 | 0 | 0 | 2 |
| Direct | 0.27.0 | 1/2 | 3 | 2 | 0 |
| Worker | 0.26.0 | 0/2 | 0 | 0 | 4 |
| Worker | 0.27.0 | 0/2 | 0 | 5 | 0 |

The three scored paths count once against their shared async function.
The worker variant still has one unresolved eager path from the async
client. No penalty applies. Separate regression cases cover aliases,
shadowing, mutations, conditional bindings, deferred generators, documented
choices, argument evaluation before dispatch and altered evidence.

## Scorecards

Compared with [0.26.0](python-0.26.0.md), all 1,163 eligible async functions
retained their observations and unresolved paths. Eight functions reach
16 distinct scored calls by 38 paths. Ten worker paths remain excluded.
There are 3,625 unresolved eager paths across 849 functions. These rules
cover specific third-party interfaces and leave generic dispatch unresolved.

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

Install the local `codetestament@0.9.11` archive in an isolated directory.
The tested archive had SHA-256
`826e421d26b0f6c166a15bd36a329537aa1cb89a7f6937ccada5d3cb87e341c5`.
Use a fresh gate baseline for `python-scoped-nine-v12`. The published
default remains unchanged.

Use the [original](../../shared/calibration/corpus/python-selection.json)
and [extended](../../shared/calibration/corpus/python-async-selection.json)
manifests with the installed `node_modules/codetestament/dist` as `<dist>`.

```sh
node --max-old-space-size=4096 analyzers/python/scorecard-corpus.mjs <dist> <clone-parent> <original-output> original
node --max-old-space-size=4096 analyzers/python/scorecard-corpus.mjs <dist> <clone-parent> <extended-output> extended
node --max-old-space-size=4096 analyzers/python/verify-async-corpus.mjs <dist> <original-output> <extended-output>
```

The original audit was `7deca34c-7f1a-4b9f-a030-c3d47bbcad86` and the extended audit was
`1eedad66-7062-4cd9-a7e3-0b6ff208fe26`. Both runs used clean pinned revisions. We compared selection
settings, source inventories and hashes, implementation counts, the async
scoring ladder, all async rows and all nine dimension results. The verifier
checked the exact reviewed blocking paths and worker exclusions.

| Project | Implementation bodies | Eligible async functions | Affected | Run ID |
| --- | ---: | ---: | ---: | --- |
| Requests | 246 | 0 | 0 | 0d9d55a1-9d8c-45d2-b762-10c9a30c21a1 |
| Starlette | 508 | 135 | 0 | 42b03b38-839a-41c3-be88-31c5eaece8bd |
| HTTPie | 464 | 0 | 0 | af3d80f4-cef8-45de-83b7-bcc30fe30866 |
| Django | 9748 | 266 | 6 | e097e7bb-058b-4d61-81de-d4a09d0e1c16 |
| FastAPI | 475 | 80 | 1 | 684db345-adb4-420b-970b-0973f00e7714 |
| HTTPX | 447 | 47 | 0 | 4cc1986c-4673-469f-ae16-c50013d5783f |
| AnyIO | 1029 | 379 | 1 | 468caed1-afab-4037-923e-81530dc8de71 |
| aiohttp | 1403 | 256 | 0 | b5c46ca7-0084-4656-81df-f144056d9f78 |

On Windows, 289 Python unit tests, 84 installed CLI evidence tests,
25 installed skill checks, 21 plugin checks, 12 conformance and calibration
checks and four focused TypeScript tests passed. The 46 files in the
installed Python bundle matched the checkout. The installed reader validated
68 archived scorecards from 0.16.0 through 0.26.0 under their original
rulesets. A Windows file lock initially interrupted temporary directory
cleanup in the coverage timeout test. It passed in isolation and on the
full rerun. The full TypeScript suite and cross-platform CI were outside
this run.
