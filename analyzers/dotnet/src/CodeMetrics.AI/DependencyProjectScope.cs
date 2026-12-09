using Microsoft.CodeAnalysis;
using System.Xml.Linq;

namespace CodeMetrics.AI;

internal static class DependencyProjectScope
{
    public static IReadOnlyDictionary<string, string> Create(SolutionProjectSelection selection, string root) =>
        selection.ActiveProjects.Where(p => p.FilePath != null)
            .GroupBy(p => p.FilePath!, SolutionScope.PathComparer)
            .ToDictionary(g => Path.GetFullPath(g.Key), g => Classify(g, selection, root), SolutionScope.PathComparer);

    private static string Classify(IEnumerable<Project> projects, SolutionProjectSelection selection, string root)
    {
        // Any production variant wins. Never exclude a whole physical project because only one TFM is a test.
        if (projects.Any(p => selection.AnalyzedProjectIds.Contains(p.Id))) return "production";
        var project = projects.First();
        // Skipped reasons are keyed by display name. A name collision across physical
        // projects cannot establish development-only scope for either project.
        if (projects.Any(p => selection.ActiveProjects.Where(other => other.Name == p.Name)
                .Select(other => other.FilePath).Distinct(SolutionScope.PathComparer).Skip(1).Any())) return "unknown";
        var segments = Path.GetRelativePath(root, project.FilePath!).Replace('\\', '/').Split('/');
        if (!segments.Contains("..") && segments.SkipLast(1).Any(BenchmarkProjectRecognition.IsDirectory)) return "benchmark";
        var reasons = projects.SelectMany(p => selection.SkippedProjects.Where(s => s.Name == p.Name)).Select(s => s.Reason).ToArray();
        if (reasons.Any(r => r.StartsWith("Benchmark", StringComparison.Ordinal))) return "benchmark";
        if (reasons.Any(r => r.StartsWith("Test", StringComparison.Ordinal))) return "test";
        if (projects.All(p => selection.SkippedProjects.Any(s => s.Name == p.Name && s.Reason == "Aspire orchestration host")) &&
            reasons.All(r => r == "Aspire orchestration host") &&
            DeclaresLocalOnly(project.FilePath!) &&
            !selection.ActiveProjects.Where(p => projects.All(host => host.Id != p.Id))
                .Any(p => p.Solution.GetProjectDependencyGraph().GetProjectsThatThisProjectTransitivelyDependsOn(p.Id)
                    .Any(id => projects.Any(host => host.Id == id)))) return "localAspireAppHost";
        // Hosts, samples and unknown exclusions are not proof of development-only use.
        return "unknown";
    }

    private static bool DeclaresLocalOnly(string path)
    {
        try
        {
            var document = XDocument.Load(path);
            var declarations = document.Descendants().Where(e => e.Name.LocalName == "CodeTestamentLocalAppHost").ToArray();
            return declarations.Length == 1 && declarations[0].Value.Trim().Equals("true", StringComparison.OrdinalIgnoreCase) &&
                declarations[0].AncestorsAndSelf().All(e => e.Attribute("Condition") == null);
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or System.Xml.XmlException)
        {
            return false;
        }
    }
}
