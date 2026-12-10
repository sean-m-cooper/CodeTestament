using CodeMetrics.AI.Probes;
using CodeMetrics.AI.Tests.Helpers;
using FluentAssertions;
using Microsoft.CodeAnalysis;

namespace CodeMetrics.AI.Tests.Probes;

/// <summary>
/// Guarded '.Result' reads seen in production code (configured WhenAll, braceless branches,
/// WhenAll over a projected task collection, property-chain receivers behind '||' guards).
/// Each guarded form must stay quiet in both probes; each near-miss must still be flagged.
/// </summary>
public sealed class CompletedTaskGuardShapeTests
{
    // ── 1. ConfigureAwait on the awaited combinator ─────────────────────────

    [Theory]
    [InlineData("await Task.WhenAll(a, b).ConfigureAwait(false); return a.Result + b.Result;", false)]
    [InlineData("await (Task.WhenAll(a, b)).ConfigureAwait(true); return a.Result;", false)]
    [InlineData("a = await Task.WhenAny(a, b).ConfigureAwait(false); return a.Result;", false)]
    [InlineData("await Task.WhenAll(a, b).ConfigureAwait(false); a = other; return a.Result;", true)]
    [InlineData("await Task.WhenAll(b).ConfigureAwait(false); return a.Result;", true)]
    [InlineData("await Task.WhenAll(a, b); (a, other) = (other, a); return a.Result;", true)]
    [InlineData("if (a.Id > 0) goto read; await Task.WhenAll(a, b); read: Use(0); return a.Result;", true)]
    [InlineData("await Task.Delay(1).ConfigureAwait(false); return a.Result;", true)]
    public void ConfiguredWhenAll(string body, bool blocking) => Check($$"""
        async Task<int> M(Task<int> a, Task<int> b, Task<int> other) { {{body}} }
        """, blocking);

    // ── 2. Braceless if after a completion proof ────────────────────────────

    [Theory]
    [InlineData("if (a.Result < 0) throw new InvalidOperationException(a.Result.ToString());", false)]
    [InlineData("if (flag) Use(a.Result); else Use(-a.Result);", false)]
    [InlineData("if (flag) Use(0); else if (a.Result > 0) Use(a.Result);", false)]
    [InlineData("if (Reset(ref a)) throw new InvalidOperationException(a.Result.ToString());", true)]
    [InlineData("if ((a = other) != null) Use(a.Result);", true)]
    public void BracelessBranchAfterWhenAll(string statement, bool blocking) => Check($$"""
        async Task M(Task<int> a, Task<int> b, Task<int> other, bool flag) {
            await Task.WhenAll(a, b).ConfigureAwait(false);
            {{statement}}
        }
        """, blocking);

    // ── 3. WhenAll over a projected materialized collection ─────────────────

    [Theory]
    [InlineData("var results = tasks.ToDictionary(t => t.Name, t => t.Task.Result);", false)]
    [InlineData("var results = tasks.Select(t => t.Task.Result).ToList();", false)]
    [InlineData("foreach (var (name, task) in tasks) Use(task.Result);", false)]
    [InlineData("foreach ((var name, var task) in tasks) Use(task.Result);", false)]
    [InlineData("foreach (var t in tasks) { Use(t.Task.Result); }", false)]
    // Written or mutated between the await and the read.
    [InlineData("tasks = Start(); var results = tasks.ToDictionary(t => t.Name, t => t.Task.Result);", true)]
    [InlineData("tasks.Add((\"x\", Run())); foreach (var t in tasks) Use(t.Task.Result);", true)]
    [InlineData("foreach (var t in tasks) { tasks[0] = (\"x\", Run()); Use(t.Task.Result); }", true)]
    // Deferred reads can run after the collection changes.
    [InlineData("var pending = tasks.Select(t => t.Task.Result);", true)]
    [InlineData("Func<int> later = () => tasks.Sum(t => t.Task.Result);", true)]
    // Only a lambda's first parameter is trusted to be the element; Aggregate's is the seed.
    [InlineData("var results = tasks.Aggregate(0, (sum, t) => sum + t.Task.Result);", true)]
    public void ProjectedCollection(string read, bool blocking) => Check($$"""
        async Task M() {
            var tasks = Start().ToList();
            await Task.WhenAll(tasks.Select(t => t.Task)).ConfigureAwait(false);
            {{read}}
        }
        """, blocking);

    [Fact]
    public void WhenAllOnADifferentCollection_StillFlagged() => Check("""
        async Task M() {
            var tasks = Start().ToList();
            var others = Start().ToList();
            await Task.WhenAll(others.Select(t => t.Task)).ConfigureAwait(false);
            var results = tasks.ToDictionary(t => t.Name, t => t.Task.Result);
        }
        """, true);

