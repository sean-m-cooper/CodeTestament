# Rust crate and workspace scorecards

Rust adapter 0.1.0 is available in the local npm 0.8.0 candidate. Use the tested
local archive until publication is verified; do not substitute published 0.7.0.

Select `Cargo.toml` with `--entry-point`, or use `--ecosystem rust`. The root
workspace manifest selects its members; a nested member manifest selects that
crate. Cargo is required for offline metadata discovery. The packaged WASM parser
does not build target code, run tests/build scripts or expand procedural macros.

For a connected dependency assessment, pass `--dependency-metadata`. It invokes
separately installed cargo-audit against the existing Cargo.lock and can fetch
RustSec data. Do not generate a target lockfile or install dependencies just to
recover a score. Missing/stale/unsupported inventory or unavailable audit is a gap,
not a dependency defect. Private/git source health remains unavailable.

Preserve emitted decisions and show the actual scored count. All nine dimensions
have policies, but eligible populations and complete evidence still matter.

- Show both Method Complexity and owned-statement Decomposition components.
  Nested closures and async blocks own their bodies; test/support/generated code
  does not improve production scores. Maintainability is a Rust syntax MI proxy,
  not a Visual Studio measurement or cross-language-equivalent score.
- Explain that source selection includes written cfg alternatives; it is not a
  compiler-selected build. Show macro counts and gaps. Unexpanded macro payloads,
  derives and procedural-macro implementations are outside measured coverage.
- Error Handling concerns unexplained panic/extraction syntax in fallible owners.
  `?` propagation is supported. Respect recorded rationale and expect messages;
  do not judge the business decision. Receiver types/reachability are unresolved.
- Async/Blocking Usage covers recognized direct standard-library calls. Unknown
  helper/receiver calls are not evidence of nonblocking behavior. Do not recommend
  concurrency solely from an await or a high score.
- Security measures rationale at unsafe boundaries, not validity of unsafe code,
  authentication or overall application security. State that scope beside scores.
- Testing is static declarations/assertion signals, not executed/passing tests or
  coverage. Documentation is discoverability, not prose accuracy or API completeness.
- Dependencies use selected lock identities and audit evidence; do not turn a
  deliberate pin or a newer major release into a mandatory upgrade.

The package ships `dist/rust/SCORING.md` with formulas, exclusions and limits.
Use canonical inspection, freshness IDs and compatible baselines as for other
ecosystems. Historical evidence keeps its recorded producer and scores. Rust
policies are initial product decisions and uncalibrated across ecosystems.
