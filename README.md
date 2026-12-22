# CodeTestament

CodeTestament is a suite of deterministic code analyzers that produce shared scorecard evidence for AI-assisted codebase review.

Its goal is to guide human and AI developers toward better, more maintainable and performant code. Scores express documented product expectations and identify opportunities for improvement; they do not prove defects or replace engineering judgment. The [complexity scoring policy](shared/scorecard-schema/calibration.md#complexity-scoring-product-decision) records the accepted method-CC bands and the distinction between product decisions and their scoring implementation. Real-world usage and developer feedback should inform explicit, versioned policy revisions.

## Run your first scorecard

You need Node.js 20+ and npm. For .NET projects, install the .NET 10 SDK. For Python projects, install Python 3.12.

From the repository you want to assess, install the skill in Codex:

```sh
codex plugin marketplace add sean-m-cooper/CodeTestament
codex plugin add codetestament@codetestament
```

Start a new Codex session in that repository and ask:

> Use the CodeTestament code-scorecard skill to run the scorecard against this repo.

If your agent can write only inside the repository, ask it to pass `--cache .scorecard/cache/tools` to the skill helper and set `npm_config_cache` to an absolute path under `.scorecard/cache/npm` for the run. Allow registry access for the first install.

The report shows which dimensions were assessed and the evidence behind their scores. Each fresh run writes its evidence and inspection under `.scorecard/<ecosystem>/runs/<runId>/`. For the Claude Code marketplace commands and other installation options, see the [skill installation guide](docs/scorecard-skill.md#install-or-test).

## Analyzer outputs

The .NET and JS/TS command-line analyzers write these files by default. Python emits JSON evidence only.

| File | Description |
|------|-------------|
| `.scorecard/<ecosystem>/metrics.csv` | Raw code metrics in the shared CSV shape |
| `.scorecard/<ecosystem>/evidence.json` | Scored evidence across stable quality dimensions |

> **Public releases.** NuGet [`CodeTestament.Scorecard@2.5.2`](docs/releases/codetestament-dotnet-2.5.2.md)
> is the .NET default. JS/TS, Python and Rust use `codetestament@0.9.11`. See the
> [migration guide](docs/codetestament-migration.md) for installation and baseline compatibility.

## Agent skill

The canonical [code-scorecard skill](skills/code-scorecard/SKILL.md) lives in this
repository with its helpers, compatibility manifest, tests and evaluation fixtures.
The `codetestament` plugin packages it for agent hosts; `ai_tools` references a
pinned commit instead of maintaining another copy.

See [skill installation and maintenance](docs/scorecard-skill.md) and the
[scorecard guide](docs/code-scorecard.md). The skill retains its CC BY 4.0 license;
analyzer code remains MIT. Exact repository pins to supported legacy packages
remain honored; unpinned runs use the verified CodeTestament packages.

## Analyzers

| Ecosystem | Location | Package | Status |
|-----------|----------|---------|--------|
| .NET / C# | `analyzers/dotnet` | `CodeTestament.Scorecard@2.5.2` NuGet global tool | Available |
| JavaScript / TypeScript / React | `analyzers/javascript-typescript` | `codetestament@0.9.11` npm package | Nine scoped dimensions; scores uncalibrated |
| Python | `analyzers/python` | `codetestament-python` in `codetestament@0.9.11`; Python 3.12 required | Nine scoped dimensions with Python adapter 0.27.0 |
| Rust | `analyzers/rust` | `codetestament-rust` in npm 0.9.11; Cargo required | Nine scoped dimensions; uncalibrated |

## Shared Contract

The shared scorecard contract is documented in `shared/scorecard-schema`.

The [language adapter contract](shared/source-facts/README.md) separates parser facts from shared scoring mechanics. The [Python adapter](analyzers/python/SCORING.md) supports all nine dimensions. Only scored dimensions enter the mean. Start a fresh baseline for Python ruleset `python-scoped-nine-v12`. See the [Python validation report](docs/validation/python-0.27.0.md) and [five application scorecards](docs/validation/python-applications.md) for results and replay instructions.



Stable dimensions:

- `codeQuality`
- `maintainability`
- `errorHandling`
- `performanceAsync` — displayed as **Async/Blocking Usage**
- `security`
- `testing`
- `documentation`
- `dependencyManagement`
- `architecture`

## .NET Usage

Install the **.NET 10 SDK** and check that `dotnet --version` selects 10.x in your project directory. Then install the tool and pass your solution or project path.

```bash
dotnet tool install -g CodeTestament.Scorecard --version 2.5.2
codetestament-dotnet --solution YourProject.csproj --configuration Release
```

See the [.NET analyzer README](analyzers/dotnet/README.md) for installation, usage, options, filtering, and code-annotation details.

### .NET code annotations

The .NET analyzer recognizes several annotations that affect analysis:

- `// amp-metrics: sync-required` marks an intentionally synchronous method.
- `[FromServices]` prevents action-injected dependencies from inflating class coupling.
- `[Authorize]` and `[AllowAnonymous]` inform security findings.
- Common xUnit, NUnit, and MSTest attributes identify test methods and skipped tests.

See [Code annotations and recognized attributes](analyzers/dotnet/README.md#code-annotations-and-recognized-attributes)
for exact placement, supported spellings, and scoring effects.

## JavaScript / TypeScript Usage

```bash
npm exec --yes --package=codetestament@0.9.11 -- codetestament
```

The JS/TS analyzer supports all nine dimensions. Complexity & Decomposition reports both component scores. Architecture uses the module graph, and Error Handling reports assessed and unresolved handlers. For the optional dependency metadata probe, use `--dependency-metadata`. See the [scoring policy](analyzers/javascript-typescript/SCORING.md) for eligibility and limitations.

## Python

Requires Node.js 20+ and Python 3.12. Install the stable release without changing your project dependencies:

```sh
npm exec --yes --package=codetestament@0.9.11 -- codetestament-python --project ./pyproject.toml --scorecard-output ./python-evidence.json
npm exec --yes --package=codetestament@0.9.11 -- codetestament-evidence --input ./python-evidence.json --inspect-output ./python-inspection.json
```

Use new output filenames for each run. Python, JS/TS and Rust ship in the same stable package. See the [0.9.11 release notes](docs/releases/codetestament-npm-0.9.11.md) and [Python guide](analyzers/python/README.md) for source selection, score limits, and feedback guidance.

## Evidence and release verification

Analyzers now emit schema v3; see the [migration guide](shared/scorecard-schema/migration-v3.md). Use the shared [evidence CLI](docs/evidence-workflows.md) for baseline comparisons, optional CI gates, and SARIF export. The [pinned regression corpus](shared/calibration/README.md) checks accuracy labels and score distributions on every CI run.

## License

[MIT](LICENSE)

## Rust support

Rust adapter 0.1.0 supports Cargo crates/workspaces with nine scoped scoring policies.
Rust ships in npm `codetestament@0.9.11`. See the
[Rust guide](analyzers/rust/README.md) and [scoring policy](analyzers/rust/SCORING.md).
The bundled syn/WASM parser does not build target code or expand procedural macros.
Optional RustSec dependency assessment requires cargo-audit.
The [local validation record](docs/validation/rust-0.1.0.md) includes installed-package
checks, Serde/Tokio scorecards and a local and published invocation guidance.
