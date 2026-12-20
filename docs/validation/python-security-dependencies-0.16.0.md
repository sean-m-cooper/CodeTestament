# How much did two Python scores actually measure?

The [0.17.0 follow-up](python-0.17.0.md) records the implementation and measured changes.

Five of the six perfect Security and Dependency Management scores in the
[0.16.0 sample](python-0.16.0.md) came from populations with no matching calls
or no direct references. Django had seven calls in scope for Security.
Changing the penalty ladder alone would leave every one of those 10s intact.

## What the rules saw

| Project | Production modules | Resolved calls in catalogue | Security | Runtime declarations read / present | Direct URL references read | Dependencies |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Requests | 19 | 0 | 10 | 4 / 4 | 0 | 10 |
| Starlette | 36 | 0 | 10 | 2 / 2 | 0 | 10 |
| HTTPie | 78 | 6 | 6 | 0 / 11 | — | — |
| Django | 907 | 7 | 10 | 3 / 3 | 0 | 10 |

The [collector](../../analyzers/python/project_metrics.py) retains only
flagged calls. The [scorer](../../analyzers/javascript-typescript/src/python-scoring.ts)
assigns 10 for zero sites, 6 for one and 4 for two or more. It cannot
distinguish a reviewed call from a complete absence of relevant calls in the
retained evidence. The study re-parsed the selected files to recover counts.

- HTTPie used five supported subprocess calls and one matching HTTP call.
  The HTTP call at `httpie/internal/update_warnings.py:44` supplied
  `verify=False`. That observation alone drove the score of 6.
- Django used seven supported subprocess calls. Six omitted the shell option.
  One supplied a literal command with the option enabled, which the current
  dynamic-command rule deliberately excludes.
- The catalogue includes `yaml.unsafe_load` without a corresponding neutral
  operation. Counting that API alone as a denominator would only measure
  findings. Define comparable operations before scoring a rate.

The dependency scorer checks direct URL transport and source pinning. It
assigned 10 to each supported runtime list containing only registry entries,
including one conditional requirement without a version constraint in Django.
A version range does not identify the release in use.

- HTTPie declares 11 runtime requirements under `[options] install_requires`
  in `setup.cfg`. The current reader only accepts a static
  `[project] dependencies` array in `pyproject.toml`.
- Requests, Starlette and Django have 2, 7 and 2 optional declarations
  respectively. HTTPie has 21 entries across extras. These counts include
  repeated declarations, and enabling an extra is optional.
- Starlette has 90 package records in `uv.lock`. A raw record count cannot
  tell us which packages ship in a particular installation.

## Controlled examples

The installed local `codetestament@0.9.0` ran twelve synthetic projects through
`python-cli.js` without installing or executing their source. Each had a
production function. These are observations of adapter 0.16.0 at `ee2a40d`.

| Input variation | Score | Implication |
| --- | ---: | --- |
| Security, function returns 42 | 10 | No relevant API was exercised. |
| Security, top-level requests import and explicit `verify=True` | 10 | Indistinguishable from the empty population in the score. |
| Security, same call with `verify=False` or imported function alias | 6 | Top-level direct and aliased calls agree. |
| Security, move the import inside the function | 10 | The binding resolver misses the call. |
| Security, leave the import at module level and add an unrelated function with a parameter named `requests` | 10 | Module-wide shadow filtering suppresses even the unaffected function. |
| Security, option supplied by a parameter | 10 | The analyzer has no value for the option. |
| Dependencies, empty array, bare registry name or version range | 10 | All avoid the direct-reference checks. |
| Dependencies, ordinary HTTPS path ending in `@` and 40 hexadecimal characters | 10 | The reader labels it immutable without checking for a VCS scheme. |
| Dependencies, Git branch, plain HTTP, HTTPS with SHA-256 fragment | 6 / 2 / 10 | Positive and negative controls for the existing checks. |
| Dependencies, only the optional extra contains a plain HTTP reference | 10 | The optional entry is outside the runtime list. |
| Dependencies, `example>=1; invalid-marker` or simultaneous unconditional `example>=1` and `example<1` | 10 | Marker syntax and satisfiability are unchecked. |
| Dependencies, dynamic list or `setup.cfg` only | Skipped | The manifest reader cannot supply the required list. |

## Recommended sequence

1. **Record applicability before changing thresholds.** For Security retain
   resolved, assessed, unresolved and flagged sites by rule and source identity.
   Use lexical import scopes, including function-local imports, and preserve
   uncertainty about rebinding and unpacked keyword arguments. Show a skipped
   score when no applicable site can be assessed. A recognized finding must
   remain visible even when other sites are unresolved.
2. **Separate inventory from dependency health.** Read static
   [setuptools declarations](https://setuptools.pypa.io/en/latest/userguide/declarative_config.html)
   and [project extras](https://packaging.python.org/en/latest/specifications/pyproject-toml/#optional-dependencies)
   without running build code. Preserve groups and markers, validate
   [specifier syntax](https://packaging.python.org/en/latest/specifications/dependency-specifiers/)
   and distinguish [VCS revisions](https://pip.pypa.io/en/stable/topics/vcs-support/)
   from ordinary URL paths. Keep unsupported metadata visible. Avoid scoring
   missing locks, loose version ranges or inactive extras as defects.
3. **Test stronger evidence offline.** Start with a separate Starlette lock
   study. Match declared requirements to applicable locked versions, retaining
   marker, group and source provenance. Treat an ambiguous environment as
   unresolved. Require a dated advisory input before making package vulnerability
   claims. Replay the same four projects and targeted fixtures before promoting
   a new ruleset or adjusting the score ladder.

### What would a stricter availability rule change?

This sensitivity check removes Security when the current catalogue has zero
resolved calls and removes Dependency Management when there are zero direct
references to assess. All other recorded scores stay fixed. These are
hypothetical means, with no change to emitted scores or existing baselines.

| Project | Recorded | With availability rule |
| --- | ---: | ---: |
| Requests | 8.6 (8/9) | 8.2 (6/9) |
| Starlette | 9.4 (9/9) | 9.2 (7/9) |
| HTTPie | 8.4 (7/9) | 8.4 (7/9) |
| Django | 8.7 (9/9) | 8.6 (8/9) |

## Reproduce the inventory

Use the validated artifacts from the [four-project replay](python-0.16.0.md)
with the same clean clones and Python 3.12. Run from the repository root.

```sh
python -I analyzers/python/security_dependency_corpus.py <clone-parent> <validated-evidence-directory>
```

The script checks revisions, run identities, source hashes, retained findings
and runtime dependency measurements. It counts API spellings using the
adapter's own resolver. These counts describe detector reach and cannot
estimate recall across arbitrary Python code. The script does not contact
package registries or run the projects.
