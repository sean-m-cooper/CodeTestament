using System.IO.Compression;
using System.Text.Json;
using CodeMetrics.AI.Probes;
using FluentAssertions;

namespace CodeMetrics.AI.Tests.Probes;

public sealed class FrameworkReleaseLineTests : IDisposable
{
    private const string Empty = """{"version":1,"projects":[]}""";
    private const string Http = "Microsoft.Extensions.Http";
    private readonly string root = Path.Combine(Path.GetTempPath(), Guid.NewGuid().ToString("N"));

    public FrameworkReleaseLineTests()
    {
        Directory.CreateDirectory(root);
        File.WriteAllText(Path.Combine(root, "Directory.Packages.props"), "<Project />");
        File.WriteAllText(Path.Combine(root, "NuGet.Config"), """
            <configuration>
              <config><add key="globalPackagesFolder" value="./cache" /></config>
              <packageSources><clear/><add key="Test" value="." /></packageSources>
              <packageSourceMapping><packageSource key="Test"><package pattern="Microsoft.Extensions.*" /></packageSource></packageSourceMapping>
            </configuration>
            """);
    }

    public void Dispose() => Directory.Delete(root, true);

    private void AddPackage(string version, string framework)
    {
        using var archive = ZipFile.Open(Path.Combine(root, $"{Http.ToLowerInvariant()}.{version}.nupkg"), ZipArchiveMode.Create);
        archive.CreateEntry($"lib/{framework}/sample.dll");
        using var writer = new StreamWriter(archive.CreateEntry($"{Http}.nuspec").Open());
        writer.Write($"<package><metadata><id>{Http}</id><version>{version}</version><authors>Test</authors><description>Fixture</description></metadata></package>");
    }

    private string Report(string[] packages, string installed, params string[] frameworks) => JsonSerializer.Serialize(new
    {
        version = 1,
        projects = new[] { new {
            path = Path.Combine(root, "App.csproj"),
            frameworks = frameworks.Select(framework => new
            {
                framework,
                topLevelPackages = packages.Select(id => new { id, resolvedVersion = installed, latestVersion = "11.0.1" })
            })
        } }
    });

    [Theory]
    [InlineData(Http, "net10.0", "10.0.16", 10)]
    [InlineData("microsoft.extensions.logging.abstractions", "net10.0-windows", "9.0.1", 10)]
    [InlineData("Microsoft.EntityFrameworkCore.SqlServer", "net9.0", "9.0.2", 9)]
    [InlineData("Microsoft.AspNetCore.Authentication.JwtBearer", "net8.0", "9.0.2", 9)]
    [InlineData(Http, "net11.0", "10.0.16", null)]
    [InlineData(Http, "netstandard2.0", "10.0.16", null)]
    [InlineData(Http, "net48", "10.0.16", null)]
    [InlineData(Http, "net10.0", "10.0.16-preview.1", null)]
    [InlineData("Microsoft.Extensions.Custom", "net10.0", "10.0.16", null)]
    [InlineData("Microsoft.Data.SqlClient", "net10.0", "10.0.16", null)]
    [InlineData("ThirdParty", "net10.0", "10.0.16", null)]
    public void SelectsOnlyKnownStableLines(string id, string framework, string installed, int? major)
    {
        var row = PackageReport.Parse(Report([id], installed, framework)).Single();
        FrameworkReleaseLine.SelectMajor(row).Should().Be(major);
    }

