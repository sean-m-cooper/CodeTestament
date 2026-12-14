# Rust 0.1.0 development validation

Local validation on 2026-12-09, based on master `0a8c3d2`, in the isolated
`codex/rust-support` branch. Rust adapter 0.1.0 is bundled in the local npm 0.8.0
candidate. Neither this candidate nor a new skill default has been published.

## Implemented boundary

Cargo crate/workspace selection, nine scoped scoring policies, exclusive body
ownership, schema-v3 evidence, run/audit identity, portable configuration
fingerprints, replay validation, compatible baseline gates and SARIF are wired
through the installed package and scorecard skill. The parser is syn 2.0.110,
compiled to WASI and shipped with its dependency license notices. Runtime users
need Node and Cargo, without compiling the analyzer or the target project.

The [scoring policy](../../analyzers/rust/SCORING.md) defines populations,
formulas and exclusions. These are initial product decisions, not statistical
calibration or proof that the nine dimensions are comparable across languages.
Macro expansion, compiler type resolution, runtime behavior and coverage are
outside this Rust adapter's scope. In particular, Security measures rationale
at unsafe boundaries; it is not an application-security or memory-safety audit.

## Checks

- Broad analyzer suite: 294 tests passed across 18 files. After the final Rust
  rationale/population refinements, all 16 focused Rust tests passed again.
- Native Rust parser: seven tests passed, including exclusive ownership,
  Unicode/raw strings, safety-documentation requirements and consuming a safety
  explanation at one boundary after intervening setup statements.
- Shared source-facts conformance: eight checks passed with actual Rust,
  Python and TypeScript producers.
- Six frozen JS/TS calibration fixtures passed. Only the package version changed
  in the JS/TS baseline; existing scores and labeled findings did not change.
- Installed package smoke passed: command shims, shipped Rust WASM/policy/licenses,
  JS/TS analysis, pnpm inventory protection, inspection, comparison and SARIF.
- Installed skill: 16 .NET/JS integration checks passed; 22 Python integration
  checks passed, including explicit coverage collection. The Rust integration
  passed on the final archive, checking nine actual scores, discovery, nested
  workspace selection without `.git`, new run IDs, gates and tamper rejection.
- The Rust fixture's hostile build script was never executed. Neither a target
  Cargo.lock nor a target build directory was generated.
- Isolated plugin export verified 101 tracked files and 21 offline checks.
  Package-selection tests (five) and the skill-creator validator passed.
- Windows host: Node 24.22.2; Rust 1.100.1 GNU toolchain; cargo-audit 0.23.0.
  CI is configured for its existing Linux/Windows and Node 20/22 matrices, but
  those remote jobs have not run for this uncommitted candidate.

Earlier broad runs hit existing five-second CLI timeouts under host load; the
successful broad run used a 30-second per-test limit. An initial concurrent corpus
run exhausted available host virtual memory; sequential reruns completed. The
Python collection fixture initially used an interpreter without coverage.py;
the passing rerun explicitly selected the existing coverage environment.

## Corpus observations

The source repositories were cloned to `E:/repos` and remain clean. Their code,
tests, build scripts and procedural macros were not executed. Whole workspaces
were selected, including their written cfg alternatives.

| Project | Source revision | Production bodies | Run ID |
| --- | --- | ---: | --- |
| Serde | `0233d417233589e5429d6235cacdb93d738d543a` | 1,252 | `92718126-5ed3-4e68-a4ae-8a83574b2358` |
| Tokio | `b1ad42971fd0ea99fbb189127131d7a38d7dd0d5` | 5,244 | `5b094aa2-2e3a-4a06-bc52-48fb86f0f6ce` |
| Rust collector | this uncommitted candidate | 72 | `302caa02-5178-4837-afe3-28a378fe14b9` |

| Scoped dimension | Serde | Tokio | Collector |
| --- | ---: | ---: | ---: |
| Architecture: import concentration | 8.6 | 5.7 | 10 |
| Complexity & Decomposition | 7.8 | 8.7 | 9.1 |
| Testing: static signals | 8 | 9.3 | 10 |
| Security: unsafe rationale | 5 | 6.5 | 10 |
| Error Handling: unexplained panic paths | 9 | 9 | 10 |
| Documentation: discoverable guidance | 4.8 | 7.9 | 7 |
| Dependency Management: locked graph/RustSec | unavailable | unavailable | 10 |
| Async/Blocking Usage: direct recognized calls | unavailable | 10 | unavailable |
| Maintainability: syntax MI proxy | 8.1 | 8.2 | 7.7 |

