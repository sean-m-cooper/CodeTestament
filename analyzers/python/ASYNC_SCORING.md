# Python Async/Blocking Usage scoring study

## Python 0.27.0 synchronous HTTP and PostgreSQL calls

Use a fresh baseline for `python-scoped-nine-v12`. Report the matched API,
the async function and any synchronous helpers on the path. A synchronous
API can block even when the caller writes `await`. This check cannot measure
latency, confirm network traffic or determine whether a branch ran.

- Requests and HTTPX cover `request`, `get`, `post`, `put`, `patch`, `delete`,
  `head` and `options` on the module or a known synchronous Session or Client.
  The client methods also include `send`. Construction alone carries no penalty.
- Psycopg 3 covers `connect`, including `Connection.connect`, plus connection
  `execute`, `commit`, `rollback` and cursor `execute` and `executemany`.
  Psycopg 2 covers only direct `connect` with at most one positional argument
  and no explicit async option, connection factory or argument unpacking.
  A `conditional-driver` binding is unscored. Callback references to
  `psycopg2.connect` leave the connection mode unknown.
- The analyzer uses lexical import spelling and follows inline construction,
  a unique direct local assignment or a direct synchronous `with` binding.
  A method name or parameter annotation alone gives no credit or deduction.
  AsyncClient, AsyncConnection, generic ORM methods and unresolved receivers
  are outside this catalogue. Custom transports may avoid network access.
  Worker callbacks stay excluded. Arguments evaluated before dispatch can count.

## Python 0.26.0 filesystem calls

Start a fresh baseline for `python-scoped-nine-v11`. The catalogue adds
`tempfile.mkstemp`, `mkdtemp`, `TemporaryFile`, `NamedTemporaryFile` and
`TemporaryDirectory`. Constructing a `SpooledTemporaryFile` alone does
not establish disk access. The catalogue also recognizes `os.path.realpath`,
which can query filesystem metadata when resolving links. This matches
the existing treatment of `pathlib.Path.resolve`. Pure path manipulation
such as `os.path.join` and `normpath` stays outside the catalogue.

Report the execution context and any visible branch condition. A call
while constructing an exception message can count even when the normal
path offloads its work. A match establishes neither frequency nor latency.
Passing the function to a recognized worker keeps the callback excluded.
Calling it in an argument evaluates it before dispatch.

## Python 0.25.0 instance fields

Start a fresh baseline for `python-scoped-nine-v10`. The helper review
can trace a direct `self.field.method()` through a unique assignment in
a plain class's `__init__`. The trace's `field` records the initializer
owner ID, assignment span, receiver spelling and constructed type.
Report the two reasons separately under
`helperReview.summary.populations.production.resolution.identifiedEagerPathsByReason`.

- `instance-field-collection` identifies a supported operation on a
  built-in value, deque, defaultdict or OrderedDict. Arguments still
  execute in their own context.
- `instance-field-method` links a plain class constructed in the same
  file. The bounded search follows synchronous helpers. An async method
  retains its own observations.

Injected values, indirect factories, competing writes, inherited classes,
custom attribute access and deeper chains stay unresolved. Treat links as
source evidence. Runtime mutation and external overrides remain possible.
The owner-rate ladder and treatment of unknowns are unchanged.

## Python 0.24.0 worker dispatch

Start a fresh baseline for `python-scoped-nine-v9`. A relative import of
AnyIO's own `to_thread` module can now produce `relative-worker-dispatch`
when the selected package and worker delegation match. Keep callback
references separate from eager argument calls. A dispatch match cannot
establish that a worker ran or that the callback was safe.

The helper review marks selected unshadowed built-ins, literal methods
and methods on uniquely assigned local values as `identified-call`.
The underlying lexical call review stays intact. These targets may
invoke application code, including iterator and conversion hooks.
A class-qualified async class method or static method and a later
module-level async function can link to a selected declaration in the
same file. Its body keeps its own score. Decorators other than a recognized
method descriptor, rebinding and ambiguous receivers prevent those links.

### Reading uncertainty

Use `helperReview.summary.populations.production.resolution`. Count each
async body once for `bodiesWithoutUnresolvedEagerPaths`. Count all eager
unknown paths and deduplicate their final call IDs for distinct source
calls. A shared helper can produce many paths to a single call. The
context histogram includes unresolved callback references and deferred
generator bodies separately. Direct worker calls count only dispatch
syntax in the measured body. The identified-path histogram counts
declaration links and the additional built-in targets, including links
inside synchronous helpers. It excludes ordinary lexical import matches.
No count implies runtime coverage or adds a scoring adjustment.

