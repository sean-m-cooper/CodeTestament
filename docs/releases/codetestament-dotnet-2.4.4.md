# CodeTestament Scorecard 2.4.4

CMAI4001 recognizes structured secret-store lookup names and uppercase alert codes
without reporting them as hardcoded secrets. Credential-like values remain findings;
the rule remains heuristic and does not prove a value is safe. A literal assigned to
`Password` is now assessed from eight characters rather than sixteen.

Outdated package observations in `.AppHost` and `.ServiceDefaults` projects are
retained but excluded from the upgrade penalty, consistent with the source project
filter. Service defaults can be included in deployed services. Vulnerability and
deprecation findings still count, as do packages in other application projects.

The ruleset is `dotnet-2026-12-08-secret-lookup-aspire-scope`. Regenerate baselines
with the same analyzer version for both revisions; historical evidence is unchanged.

```sh
dotnet tool update --global CodeTestament.Scorecard --version 2.4.4
```

CodeTestament plugin 0.4.1 selects 2.4.4 by default. Update the plugin and
reload the host; exact repository pins must be updated separately.
