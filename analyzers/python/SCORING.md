# Python scoring, adapter 0.27.0

The `python-scoped-nine-v12` ruleset supports nine partial dimensions.
Only scored dimensions enter the mean. Always show the actual count and any missing inputs.
This is an initial policy, without calibration across languages.

Production bodies own their syntax exclusively. Tests, generated code and support
files cannot raise production scores. Missing production implementations skip project grades.
Module and class handlers can still supply Error Handling evidence. Production parse failures invalidate the assessment. Single-file
runs omit project documentation, test discovery and dependency grades.

| Dimension | Evidence and scoring |
| --- | --- |
| Complexity & Decomposition | Average the existing [Method Complexity](METHOD_COMPLEXITY.md) score with the production [owned statement](DECOMPOSITION.md) score. 10/20/40/80/160 statements map to 10/8/6/4/0. Lambdas have complexity only. With only lambdas the dimension reports Method Complexity alone. Nesting, coverage and duplication remain review evidence. |
| Maintainability | For each production statement body, V = max(1, token count × log₂(max(2, unique tokens))). Clamp (171 − 5.2 ln V − 0.23 CC − 16.2 ln(max(1, statements))) × 100/171 to 0–100. Syntax MI values 0/40/60/80/100 map to 0/2/6/8/10. Tokens count names, attributes, literals and operators, excluding docstrings and nested definitions. No source text or literal values are needed to replay the calculation. |
| Error Handling | Count each eligible production handler once, including module and class suites. Exclude unresolved empty suites from numerator and denominator. Bounded continuations recognize explicit returns and raises. They leave uncertain generator, loop and selective-handler exits for review. Score 10 × (1 − unexplained empty suites / handlers), capped at 9 if any are unexplained. Local documentation, recognized optional import guards and immediate literal fallbacks avoid a penalty. Tool directives alone do not explain intent. Substantive handlers receive no penalty. The score says nothing about recovery correctness. No eligible handlers means unavailable. |
| Async/Blocking Usage | Preserve the [async policy](ASYNC_SCORING.md), including unavailable when no production async bodies exist. |
| Architecture | Count distinct project import targets and one per outside import root per production module, excluding standard-library spellings, package initializers, future imports, explicit same-name reexports and conventional TYPE_CHECKING blocks. Over 10 is a hotspot. Score 10 − min(6, 12 × hotspot fraction) − min(4, 2 × max(0, peak / 10 − 1)). This measures syntax, not resolved dependencies or responsibility boundaries. |
| Testing | Count active definitions and recognized checks separately. For eligible cases, score (2 × active + 8 × checked) / eligible. Conditional cases stay outside the denominator. Skips and placeholders receive zero. See the static discovery limits below. |
| Security | Count assessed production calls in the lexical catalogue below. Zero, one or multiple flagged calls score 10, 6 or 4 when at least one call is assessable. Absent or wholly unresolved populations are unavailable. |
| Documentation | A root README with at least 40 alphanumeric characters earns 4, with 3 each for usage or installation guidance and test or contribution guidance. Commands, Python examples and guide references supply line evidence. A badge, feature claim or heading alone earns no guidance points. Missing README earns zero. Unreadable input is unavailable. |
| Dependency Management | Only unconditional runtime requirements with an assessable check contribute. Start at 10. Plain HTTP and exact advisory matches cap at 2, an incompatible lock at 4, and a mutable direct reference at 6. Apply the lowest cap once. No applicable check means unavailable. |

Statement and MI ladders interpolate linearly. The weakest fifth (rounded up)
receives 40% weight and the remainder 60%. A singleton receives full weight.
Scores round half up to one decimal. Findings explain aggregate inputs and never
deduct twice. Project measurements are retained under `architecture.projectMetrics`
and bound to the selection and invocation. The reader checks their consistency
and replays scoring offline. It cannot authenticate a rewritten artifact.
Historical 0.15.0, 0.16.0, 0.17.0, 0.18.0, 0.19.0, 0.20.0, 0.21.0, 0.22.0, 0.23.0, 0.24.0, 0.25.0 and 0.26.0 evidence retains its original policies. Start a fresh baseline for 0.27.0.

## Async helper applicability

From 0.27.0, [synchronous client calls](ASYNC_SCORING.md) include selected
Requests, HTTPX and PostgreSQL operations with import or constructor evidence.

