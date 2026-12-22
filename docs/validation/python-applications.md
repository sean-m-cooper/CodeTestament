# Python application scorecards

We added five applications to the eight existing Python projects. Each
checkout was analyzed twice at the same Git revision with the same source
selection, once with Python 0.26.0 and once with 0.27.0. A separate run on
an older Open WebUI release tests synchronous HTTP calls in production code.
It does not count as a sixth application.

## Results with Python 0.27.0

These are static assessments of selected Python components. The mean uses
only scored dimensions, rounded half up to one decimal. C&D combines
complexity and decomposition. A dash marks a skipped dimension.

| Application | Architecture | C&D | Testing | Security | Error handling | Dependencies | Async | Maintainability | Docs | Mean (scored) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Open WebUI | 9.8 | 6.9 | — | 10 | 9 | 10 | 10 | 5.6 | 7 | 8.5 (8/9) |
| Mealie | 4.7 | 8.2 | 9.9 | 10 | 10 | 10 | 8 | 6.9 | 4 | 8.0 (9/9) |
| Freqtrade | 5.1 | 7.6 | 9.9 | 10 | 10 | — | 10 | 6.3 | 10 | 8.6 (8/9) |
| Paperless-ngx | 4.6 | 7.3 | 9.9 | 10 | 9 | 10 | 10 | 6.4 | 10 | 8.6 (9/9) |
| SearXNG | 5.7 | 7.4 | 9.9 | 10 | 9 | — | 10 | 6.4 | 10 | 8.6 (8/9) |

Open WebUI had no Python test files in the selected scope. The dependency check found no assessable runtime references, locked constraints or exact advisory observations for Freqtrade. SearXNG uses requirements files and has no supported dependency manifest in this checkout. Skip reasons apply only to the selected source and supplied evidence.

## Async/Blocking Usage

The score counts each affected production async function once. A source
call can be reached from several functions, and a function can have several
paths to one call. Some branches are mutually exclusive. None of these
counts estimate runtime frequency or elapsed time.

| Application | 0.26 | 0.27 | Affected | Eligible | Rate | Scored sites | Scored paths | Excluded worker paths | Unresolved eager paths |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Open WebUI | 10 | 10 | 22 | 2893 | 0.76% | 36 | 41 | 21 | 23597 |
| Mealie | 8 | 8 | 5 | 116 | 4.31% | 10 | 10 | 0 | 758 |
| Freqtrade | 10 | 10 | 0 | 124 | 0.00% | 0 | 0 | 0 | 484 |
| Paperless-ngx | 10 | 10 | 0 | 15 | 0.00% | 0 | 0 | 0 | 40 |
| SearXNG | 10 | 10 | 0 | 12 | 0.00% | 0 | 0 | 0 | 43 |

All five applications retained their scores under the expanded client
catalogue. Together they contain 3,160 eligible async functions. The analyzer
found 51 scored paths to 46 distinct calls across 27 functions. It
left 24,922 eager paths unresolved in 2,522 functions. Unresolved
paths carry no penalty. A 10 therefore cannot establish that every call
is nonblocking.

Open WebUI illustrates why the counts matter. Its 22 affected functions
represent 0.76% of 2,893, below the 1% cutoff for a 10. Mealie has five
affected functions out of 116 (4.31%) for an 8. Mealie's scored paths lead
to file opens, path resolution and a file copy. Network activity in either
application may also pass through abstractions outside the catalogue.

## Historical control

