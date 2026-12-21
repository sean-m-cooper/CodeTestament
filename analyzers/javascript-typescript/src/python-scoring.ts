import { aggregatePopulation } from "#source-facts/population.mjs";
import type { SourceFacts } from "#source-facts/contract.mjs";
import { fraction, roundScore } from "./score-arithmetic.js";
import { hash, scored, type Dimension, type Evidence, type Finding } from "./evidence.js";
import { firstMatch } from "./scoring-decision.js";
import type { PythonProject } from "./python-project.js";
import type { PythonDecomposition } from "./python-decomposition.js";
import type { PythonErrorContext } from "./python-error-context.js";

type Dimensions = Evidence["dimensions"];
const ratio = (points: number, count: number) => roundScore(fraction(BigInt(points), BigInt(count)));
const policy = (key: string) => "python/" + key + "/v1";

function skip(key: string, reason: string): Dimension {
  return { status: "skipped", basis: reason, findings: [],
    scope: { id: policy(key), coverage: "partial", includes: [], excludes: ["insufficient-evidence"] } };
}

function grade(key: string, score: number, basis: string, inputs: Record<string, unknown>, findings: Finding[],
  includes: string[], excludes: string[], eligible: (f: Finding) => boolean = () => true): Dimension {
  const decision = firstMatch(policy(key), inputs, [{ id: "population", condition: basis, score, matched: true,
    categories: [...new Set(findings.filter(eligible).map(f => f.category))] }]);
  return { ...scored(decision, basis, findings, inputs, eligible),
    scope: { id: decision.policy, coverage: "partial", includes, excludes } };
}

function finding(category: string, file: string, line: number | undefined, message: string,
  observations: Record<string, unknown>, identity = ""): Finding {
  return { category, file, ...(line ? { line } : {}), message, observations,
    ruleId: policy(category), fingerprint: hash([category, file, line, identity].join("|")),
    severity: "warning", confidence: "medium" };
}

function structure(d: Dimensions, project: PythonProject, bodies: PythonDecomposition) {
  const owners = bodies.functions.filter(f => f.population === "production" && f.measurement);
  const weak = Math.ceil(owners.length / 5);
  if (!weak) {
    d.maintainability = skip("maintainability", "No production statement bodies for syntax MI.");
    return;
  }
  const size = aggregatePopulation(owners.map(f => ({ id: f.id, value: f.measurement!.ownedStatements })),
    [[10, 10], [20, 8], [40, 6], [80, 4], [160, 0]], true, weak)!;
  const complexity = d.codeQuality.score!;
  const findings = owners.filter(f => f.measurement!.ownedStatements > 40).map(f =>
    finding("largePythonBody", f.file, f.line, "Review the responsibilities of this implementation.",
      { functionId: f.id, member: f.member, statements: f.measurement!.ownedStatements }, f.id));
  d.codeQuality = { ...d.codeQuality, ...grade("complexity-decomposition", ratio(Math.round(10 * (complexity + size.score)), 20),
    "Mean of Method Complexity and owned-statement Decomposition. Lambdas contribute only to complexity.",
    { methodComplexity: complexity, decomposition: size.score, statementBodies: owners.length },
    [...d.codeQuality.findings, ...findings], ["production-function-complexity", "owned-statements"],
    ["nested-definition-double-counting", "duplication-scoring", "coverage-scoring"],
    f => f.category === "largePythonBody" || f.category === "methodComplexityReview" && f.observations.population === "production"),
    displayName: "Complexity & Decomposition", decompositionPopulation: size };
  const volumes = new Map(project.modules.flatMap(m => m.volumes).map(row => [row.id, row]));
  const measurements = owners.map(f => {
    const row = volumes.get(f.id)!;
    const volume = Math.max(1, row.tokens * Math.log2(Math.max(2, row.unique)));
    const mi = 171 - 5.2 * Math.log(volume) - .23 * f.complexity - 16.2 * Math.log(Math.max(1, f.measurement!.ownedStatements));
    return { id: f.id, value: Math.max(0, Math.min(100, mi * 100 / 171)) };
  });
  const population = aggregatePopulation(measurements, [[0, 0], [40, 2], [60, 6], [80, 8], [100, 10]], false, weak)!;
  const low = measurements.flatMap(({ id, value }, i) => value < 40 ? [
    finding("lowSyntaxMI", owners[i].file, owners[i].line, "Review a low syntax maintainability index.",
      { functionId: id, member: owners[i].member, value }, id)] : []);
  d.maintainability = { ...grade("maintainability", population.score,
    "Syntax MI proxy from owned tokens, statements and CC. Weakest fifth receives 40% weight.",
    { owners: owners.length, weakCount: weak, below40: low.length }, low,
    ["owned-syntax-volume", "production-statement-bodies"], ["lambdas", "change-cost-prediction"]), measurements, population };
}

