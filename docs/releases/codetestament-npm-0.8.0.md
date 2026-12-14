# CodeTestament npm 0.8.0

Adds Rust adapter 0.1.0 with Cargo crate/workspace selection and all nine scoped
scorecard dimensions. The same npm package retains JS/TS scoring and Python
adapter 0.15.0. Python Error Handling remains unscored.

```sh
npm exec --yes --package=codetestament@0.8.0 -- codetestament-rust --project Cargo.toml --scorecard-output evidence.json
```

Node 20+ and Cargo are required. The packaged syn/WASI parser needs no local
compilation and does not build the target, execute its tests/build scripts, or
expand procedural macros. Select a root workspace Cargo.toml for all members or
a nested member's manifest for that crate.

The nine policies cover import concentration, complexity/decomposition, static
test signals, unsafe rationale, unexplained panic paths, documentation discovery,
locked dependency health, recognized async/blocking calls and a syntax MI proxy.
Scores require eligible populations and sufficient evidence. Missing scores do
not become zero or ten. Security's unsafe-rationale score is not a memory-safety
or application-security verdict. Macro expansion and compiler type resolution
remain outside scope; cross-language calibration is not claimed.

Dependency assessment uses an existing supported Cargo.lock. Opt in with
`--dependency-metadata` and separately installed cargo-audit for RustSec data.
Missing/stale locks, private/git sources and failed audits remain unavailable.
Target lockfiles are not generated to manufacture a score.

Evidence includes fresh run/audit IDs, source digests and replayable decisions.
The canonical reader supports inspection, compatible baseline gates and SARIF.
Explanatory comments and substantive safety contracts are honored; unexpanded
macros, tests, support code and generated source have explicit scope boundaries.

JS/TS policy is unchanged, but version compatibility requires regenerating both
sides of a JS/TS baseline comparison with 0.8.0. Preserve historical reports.
The skill/default promotion follows verification of the published package;
exact repository pins require explicit updates. .NET remains independently
versioned at 2.4.6.

See [Rust scoring](../../analyzers/rust/SCORING.md) and the
[validation record](../validation/rust-0.1.0.md) for formulas, corpus observations
and the local/remote validation boundaries.
