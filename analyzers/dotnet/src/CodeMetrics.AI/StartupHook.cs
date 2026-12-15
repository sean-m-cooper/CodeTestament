using System.Reflection;
using System.Runtime.CompilerServices;
using CodeMetrics.AI;
using Microsoft.Build.Locator;

// .NET invokes this entry point before Roslyn's out-of-process build host starts.
internal static class StartupHook
{
    public static void Initialize()
    {
        if (Assembly.GetEntryAssembly()?.GetName().Name == "Microsoft.CodeAnalysis.Workspaces.MSBuild.BuildHost" &&
            Environment.GetEnvironmentVariable(DotNetSdkOverride.BuildHostSdkVariable) is { } sdkPath)
            RegisterSdk(sdkPath);
    }

    [MethodImpl(MethodImplOptions.NoInlining)]
    private static void RegisterSdk(string sdkPath)
    {
        MSBuildLocator.RegisterMSBuildPath(sdkPath);
        Environment.SetEnvironmentVariable("DOTNET_MSBUILD_SDK_RESOLVER_SDKS_DIR", Path.Combine(sdkPath, "Sdks"));
        Environment.SetEnvironmentVariable("DOTNET_MSBUILD_SDK_RESOLVER_SDKS_VER", Path.GetFileName(sdkPath));
    }
}
