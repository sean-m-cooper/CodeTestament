using System.Diagnostics;

namespace CodeMetrics.AI.Probes;

internal static class DependencyCommandRunner
{
    internal static Task<DependencyProbe.DependencyCommandResult> RunAsync(
        string solutionPath, string args, CancellationToken cancellationToken, string workingDirectory,
        DotNetSdkOverride? sdkOverride)
    {
        var start = CreateStartInfo(solutionPath, args, workingDirectory, sdkOverride);
        Console.Error.WriteLine($"Dependency check: {args}");
        return CaptureAsync(start, args, TimeSpan.FromMinutes(5), cancellationToken);
    }

    internal static ProcessStartInfo CreateStartInfo(string solutionPath, string args, string workingDirectory,
        DotNetSdkOverride? sdkOverride = null)
    {
        var start = new ProcessStartInfo(sdkOverride?.DotNetPath ?? "dotnet")
        {
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            UseShellExecute = false,
            CreateNoWindow = true,
            WorkingDirectory = workingDirectory
        };
        if (sdkOverride is not null)
        {
            start.ArgumentList.Add("exec");
            start.ArgumentList.Add(sdkOverride.CliPath);
        }
        foreach (var arg in new[] { "list", solutionPath, "package" }
            .Concat(args.Split(' ', StringSplitOptions.RemoveEmptyEntries))
            .Concat(["--format", "json", "--output-version", "1"]))
            start.ArgumentList.Add(arg);
        // Let the launched CLI configure its own MSBuild, including when invoked by explicit path.
        foreach (var key in new[] { "MSBUILD_EXE_PATH", "MSBuildSDKsPath", "MSBuildExtensionsPath",
            "DOTNET_MSBUILD_SDK_RESOLVER_SDKS_DIR", "DOTNET_MSBUILD_SDK_RESOLVER_SDKS_VER",
            "DOTNET_MSBUILD_SDK_RESOLVER_CLI_DIR" })
            start.Environment.Remove(key);
        if (sdkOverride is not null)
        {
            start.Environment["DOTNET_HOST_PATH"] = sdkOverride.DotNetPath;
            start.Environment["DOTNET_MSBUILD_SDK_RESOLVER_SDKS_DIR"] = Path.Combine(sdkOverride.SdkPath, "Sdks");
            start.Environment["DOTNET_MSBUILD_SDK_RESOLVER_SDKS_VER"] = sdkOverride.Version;
        }
        return start;
    }

    internal static async Task<DependencyProbe.DependencyCommandResult> CaptureAsync(
        ProcessStartInfo start, string args, TimeSpan commandTimeout, CancellationToken cancellationToken)
    {
        using var process = Process.Start(start)
            ?? throw new InvalidOperationException("dotnet process could not be started.");
        using var timeout = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
        timeout.CancelAfter(commandTimeout);
        var stdout = process.StandardOutput.ReadToEndAsync(timeout.Token);
        var stderr = process.StandardError.ReadToEndAsync(timeout.Token);
        try
        {
            await Task.WhenAll(stdout, stderr, process.WaitForExitAsync(timeout.Token));
        }
        catch (OperationCanceledException)
        {
            if (!process.HasExited) process.Kill(entireProcessTree: true);
            await process.WaitForExitAsync(CancellationToken.None);
            if (cancellationToken.IsCancellationRequested) throw;
            throw new TimeoutException("Package command exceeded five minutes.");
        }

        return new DependencyProbe.DependencyCommandResult(args, await stdout, await stderr, process.ExitCode);
    }
}