## Python 0.23.0 relative imports

Follow one explicit module-level relative import to an undecorated function
in the same selected population. A direct alias such as
`from ..tasks import save as persist` and a verified sibling module such
as `from . import tasks` followed by `tasks.save()` can both identify a
target. The latter requires a selected package initializer without a
competing binding. Preserve caller context and report `relativeFunctionLinks`
separately. Async bodies own their own observations. Re-exports, ambiguous
modules, shadowed bindings and general constructor dispatch stay unresolved.

## Python 0.22.0 inherited receivers

A direct `self` or `cls` call can follow one explicit `from module import Base`
into a selected file in the same population. Relative imports and aliases
are supported. The derived class must have a single base and no local
binding for that method. The target must be a plain root class.
An `inherited-method` link records the receiver spelling, import line,
module, relative level, base class and target owner. The reader checks
the file path and owner chain. It cannot prove runtime dispatch.

Synchronous paths retain the depth limit and source-level explanations.
An async target owns its own score. Further virtual dispatch from an
inherited helper stays unresolved because a subclass could override it.
Ambiguous modules, detected mutations, multiple bases and custom
decorators also block inference. No target code is imported.

### Reading uncertainty

Use `performanceAsync.helperReview.summary.populations.production` for
`inheritedMethodLinks`, `unresolvedPathsByKind` and the eager subset
`unresolvedEagerPathsByKind`. Each unresolved path has one kind and a
more specific reason. Following a synchronous helper can expose additional
unknowns even when the original call now has a known target.

| Kind | Interpretation |
| --- | --- |
| parameter-dispatch | The caller supplies the callable or receiver. |
| dynamic-expression | A computed callable, callback expression or virtual dispatch needs more context. |
| analysis-boundary | A depth, recursion, generator, decorator, selection or source-order guard stopped traversal. |
| unresolved-local | A local value or member lacks a supported target. |
| imported-reference | A callback has an import spelling outside the blocking catalogue. |
| ambiguous-binding | A binding cannot be uniquely established or another conservative guard applies. |

`otherEagerImportsByScope` separately counts direct eager `other-import-call`
sites on the async bodies. Compare their top-level spelling with analyzed
file and directory names, including the conventional `src/` layout.
`outside-selected-roots` may include standard library, third-party and
omitted project code. This is a scope hint only. No uncertainty bucket
changes the score or establishes safe execution.

## Python 0.21.0 receiver resolution

A direct lexical reference or a matching method on `self` or `cls` can
identify a selected async body. The terminal `async-owner-link` trace
records its `targetOwnerId`. The analyzer stops there because the target
already has its own row. Count these links under
`performanceAsync.helperReview.summary.populations.production.asyncOwnerLinks`.
A link can occur in a callback position and does not imply an await.

- Accept plain instance methods, matched built-in `@classmethod` methods
  and unshadowed built-in `@staticmethod` targets. Require a unique
  declaration on the receiver's class and reject custom decorators,
  ambiguous bindings and detected method replacements.
- For `worker = Worker()` followed by `worker.save()`, require a unique
  earlier local assignment and a plain module-level class in the same file
  without bases, custom metaclass, decorators or `__new__`. Keep a link
  to the construction call. This does not evaluate constructor side effects.
- Keep direct imports of thread helpers and `sync_to_async` identifiable
  when unrelated reflective writes target only function-local names
  without import bindings. Namespace mutation and ambiguous imports still
  prevent resolution. Eager argument evaluation remains separate.
- Retain unresolved paths for injected callables and receivers, missing
  members and dynamic dispatch. A method name alone cannot establish
  blocking behavior. These paths incur no penalty.

## Python 0.20.0 filesystem detection

The initial study below documents the seven original calls and scoring
ladder. The current adapter keeps that ladder and adds the catalogue in
`async_usage.FILESYSTEM`. Each run retains the exact names under
`performanceAsync.review.configuration.blockingCatalogue`.

- Detect unshadowed `open`, explicitly imported file operations in `builtins`,
  `io`, `os`, `os.path` and `shutil`, and selected `pathlib.Path` operations.
  Imports can use aliases. Distinct unaliased imports of a package and its
  submodules can share the same root after both imports.
- Recognize a direct `Path(...)` receiver or a unique prior simple local
  assignment from that constructor. Unknown receivers, reassigned variables
  and arbitrary `.read()` calls cannot establish filesystem access. Pure
  path operations such as `os.path.join` receive no deduction.
- Follow direct `cls.method()` calls between uniquely declared methods with
  matching unshadowed `@classmethod` decorators in the same class. Inherited
  targets, custom decorators and rebound receivers stay unresolved.
