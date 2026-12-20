# Python 0.20.0 validation

The [previous review](python-0.19.0.md) found that Django's async file
sessions reached synchronous I/O through local helpers. Version 0.20.0
follows those paths and distinguishes argument evaluation from callbacks
passed to thread helpers. The [owner-rate ladder](../../analyzers/python/ASYNC_SCORING.md)
is unchanged. A new ruleset, `python-scoped-nine-v5`, keeps these findings
separate from earlier baselines.

## Paired results

The four runs use the same revisions, source selection and production body
counts as 0.19.0. Overall scores use half-up rounding across scored dimensions.
A dash means no selected production async implementations.

| Project | Async bodies affected | Async score, previous → current | Overall, previous → current | Scored |
| --- | ---: | ---: | ---: | ---: |
| Requests | — | — | 8.1 → 8.1 | 6/9 |
| Starlette | 0/135 | 10 → 10 | 8.9 → 8.9 | 8/9 |
| HTTPie | — | — | 8.4 → 8.4 | 7/9 |
| Django | 6/266 | 10 → 8 | 8.6 → 8.3 | 8/9 |

All eight other dimensions held steady. Django's 6 affected bodies represent
2.26% of its production async implementations. The analyzer recorded
31 paths to 12 distinct scored source calls.

### Django

The file-session backend in `django/contrib/sessions/backends/file.py`
shows why a method can be affected even when it contains no I/O itself.
The following examples identify a reachable syntax path for each entry point.
A method counts once even when multiple operations or paths are present.

| Async entry point | Synchronous helper | Example operation | Line |
| --- | --- | --- | ---: |
| `aload` | `load` | `open` | 82 |
| `acreate` | `create` → `save` | `os.open` | 138 |
| `asave` | `save` | `os.write` | 171 |
| `aexists` | `exists` | `os.path.exists` | 190 |
| `adelete` | `delete` | `os.unlink` | 201 |
| `aclear_expired` | `clear_expired` | `os.listdir` | 213 |

The last row follows a pair of unshadowed `@classmethod` declarations.
These observations identify synchronous work worth reviewing. The analyzer
does not measure latency, execute the calls or prove which branch will run.

### Starlette

`starlette/responses.py:353` and `starlette/staticfiles.py:205` pass
`os.stat` to `anyio.to_thread.run_sync`. Both operations appear as excluded
callbacks. The analyzer now recognizes nine direct AnyIO dispatches in
production async bodies, up from two. Distinct bare imports of `anyio`
and `anyio.to_thread` refer to the same package root. Aliases that conflict
or are rebound remain unresolved.

### Limits of the evidence

| Project | Bodies with any unresolved path, previous → current | Bodies with unresolved eager paths, previous → current |
| --- | ---: | ---: |
| Starlette | 129 → 119 | 128 → 118 |
| Django | 252 → 249 | 235 → 232 |

The earlier eager counts were recomputed from retained trace contexts.
The new summary records them directly. Bodies can have both known and
unknown paths. A callback reference, deferred generator body or
thread-helper callback alone cannot establish an eager blocking call.
Unknown calls incur no penalty. Recognizing a built-in such as `len`
identifies its spelling without proving that user-defined behavior is cheap.

## Reproduction

Use the [pinned checkouts](../../shared/calibration/corpus/python-selection.json)
and an isolated install of the local `codetestament@0.9.4` archive. Its SHA-256
was `b3f918730ca3e9972b580ea5a2d6ee093fa0d12f083ba1e0a35882f7b9e98d02`.
The runner verifies repository cleanliness, excludes the intentional Django
syntax-error fixture and validates fresh evidence without executing target code.

```sh
node --max-old-space-size=4096 analyzers/python/scorecard-corpus.mjs <install>/node_modules/codetestament/dist <clone-parent> <new-output-directory>
```

Audit `5a1a0255-43bf-48e4-9741-7120cdf0b690` contains these runs.

| Project | Bodies | Run ID |
| --- | ---: | --- |
| Requests | 246 | `53d718c1-76cb-4f9b-9436-04675f3adee9` |
| Starlette | 508 | `9e7e91c2-84cb-42a0-903c-0fbd00cbbd9b` |
| HTTPie | 464 | `d1215763-6bfd-4162-8879-ae5ace4853b3` |
| Django | 9,748 | `3b82e754-6260-414f-a37e-51252dafead4` |

On Windows, 265 Python unit tests, 72 installed CLI evidence tests,
25 skill checks, 21 plugin checks, 10 conformance and calibration checks
and four focused TypeScript tests passed. Full cross-platform CI and
the broader TypeScript suite were outside this run.
The 43 installed Python bundle files matched the source. The validator
replayed all 16 archived corpus scorecards from versions 0.16.0 through
0.19.0 using their original policies.
