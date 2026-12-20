# Python 0.17.0 validation

The [previous applicability study](python-security-dependencies-0.16.0.md)
identified five perfect scores with no applicable call or direct reference.
Under [python-scoped-nine-v2](../../analyzers/python/SCORING.md), four of
those scores became unavailable. Starlette retained its dependency score
because the analyzer could now verify one locked version against a requirement.

## Paired results

The [0.16.0 baseline](python-0.16.0.md) and these runs used the same four
clean revisions, production roots, test selections and Django syntax-fixture
exclusion. The two rulesets need separate baselines. Changes below reflect
the analyzer and denominator, with no change to the projects. Each mean
rounds half up to one decimal over the available scores. A dash means
unavailable.

| Dimension | Requests | Starlette | HTTPie | Django |
| --- | ---: | ---: | ---: | ---: |
| Architecture | 7.0 | 9.2 | 7.7 | 5.0 |
| Complexity & Decomposition | 8.2 | 8.3 | 8.2 | 7.6 |
| Testing | 9.9 | 10 | 9.7 | 9.9 |
| Security | — | — | 6 | 10 |
| Error Handling | 10 | 10 | 10 | 9 |
| Dependency Management | — | 10 | — | — |
| Async/Blocking Usage | — | 10 | — | 10 |
| Maintainability | 6.9 | 7.1 | 7.1 | 7.1 |
| Documentation | 7 | 10 | 10 | 10 |
| Previous mean | 8.6 | 9.4 | 8.4 | 8.7 |
| **Current mean** | **8.2** | **9.3** | **8.4** | **8.6** |
| **Scored** | **6/9** | **8/9** | **7/9** | **8/9** |

## What the analyzer could assess

| Project | Security assessed | Flagged within assessed | Unresolved calls | Runtime checks / declarations | Other declarations |
| --- | ---: | ---: | ---: | ---: | ---: |
| Requests | 0 | 0 | 0 | 0/4 | 16 |
| Starlette | 0 | 0 | 1 | 1/2 | 25 |
| HTTPie | 6 | 1 | 0 | 0/11 | 21 |
| Django | 7 | 0 | 2 | 0/3 | 3 |

- Requests had no supported security calls. Starlette had one unresolved
  YAML binding. HTTPie retained its explicit TLS verification finding at
  `httpie/internal/update_warnings.py:44`. Django had two unresolved sites,
  one ambiguous subprocess binding and one YAML loader. The remaining seven
  sites had no flagged patterns. That 10 describes those seven calls only.
- The analyzer read all 20 runtime requirements, up from 9. This includes
  HTTPie's 11 declarations in `setup.cfg`. Of 65 additional declarations,
  none contributes runtime credit or deductions. These are declaration counts,
  including repeated package names across extras, groups and build metadata.
- Starlette's `uv.lock` contained 90 records. The unique `anyio` 4.15.1
  record satisfied `>=4.0.0,<5`. The `typing_extensions` requirement depends
  on the Python version. No target environment was assumed. The remaining
  projects supplied neither unambiguous locked constraints nor runtime
  direct references that could be checked.
- No dated advisory snapshot was supplied for these four runs. There was
  no vulnerability assessment. Controlled fixtures exercised an exact
  public PyPI match, mismatched versions, a private registry, missing
  observations, invalid input and historical import rejection.

## Replay

From the repository root, use clean clones at the
[pinned revisions](../../shared/calibration/corpus/python-selection.json).
Install the local archive in a separate directory. The replay parses source
without installing dependencies of the target projects or executing them.

```sh
node --max-old-space-size=4096 analyzers/python/scorecard-corpus.mjs <install>/node_modules/codetestament/dist <clone-parent> <new-output-directory>
```

Windows validation used the local `codetestament@0.9.1` archive with SHA-256
`620389d2a049986954800deea0215ecc153090294f7806155182f64191ea7fc5`.

### Controlled checks

The same twelve synthetic CLI examples used in the applicability study
verified both directions of the change. The ordinary HTTPS path ending in a
40-hex suffix now receives 6 as a mutable reference. The exact Git revision
and archive digest checks remain separate. Direct, aliased and locally
imported HTTP calls with an explicit disabled TLS option consistently score 6,
including when a separate function shadows the import. A dynamic option
alone and a module with no supported calls both leave Security unavailable.
Incompatible declarations without a lock remain unverified. The parser does
not attempt to solve arbitrary sets of constraints.

### Run identifiers

Audit `95e00364-e800-4df8-8544-a9f867254cc0` paired the following validated
runs with the baseline revisions.

| Project | Bodies | Run ID |
| --- | ---: | --- |
| Requests | 246 | `fd7c5eae-f7a1-4d11-a40b-691c645be415` |
| Starlette | 508 | `d7c8d9ac-8c86-4247-9951-8d10730d2eb4` |
| HTTPie | 464 | `96196dbe-ee7b-4380-9140-8abe01897a87` |
| Django | 9,748 | `46a6cd3a-2a95-4540-a38a-426a289da353` |

## Local regression checks

On Windows, 251 Python unit tests, 67 installed evidence checks, 25 Python
and Rust skill checks, 21 isolated plugin checks, 10 shared conformance
and calibration tests, and four focused TypeScript checks passed. The
installed validator also replayed all four original 0.16.0 evidence files.
All 42 files in the installed Python bundle matched the source files.
The complete TypeScript and cross-platform CI matrices were outside this run.