- Direct arguments run before dispatch. Passing `os.stat` into a recognized
  thread helper is excluded. Calling `os.stat(path)` in the argument list
  supplies eager evidence. Keep the existing exclusions for declared intent
  and deferred work. A static match cannot determine actual latency.
- A small set of unshadowed built-ins gets a distinct call category. This
  identifies the callable only. It cannot establish the behavior of user
  code invoked through it. Unresolved paths are reported by execution
  context and as distinct async bodies with at least one eager unknown.
  Unknowns do not affect the numerator. Production async bodies continue
  to count once in the denominator.

## Original scoring study

Policy `python/async-blocking-owner-rate-v1` implements a standalone numeric score
over the existing [async helper evidence](BEHAVIOR_REVIEW.md). It measures detected
blocking usage in selected production async implementations. It does not measure
latency, throughput, appropriate concurrency, or the correctness of a business
decision.

Python adapter **0.15.0**, ruleset `python-2026-10-28-async-scoring-v1`, now packages
this policy at `dimensions.performanceAsync`, with `helperReview` and `asyncScoring`
reports supporting the dimension score. The standalone report keeps its study
producer and scope; the enclosing dimension supplies the versioned scorecard
contract. Method Complexity is unchanged; Error Handling remains unscored.

The canonical validator checks identities, source/selection hashes, bounded path
structure, root-call references, classifications and contribution accounting. It
recomputes the owner-rate score and rejects inconsistent supplied scores. It does
not independently reparse Python during historical import or authenticate source
claims: a coherently rewritten source report is outside those integrity guarantees.
Source analysis itself regenerates and verifies the measurements before scoring.

Current aggregates use only available dimension scores and must be labeled partial
assessment, at most 2/9 dimensions scored. Historical 0.14.0 and earlier evidence
keeps its original contract. Compatible 0.15.0 runs can compare/gate; incompatible
versions, policies, scopes and selections cannot. The npm archive remains a local
development delivery, not a published Python release.

## Population and ladder

Let N be the number of distinct selected production `async def` implementations,
including async generators. Let B be the number of those owners with at least one
non-excluded blocking-catalogue observation in its eager execution context.
Each owner contributes once to B and once to N, regardless of call or path count.
Ordinary synchronous functions cannot dilute the denominator. Selected test,
support, and generated owners retain observations but do not enter either count.
Declaration-only exclusions remain those of source selection. Nested async owners
count separately; their bodies never count against their enclosing function.

| Affected owner rate | Score |
| --- | ---: |
| B = 0 or below 1% | 10 |
| Below 2% | 9 |
| Below 5% | 8 |
| At most 10% | 6 |
| At most 15% | 4 |
| At most 20% | 2 |
| Above 20% | 0 |

The accepted JS/TS owner-rate bands supply the product-policy baseline. Exact
integer cross-products choose the band; rounded percentages never choose it.
Zero eligible owners means **unavailable**, not 10. A small population can score
0 for one affected owner. Below 1%, a 10 can still contain scored observations;
always show B and N. These thresholds are coaching policy, not empirical defect
prediction or evidence of score equivalence between languages.

All selected production async implementations enter N, even if they currently do
no awaiting or delegate to another async function. This is a declared-async
population, consistent with the existing Python ownership inventory. It is not a
measurement of actual suspension, nontrivial workloads, or reachable functions.
Changing eligibility later requires another policy rather than silent retuning.

## Scored observations and exclusions

The seven existing import spellings are the complete initial catalogue:
`time.sleep`, `subprocess.run`, `subprocess.call`, `subprocess.check_call`,
`subprocess.check_output`, `os.system`, and `urllib.request.urlopen`.

Direct calls and supported eager same-file synchronous helper paths qualify.
Repeated helper calls affect their async root once. Two async roots using the same
helper affect two owners; `distinctScoredSourceCalls` separately deduplicates the
shared blocking expression. Synchronous helpers never become extra denominator
credit. No severity weighting or additional per-call deduction is applied.

Recognized thread-helper callbacks, wrapper callback references, and deferred
generator work remain observations without deductions. `to_thread(work())`
evaluates `work()` eagerly and does not receive a callback exemption. A generator
expression's first iterable retains eager context. Creating a synchronous
generator or coroutine does not prove execution of its body. Sequential awaits,
throttling, and missing concurrency are not scored hazards.

Import spelling is not authenticated runtime identity. The existing binding and
helper vetoes apply, including shadowing, mutation, ambiguous decorators, source
order, same-file scope, and the three-edge helper limit. Arguments and conditions
are not evaluated; unreachable syntax or zero-duration sleep can remain a signal.
Receiver calls, cross-file helpers, arbitrary callbacks, CPU-heavy work, and
non-catalogue APIs remain outside detection. No automatic rewrite is prescribed.

