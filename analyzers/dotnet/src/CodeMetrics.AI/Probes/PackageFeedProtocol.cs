namespace CodeMetrics.AI.Probes;

internal sealed record PackageFeedRequest(string Directory, string[] Sources, string Package, string Version, int? ReleaseMajor);
internal sealed record PackageFeedResponse(PackageFrameworkSet? Frameworks, IReadOnlyList<string> Reasons, string? AlignedVersion);