The [Open WebUI v0.6.43 source](https://github.com/open-webui/open-webui/tree/a7271532f8a38da46785afcaa7e65f9a45e7d753/backend/open_webui)
contains synchronous Requests calls in async functions, through local
helpers and in worker callbacks. On this fixed revision the overall mean
moved from 7.9 to 7.6, with nine dimensions scored. Only async changed.

| Revision | 0.26 | 0.27 | Affected | Eligible | Rate | Scored sites | Scored paths | Excluded worker paths | Unresolved eager paths |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Open WebUI v0.6.43 | 9 | 6 | 28 | 547 | 5.12% | 50 | 70 | 10 | 3658 |

- The new rules added 21 direct paths and 29 through helpers. These 50
  paths end at 30 distinct Requests calls and reach 24 async functions.
  Three already had other blocking observations, so the affected count
  rose from 7 to 28. That moved the rate from 1.28% to 5.12%.
- The [pipeline router](https://github.com/open-webui/open-webui/blob/a7271532f8a38da46785afcaa7e65f9a45e7d753/backend/open_webui/routers/pipelines.py#L216-L240)
  calls Requests directly. The [image helper](https://github.com/open-webui/open-webui/blob/a7271532f8a38da46785afcaa7e65f9a45e7d753/backend/open_webui/routers/images.py#L470-L484)
  makes a request only for URL inputs and chooses one of two calls based
  on headers. Ten call sites reach the same two lines, producing
  20 static paths. The [worker dispatch](https://github.com/open-webui/open-webui/blob/a7271532f8a38da46785afcaa7e65f9a45e7d753/backend/open_webui/routers/images.py#L606-L613)
  is one of six newly recognized Requests callbacks excluded from scoring.
- This comparison isolates the ruleset change. The two Open WebUI
  revisions differ in code, scope and test populations. Their scores
  cannot establish a trend in runtime performance.

### Remaining limitations

1. The [nested session in the older release](https://github.com/open-webui/open-webui/blob/a7271532f8a38da46785afcaa7e65f9a45e7d753/backend/open_webui/routers/ollama.py#L1653-L1666)
   calls `session.post` inside several nested blocks. The analyzer
   recognizes direct local `with` bindings and misses this nested binding.
   The enclosing function already counts because of file operations.
2. In the [newer PostgreSQL helper](https://github.com/open-webui/open-webui/blob/8f8ff29b4c6e869049ccc915b2d73ab5ff3f03d4/backend/open_webui/retrieval/external.py#L219-L295),
   a guarded import and a nested cursor leave the database calls unresolved.
   The analyzer correctly follows `asyncio.to_thread(_search)` at line 294.
   Any future resolution should preserve that worker context.

The [review checks](../../analyzers/python/application-client-review.mjs)
record the exact client paths, execution contexts and these two limitations
for this ruleset. A change requires checking the pinned source again.

## Scope and reproduction

The [application manifest](../../shared/calibration/corpus/python-applications.json)
pins repository URLs, revisions and include paths. The analyzer reads
selected source and root metadata without installing dependencies,
importing the applications or running their tests. We used the following
scopes on Windows with Python 3.12 and Node.js 24.

- Open WebUI covers `backend/open_webui/**`. The historical control
  uses a separate checkout named `open-webui-v0.6.43`.
- Mealie uses `mealie/**` at v3.25.0. The newer checkout we inspected
  requires Python 3.14 and ten selected files failed Python 3.12 parsing.
  We used a compatible release instead of dropping files.
- Freqtrade covers `freqtrade/**` and its tests. The separate client,
  examples and user data are outside this selection.
- Paperless-ngx covers `src/**`. We classify `src/paperless_testing/**`
  as test support to keep it out of production measurements.
- SearXNG covers `searx/**` and tests. Four unrelated template filenames
  contain colons. On Windows, use a cone-mode sparse checkout with a
  sparse index for `searx` and `tests`. The runner checks the selected
  Python files against the pinned Git tree.

Use a fresh parent directory or existing clean clones. The following
PowerShell example creates missing checkouts under `E:/repos` and stops
on revision drift. It leaves existing worktrees untouched.

```powershell
$manifest = Get-Content -Raw shared/calibration/corpus/python-applications.json | ConvertFrom-Json
foreach ($item in ($manifest.samples + $manifest.controls)) {
    $root = Join-Path 'E:/repos' $item.repository
    if (!(Test-Path -LiteralPath $root)) {
        git clone --no-checkout --filter=blob:none --depth 1 $item.url $root
        if ($LASTEXITCODE) { throw "Clone failed for $root" }
        if ($item.sparseDirectories) {
            $directories = $item.sparseDirectories
            git -C $root sparse-checkout set --cone --sparse-index $directories
            if ($LASTEXITCODE) { throw "Sparse selection failed for $root" }
        }
        git -C $root fetch --depth 1 origin $item.revision
        if ($LASTEXITCODE) { throw "Fetch failed for $root" }
        git -C $root switch --detach $item.revision
        if ($LASTEXITCODE) { throw "Checkout failed for $root" }
    }
    if ((git -C $root rev-parse HEAD) -ne $item.revision) { throw "Unexpected revision in $root" }
}
```

Use the installed `dist` directories from the [0.26.0](python-0.26.0.md)
and [0.27.0](python-0.27.0.md) local packages. Each scorecard command
requires a new output directory. The main group and the control have
separate audit IDs.

```sh
node --max-old-space-size=6144 analyzers/python/scorecard-corpus.mjs <dist26> E:/repos <apps26> applications
node --max-old-space-size=6144 analyzers/python/scorecard-corpus.mjs <dist27> E:/repos <apps27> applications
node --max-old-space-size=6144 analyzers/python/verify-application-corpus.mjs <dist27> <apps26> <apps27>
node --max-old-space-size=6144 analyzers/python/scorecard-corpus.mjs <dist26> E:/repos <control26> control
node --max-old-space-size=6144 analyzers/python/scorecard-corpus.mjs <dist27> E:/repos <control27> control
node --max-old-space-size=6144 analyzers/python/verify-application-corpus.mjs <dist27> <control26> <control27> control
```

The runner defaults to the original eight (`core`). The `original` and
`extended` groups each contain four. Explicit `all` selects the 13 distinct
projects. Only `control` runs the historical release.

## Run record

- Five applications with Python 0.26.0 used audit `de849ff6-4886-499b-b7f9-c75ca3c9cab9`.
- Five applications with Python 0.27.0 used audit `63784c6d-e1ee-4bc6-a8ff-dc7dea0e2a35`.
- Historical control with Python 0.26.0 used audit `a44584ec-df2f-4558-af0f-222df1a39443`.
- Historical control with Python 0.27.0 used audit `a0d6258c-773c-4291-9511-4c19b2f8d39a`.

| Application | Implementation bodies | 0.26.0 run | 0.27.0 run |
| --- | ---: | --- | --- |
| Open WebUI | 5330 | c8da8c58-992d-4860-adf9-34cd77b8512f | d76c245f-8a44-4149-be00-27f27ca9e8dd |
| Mealie | 1748 | cda3adfb-ede8-4e60-b97f-f73004a20772 | e62a8ae6-fa02-43f7-90d4-97e673836b56 |
| Freqtrade | 2357 | ca8f9e9d-7ddf-4ef6-a5e1-146251ea7c75 | d0f53fac-36e1-41cb-88b6-42506bfa957d |
| Paperless-ngx | 1614 | 63f2d346-f82c-4e83-b711-7e7b210efde8 | 3ede2737-8425-48d0-a128-ba632929e496 |
| SearXNG | 1835 | ba77642b-b988-4a69-95a5-cc04f9ec29d5 | b70408da-2b05-4162-ab71-d313f2d6a651 |
| Open WebUI v0.6.43 | 1728 | 2d97992c-7495-4fa8-8d51-44052d09ec6d | 61a4aaae-577b-46c0-b933-aa2ffdc495e0 |

All 12 runs used unique IDs. We verified clean Git revisions, source hashes,
matching selections, owner populations, the scoring ladder and the
unchanged non-async scores. The 0.27.0 reader validated all 12 documents.
The original eight-project review also passed against archived 0.25.0,
0.26.0 and 0.27.0 evidence. The local calibration and conformance suites
passed 16 checks. These checks run without cloning public projects in CI.
