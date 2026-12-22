# CodeTestament 0.9.11

This is the final public CodeTestament release. It brings all nine scorecard
dimensions to Python projects through the bundled Python 0.27.0 analyzer.
The npm package also includes the JavaScript/TypeScript and Rust analyzers.
The .NET tool remains a separate NuGet package.

## What's new for Python

- Architecture, Complexity & Decomposition, Testing, Security, Error Handling,
  Dependency Management, Async/Blocking Usage, Maintainability and Documentation
  now have explicit scoring policies. A dimension with insufficient evidence is
  skipped. The overall mean includes only scored dimensions.
- Async analysis follows local helpers, selected receivers and synchronous
  client calls. It distinguishes worker callbacks from work evaluated before
  dispatch. Unresolved paths stay visible without a penalty.
- Test checks, exception handling decisions, dependency observations and
  documentation guidance include source evidence. Static checks cannot establish
  runtime performance, test coverage or application security.

## Upgrade

Use Node.js 20 or later and Python 3.12. From the project root, run

```sh
npx --yes --package=codetestament@0.9.11 codetestament-python --project . --scorecard-output evidence.json
```

Start a fresh comparison baseline for Python ruleset `python-scoped-nine-v12`.
Use matching package versions, selection and configuration on both sides
of a gate. Existing exact pins continue to select their recorded versions.
Historical reports remain available for inspection.

See the [Python scoring policies](../../analyzers/python/SCORING.md),
[eight-project validation](../validation/python-0.27.0.md) and
[five application scorecards](../validation/python-applications.md).
The application report includes the separate historical Open WebUI control
and the limits of nested client and guarded import resolution.