## Documented choice

`adjacent-simple-statement-declared-blocking-prose-v1` retains qualifying comments as
`documented-choice` observations without deductions. It checks each call along
the eager path, so a rationale at one async call site applies only to that path;
a rationale on the blocking statement in the shared helper applies to every
observed path through it.

A comment must be an actual Python comment token immediately above a simple
statement at the same indentation, or trailing its final line. The statement can
be a call expression, assignment, return, raise, or assertion. Multiple statements
on a line, one-line compound suites, declaration boundaries, intervening statements,
blank lines, and comments attached to an enclosing branch do not inherit intent.
Multiline statements and Python's UTF-8 AST columns are handled explicitly.

The prose must contain `blocking`, `synchronous`, `sync-over-async`, or `sleep`,
and an intent word: `intentional`, `intentionally`, `deliberate`, `deliberately`,
`required`, `necessary`, or `unavoidable`. It must have at least two alphabetic
words. Tool directives, TODO/FIXME/HACK/XXX markers, and text that parses as Python
code do not qualify. Caution words (`not`, `never`, `avoid`, `remove`, `replace`,
`shouldn't`, `mustn't`, `unnecessary`) withhold automatic exclusion. For example,
"Blocking should be avoided" is a warning, not an exemption. The conservative
caution rule can also withhold valid explanations such as "Blocking is required
because the device does not support async"; rewriting the local declaration to
"Synchronous operation required by the device protocol" makes intent explicit.
This is a deterministic documentation convention, not natural-language verification
that an explanation is adequate. General docstrings and strings that
look like comments do not qualify. No Python CMAI annotation syntax is introduced
by this study.

```python
async def run():
    # Synchronous operation required by the device protocol.
    time.sleep(1)
```

The observation and rationale remain visible. The score trusts the declared
choice without judging its business justification or claiming the call is safe.

## Unknowns and availability

Unresolved paths remain attached to every owner and summarized by reason, along
with `ownersWithUnresolvedPaths`. They receive no deduction and are not classified
as nonblocking or correct. Owners with unresolved paths remain in the declared
async population; removing them would select a different denominator and could
inflate or distort the affected rate. These counts are not semantic-analysis
coverage percentages. Even an imported non-catalogue call can have unknown
behavior without producing an unresolved helper path.

A 10 means the observed affected-owner rate falls in the top band of this narrow
catalogue. It does **not** certify excellent or safe async code. Report unresolved
counts and the limited scope beside any score, especially for a zero-match
codebase. Neither the absence of catalogue matches nor passing curated tests
establishes recall across real Python applications.

An incomplete parse, stale/tampered helper evidence, source mismatch, or exhausted
global traversal/index budget withholds the score and all contribution rows.
The existing helper-depth limit retains an explicit unresolved path. The new
comment/source index is capped at 1,000,000 AST nodes across files needed for
candidate classification; helper budgets remain unchanged. All prior evidence is
regenerated against source and compared before scoring. Selection, policies,
configuration fingerprints, source digests, and run/audit IDs bind the result.
These integrity checks do not authenticate externally edited files or lock a
concurrently changing filesystem.

## Run and validate

Python 3.12, standard library only; target code is never imported or executed:

```powershell
py -3.12 analyzers/python/async_scoring.py E:/repos/project --output TestResults/async-score.json
py -3.12 -m unittest discover -s analyzers/python/tests -p test_async_scoring.py -v
py -3.12 analyzers/python/async_scoring_corpus.py --repos E:/repos --baseline TestResults/python-async-adapters-package-2026-10-24/final --helpers TestResults/python-behavior-review-final-2026-10-24 --output TestResults/async-scoring-new
```

The scoring CLI accepts the existing selection flags and optional UUID run/audit
IDs. It requires a new output JSON file with an existing parent, or writes to
stdout. Complete reports, including empty populations, exit 0; incomplete reports
and invalid invocations exit 2. This output is not a v3 scorecard or a gate input.

The corpus runner verifies clean pinned revisions before and after each run,
exact original source facts, and exact prior async/helper evidence apart from
fresh invocation IDs/timestamps. It records implementation hashes, contribution
hashes, and uncertainty alongside scores. It does not rerun target tests or alter
corpus source. Unit tests cover exact thresholds, positive/negative execution
contexts, intent boundaries, populations, shared-helper deduplication, budgets,
source drift, tampering, and CLI output preservation.
