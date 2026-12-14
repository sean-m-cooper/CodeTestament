# CodeTestament plugin 0.5.0

The scorecard skill now discovers Cargo.toml and uses Rust adapter 0.1.0 from
`codetestament@0.8.0`. The same npm default supplies JS/TS and Python adapter 0.15.0.
.NET remains on `CodeTestament.Scorecard@2.4.6`; Python Error Handling stays unscored.

Update CodeTestament through your plugin marketplace and reload the host. Existing
exact repository pins remain authoritative. To analyze Rust, select a Cargo.toml
or ask for the Rust ecosystem. Cargo is required; target code is not built or run.

Rust has nine scoped scoring policies. The skill reports actual scored counts,
macro/cfg limitations and unavailable evidence. In particular, Security assesses
unsafe-boundary rationale, Testing uses static signals, and Maintainability is
a syntax MI proxy. These are not comprehensive security, passing-test, runtime
performance or cross-language comparability claims.

Optional RustSec assessment requires cargo-audit and an existing supported lockfile.
Missing/private/failed dependency evidence stays unavailable. Historical evidence
is preserved; create both sides of a baseline with matching versions and settings.

Registry verification covers all four ecosystems from empty caches, including
Rust's nine scores, packaged WASM, distinct run IDs and absence of target build
output. The canonical skill remains in this repository; ai_tools references its
exact release commit rather than copying the implementation.