    [Theory]
    [InlineData("t => t.Other", "var results = tasks.ToDictionary(t => t.Name, t => t.Task.Result);", true)]
    [InlineData("t => t.Other", "foreach (var (name, task, other) in tasks) Use(task.Result);", true)]
    [InlineData("t => t.Other", "foreach (var (name, task, other) in tasks) Use(other.Result);", false)]
    [InlineData("t => t.Other", "foreach (var (name, other, task) in tasks) Use(task.Result);", false)]
    public void WhenAllOverAProjectedMember_ProvesOnlyThatMember(string projection, string read, bool blocking) => Check($$"""
        async Task M() {
            var tasks = Start().Select(t => (t.Name, t.Task, Other: Run())).ToList();
            await Task.WhenAll(tasks.Select({{projection}})).ConfigureAwait(false);
            {{read}}
        }
        """, blocking);

    [Theory]
    [InlineData("var tasks = Shared;", "")]
    [InlineData("var tasks = Start();", "")]
    [InlineData("var tasks = Start().ToList(); var alias = tasks;", "alias.Add((\"x\", Run()));")]
    [InlineData("var tasks = Start().ToList(); Keep(tasks);", "")]
    public void CollectionThatMayBeShared_StillFlagged(string declaration, string between) => Check($$"""
        async Task M() {
            {{declaration}}
            await Task.WhenAll(tasks.Select(t => t.Task)).ConfigureAwait(false);
            {{between}}
            foreach (var (name, task) in tasks) Use(task.Result);
        }
        static readonly List<(string Name, Task<int> Task)> Shared = Start();
        static void Keep(List<(string Name, Task<int> Task)> tasks) { }
        """, true);

    [Fact]
    public void LazyProjectionNotMaterialized_StillFlagged() => Check("""
        async Task M(int[] items) {
            var tasks = items.Select(item => (Name: item.ToString(), Task: Run()));
            await Task.WhenAll(tasks.Select(t => t.Task)).ConfigureAwait(false);
            var results = tasks.ToDictionary(t => t.Name, t => t.Task.Result);
        }
        """, true);

    [Theory]
    [InlineData("var tasks = new List<Task<int>> { Run(), Run() };", "foreach (var task in tasks) Use(task.Result);", false)]
    [InlineData("var tasks = new[] { Run(), Run() };", "var total = tasks.Sum(task => task.Result);", false)]
    [InlineData("IEnumerable<Task<int>> tasks = new[] { Run(), Run() };", "var total = tasks.Sum(task => task.Result);", true)]
    public void WhenAllOverTheTaskCollectionItself(string declaration, string read, bool blocking) => Check($$"""
        async Task M() {
            {{declaration}}
            await Task.WhenAll(tasks);
            {{read}}
        }
        """, blocking);

    [Fact]
    public void CollectionCapturedByALambda_StillFlagged() => Check("""
        async Task M() {
            var tasks = Start().ToList();
            Action add = () => tasks.Add(("x", Run()));
            await Task.WhenAll(tasks.Select(t => t.Task)).ConfigureAwait(false);
            add();
            var results = tasks.ToDictionary(t => t.Name, t => t.Task.Result);
        }
        """, true);

    // ── 4. Property-chain receivers and '||' early exits ────────────────────

    [Theory]
    [InlineData("if (!run.Task.IsCompletedSuccessfully) { Use(0); return 0; } return run.Task.Result;", false)]
    [InlineData("if (view == null || !view.Run.Task.IsCompletedSuccessfully) return 0; return view.Run.Task.Result;", false)]
    [InlineData("if (flag || view == null || !(view.Run.Task.IsCompleted)) throw new InvalidOperationException(); return view.Run.Task.Result;", false)]
    [InlineData("if (view.Run.Task.IsCompleted) return view.Run.Task.Result; return 0;", false)]
    [InlineData("return view.Run.Task.IsCompleted ? view.Run.Task.Result : 0;", false)]
    [InlineData("if (!view.Holder.Task.IsCompleted) return 0; return view.Holder.Task.Result;", false)]
    // The '||' guard does not exit, or completion is not what the disjunct proves.
    [InlineData("if (view == null || !view.Run.Task.IsCompletedSuccessfully) Use(0); return view.Run.Task.Result;", true)]
    [InlineData("if (view == null || view.Run.Task.IsCompleted) return 0; return view.Run.Task.Result;", true)]
    [InlineData("if (!view.Run.Task.IsCompleted || Reset(ref view)) return 0; return view.Run.Task.Result;", true)]
    [InlineData("if (!view.Run.Task.IsCompleted) return 0; view = Other(); return view.Run.Task.Result;", true)]
    [InlineData("if (!view.Run.Task.IsCompleted) { if (flag) goto read; return 0; } read: Use(0); return view.Run.Task.Result;", true)]
    // Links that another thread or a derived type can change.
    [InlineData("if (!view.Mutable.Task.IsCompleted) return 0; return view.Mutable.Task.Result;", true)]
    [InlineData("if (!run.Settable.IsCompleted) return 0; return run.Settable.Result;", true)]
    [InlineData("if (!run.Computed.IsCompleted) return 0; return run.Computed.Result;", true)]
    [InlineData("if (!run.Overridable.IsCompleted) return 0; return run.Overridable.Result;", true)]
    [InlineData("if (!view.Holder.Plain.IsCompleted) return 0; return view.Holder.Plain.Result;", true)]
    [InlineData("var box = view.Box; if (!box.Task.IsCompleted) return 0; box.Reset(); return box.Task.Result;", true)]
    public void PropertyChainGuards(string body, bool blocking) => Check($$"""
        async Task<int> M(View view, ReportRun run, bool flag) { {{body}} }
        static View Other() => null!;
        static bool Reset(ref View view) { view = null!; return true; }
        """, blocking);