From 0.26.0, the catalogue includes synchronous temporary file and
directory creation and `os.path.realpath`. The same execution context,
documented intent and affected-body rules apply.

From 0.25.0, direct instance field calls can use a unique initializer
assignment to identify a collection method or reach a selected same-file
helper. A source link alone carries no penalty.

From 0.24.0 the [async review](ASYNC_SCORING.md) recognizes bounded
AnyIO worker dispatch, additional built-ins and explicit local async
declarations. It separates distinct source calls from unresolved paths
and reports bodies without an unresolved eager path. The score still
uses the rate of eligible bodies with a scored blocking signal.

From 0.19.0 the bounded helper search includes direct `self.method()` calls
to a unique undecorated synchronous method declared in the same class.
This includes methods declared later in the class. The existing depth limit,
execution context, intent exclusions and per-async-body ladder still apply.
Shadowing, visible writes to the receiver method, custom attribute lookup,
inherited-only methods and ambiguous bindings supply no inferred target.
A source link cannot establish runtime dispatch. Report affected bodies,
eligible bodies and bodies with unresolved paths together. Unknowns incur
no deduction.

From 0.20.0 the [blocking catalogue](ASYNC_SCORING.md) includes synchronous
filesystem calls. Report `ownersWithUnresolvedEagerPaths` separately from
`ownersWithUnresolvedPaths`. The latter also includes deferred work and
callbacks. Neither count measures the number of blocking operations.

## Architecture import scope

From 0.23.0 the scored unit for outside imports is the top-level Python
import name. For example, three Starlette modules count as one outside
dependency in FastAPI. Three FastAPI modules still count separately.
Derive local roots from selected production paths, allowing a leading
`src/`. Resolve leading dots against the importing file when possible
so equivalent local spellings count once. Keep relative names distinct
when the package boundary is uncertain. This heuristic can group omitted
local code or separate a distribution spanning multiple import roots.

`architecture.projectMetrics.modules[].imports` keeps the original targets.
`architecture.importReview` shows raw and counted fan-out, local targets
and outside roots for every module with more than ten raw imports. Only
counts above ten after grouping produce findings. The hotspot-rate and
peak-severity formula stays unchanged. Earlier versions use raw spellings.

## Documentation applicability

Use the first matching line for each signal in `documentation.signals`.
Recognized forms include package installation commands, interactive imports,
imports in fenced Python examples, test commands and relevant Markdown or
reStructuredText guide references. From 0.23.0 an indented Python example
under a reStructuredText code, code-block or sourcecode directive also
supplies usage evidence. Keep the first import line, skip directive options
and stop at the first nonblank dedented line. A guide reference supplies
direction only.
The analyzer does not fetch links, execute examples or verify their accuracy.
It ignores HTML comments, image badges and lines longer than 4,096 characters
when collecting guidance. Earlier profiles used a keyword match.

From 0.21.0, a resolved call to another async implementation links to
that implementation's own row. Only synchronous helper paths propagate
blocking observations to the caller. The [receiver rules](ASYNC_SCORING.md)
also cover a unique local assignment from a plain class in the same file.
A link identifies a declaration. It cannot prove runtime dispatch or
whether a coroutine is awaited. The owner-rate ladder stays the same.

From 0.22.0, selected code can follow a method on one directly imported
base class. The same owner counting and documented-intent rules apply
across the file boundary. See [inheritance limits](ASYNC_SCORING.md).

## Testing applicability

This partial dimension measures how often selected test definitions contain
a recognizable check. It cannot establish breadth of production coverage,
execution, passing outcomes or the quality of expected values. Even a small
suite can have a high score. Always report the population alongside it.

- Inspect test-named files and explicit test paths. Exclude recognized pytest
  fixtures, disabled modules/classes and pytest-style classes with constructors.
  Recognize test-prefixed functions and methods in Test-prefixed classes,
  TestCase-style classes and local subclasses. Count a parameterized definition
  once. Unresolved inherited tests and custom discovery can be missed.
- An unconditional skip or placeholder stays in the denominator at zero.
  Dynamic skip conditions are reported separately. Trivial literal assertions
  and simple self-comparisons supply no check. Each active case earns two
  points, with eight more for at least one recognized check.
- Checks include nonconstant asserts, unittest assertions, mock checks,
  pytest exception/warning contexts and selected browser expectations.
  Follow up to two direct calls into selected test helpers, including local
  functions, self methods and named imports. A conditional raise in a traced
  assertion or expectation helper is a check signal. A helper name alone
  earns no credit. No runtime dispatch or arbitrary data flow is inferred.
