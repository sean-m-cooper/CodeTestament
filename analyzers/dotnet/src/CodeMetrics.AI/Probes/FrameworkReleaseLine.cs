namespace CodeMetrics.AI.Probes;

/// <summary>Only packages whose major releases track .NET participate in this policy.</summary>
internal static class FrameworkReleaseLine
{
    // Use explicit identities. Even Microsoft.Extensions.* contains independently versioned products.
    private static readonly HashSet<string> Packages = new(StringComparer.OrdinalIgnoreCase)
    {
        "Microsoft.Extensions.Caching.Abstractions", "Microsoft.Extensions.Caching.Memory",
        "Microsoft.Extensions.Caching.SqlServer", "Microsoft.Extensions.Caching.StackExchangeRedis",
        "Microsoft.Extensions.Configuration", "Microsoft.Extensions.Configuration.Abstractions",
        "Microsoft.Extensions.Configuration.Binder", "Microsoft.Extensions.Configuration.CommandLine",
        "Microsoft.Extensions.Configuration.EnvironmentVariables", "Microsoft.Extensions.Configuration.FileExtensions",
        "Microsoft.Extensions.Configuration.Ini", "Microsoft.Extensions.Configuration.Json",
        "Microsoft.Extensions.Configuration.KeyPerFile", "Microsoft.Extensions.Configuration.UserSecrets",
        "Microsoft.Extensions.Configuration.Xml", "Microsoft.Extensions.DependencyInjection",
        "Microsoft.Extensions.DependencyInjection.Abstractions", "Microsoft.Extensions.Diagnostics",
        "Microsoft.Extensions.Diagnostics.Abstractions", "Microsoft.Extensions.Diagnostics.HealthChecks",
        "Microsoft.Extensions.Diagnostics.HealthChecks.Abstractions", "Microsoft.Extensions.Diagnostics.HealthChecks.EntityFrameworkCore",
        "Microsoft.Extensions.FileProviders.Abstractions", "Microsoft.Extensions.FileProviders.Composite",
        "Microsoft.Extensions.FileProviders.Embedded", "Microsoft.Extensions.FileProviders.Physical",
        "Microsoft.Extensions.FileSystemGlobbing", "Microsoft.Extensions.Hosting",
        "Microsoft.Extensions.Hosting.Abstractions", "Microsoft.Extensions.Hosting.Systemd",
        "Microsoft.Extensions.Hosting.WindowsServices", "Microsoft.Extensions.Http", "Microsoft.Extensions.Http.Polly",
        "Microsoft.Extensions.Identity.Core", "Microsoft.Extensions.Identity.Stores",
        "Microsoft.Extensions.Localization", "Microsoft.Extensions.Localization.Abstractions",
        "Microsoft.Extensions.Logging", "Microsoft.Extensions.Logging.Abstractions",
        "Microsoft.Extensions.Logging.Configuration", "Microsoft.Extensions.Logging.Console",
        "Microsoft.Extensions.Logging.Debug", "Microsoft.Extensions.Logging.EventLog",
        "Microsoft.Extensions.Logging.EventSource", "Microsoft.Extensions.Logging.TraceSource",
        "Microsoft.Extensions.ObjectPool", "Microsoft.Extensions.Options",
        "Microsoft.Extensions.Options.ConfigurationExtensions", "Microsoft.Extensions.Options.DataAnnotations",
        "Microsoft.Extensions.Primitives", "Microsoft.Extensions.WebEncoders",
        "Microsoft.AspNetCore.Authentication.JwtBearer", "Microsoft.AspNetCore.Authentication.OpenIdConnect",
        "Microsoft.AspNetCore.Authentication.MicrosoftAccount", "Microsoft.AspNetCore.Authentication.Google",
        "Microsoft.AspNetCore.Authorization", "Microsoft.AspNetCore.Components", "Microsoft.AspNetCore.Components.Web",
        "Microsoft.AspNetCore.Components.WebAssembly", "Microsoft.AspNetCore.Components.WebAssembly.Server",
        "Microsoft.AspNetCore.DataProtection", "Microsoft.AspNetCore.DataProtection.Abstractions",
        "Microsoft.AspNetCore.DataProtection.EntityFrameworkCore", "Microsoft.AspNetCore.Identity.EntityFrameworkCore",
        "Microsoft.AspNetCore.Identity.UI", "Microsoft.AspNetCore.Mvc.NewtonsoftJson",
        "Microsoft.AspNetCore.Mvc.Testing", "Microsoft.AspNetCore.OpenApi", "Microsoft.AspNetCore.TestHost",
        "Microsoft.AspNetCore.SignalR.Client", "Microsoft.AspNetCore.SignalR.Client.Core",
        "Microsoft.EntityFrameworkCore", "Microsoft.EntityFrameworkCore.Abstractions",
        "Microsoft.EntityFrameworkCore.Analyzers", "Microsoft.EntityFrameworkCore.Cosmos",
        "Microsoft.EntityFrameworkCore.Design", "Microsoft.EntityFrameworkCore.InMemory",
        "Microsoft.EntityFrameworkCore.Proxies", "Microsoft.EntityFrameworkCore.Relational",
        "Microsoft.EntityFrameworkCore.Sqlite", "Microsoft.EntityFrameworkCore.Sqlite.Core",
        "Microsoft.EntityFrameworkCore.SqlServer", "Microsoft.EntityFrameworkCore.Tools"
    };

    internal static int? SelectMajor(PackageReport.PackageRow package)
    {
        if (!Packages.Contains(package.Package) ||
            TargetFrameworkParser.Parse(package.TargetFramework) is not { Family: FrameworkFamily.ModernDotNet } tfm ||
            !Version.TryParse(package.ResolvedVersion.Split('+')[0], out var installed) ||
            !Version.TryParse(package.LatestVersion?.Split('+')[0], out var latest))
            return null;

        // Never recommend a downgrade when a project has already adopted a newer line.
        var major = Math.Max(tfm.Version.Major, installed.Major);
        return latest.Major > major ? major : null;
    }

    internal static Version Normalize(string value)
    {
        var version = Version.Parse(value.Split('+')[0]);
        return new Version(version.Major, version.Minor, Math.Max(0, version.Build), Math.Max(0, version.Revision));
    }
}