    [Fact]
    public void ReadonlyFieldReceiver_IsRecognized() => Check("""
        private readonly Task<int> cached = Run();
        int M() => cached.IsCompleted ? cached.Result : 0;
        """, false);

    [Fact]
    public void ReadonlyFieldOfAMutableStruct_StillFlagged() => Check("""
        struct S {
            readonly Task<int> cached;
            void Reset() => this = default;
            int M() { if (!cached.IsCompleted) return 0; Reset(); return cached.Result; }
        }
        """, true);

    // ── PR #33 review regressions ───────────────────────────────────────────

    [Theory]
    // A view that can be the source itself, or a method group that runs later, is an alias.
    [InlineData("var alias = tasks.AsEnumerable();", "((Task<int>[])alias)[0] = pending;")]
    [InlineData("var alias = tasks.Cast<Task<int>>();", "((Task<int>[])alias)[0] = pending;")]
    // DefaultIfEmpty returns a nonempty array itself on .NET 10; unlisted operators are not trusted.
    [InlineData("var alias = tasks.DefaultIfEmpty();", "((Task<int>[])alias)[0] = pending;")]
    [InlineData("var alias = tasks.Skip(0);", "((Task<int>[])alias)[0] = pending;")]
    [InlineData("var alias = (object)tasks.SyncRoot;", "((Task<int>[])alias)[0] = pending;")]
    [InlineData("Func<Task<int>[]> alias = tasks.ToArray;", "")]
    public void CollectionViewOrMethodGroup_IsAnAlias(string declaration, string between) => Check($$"""
        async Task M(Task<int> pending) {
            var tasks = new[] { Run(), Run() };
            {{declaration}}
            await Task.WhenAll(tasks);
            {{between}}
            var total = tasks.Sum(t => t.Result);
        }
        """, true);

    [Theory]
    // A derived list declared as List<T> runs its own constructor, which can publish 'this'.
    [InlineData("List<Task<int>> tasks = new SharedTasks(Run());", "SharedTasks.Latest[0] = pending;", true)]
    [InlineData("List<Task<int>> tasks = new SharedTasks(Run());", "", true)]
    // The framework List<T>, created explicitly, target-typed or as a collection expression.
    [InlineData("List<Task<int>> tasks = new List<Task<int>> { Run() };", "", false)]
    [InlineData("List<Task<int>> tasks = new() { Run() };", "", false)]
    [InlineData("List<Task<int>> tasks = [Run(), Run()];", "", false)]
    public void ConstructedListType(string declaration, string between, bool blocking) => Check($$"""
        async Task M(Task<int> pending) {
            {{declaration}}
            await Task.WhenAll(tasks);
            {{between}}
            var total = tasks.Sum(t => t.Result);
        }
        sealed class SharedTasks : List<Task<int>> {
            public static SharedTasks Latest = null!;
            public SharedTasks(Task<int> task) { Add(task); Latest = this; }
        }
        """, blocking);

    [Fact]
    public void InPlaceCollectionUsesBeforeTheAwait_StayRecognized() => Check("""
        async Task M() {
            var tasks = new List<Task<int>>();
            tasks.Add(Run());
            var count = tasks.Count + tasks.Where(t => t != null).Count();
            await Task.WhenAll(tasks);
            var total = tasks.Sum(t => t.Result);
        }
        """, false);

