using System.Text.Json;
using System.Text.RegularExpressions;
using System.Xml.Linq;
using Microsoft.Build.Locator;

namespace CodeMetrics.AI;

internal sealed record DotNetSdkOverride(string Version, string SdkPath, string DotNetPath)
{
    internal const string BuildHostSdkVariable = "CODETESTAMENT_BUILD_HOST_SDK_PATH";
    private const string StartupHooksVariable = "DOTNET_STARTUP_HOOKS";

    internal static DotNetSdkOverride Resolve(string version)
    {
        if (!Regex.IsMatch(version, @"\A[0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9]+(?:[.-][A-Za-z0-9]+)*)?\z"))
            throw new ArgumentException("--dotnet-sdk requires a full SDK version such as 10.0.405.");

        var directory = Directory.CreateTempSubdirectory("codetestament-sdk-");
        try
        {
            // Let .NET locate the exact installation without consulting the target repository's pin.
            File.WriteAllText(Path.Combine(directory.FullName, "global.json"),
                JsonSerializer.Serialize(new { sdk = new { version, rollForward = "disable" } }));
            var instance = MSBuildLocator.QueryVisualStudioInstances(new VisualStudioInstanceQueryOptions
            {
                DiscoveryTypes = DiscoveryType.DotNetSdk,
                WorkingDirectory = directory.FullName,
                AllowAllRuntimeVersions = true,
                AllowAllDotnetLocations = true
            }).FirstOrDefault();
            if (instance is null || !Path.GetFileName(instance.MSBuildPath).Equals(version, StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException($"Requested .NET SDK {version} is not installed.");
            if (instance.Version.Major > Environment.Version.Major)
                throw new InvalidOperationException($"Requested .NET SDK {version} needs a newer .NET runtime than this scorecard process ({Environment.Version}).");
            var dotnet = Path.GetFullPath(Path.Combine(instance.MSBuildPath, "..", "..",
                OperatingSystem.IsWindows() ? "dotnet.exe" : "dotnet"));
            if (!File.Exists(dotnet) || !File.Exists(Path.Combine(instance.MSBuildPath, "dotnet.dll")))
                throw new InvalidOperationException($"The installation for .NET SDK {version} is incomplete.");
            return new(version, instance.MSBuildPath, dotnet);
        }
        catch (InvalidOperationException ex) when (ex.Message.Contains("hostfxr", StringComparison.OrdinalIgnoreCase))
        {
            throw new InvalidOperationException($"Could not locate requested .NET SDK {version}. Check dotnet --list-sdks.", ex);
        }
        finally
        {
            directory.Delete(recursive: true);
        }
    }

    internal string CliPath => Path.Combine(SdkPath, "dotnet.dll");

    internal static void RequireSdkStyleProjects(IEnumerable<string> projectPaths)
    {
        foreach (var path in projectPaths)
        {
            var project = XDocument.Load(path).Root!;
            if (project.Attribute("Sdk") is not null || project.Elements("Sdk").Any() ||
                project.Elements("Import").Attributes("Sdk").Any() ||
                project.Elements("PropertyGroup").Elements().Any(property =>
                    property.Name.LocalName is "TargetFramework" or "TargetFrameworks"))
                continue;

            throw new InvalidOperationException(
                $"--dotnet-sdk requires SDK-style projects. '{path}' can use a separate legacy MSBuild host.");
        }
    }

    internal IDisposable ConfigureBuildHost()
    {
        var hook = typeof(StartupHook).Assembly.Location;
        var sdk = Environment.GetEnvironmentVariable(BuildHostSdkVariable);
        var hooks = Environment.GetEnvironmentVariable(StartupHooksVariable);
        Environment.SetEnvironmentVariable(BuildHostSdkVariable, SdkPath);
        Environment.SetEnvironmentVariable(StartupHooksVariable,
            string.IsNullOrEmpty(hooks) ? hook : $"{hooks}{Path.PathSeparator}{hook}");
        return new RestoreBuildHostEnvironment(sdk, hooks);
    }

    private sealed record RestoreBuildHostEnvironment(string? Sdk, string? Hooks) : IDisposable
    {
        public void Dispose()
        {
            Environment.SetEnvironmentVariable(BuildHostSdkVariable, Sdk);
            Environment.SetEnvironmentVariable(StartupHooksVariable, Hooks);
        }
    }
}