- Each case records its check kind and, for a delegated check, the selected
  helper location. A smoke test can intentionally rely on completion. An
  unrecognized check warrants review, not a conclusion about test correctness.
- Missing test files in an unfiltered project score zero. A single-file
  analysis, filtered selection with no tests, incomplete discovery, test
  files without supported cases or only conditional tests are unavailable.
  Coverage and CRAP reports remain independent of this score.

## Security applicability

The collector uses lexical import scopes, including aliases and direct local imports.
Each site carries its API, rule, line, column, status and reason. The summary
counts a flagged site among assessed sites. Unresolved sites are separate.
An import spelling cannot establish the package actually loaded at runtime.

- Supported subprocess calls flag a nonliteral command with an explicit shell.
  `os.system`, `os.popen` and `asyncio.create_subprocess_shell` imply a shell.
- Selected module-level Requests and HTTPX calls and HTTPX client constructors
  flag explicit `verify=False`. SSL context constructors distinguish default
  contexts from `_create_unverified_context`.
- PyYAML safe and unsafe loaders include the explicit `Loader` argument on
  `load` and `load_all`. Other loaders and ambiguous bindings remain unresolved.

The catalogue does not follow arbitrary object receivers or runtime data flow.
An observed option warrants review and cannot establish exploitability.

## Dependency applicability

The pinned [PyPA packaging 25.0 wheel](https://pypi.org/project/packaging/25.0/)
ships unchanged with its license files. The SHA-256 is
`29572ef2b1f17581046b3a2227d5c611fb25ec70ca1ba8554b24b0e69331a484`.
The isolated interpreter reads the wheel directly. No project install or network access is needed.

Scan static `project.dependencies` and, for a project without that metadata table,
multiline `setup.cfg` declarations under `[options] install_requires`. Keep extras,
dependency groups, group include edges and build requirements separate. Do not
expand group includes into runtime dependencies. Retain markers without
evaluating them against the host. Unsupported or dynamic metadata stays unavailable.
A bare name, a version constraint alone and an empty list earn no credit.

Recognize full 40-hex Git revisions on Git URLs and SHA-256 fragments on HTTPS
archives. Do not retain direct URLs. For registry packages, inspect adjacent
`uv.lock` (version 1), [Poetry](https://github.com/python-poetry/poetry/blob/2.2.1/poetry.lock)
(`poetry.lock` 2.1) or [PyPA](https://packaging.python.org/en/latest/specifications/pylock-toml/)
(`pylock.toml` 1.0). Multiple recognized files leave lock evidence unavailable.
Poetry needs an unconditional, nonoptional main-group record. Only static
project or setup.cfg declarations enter the inventory. Legacy Poetry
dependency tables are outside scope. Pylock records require distribution
artifacts and exclude environment-specific locks, markers, VCS, directory
and direct archive sources. These are bounded metadata checks without
artifact downloads, hash verification or complete format validation.
Only an explicit PyPI simple index can join an advisory snapshot.
The lock receipt records filename, content digest and record count.
A unique unconditional registry version can be
checked against a declared specifier. Missing, conditional, multiply resolved
and unsupported lock entries do not establish a binding. This is a direct
constraint check with prereleases allowed, without transitive resolution,
environment selection or any requirement to ship a lockfile.

### Optional offline advisories

Pass `--advisories-json <path>` to the CLI or `--python-advisories-json <path>`
to the skill. Supply a trusted, dated JSON snapshot. This synthetic example
shows one explicit observation and one checked version with no reported IDs.

```json
{
  "schemaVersion": 1,
  "ecosystem": "PyPI",
  "asOfUtc": "2025-01-01T00:00:00Z",
  "packages": [
    { "name": "example", "version": "1.0", "ids": ["TEST-001"] },
    { "name": "example", "version": "1.1", "ids": [] }
  ]
}
```

Only an exact normalized package and version from a unique public PyPI lock
record can inherit those IDs. A private registry never inherits observations
by name. Missing snapshot entries remain unknown. The report preserves the
input digest and observation time. An invalid supplied snapshot fails analysis.
Treat snapshot age and source trust as review context. The score does not
establish current package health, compatibility, freshness or freedom from vulnerabilities.
