using System.Text.Json;
using CodeMetrics.AI.Probes;

// Only a bounded metadata response crosses the process boundary. Credential-provider
// logs and configuration exception messages must never enter scorecard evidence.
Console.SetError(TextWriter.Null);
var output = Console.Out;
Console.SetOut(TextWriter.Null);
var reasons = new List<string>();
PackageFrameworkSet? frameworks = null;
string? alignedVersion = null;
try
{
    using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(20));
    var request = JsonSerializer.Deserialize<PackageFeedRequest>(await Console.In.ReadLineAsync(timeout.Token) ?? throw new InvalidDataException())
        ?? throw new InvalidDataException();
    var resolver = new ConfiguredNuGetPackageResolver(request.Directory, request.Sources);
    if (request.ReleaseMajor is int major)
        alignedVersion = await resolver.LatestStableAsync(request.Package, major, timeout.Token, reasons.Add);
    if (request.ReleaseMajor == null || alignedVersion != null)
        frameworks = await resolver.FindAsync(request.Package, alignedVersion ?? request.Version, timeout.Token, reasons.Add);
}
catch (OperationCanceledException)
{
    reasons.Add("packageBudgetExceeded");
}
catch (Exception exception)
{
    reasons.Add("configuredSource:" + exception.GetType().Name);
}
await output.WriteLineAsync(JsonSerializer.Serialize(new PackageFeedResponse(frameworks, reasons.Distinct().ToArray(), alignedVersion)));
