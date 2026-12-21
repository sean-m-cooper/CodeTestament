# Python 0.22.0 validation

The [previous study](python-0.21.0.md) identified 32 paths in Django's
session backends with a possible inherited target. This run follows a
method through one explicit base import, classifies remaining unknowns
and adds four async libraries to the evaluation. The [scoring ladder](../../analyzers/python/ASYNC_SCORING.md)
is unchanged. Begin a fresh baseline for `python-scoped-nine-v7`.

## Paired scorecards

Each project ran with the same revision, source selection and implementation
count on Python 0.21.0 and 0.22.0. We compared the individual observations
on every eligible async body, as well as the nine dimension results.
All scores, skips and blocking observations held steady.

A dash means the dimension lacked applicable evidence. The mean uses
only scored dimensions and rounds half up to one decimal. C&D combines
method complexity and decomposition. Each score covers a limited static scope.

| Project | Architecture | C&D | Testing | Security | Error handling | Dependencies | Async | Maintainability | Docs | Mean (scored) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Requests | 7 | 8.2 | 9.7 | — | 10 | — | — | 6.9 | 7 | 8.1 (6/9) |
| Starlette | 9.2 | 8.3 | 9.9 | — | 10 | 10 | 10 | 7.1 | 7 | 8.9 (8/9) |
| HTTPie | 7.7 | 8.2 | 9.9 | 6 | 10 | — | — | 7.1 | 10 | 8.4 (7/9) |
| Django | 5 | 7.6 | 9.8 | 10 | 9 | — | 8 | 7.1 | 10 | 8.3 (8/9) |
| FastAPI | 4.5 | 7.4 | 10 | — | 10 | 10 | 10 | 6.7 | 10 | 8.6 (8/9) |
| HTTPX | 8.3 | 7.7 | 10 | 10 | 9 | — | 10 | 7.2 | 10 | 9.0 (8/9) |
| AnyIO | 6.7 | 8.5 | 9.2 | 10 | 9 | — | 10 | 7.5 | 4 | 8.1 (8/9) |
| aiohttp | 5.7 | 7.5 | 9.8 | — | 9 | — | 10 | 7.1 | 4 | 7.6 (7/9) |

## Async evidence

The two path columns count unresolved eager paths. The bodies column
counts distinct async bodies with at least one such path on 0.22.0.
The last column counts other direct eager imported calls whose top-level
names fall outside the analyzed source roots. These can include standard
library, external or omitted code. They are separate from unknown paths.

| Project | Affected / eligible | Paths 0.21 | Paths 0.22 | Bodies with eager unknowns | Inherited links | Outside imports |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Requests | — | 0 | 0 | 0 | 0 | 0 |
| Starlette | 0/135 | 489 | 489 | 110 | 0 | 49 |
| HTTPie | — | 0 | 0 | 0 | 0 | 0 |
| Django | 6/266 | 382 | 381 | 136 | 28 | 27 |
| FastAPI | 0/80 | 385 | 385 | 70 | 0 | 80 |
| HTTPX | 0/47 | 128 | 128 | 32 | 0 | 6 |
| AnyIO | 1/379 | 1120 | 1120 | 350 | 0 | 167 |
| aiohttp | 0/256 | 1477 | 1477 | 218 | 0 | 123 |

### Classification of unresolved eager paths

Each path contributes to exactly one column. Parameter dispatch describes
a caller-supplied object or callable. A dynamic expression can include a
computed target or virtual dispatch back to a subclass. A boundary records
a deliberate traversal limit. A local name or member can remain unresolved
even with a unique binding. Ambiguous bindings include reflective writes.
Imported references are callbacks identified only by import spelling.

| Project | Parameter | Dynamic | Boundary | Local | Ambiguous | Imported reference |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Requests | 0 | 0 | 0 | 0 | 0 | 0 |
| Starlette | 101 | 52 | 1 | 257 | 78 | 0 |
| HTTPie | 0 | 0 | 0 | 0 | 0 | 0 |
| Django | 51 | 68 | 17 | 154 | 91 | 0 |
| FastAPI | 100 | 45 | 19 | 148 | 73 | 0 |
| HTTPX | 8 | 3 | 5 | 54 | 58 | 0 |
| AnyIO | 61 | 67 | 15 | 741 | 236 | 0 |
| aiohttp | 88 | 147 | 3 | 1075 | 164 | 0 |

### What changed in Django

The analyzer linked 26 of the 32 candidate paths into `SessionBase`.
It followed 18 synchronous helpers and linked eight async implementations.
The other six reached the helper depth limit. Two additional links
reached `BaseHandler`, one synchronous and one async.