    [Fact]
    public void SevenCurrentAndFourStale_ScoreEight_WithoutChangingOtherPenalties()
    {
        string[] ids = [Http, "Microsoft.Extensions.Logging", "Microsoft.Extensions.Logging.Abstractions",
            "Microsoft.Extensions.Configuration", "Microsoft.Extensions.Options", "Microsoft.Extensions.DependencyInjection",
            "Microsoft.Extensions.DependencyInjection.Abstractions", "One", "Two", "Three", "Four"];
        var report = Report(ids, "10.0.16", "net10.0");
        var rows = PackageReport.Parse(report);
        var compatible = rows.ToDictionary(row => row.Upgrade, _ => true);
        var assessment = new PackageCompatibilityAssessment(compatible, [], 11, 11, 0)
        {
            AlignedVersions = rows.Where(row => FrameworkReleaseLine.SelectMajor(row) == 10)
                .ToDictionary(row => row.Upgrade, _ => "10.0.16")
        };
        DependencyProbe.AnalyzeOutput(Empty, report, Empty, root, false, frameworkCompatibility: compatible)
            .Score.Should().Be(4);
        var result = DependencyProbe.AnalyzeOutput(Empty, report, Empty, root, false,
            frameworkCompatibility: compatible, compatibilityAssessment: assessment);
        result.Score.Should().Be(8);
        result.Basis.Should().Contain("outdated=4,").And.Contain("outdatedCurrentOnReleaseLineExcluded=7,");
        result.Findings.Count(f => f.Severity == "warning").Should().Be(4);
        var current = result.Findings.Single(f => f.Package == Http);
        current.Severity.Should().Be("info");
        current.Observations["latestVersion"].Should().Be("11.0.1");
        current.Observations["latestFrameworkAlignedVersion"].Should().Be("10.0.16");
        current.Observations["scoreDisposition"].Should().Be("excludedCurrentOnReleaseLine");
        var other = Report([Http], "10.0.16", "net10.0");
        DependencyProbe.AnalyzeOutput(Empty, report, other, root, false,
            frameworkCompatibility: compatible, compatibilityAssessment: assessment).Score.Should().Be(4);
        DependencyProbe.AnalyzeOutput(other, report, Empty, root, false,
            frameworkCompatibility: compatible, compatibilityAssessment: assessment).Score.Should().Be(0);
    }

    [Theory]
    [InlineData("10.0.16", 10)]
    [InlineData("10.0.12", 8)]
    [InlineData("9.0.4", 8)]
    public async Task MappedFeed_SelectsLatestStablePatchAndInspectsThatVersion(string installed, int score)
    {
        AddPackage("10.0.9", "net10.0");
        AddPackage("10.0.16", "net10.0");
        AddPackage("10.0.17-preview.1", "net10.0");
        AddPackage("11.0.1", "net11.0");
        var report = Report([Http], installed, "net10.0");
        var assessment = await Assess(report);
        assessment.Failures.Should().BeEmpty();
        assessment.AlignedVersions.Values.Should().Equal("10.0.16");
        assessment.Results.Values.Should().Equal(true);
        var result = DependencyProbe.AnalyzeOutput(Empty, report, Empty, root, false,
            frameworkCompatibility: assessment.Results, compatibilityAssessment: assessment);
        result.Score.Should().Be(score);
    }

    [Fact]
    public async Task EachTargetUsesItsOwnLine_AndAnUnavailableLineWithholdsTheScore()
    {
        AddPackage("9.0.4", "net9.0");
        AddPackage("10.0.16", "net10.0");
        var report = Report([Http], "9.0.4", "net9.0", "net10.0");
        var assessment = await Assess(report);
        assessment.AlignedVersions.Values.Should().BeEquivalentTo(["9.0.4", "10.0.16"]);
        var result = DependencyProbe.AnalyzeOutput(Empty, report, Empty, root, false,
            frameworkCompatibility: assessment.Results, compatibilityAssessment: assessment);
        result.Basis.Should().Contain("outdated=1,").And.Contain("outdatedCurrentOnReleaseLineExcluded=1,");

        var missing = Report([Http], "8.0.1", "net8.0");
        var unavailable = await Assess(missing);
        unavailable.Failures.Single().Reasons.Should().Contain("releaseLineUnavailable");
        DependencyProbe.AnalyzeOutput(Empty, missing, Empty, root, false,
            frameworkCompatibility: unavailable.Results, compatibilityAssessment: unavailable).Status.Should().Be("failed");
    }

    [Fact]
    public async Task OlderFeedSnapshot_CannotRecommendADowngrade()
    {
        AddPackage("10.0.15", "net10.0");
        var assessment = await Assess(Report([Http], "10.0.16", "net10.0"));
        assessment.Results.Should().BeEmpty();
        assessment.Failures.Single().Reasons.Should().Contain("releaseLineBehindInstalledVersion");
    }

    private Task<PackageCompatibilityAssessment> Assess(string report) =>
        PackageFrameworkCompatibility.AssessAsync(PackageFrameworkCompatibility.ParseOutdatedOutput(report),
            report, TestContext.Current.CancellationToken, workingDirectory: root);
}
