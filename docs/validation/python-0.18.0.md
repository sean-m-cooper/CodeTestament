# Python 0.18.0 validation and nine-dimension review

The [new Testing policy](../../analyzers/python/SCORING.md#testing-applicability)
gives most of the credit to tests with a recognizable check. The four
projects still have high Testing scores. The checks themselves explain why.
A high score here establishes neither production coverage nor passing tests.

## Paired scorecards

The [0.17.0 baseline](python-0.17.0.md) and these runs used the same clean
[pinned checkouts](../../shared/calibration/corpus/python-selection.json),
selection options and implementation counts. All eight other dimensions
retained their scores or reasons for unavailability. Treat the new ruleset
as a fresh baseline. The comparison below measures the analyzer change.

| Dimension | Requests | Starlette | HTTPie | Django |
| --- | ---: | ---: | ---: | ---: |
| Architecture | 7.0 | 9.2 | 7.7 | 5.0 |
| Complexity & Decomposition | 8.2 | 8.3 | 8.2 | 7.6 |
| Testing, previous → current | 9.9 → 9.7 | 10 → 9.9 | 9.7 → 9.9 | 9.9 → 9.8 |
| Security | — | — | 6 | 10 |
| Error Handling | 10 | 10 | 10 | 9 |
| Dependency Management | — | 10 | — | — |
| Async/Blocking Usage | — | 10 | — | 10 |
| Maintainability | 6.9 | 7.1 | 7.1 | 7.1 |
| Documentation | 7 | 10 | 10 | 10 |
| **Mean, previous → current** | **8.2 → 8.1** | **9.3 → 9.3** | **8.4 → 8.4** | **8.6 → 8.6** |
| **Scored** | **6/9** | **8/9** | **7/9** | **8/9** |

A dash means unavailable. Means round half up to one decimal over the scored
dimensions only. Different denominators limit comparisons between projects.

## Testing

Each assessed definition earns 2 points for being active and another 8 for
a direct or delegated check. Each definition counts once, regardless of
parameterization or assertion count. A skipped test or placeholder earns
zero. A conditional test with an unknown condition stays outside the mean.

| Project | Found | Conditional | Assessed | Direct | Delegated | Active without recognized check | Skipped | Placeholder |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Requests | 347 | 5 | 342 | 328 | 0 | 13 | 1 | 0 |
| Starlette | 582 | 4 | 578 | 571 | 0 | 7 | 0 | 0 |
| HTTPie | 429 | 14 | 415 | 370 | 39 | 3 | 3 | 0 |
| Django | 17,123 | 562 | 16,561 | 16,022 | 176 | 322 | 5 | 36 |

Spot checks against the pinned sources explain the changes.

- Requests checks that attributes can be accessed in `tests/test_packages.py`.
  Access alone can raise. These legitimate smoke tests earn activity credit.
- Starlette's `tests/conftest.py:38` defines a fixture named
  `test_client_factory`. Removing it brings the inventory from 583 to 582.
- HTTPie's `tests/test_output.py:362` calls `self._validate_crlf(r)`, which
  checks the response. The helper's location is retained in the evidence.
- Django's `tests/admin_changelist/tests.py:1612` calls the nested
  `check_results_order` helper. The collector can now follow this call.
  Framework-specific discovery and dynamic dispatch remain incomplete.

Four independent installed CLI controls yielded 0 for a lone `assert True`,
2 for a smoke call, 10 for a comparison with the result of a call, and
unavailable for an exclusively conditional suite. Keep the distinction
between checks and coverage. A single checked example can still earn 10.

## Review of the other eight dimensions

**Async/Blocking Usage is the highest priority.** Starlette and Django both
scored 10 with zero detected blocking calls. At least one call path was
unresolved in 129 of 135 Starlette async bodies and 257 of 266 Django async
bodies. These are counts of bodies, not percentages of unresolved calls.
A body can contain both resolved and unresolved paths.

A controlled run isolates the gap. Each row used one async function.

| Execution path | Score | What the analyzer saw |
| --- | ---: | --- |
| Direct `time.sleep(1)` | 0 | Blocking call |
| Module-level `read()` calling `time.sleep(1)` | 0 | Blocking call via helper |
| Same class, `self.read()` calling `time.sleep(1)` | 10 | Unresolved receiver |
| `await asyncio.to_thread(time.sleep, 1)` | 10 | Recognized thread offload |

Django's `django/contrib/sessions/backends/file.py` has a real example of
the shape. `adelete` calls `self.delete`, which calls `os.unlink` in this
class. The receiver and the filesystem API are separate limits of the
[current catalogue](../../analyzers/python/ASYNC_SCORING.md). Start with
unambiguous same-class helper resolution and show how much was assessed.
Keep ambiguous dispatch visible without penalizing it. Test filesystem
patterns separately before expanding the catalogue.

**Documentation needs stronger evidence.** Starlette earns all three
testing/contribution points from a badge, a test-client feature and a
coverage claim. HTTPie actually links a contribution guide. Both score 10.
A minimal README headed “Installation” describing a “test client” also
scored 10 without any test instructions. Require actionable instructions
or a relevant guide link for these points. Check Markdown and reStructuredText.

**Complexity & Decomposition needs both component scores visible.** Method
Complexity was 7.0, 7.1, 6.8 and 5.6 in table order. Decomposition was 9.4,
9.5, 9.6 and 9.6. Django's combined 7.6 obscures a CC of 99 in
`BaseDatabaseSchemaEditor._alter_field`. Preserve the component breakdown
and identify the worst method before changing the blend.

**Architecture identifies concrete review targets.** Modules exceeding
10 import targets numbered 3/18, 1/34, 4/66 and 57/708. Peak counts were
15, 12, 18 and 38. Django's `django/contrib/admin/options.py` hits the
severity cap. Review orchestration and reexports before inferring a
responsibility problem from a high import count.

**Maintainability showed little separation.** The counts below MI 40 were
2/246, 4/507, 3/460 and 72/9,612. All four rates are below 1%. A range
of 6.9 to 7.1 is plausible on these samples. Test the weakest-fifth
weighting against more varied projects before recalibrating it.

**Error Handling merits a targeted review of the cap.** The four runs
had 0/62, 0/55, 0/64 and 16/1,192 unexplained handlers, with 4, 7, 5 and
75 unresolved cases excluded. Django's raw result rounds to 9.9 and
the cap makes it 9. Its `SessionStore.delete` silently catches `OSError`
at line 202. The missing rationale is observable. Whether ignoring the
failure is appropriate depends on the application.

**Security should continue to report scope.** Requests had no supported
sites and Starlette's one candidate was unresolved. HTTPie had one explicit
`verify=False` out of six assessed calls. Django had seven assessed calls
with no findings and two unresolved calls. Its 10 applies only to those
seven calls.

**Dependency Management needs broader inputs.** Only one of 20 runtime
declarations could be checked. Starlette's `anyio` 4.15.1 satisfied its
declared constraint. No dated advisory snapshot was supplied. Keep the
other three results unavailable and expand lockfile coverage against
projects that actually provide resolved versions.

## Replay and verification

Install the local `codetestament@0.9.2` archive in an isolated directory.
Its SHA-256 was `14f98dbd831b8fa5dfa83fc4c33a7b8ab441c3ce085c495a759374ddb5e12997`.
From the repository root run the following against the pinned checkouts.

```sh
node --max-old-space-size=4096 analyzers/python/scorecard-corpus.mjs <install>/node_modules/codetestament/dist <clone-parent> <new-output-directory>
```

The runner verifies clean revisions before and after analysis, excludes
Django's intentional syntax-error fixture and validates fresh evidence.
It does not run the target projects or their test suites.

Audit `c166ff56-1368-4609-9179-4d02c0e054ef` used `python-scoped-nine-v3`.

| Project | Bodies | Run ID |
| --- | ---: | --- |
| Requests | 246 | `0333fc82-38ff-4d98-839a-57a12cb44281` |
| Starlette | 508 | `5ecac805-3df6-40d2-8208-c10d02932c72` |
| HTTPie | 464 | `3a7b646c-991c-4228-b490-8c85ae0a6a52` |
| Django | 9,748 | `f89715a8-42cf-4940-8a84-b650affd8555` |

On Windows, 257 Python unit tests, 68 installed evidence checks, 25 skill
integration checks, 21 plugin checks, 10 shared conformance and calibration
checks and four focused TypeScript checks passed. The installed validator
also replayed all eight archived 0.16.0 and 0.17.0 scorecards. All 43
installed Python bundle files matched their source files. Full TypeScript
and cross-platform CI matrices were outside this run.