function handling(context: PythonErrorContext, project: PythonProject): Dimension {
  const handlers = context.handlerReview.handlers.filter(row => row.population === "production");
  const empty = handlers.filter(h => h.classification === "undocumented-no-op");
  const pending = new Map(empty.map(h => [h.id, h]));
  const patterns = new Map(context.contexts.map(row => [row.handlerId, row.classification.pattern]));
  const warnings: Finding[] = [];
  let unresolved = 0;
  for (const module of project.modules) {
    for (const row of module.emptyHandlers) {
      const handler = pending.get(row.id);
      if (!handler || handler.file !== module.file) throw new Error("Unknown or duplicate Python handler disposition.");
      pending.delete(row.id);
      if (patterns.get(row.id) && row.classification !== "explicit-fallback")
        throw new Error("Python fallback disposition disagrees with its context.");
      if (row.classification === "unresolved") unresolved++;
      if (row.classification !== "unexplained-swallowing-candidate") continue;
      if (row.reasons[0] !== "no-local-action-or-rationale-observed")
        throw new Error("Python handler candidate requires an unexplained fallthrough.");
      warnings.push(finding("unexplainedEmptyHandler", handler.file, handler.line,
        "No local action, rationale or supported fallback was found. Review whether suppression is intentional.",
        { handlerId: handler.id, member: handler.owner.member }, handler.id));
    }
  }
  if (pending.size) throw new Error("Missing Python handler dispositions.");
  const eligible = handlers.length - unresolved;
  if (!eligible) return skip("errorHandling", handlers.length ? "All empty handlers have unresolved context." : "No production exception handlers.");
  const affected = warnings.length;
  return grade("errorHandling", Math.min(affected ? 9 : 10, ratio(10 * (eligible - affected), eligible)),
    "Unexplained empty suites among eligible production handlers. Documented choices and explicit fallbacks are exempt.",
    { handlers: handlers.length, eligible, unresolved, affected, exemptPatterns: empty.length - affected - unresolved,
      documentedEmpty: handlers.filter(h => h.classification === "documented-no-op").length },
    warnings, ["owned-handler-suites", "local-documentation", "guarded-imports", "bounded-continuations"],
    ["unresolved-empty-suites", "semantic-recovery", "exception-type-resolution", "context-manager-suppression"]);
}

type ModuleRow = PythonProject["modules"][number];

