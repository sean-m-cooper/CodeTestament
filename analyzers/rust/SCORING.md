# Rust scoring and selection v1

Ruleset `rust-2026-12-09-scoped-v1`; adapter 0.1.0. All scopes are partial.
Unavailable is neither zero nor ten. Overall scores use only scored dimensions
and must show the count. These are initial product decisions, subject to corpus
calibration; no cross-language equivalence or defect prediction is claimed.

## Selection

Select all workspace members for root Cargo.toml, or only the explicit nested
member. Parse written .rs files within selected crates. Build output, vendored
code, fixtures, symlinks and unselected nested crates are excluded. Build scripts,
examples, benchmarks and generated files are excluded from production scoring.
Test attributes/cfg(test) bodies are separate. Source is counted once regardless
of target count. Written cfg alternatives form a source union, not a compiled
build. Custom targets outside a crate fail closed. Syntax errors invalidate the
whole assessment instead of manufacturing clean scores.

Functions, methods, trait default bodies, closures and async blocks own statements
and decisions exclusively. Declarations and enum members are not implementations.
Macros are not expanded: payload branches/calls, derive-generated implementations
and procedural macros are outside scope. Macro counts are disclosed. Unreferenced
written source can be included. No compiler reachability or test execution claim.
The shared `population.types` field is zero because this adapter does not collect
a type population; module inventory is recorded separately and is not a type count.

## Policies

| Dimension | Policy and scope |
| --- | --- |
| Complexity & Decomposition | Mean component scores. CC anchors 3/5/10/20/40 map to 10/8/6/4/0; one worst body 40%, remainder 60%. Owned statements 10/20/40/80/160 map to 10/8/6/4/0; weakest ceil(N/5) 40%, remainder 60%. CC starts at 1: if, loops, short-circuit operators add one; match adds arms-minus-one plus guards. Pattern alternatives in one arm and `?` add no penalty. |
| Maintainability | Syntax MI proxy: clamp((171-5.2 ln(V)-0.23 CC-16.2 ln(max(1,statements)))*100/171,0,100). V=max(1,owned-token-count*log2(max(2,unique-owned-tokens))). MI 0/40/60/80/100 maps to 0/2/6/8/10; weakest quintile 40%, remainder 60%. Tokens are owned identifiers, literals and unary/binary operators. Not Visual Studio MI or estimated change cost. |
| Error Handling | min(10-10*affected/eligible, any affected?9:10). Distinct owners with Result-return spelling, `?`, extraction or panic syntax are eligible. Unexplained unwrap/expect/panic/todo/unimplemented spellings are review leads. Receiver types and failure reachability are unresolved. Intent comments and substantive literal expect messages remove the operation's penalty. |
| Async/Blocking Usage | Affected/eligible owners: <1% 10; <2% 9; <5% 8; <=10% 6; <=15% 4; <=20% 2; otherwise 0. Async bodies own direct qualified std blocking calls. Deferred synchronous closures add no penalty. Aliases, receiver calls, helper flows and scheduling are unresolved; this is not runtime performance. |
| Security | min(10-10*undocumentedUnsafeOwners/unsafeOwners, any missing?9:10); no unsafe blocks gives 10 within this scope. Assesses explanatory rationale, not validity or memory safety. No authentication, taint, FFI-signature or credential assessment. RustSec belongs to Dependency Management. |
| Testing | (8*active+2*direct assertion-bearing)/recognized tests; no tests gives 0. Test attributes include tokio::test; ignored and placeholder tests receive no active credit. Custom harnesses/helper assertions/doctests may be missed. Not passing tests or coverage. |
| Documentation | Per selected crate: substantive README >=40 nonformatting characters 4; usage/install/examples 3; testing/contributing 3. Mean crates. Workspace README can document members. Rustdoc counts are informational. Not prose accuracy or API completeness. |
| Architecture | 10-min(6,12*hotspots/modules)-min(4,2*max(0,worstImports/10-1)); threshold 10 distinct implementation use targets per source file. Reexports excluded. Source names are not resolved types or proof of an SRP defect. |
| Dependency Management | Complete selected lock graph: RustSec advisory cap 2; audit warning cap 8; otherwise 10. No external packages needs no network. Cargo.lock v3/v4, reachable package identities and Rust semver requirements. Missing/stale/unsupported graph, private/git sources or unavailable requested audit stay unscored. No penalty for deliberate pins/newer major versions; no upgrade safety or runtime reachability claim. |

Shared population arithmetic uses decimal half-up rounding to one decimal. A
single owner gets full weight. Findings identify policy inputs, not additional
independent deductions. Explanatory comments are accepted without judging the
developer's business decision.
Adjacent explanatory comments and a substantive `expect` message establish intent.
An explicit `SAFETY:` comment can precede setup statements in its lexical block;
it is consumed by the next unsafe boundary and does not excuse later operations.
Safety contracts on an enclosing unsafe impl or a function's safety documentation
are also honored. These syntactic associations cannot prove the explanation correct.

The canonical reader replays decisions from retained measurements. Compare only
matching versions, rulesets, selections, network modes and dimension availability.
Source digests record collected content; configuration fingerprints describe
settings, not content or absolute worktree locations. Preserve historical evidence.
