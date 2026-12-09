# CodeTestament Scorecard 2.4.5

ServiceDefaults outdated dependencies again count in Dependency Management when an
upgrade is compatible. Services can include these dependencies at runtime. AppHost
outdated observations remain informational.

A recognized AppHost with an unconditional `<CodeTestamentLocalAppHost>true</CodeTestamentLocalAppHost>`
project property declares local-only use. Its vulnerability findings remain in
Dependency Management but do not affect Security if no selected project references
the host. Unmarked, referenced, and ambiguous hosts remain Security inputs, as does
any production or unknown occurrence of the same vulnerable package/version. This
property records intent, not proof of deployment or absence of exposure.

The ruleset is `dotnet-2026-12-08-aspire-dependency-scope`. Regenerate comparison
baselines with the same analyzer version for both revisions.

```sh
dotnet tool update --global CodeTestament.Scorecard --version 2.4.5
```

CodeTestament plugin 0.4.2 selects 2.4.5 by default. Update the plugin and
reload the host; exact repository pins must be updated separately.
