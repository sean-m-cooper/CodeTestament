# CodeTestament Rust

Rust adapter 0.1.0 is bundled in npm `codetestament@0.8.0`.

```sh
npm exec --yes --package=codetestament@0.8.0 -- codetestament-rust --project Cargo.toml --scorecard-output evidence.json
```

`codetestament-rust --project Cargo.toml --scorecard-output new-evidence.json`
analyzes a crate or workspace. Requires Node 20+ and Cargo supporting the target
manifest. The bundled syn 2.0.110 WebAssembly parser does not build the target,
execute tests/build scripts/procedural macros, or load target code. Cargo metadata
runs offline without dependency resolution, outside the target's configuration
directory. No target lockfile is generated. Rust 2021/2024 syntax is supported.

All nine dimensions have scoped policies; missing populations or dependency
evidence remain unavailable. [SCORING.md](SCORING.md) documents formulas and limits.
Pass `--dependency-metadata` to invoke separately installed `cargo-audit` against
the existing Cargo.lock. This may fetch RustSec data. Private/git dependencies
remain unassessed. No target dependency or audit-tool installation is performed.

Output is schema-v3 evidence with fresh run/audit IDs, source digests, exclusive
populations and replayable decisions. Existing files are never overwritten.
Inspect, compare, gate and export SARIF using `codetestament-evidence`.

## Build

Requires a working Rust toolchain with its platform linker. Installed users do
not compile the analyzer: npm ships the compiled WASM parser and policies.

```sh
rustup target add wasm32-wasip1
cargo test --locked --manifest-path analyzers/rust/Cargo.toml
npm ci --prefix analyzers/javascript-typescript
npm test --prefix analyzers/javascript-typescript
```

`CODETESTAMENT_RUST_TOOLCHAIN` optionally selects a local build toolchain, such as
`stable-x86_64-pc-windows-gnu`. It affects the analyzer build only.

References: [syn](https://docs.rs/syn/2.0.110/syn/),
[Cargo metadata](https://doc.rust-lang.org/cargo/commands/cargo-metadata.html),
[cargo-audit](https://github.com/rustsec/rustsec/tree/main/cargo-audit).