Matching paths by their ordered call IDs explains the small net change.
Resolving 28 eager paths revealed 27 additional unknowns inside synchronous
helpers. Seventeen involved virtual dispatch where a subclass could
override the base implementation. The number of bodies with eager
unknowns fell from 140 to 136. The six affected file-session bodies
and 12 distinct blocking source calls were unchanged.

Across all eight projects, seven of 1,163 production async bodies contained
a scored signal. Another measurement captures the limits of that count.
Of those 1,163 bodies, 916 have at least one unresolved eager path.
These populations can overlap. The most common unknown kind was a local
name or member (2,429 of 3,980 paths).

### Findings in the new projects

- **AnyIO** scores 10 with one affected body out of 379 (0.26%). In
  `src/anyio/_core/_sockets.py`, `setup_unix_local_socket` checks the
  filesystem at line 912 with `os.stat` and conditionally removes a socket
  at line 923 with `os.unlink`. Both are synchronous and belong to one
  body. The score of 10 follows the existing under-1% rule. It cannot
  establish the runtime cost of either call.
- **FastAPI** scores 4.5 on Architecture. Six of 47 modules exceed the
  import threshold of 10. The largest counts are 31 in `routing.py`,
  28 in `applications.py` and 25 in `dependencies/utils.py`. Routing and
  application setup coordinate many components. Review those responsibilities
  before recommending a split.
- **aiohttp** and **AnyIO** both score 4 on Documentation for different
  reasons. The aiohttp README includes client and server examples in
  reStructuredText Python directives. A paired fixture confirmed that
  `readme_signals` credits the same import in a Markdown fence but misses
  `.. code-block:: python`. Treat this as an analyzer limitation. AnyIO's
  README links to a documentation landing page without a recognized command
  or specific usage or contributor guide. This study left the Documentation
  policy and parser unchanged.
- **HTTPX** scores 10 on Async/Blocking Usage with 32 of 47 async bodies
  still containing eager unknowns. Calls such as `response.aread()` require
  more evidence about the object returned to the caller.

### Next receiver study

Across the four new projects, 282 direct eager unknowns in the local
category use names matching explicit module-level relative imports.
AnyIO accounts for 149, aiohttp for 127 and HTTPX for six. Examples
include AnyIO's `checkpoint` and `get_async_backend`. These counts match
the first component of the call spelling to a relative import in the same
file. Rebinding, re-exports and dynamic returns require further checks.
They are candidates for investigation and receive no deduction.

## Reproduction

The [original selections](../../shared/calibration/corpus/python-selection.json)
and [four added selections](../../shared/calibration/corpus/python-async-selection.json)
pin each checkout. The original manifest remains unchanged so historical
calibration runs retain their population. The runner verifies clean
checkouts before and after analysis and validates each scorecard without
running project code. Use the local `codetestament@0.9.6` archive. Its
SHA-256 in this study was
`f6ab28f11fbc610b79c0009d84200fe4be608c1538cda84df02ae95da13dbc7c`.

```sh
node --max-old-space-size=4096 analyzers/python/scorecard-corpus.mjs <install>/node_modules/codetestament/dist <clone-parent> <new-output-directory>
```

The default runs all eight checkouts. Append `original` or `extended`
for a group of four. The original group used audit
`a729507c-01a0-4cfe-a864-252579895397` and the extended group used
`a5198bbf-a8e8-4b94-b455-1d12dc4f5112`.

| Project | Implementation bodies | Run ID |
| --- | ---: | --- |
| Requests | 246 | a7ab396c-59f2-4a22-96a8-14fe2bec660f |
| Starlette | 508 | 075e3042-1fec-4aa5-8f70-bbd0b0f2ec4c |
| HTTPie | 464 | 743403ea-1ae9-422e-ad2c-4b5ac4000fb1 |
| Django | 9748 | 8da539f6-636c-4f4e-a2c4-d5a03a449371 |
| FastAPI | 475 | a76078d4-d006-4f4c-b402-90df1ca22390 |
| HTTPX | 447 | 0e1f8f5d-2adf-4566-9520-238ab521085c |
| AnyIO | 1029 | 8dc77037-380e-44cc-8f98-ebc7e060c2ba |
| aiohttp | 1403 | 74efa26e-740c-417b-8153-6bbff152f251 |

On Windows, 274 Python unit tests, 75 installed CLI evidence tests, 25
skill checks, 21 plugin checks, 10 calibration and conformance checks
and four focused TypeScript tests passed. The validator accepted 24
previous scorecards from the original corpus (0.16.0 through 0.21.0)
and all four new 0.21.0 baselines. All 44 packaged Python files matched
the source. The full TypeScript suite and cross-platform CI were outside
this validation.
