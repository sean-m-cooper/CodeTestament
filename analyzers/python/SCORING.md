# Python scoring, adapter 0.16.0

The `python-scoped-nine-v1` ruleset supports nine partial dimensions.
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
| Architecture | Count distinct static import targets per production module, excluding standard-library spellings, package initializers, future imports, explicit same-name reexports and conventional TYPE_CHECKING blocks. Over 10 is a hotspot. Score 10 − min(6, 12 × hotspot fraction) − min(4, 2 × max(0, peak / 10 − 1)). This measures syntax, not resolved dependencies or responsibility boundaries. |
| Testing | Across recognized pytest and unittest cases, average 8 points for an active body plus 2 for a direct assertion, self.assert… call or pytest.raises/warns. Unconditional skips and placeholders receive zero. No tests in an unfiltered project gives zero. Incomplete test discovery is unavailable. No test execution or coverage claim. |
| Security | Review known top-level import bindings for subprocess calls with shell=True and nonliteral command, requests/httpx with verify=False and yaml.unsafe_load. Zero/one/multiple sites score 10/6/4. No data flow, exploitability or comprehensive security claim. |
| Documentation | A root README with at least 40 alphanumeric characters earns 4, with 3 each for usage/install/examples and testing/contribution terms. Missing README earns zero. Unreadable input is unavailable. |
| Dependency Management | Direct source integrity in an explicit static pyproject.toml project.dependencies array. Plain HTTP direct references cap at 2, mutable direct references at 6, otherwise 10. Recognize SHA-256 archive hashes or full commit IDs. Registry requirements are neutral regardless of version bounds. Missing, dynamic or unsupported input is unavailable. No resolution, vulnerability, freshness, lock consistency or compatibility claim. |

Statement and MI ladders interpolate linearly. The weakest fifth (rounded up)
receives 40% weight and the remainder 60%. A singleton receives full weight.
Scores round half up to one decimal. Findings explain aggregate inputs and never
deduct twice. Project measurements are retained under `architecture.projectMetrics`
and bound to the selection and invocation. The reader checks their consistency
and replays scoring offline. It cannot authenticate a rewritten artifact.
Historical 0.15.0 evidence retains its original two possible scores and needs a
fresh baseline for 0.16.0.