Serde and Tokio have no checked-in Cargo.lock at these snapshots. The analyzer
retains that dependency gap rather than creating a lockfile or a clean score.
Serde and the collector have no eligible production async owners. Tokio has
238 eligible async owners with no recognized direct blocking calls; unresolved
helper/receiver calls remain outside that conclusion.

Corpus review produced regression fixes: exclude Cargo bench targets outside
conventional directories, avoid classifying `std::fs::DirBuilder::new()` as I/O,
honor enclosing unsafe contracts and safety explanations preceding setup work,
and reject unrelated comments or raw-string contents as rationale. Tokio retains
177 owners without recognized rationale among 512 owners with unsafe blocks.
Serde retains one among two. These are documentation-review leads, not confirmed
security vulnerabilities; a small denominator can produce a low score.

The live RustSec check found advisories in the collector's initial serde_json
1.0.145 pin. Updating it to 1.0.157 removed the reported advisories; the final
selected graph assessment is available and scores 10. This is a dependency
observation at collection time, not a lasting absence-of-vulnerabilities claim.

Local evidence is under `TestResults/rust-corpus/*-reviewed.json`; those generated
files are not committed. Final npm archive:
`TestResults/rust-package/codetestament-0.8.0.tgz`, SHA-256
`8f9262a811a03726693a9b93ea646f03fbb67425ee516e8e009e38f7b9450cbd`.

## Use the local candidate

From this checkout, after building/packing the candidate:

```powershell
node skills/code-scorecard/scripts/run-scorecard.mjs --repo E:/repos/your-rust-project --ecosystem rust --npm-tool codetestament@0.8.0 --npm-package E:/repos/CodeTestament-rust/TestResults/rust-package/codetestament-0.8.0.tgz
```

Add `--entry-point path/to/Cargo.toml` for a selected member. Add
`--dependency-metadata` only for a connected RustSec assessment with cargo-audit
installed and an existing supported lockfile. Published package defaults remain
.NET 2.4.5 and npm 0.7.0 until a separate verified release/default promotion.

## Release verification — 2026-12-14

The development record above is historical. Rust support was merged in
[PR #35](https://github.com/sean-m-cooper/CodeTestament/pull/35) after the Windows/Linux
CI and package-contract matrices passed. Release tag `js-v0.8.0` identifies commit
`b59a20a7ac2518648ae150101eb7fe788a0db88e`, including current .NET 2.4.6 defaults.
The [npm publishing workflow](https://github.com/sean-m-cooper/CodeTestament/actions/runs/49399580159)
passed and verified `codetestament@0.8.0` on the `latest` channel.

Empty-cache registry verification subsequently passed for .NET 2.4.6, JS/TS 0.8.0,
Python adapter 0.15.0 and Rust adapter 0.1.0. All four produced complete, fresh,
canonically validated evidence under audit `369d8a60-ce26-4f72-832c-0965fac8db55`.
Rust produced nine scored dimensions without creating Cargo.lock or target output;
its run ID was `064a6ad9-56bb-4fdd-a465-9c3acdce8272`. The relocated JS/TS baseline
remained compatible. A separate Python check verified two scored dimensions and
unscored Error Handling under run `26b433cf-f59a-4782-a5bc-af8af36daafe`.

The Python-only check initially encountered stale npm metadata. Its test now
isolates npm's download cache as well as the tool cache, and the fresh rerun passed.
Published tarball integrity:
`sha512-DFZqwhSPjZDXNEM9FYJBjpRw8igFqtuskV7VVbBWkClhP4VgmEFYaavrCEURAFJ9l4fGIbNH6R2WvtEYgJKCKQ==`.

A fresh cargo-audit 0.23.0 query reported zero advisories and no warnings for the
collector lock graph, using RustSec database commit
`65a1036c9f9dd0462391d097dc7c0933d33e7e65`. This remains a time-bound observation.
Plugin 0.5.0 promotes the verified npm release for JS/TS, Python and Rust while
preserving .NET 2.4.6 and all supported exact historical pins.
