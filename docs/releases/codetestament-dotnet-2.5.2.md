# CodeTestament.Scorecard 2.5.2

Dependency Management now checks selected Microsoft.Extensions, ASP.NET Core
and EF Core packages against the stable release line for each target framework.
A project already using a newer major stays on that line. SDK selection remains
independent of this policy.

For example, if 10.0.16 is current for .NET 10 and 11.0.1 is available,
a net10.0 project using Microsoft.Extensions.Http 10.0.16 sees an informational
finding. Version 10.0.15 still counts as outdated. Vulnerabilities and
deprecations continue to count independently.

The report retains the overall feed version and records the selected candidate
in `latestFrameworkAlignedVersion`. Missing release-line metadata withholds
the score. See the [selection policy](../../shared/scorecard-schema/dependency-metadata-policy.md#framework-release-lines)
and [package list](../../analyzers/dotnet/src/CodeMetrics.AI/Probes/FrameworkReleaseLine.cs).

## Upgrade

```sh
dotnet tool update --global CodeTestament.Scorecard --version 2.5.2
```

Use a fresh baseline for `dotnet-2026-12-22-framework-release-lines`.
For an existing comparison, regenerate both reports using 2.5.2 and matching
SDK and analysis settings. No npm update is required.
