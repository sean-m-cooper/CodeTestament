# Python 0.21.0 receiver resolution

The [0.20.0 review](python-0.20.0.md) left 350 of 401 production async
bodies with at least one unresolved eager call path. The new analyzer
can identify a local async declaration without attributing its work to
each caller. It also separates more Django callbacks from work evaluated
before thread dispatch. The [scoring ladder](../../analyzers/python/ASYNC_SCORING.md)
is unchanged. Use a fresh baseline for `python-scoped-nine-v6`.

## Paired results

All four runs matched the [previous study](python-0.20.0.md) on revision,
selection and implementation count. All dimension scores, skipped dimensions
and per-body blocking observations were unchanged. A dash indicates no
selected production async implementations.

| Project | Affected / eligible | Async score | Overall | Scored |
| --- | ---: | ---: | ---: | ---: |
| Requests | — | — | 8.1 | 6/9 |
| Starlette | 0/135 | 10 | 8.9 | 8/9 |
| HTTPie | — | — | 8.4 | 7/9 |
| Django | 6/266 | 8 | 8.3 | 8/9 |

Django retains 31 paths to 12 distinct scored calls in six file-session
methods. Starlette retains both offloaded `os.stat` observations as exclusions.

| Project | Bodies with any unknown | Bodies with eager unknowns | Unresolved eager paths | Async links / distinct targets |
| --- | ---: | ---: | ---: | ---: |
| Starlette | 119 → 111 | 118 → 110 | 523 → 489 | 36 / 21 |
| Django | 249 → 214 | 232 → 140 | 595 → 382 | 112 / 53 |

Across both projects, the number of bodies with eager unknowns fell
from 350 to 250. Of the 148 async links, 125 resolve methods declared
on the same class and 23 resolve direct lexical references.

- Starlette resolved 36 eager async references and two synchronous
  helper calls. Following the helpers exposed four more unknown paths.
- Django resolved 111 eager async references and one deferred reference.
  Another 102 eager paths moved into wrapper and callback contexts.
  Those callback paths still count toward total uncertainty.

## What the new evidence means

In Starlette's `starlette/endpoints.py`, `WebSocketEndpoint.dispatch` calls
`self.on_connect`, `self.decode`, `self.on_receive` and `self.on_disconnect`
at lines 72, 80, 81 and 89. Each has its own async implementation on the
class. The analyzer records four links. Each target retains ownership of
its own potential blocking calls even when many callers reference it.

In `starlette/middleware/body_limit.py`, `self.receive()` and `self.send()`
at lines 108 and 122 look similar. The properties return callbacks. Linking
either use directly to the getter as a complete account of the call
would lose the injected behavior. Both remain unresolved.

A regression fixture exercises a third case, `worker = Worker()` followed
by `worker.save()`. If a unique earlier local construction identifies
a plain class in the same file, a synchronous `save` can now expose
`time.sleep` to the caller. An async target keeps its own finding. None
of the four projects needed this constructor rule. Factory results,
reassigned receivers and classes with custom construction remain unknown.

Django's `django/contrib/auth/backends.py:22` calls
`sync_to_async(self.authenticate)(request, **kwargs)`. Previously, an
unrelated reflective write elsewhere in the file obscured the direct
wrapper import. The analyzer now separates wrapper construction and
invocation for 51 additional uses in Django. It still records callback
uncertainty. A blocking operation evaluated in an argument before
dispatch would remain eligible for scoring.

### Remaining receiver questions

A separate source review matched the last call of each remaining eager
path back to the pinned AST. Django has 32 paths through classes naming
`SessionBase` as their sole base where the called method has no local
declaration. Each name matches a declaration in
`django/contrib/sessions/backends/base.py`. Of those paths, 24 match
synchronous definitions and eight match async definitions. These are
paths, so a shared helper can appear more than once. A future cross-file
pass could check exact imports, base definitions and overrides before
following any of them. This version leaves them unresolved.

Starlette's most common unresolved direct spellings include `send`
(39 paths) and `self.app` (30). A named parameter or a stored application
can have many implementations. The analyzer keeps those paths visible
without inferring behavior from their names.

## Reproduction

Use the [pinned checkouts](../../shared/calibration/corpus/python-selection.json)
and an isolated install of the local `codetestament@0.9.5` archive.
The SHA-256 of the tested archive was
`ed6845f1362c32cb9e09cda27fd1fcf3251515211e55556db5ca9c36800da9f8`.

```sh
node --max-old-space-size=4096 analyzers/python/scorecard-corpus.mjs <install>/node_modules/codetestament/dist <clone-parent> <new-output-directory>
```

Under `dimensions.performanceAsync.asyncScoring.summary`, compare
`ownersWithUnresolvedEagerPaths` with `unresolvedPathsByContext["async-body"]`.
The former counts each body once. The latter counts every unresolved path
through it. Use `helperReview.functions[].traces` to follow
`async-owner-link` targets by ID. A target can have multiple incoming links.

Audit `19a827eb-75e6-4610-980a-72b8c3ddcb9b` contains these runs.

| Project | Bodies | Run ID |
| --- | ---: | --- |
| Requests | 246 | `aa5b0df8-078c-4d46-b1b1-ac7a7a319960` |
| Starlette | 508 | `9fe67757-9402-42a8-a207-c0bcd0068ac3` |
| HTTPie | 464 | `28429fb6-3028-457c-ae22-89c20f730233` |
| Django | 9,748 | `f96d520d-29c7-4dd6-810c-5446edbb1e58` |

On Windows, 271 Python unit tests, 73 installed CLI evidence tests,
25 skill checks, 21 plugin checks, 10 conformance and calibration checks
and four focused TypeScript tests passed. The installed Python bundle
matched all 43 source files. The packaged validator accepted all 20 saved
scorecards from 0.16.0 through 0.20.0 under their original rulesets.
The full TypeScript suite and cross-platform CI were outside this run.