    [Theory]
    // Unseeded Aggregate's first parameter is the previous callback result after step one.
    [InlineData("var last = tasks.Aggregate((acc, next) => { Use(acc.Result); return pending; });", true)]
    [InlineData("var last = tasks.Aggregate((acc, next) => { Use(next.Result); return acc; });", true)]
    // The indexed Select overload still passes the element first.
    [InlineData("var values = tasks.Select((t, index) => t.Result + index).ToList();", false)]
    // A write a later loop iteration repeats before the read.
    [InlineData("var total = tasks.Sum(t => { for (var i = 0; i < 2; i++) { Use(t.Result); t = pending; } return 0; });", true)]
    [InlineData("var total = tasks.Sum(t => { var i = 0; again: Use(t.Result); t = pending; if (i++ < 1) goto again; return 0; });", true)]
    // Each invocation rebinds the parameter, so a write after the read cannot reach it.
    [InlineData("var total = tasks.Sum(t => { Use(t.Result); t = pending; return 0; });", false)]
    public void ElementLambdaRoles(string read, bool blocking) => Check($$"""
        async Task M(Task<int> pending) {
            var tasks = new[] { Run(), Run(), Run() };
            await Task.WhenAll(tasks);
            {{read}}
        }
        """, blocking);

    [Theory]
    [InlineData("if (a.IsCompleted) { for (var i = 0; i < 2; i++) { Use(a.Result); a = other; } }", true)]
    [InlineData("await Task.WhenAll(a, b); for (; a.Result > 0; a = other) { }", true)]
    [InlineData("await Task.WhenAll(a, b); while (b.IsCompleted) { Use(a.Result); a = other; }", true)]
    [InlineData("if (a.IsCompleted) { for (var i = 0; i < 2; i++) Use(a.Result); a = other; }", false)]
    public void WritesOnEarlierLoopIterations(string body, bool blocking) => Check($$"""
        async Task M(Task<int> a, Task<int> b, Task<int> other) { {{body}} }
        """, blocking);

    [Theory]
    [InlineData("ref var alias = ref run; if (!run.Task.IsCompleted) return 0; alias = pendingRun; return run.Task.Result;", true)]
    [InlineData("ref var alias = ref task; if (!task.IsCompleted) return 0; alias = pending; return task.Result;", true)]
    [InlineData("if (!run.Task.IsCompleted) return 0; return run.Task.Result;", false)]
    public void RefAliasOfTheRoot(string body, bool blocking) => Check($$"""
        int M(ReportRun run, ReportRun pendingRun, Task<int> task, Task<int> pending) { {{body}} }
        """, blocking);

    [Theory]
    [InlineData("int M(ref ReportRun run) { if (!run.Task.IsCompleted) return 0; return run.Task.Result; }")]
    [InlineData("int M(in Task<int> task) => task.IsCompleted ? task.Result : 0;")]
    [InlineData("class Primary(Task<int> task) { int M() => task.IsCompleted ? task.Result : 0; void Reset() => task = Run(); }")]
    public void RootThatRefersToSharedStorage_StillFlagged(string members) => Check(members, true);

    private static void Check(string members, bool expectFinding)
    {
        var (_, _, compilation) = RoslynTestHelper.CompileCodeAtPath($$"""
            using System; using System.Collections.Generic; using System.Linq; using System.Threading.Tasks;
            class C {
                {{members}}
                static Task<int> Run() => Task.Run(() => 1);
                static List<(string Name, Task<int> Task)> Start() => new() { ("a", Run()) };
                static bool Reset(ref Task<int> task) { task = Run(); return true; }
                static void Use(int value) { }
            }
            sealed record View(ReportRun Run, Holder Holder, MutableHolder Mutable, MutableStruct Box);
            class ReportRun {
                public ReportRun(Task<int> task) { Task = task; Settable = task; Overridable = task; }
                public Task<int> Task { get; }
                public Task<int> Settable { get; set; }
                public Task<int> Computed => Task;
                public virtual Task<int> Overridable { get; }
            }
            sealed class Holder { public Holder(Task<int> task) => Task = task; public readonly Task<int> Task; public Task<int> Plain = null!; }
            sealed class MutableHolder { public Task<int> Task { get; set; } = null!; }
            struct MutableStruct {
                public MutableStruct(Task<int> task) => Task = task;
                public Task<int> Task { get; }
                public void Reset() => this = default;
            }
            """, Path.Combine(Path.GetTempPath(), "GuardShapeSource.cs"));
        compilation.GetDiagnostics(TestContext.Current.CancellationToken)
            .Where(d => d.Severity == DiagnosticSeverity.Error).Should().BeEmpty();
        PerformanceAsyncProbe.Analyze([("App", compilation)]).Findings.Any(f => f.Category == "syncOverAsync")
            .Should().Be(expectFinding);
        ErrorHandlingProbe.Analyze([("App", compilation)]).Findings.Any(f => f.Category == "syncBlockingCall")
            .Should().Be(expectFinding);
    }
}