function moduleParts(file: string) {
  return file.replace(/^src\//, "").replace(/\.py$/, "").split("/");
}

/** Use selected source roots as a boundary, without importing or resolving distributions. */
function importScope(row: ModuleRow, roots: Set<string>) {
  const path = moduleParts(row.file);
  const internal = new Set<string>(), outside = new Set<string>();
  for (const spelling of row.imports) {
    const level = spelling.match(/^\.+/)?.[0].length ?? 0;
    const root = spelling.split(".")[0];
    if (level) {
      // Keep an out-of-scope relative spelling distinct when the package root is unknown.
      internal.add(level < path.length ? [...path.slice(0, -level), spelling.slice(level)].join(".") : spelling);
    } else if (roots.has(root)) internal.add(spelling);
    else outside.add(root);
  }
  return { file: row.file, raw: row.imports.length, counted: internal.size + outside.size,
    internalTargets: [...internal].sort(), outsideRoots: [...outside].sort() };
}

function architecture(project: PythonProject, grouped: boolean): Dimension {
  const modules = project.modules.filter(m => !/(^|\/)__init__\.py$/.test(m.file));
  if (!modules.length) return skip("architecture", "No production modules outside package initializers.");
  const roots = new Set(project.modules.map(m => moduleParts(m.file)[0]));
  const rows = modules.map(m => ({ ...m, scope: grouped ? importScope(m, roots) : undefined }));
  const count = (m: typeof rows[number]) => m.scope?.counted ?? m.imports.length;
  const hotspots = rows.filter(m => count(m) > 10);
  const worst = Math.max(...rows.map(count));
  const penalty = Math.min(6, 12 * hotspots.length / modules.length) + Math.min(4, 2 * Math.max(0, worst / 10 - 1));
  const rawHotspots = rows.filter(m => m.imports.length > 10);
  const dimension = grade(grouped ? "architecture-import-scope" : "architecture", ratio(Math.round((10 - penalty) * 1e6), 1e6),
    grouped ? "Import fan-out counts distinct project targets and one per outside import root. Review signals only." :
      "Import fan-out by production module. Hotspot prevalence and peak severity are review signals.",
    { eligibleModules: modules.length, hotspots: hotspots.length, worst, threshold: 10,
      ...(grouped ? { rawHotspots: rawHotspots.length, rawWorst: Math.max(...rows.map(m => m.imports.length)) } : {}) },
    hotspots.map(m => finding("importFanOut", m.file, undefined, "Review this module's import dependencies.",
      { imports: m.imports, ...(m.scope ? { importScope: m.scope } : {}) })),
    grouped ? ["distinct-project-targets", "outside-import-roots"] : ["distinct-static-module-spellings"],
    ["standard-library-imports", "package-initializers", "runtime-imports", "resolved-coupling"]);
  if (grouped) {
    dimension.importReview = rawHotspots.map(m => m.scope);
    dimension.measurementHash = hash(JSON.stringify(rows.map(m => [m.file, m.imports])));
  }
  return dimension;
}

function testChecks(project: PythonProject): Dimension {
  const cases = project.tests.flatMap(t => t.cases.map(c => ({ ...c, file: t.file })));
  const assessed = cases.filter(c => c.status !== "conditional");
  const active = assessed.filter(c => c.status === "active");
  const direct = active.filter(c => c.check === "direct").length;
  const delegated = active.filter(c => c.check === "delegated").length;
  const withChecks = direct + delegated;
  const summary = { tests: cases.length, assessed: assessed.length, active: active.length,
    direct, delegated, withChecks, withoutRecognizedCheck: active.length - withChecks,
    skipped: assessed.filter(c => c.status === "skipped").length,
    placeholders: assessed.filter(c => c.status === "placeholder").length,
    conditional: cases.length - assessed.length };
  if (!assessed.length && project.tests.length) {
    return { ...skip("test-checks", cases.length ? "Only conditionally enabled tests were recognized." :
      "Test files were selected, but no supported test definitions were recognized."), summary };
  }
  const inactive = assessed.filter(c => c.status !== "active").map(c => finding("inactiveTest", c.file,
    c.line, "Review a skipped or placeholder test.", { member: c.member, status: c.status }));
  const checks = grade("test-checks", assessed.length ? ratio(2 * active.length + 8 * withChecks, assessed.length) : 0,
    "Two points per active definition and eight for a recognized direct or delegated check. Conditional tests are excluded.",
    summary, inactive, ["test-definitions", "direct-assertions", "bounded-test-helpers"],
    ["execution", "coverage", "dynamic-discovery", "conditional-tests", "parameter-expansion"]);
  return { ...checks, summary };
}

function testing(project: PythonProject, facts: SourceFacts): Dimension {
  const filters = facts.selection!.options;
  if (project.documentation.status === "single-file") return skip("testing", "Single-file scope omits project test discovery.");
  const unavailable = project.tests.filter(t => t.status === "unavailable");
  if (unavailable.length) return skip("testing",
    "Incomplete test discovery. Cannot read or parse " + unavailable.map(t => t.file).slice(0, 3).join(", ") +
    (unavailable.length > 3 ? " and " + (unavailable.length - 3) + " more files." : "."));
  if (!project.tests.length && (filters.include.length || filters.exclude.length))
    return skip("testing", "No test files in the filtered selection.");
  if (project.version >= 3) return testChecks(project);
  const cases = project.tests.flatMap(file => file.cases.map(item => ({ ...item, file: file.file })));
  const active = cases.filter(c => c.status === "active");
  const checking = active.filter(c => c.assertion);
  return grade("testing", cases.length ? ratio(8 * active.length + 2 * checking.length, cases.length) : 0,
    "Static pytest and unittest signals. Active cases receive eight points and direct checks two more.",
    { tests: cases.length, active: active.length, withChecks: checking.length,
      placeholders: cases.filter(c => c.status === "placeholder").length, skipped: cases.filter(c => c.status === "skipped").length },
    cases.filter(c => c.status !== "active").map(c => finding("inactiveTest", c.file, c.line, "Review a skipped or placeholder test.",
      { member: c.member, status: c.status })), ["test-definitions", "direct-assertions"], ["execution", "coverage", "helper-assertions"]);
}

function security(project: PythonProject): Dimension {
  const warnings = project.modules.flatMap(m => m.security.map(s => finding(s.kind, m.file, s.line,
    "Review the security-sensitive call and its inputs. This syntax alone does not establish exploitability.", s, String(s.column))));
  return grade("security", warnings.length ? warnings.length === 1 ? 6 : 4 : 10,
    "Selected import-resolved calls with disabled TLS verification, dynamic shell arguments or an unsafe YAML loader.",
    { sites: warnings.length, modules: project.modules.length }, warnings, ["bounded-call-catalogue"],
    ["data-flow", "runtime-security", "dependency-advisories", "unresolved-receivers"]);
}

function documentation(doc: PythonProject["documentation"]): Dimension {
  if (doc.status === "unavailable" || doc.status === "single-file")
    return skip("documentation", "Project README unavailable for this scope.");
  const readme = doc.status === "measured" && doc.substantive;
  const usage = readme && doc.status === "measured" && doc.usage;
  const testing = readme && doc.status === "measured" && doc.testing;
  return grade("documentation", Number(readme) * 4 + Number(usage) * 3 + Number(testing) * 3,
    doc.status === "measured" && doc.signals ? "Substantive root README with installation or usage and test or contribution guidance." :
      "Root README presence and usage and testing/contribution signals.", { readme, usage, testing }, [],
    ["root-readme"], ["prose-accuracy", "api-completeness"]);
}

function dependencies(report: PythonProject["dependencies"]): Dimension {
  if (report.status !== "measured") return skip("dependencyManagement", "No supported static project.dependencies array.");
  const hazards = new Map<string, string>();
  for (const { name, kind } of report.requirements) {
    if (kind === "insecure-url" || kind === "mutable-url" && !hazards.has(name)) hazards.set(name, kind);
  }
  const warnings = [...hazards].map(([name, kind]) => finding("dependencyReference", "pyproject.toml", undefined,
    "Review direct dependency transport or pin the source to an immutable revision.", { name, kind }, name));
  const insecure = [...hazards.values()].includes("insecure-url");
  return grade("dependencyManagement", insecure ? 2 : hazards.size ? 6 : 10,
    "Direct dependency source integrity only. Registry constraints and intentional version pins do not establish freshness.",
    { declarations: report.requirements.length, affectedPackages: hazards.size, insecureTransport: insecure }, warnings,
    ["static-project-dependencies", "direct-url-transport-and-immutability"], ["advisories", "resolution", "transitives", "upgrade-compatibility"]);
}

function securityUsage(project: PythonProject): Dimension {
  const sites = project.modules.flatMap(m => m.security.map(site => ({ file: m.file, site })));
  const assessed = sites.filter(({ site }) => site.status !== "unresolved");
  const warnings = assessed.filter(({ site }) => site.status === "flagged").map(({ file, site }) =>
    finding(site.kind, file, site.line, "Review the call and its inputs. The pattern alone cannot establish exploitability.",
      site, String(site.column)));
  const counts = new Map<string, { assessed: number; unresolved: number; flagged: number }>();
  for (const { site } of sites) {
    const row = counts.get(site.kind) ?? { assessed: 0, unresolved: 0, flagged: 0 };
    if (site.status === "unresolved") row.unresolved++;
    else row.assessed++;
    if (site.status === "flagged") row.flagged++;
    counts.set(site.kind, row);
  }
  const summary = { candidates: sites.length, assessed: assessed.length, unresolved: sites.length - assessed.length,
    flagged: warnings.length, byRule: Object.fromEntries(counts) };
  const dimension = assessed.length ? grade("security-usage", warnings.length ? warnings.length === 1 ? 6 : 4 : 10,
    "Assessed shell invocation, TLS configuration and YAML loading calls. Unknown sites receive no credit.",
    summary, warnings, ["lexical-imports", "catalogue-calls"], ["data-flow", "runtime-security", "unresolved-sites"]) :
    skip("security-usage", sites.length ? "All recognized security calls have unresolved bindings or options." :
      "No calls in the supported Python security catalogue.");
  return { ...dimension, summary };
}

function dependencyHealth(report: PythonProject["dependencies"], multipleFormats: boolean): Dimension {
  if (report.status !== "measured")
    return skip("dependency-health", report.status === "single-file" ? "Single-file selection has no project dependency inventory." :
      report.status === "missing" ? "No supported Python dependency manifest." : "Unsupported, dynamic or unreadable project dependencies.");
  const runtime = report.requirements.filter(r => r.scope === "runtime");
  const checks = runtime.filter(r => !r.marker && (r.kind.endsWith("-url") ||
    ["compatible", "incompatible"].includes(r.match!) || r.advisories !== null));
  const risks = new Map<string, { score: number; category: string; message: string; observations: Record<string, unknown> }>();
  for (const row of checks) {
    function add(score: number, category: string, message: string) {
      const key = row.name + "/" + category;
      if ((risks.get(key)?.score ?? 10) > score)
        risks.set(key, { score, category, message, observations: { name: row.name, kind: row.kind,
          specifier: row.specifier, lockedVersion: row.version, advisories: row.advisories } });
    }
    if (row.kind === "insecure-url") add(2, "dependencyReference", "Review plain HTTP transport for this dependency.");
    if (row.kind === "mutable-url") add(6, "dependencyReference", "Review whether the direct source needs an immutable revision.");
    if (row.match === "incompatible") add(4, "dependencyLockMismatch", "The unique locked version falls outside the declared requirement.");
    if (row.advisories?.length) add(2, "dependencyAdvisory", "Review advisory IDs for this locked version in the supplied snapshot.");
  }
  const findings = [...risks].map(([key, r]) => finding(r.category, report.file!, undefined, r.message, r.observations, key));
  const summary = { declarations: report.requirements.length, runtime: runtime.length, assessed: checks.length,
    unresolved: runtime.length - checks.length, locked: runtime.filter(r => r.version).length,
    checkedAdvisories: runtime.filter(r => r.advisories !== null).length,
    snapshot: report.snapshot, lock: report.lock, flagged: findings.length };
  const dimension = checks.length ? grade("dependency-health", Math.min(10, ...[...risks.values()].map(r => r.score)),
    multipleFormats ? "Runtime direct references, unambiguous locked constraint matches and supplied exact-version advisory records." :
      "Runtime direct references, unambiguous uv.lock constraint matches and supplied exact-version advisory records.",
    summary, findings, ["direct-references", "runtime-lock-consistency", "supplied-advisories"],
    ["transitive-health", "freshness", "inactive-groups", "conditional-requirements", "runtime-compatibility"]) :
    skip("dependency-health", "No assessable runtime direct references, locked constraints or exact advisory observations.");
  return { ...dimension, summary };
}

export function scoreProject(d: Dimensions, project: PythonProject, facts: SourceFacts,
  bodies: PythonDecomposition, context: PythonErrorContext, groupedImports: boolean) {
  d.errorHandling = { ...d.errorHandling, ...handling(context, project) };
  if (facts.functions.some(fn => fn.population === "production")) {
    structure(d, project, bodies);
    d.architecture = architecture(project, groupedImports);
    d.security = project.version >= 2 ? securityUsage(project) : security(project);
    d.testing = testing(project, facts);
    d.documentation = documentation(project.documentation);
    d.dependencyManagement = project.version >= 2 ? dependencyHealth(project.dependencies, project.version >= 4) : dependencies(project.dependencies);
  } else {
    for (const key of ["maintainability", "architecture", "security", "testing", "documentation", "dependencyManagement"] as const)
      d[key] = skip(key, "No selected production implementations.");
  }
  d.architecture.projectMetrics = project;
  if (project.version >= 4) d.documentation.measurementHash = hash(JSON.stringify(project.documentation));
  if (project.version >= 3) d.testing.measurementHash = hash(JSON.stringify(project.tests));
  if (project.version >= 2) {
    d.security.measurementHash = hash(JSON.stringify(project.modules.map(m => [m.file, m.security])));
    d.dependencyManagement.measurementHash = hash(JSON.stringify(project.dependencies));
  }
}
