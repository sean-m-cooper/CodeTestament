# CodeTestament Scorecard 2.5.0

Scorecard uses the selected solution or project directory for .NET SDK discovery. For SDK-style projects, `--dotnet-sdk` takes an exact installed SDK version and uses it for Roslyn's build host and all three dependency checks.

```sh
dotnet tool update --global CodeTestament.Scorecard --version 2.5.0
codetestament-dotnet --solution MyApp.slnx --dotnet-sdk 10.0.405
```

Roslyn still checks the repository's SDK pin before evaluating projects. When the SDK in `global.json` is unavailable, use the [temporary pin workflow](../../skills/code-scorecard/bootstrap.md#temporary-sdk-pin-for-a-net-audit) in a disposable checkout.

The tool continues to target .NET 10 and can roll forward to a newer installed runtime. The scoring ruleset remains `dotnet-2026-12-10-guarded-task-results`. Generate both sides of scorecard comparisons with the same analyzer version and SDK selection.
