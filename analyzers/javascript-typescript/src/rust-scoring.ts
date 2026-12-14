import { aggregatePopulation, complexityAnchors } from '#source-facts/population.mjs';
import { fraction, roundScore } from './score-arithmetic.js';
import { firstMatch } from './scoring-decision.js';
import { scored, hash, type Dimension, type Finding } from './evidence.js';
import type { DimensionKey } from './scorecard-contract.js';
import type { RustDependencies } from './rust-dependencies.js';

export const rustVersion = '0.1.0';
export const rustRuleset = 'rust-2026-12-09-scoped-v1';
export interface RustOperation { kind: string; line: number; documented: boolean; detail: string }
export interface RustFunction {
  id: string; file: string; member: string; line: number; column: number; population: string;
  complexity: number; statements: number; decisions: Record<string, number>; tokenCount: number; uniqueTokens: number;
  asyncOwner: boolean; public: boolean; documented: boolean; test: boolean; ignored: boolean;
  assertions: number; fallible: boolean; operations: RustOperation[]; macroCalls: number;
}
export interface RustMeasurements {
  version: 1; parser: 'syn'; parserVersion: '2.0.110';
  functions: RustFunction[];
  files: { file: string; category: string; contentSha256: string; imports: string[]; macros: number; conditionalItems: number }[];
  documentation: { package: string; readme: boolean; usage: boolean; testing: boolean }[];
  dependencies: RustDependencies;
  gaps: string[];
}
const round = (value: number) => roundScore(fraction(BigInt(Math.round(value * 1_000_000)), 1_000_000n));
const unavailable = (key: string, reason: string): Dimension => ({ status: 'skipped', basis: reason, findings: [],
  scope: { id: `rust/${key}/v1`, coverage: 'partial', includes: [], excludes: ['missing-population-or-evidence'] } });
function dimension(key: string, score: number, basis: string, inputs: Record<string, unknown>, findings: Finding[], includes: string[], excludes: string[] = []): Dimension {
  const decision = firstMatch(`rust/${key}/v1`, inputs, [{ id: 'population', condition: 'recorded Rust policy inputs', matched: true, score,
    categories: [...new Set(findings.map(f => f.category))] }]);
  return { ...scored(decision, basis, findings, inputs), scope: { id: decision.policy, coverage: 'partial', includes,
    excludes: ['macro-expansion', 'compiler-type-resolution', 'runtime-correctness', ...excludes] } };
}
function finding(key: string, category: string, fn: RustFunction, message: string, observations: Record<string, unknown> = {}): Finding {
  return { category, ruleId: `rust/${key}/${category}`, fingerprint: hash(`${key}|${category}|${fn.id}`),
    file: fn.file, line: fn.line, member: fn.member, severity: 'warning', confidence: 'medium', message,
    observations: { scoreDisposition: 'policyInput', ...observations } };
}
export function rustDimensions(measurements: RustMeasurements): Record<DimensionKey, Dimension> {
  const owners = measurements.functions.filter(f => f.population === 'production');
  const result = {} as Record<DimensionKey, Dimension>;
  const complexity = aggregatePopulation(owners.map(f => ({ id: f.id, value: f.complexity })), complexityAnchors, true, 1);
  const decomposition = aggregatePopulation(owners.map(f => ({ id: f.id, value: f.statements })), [[10, 10], [20, 8], [40, 6], [80, 4], [160, 0]], true, Math.ceil(owners.length / 5));
  result.codeQuality = complexity && decomposition ? {
    ...dimension('codeQuality', round((complexity.score + decomposition.score) / 2),
      'Complexity & Decomposition: mean of method complexity and owned-statement decomposition. Syntax-only; unexpanded macro bodies are outside measurement.',
      { methodComplexity: complexity.score, decomposition: decomposition.score, eligibleOwners: owners.length, macroCalls: owners.reduce((n, f) => n + f.macroCalls, 0) },
      owners.filter(f => f.complexity > 10 || f.statements > 40).map(f => finding('codeQuality', 'complexityOrSizeHotspot', f, 'Review this implementation body.', { complexity: f.complexity, ownedStatements: f.statements })),
      ['owned-function-complexity', 'owned-statements', 'once-only-populations']), displayName: 'Complexity & Decomposition', componentDetails: { methodComplexity: complexity, decomposition }
  } : unavailable('codeQuality', 'No production implementation bodies.');
  const mi = owners.map(f => {
    const volume = Math.max(1, f.tokenCount * Math.log2(Math.max(2, f.uniqueTokens)));
    return { id: f.id, value: Math.max(0, Math.min(100, (171 - 5.2 * Math.log(volume) - .23 * f.complexity - 16.2 * Math.log(Math.max(1, f.statements))) * 100 / 171)) };
  });
  const miPopulation = aggregatePopulation(mi, [[0, 0], [40, 2], [60, 6], [80, 8], [100, 10]], false, Math.ceil(owners.length / 5));
  result.maintainability = miPopulation ? { ...dimension('maintainability', miPopulation.score,
    'Rust syntax-based MI proxy: exclusive identifiers/literals/operators, CC and owned statements. Weakest quintile 40%, remainder 60%; not cross-language-equivalent or a change-cost estimate.',
    { eligibleOwners: owners.length, measurements: mi, population: miPopulation }, [], ['owned-syntax-mi-proxy']) } : unavailable('maintainability', 'No production implementation bodies.');
  const fallible = owners.filter(f => f.fallible);
  const unexplained = fallible.filter(f => f.operations.some(o => ['panicExtraction', 'panicMacro'].includes(o.kind) && !o.documented));
  result.errorHandling = fallible.length ? dimension('errorHandling', Math.min(unexplained.length ? 9 : 10, round(10 - 10 * unexplained.length / fallible.length)),
    'Partial Error Handling: unexplained panic/extraction syntax among fallible owners. Question-mark propagation and documented intent are honored; receiver types and recovery correctness are not resolved.',
    { eligibleOwners: fallible.length, affectedOwners: unexplained.length, countingUnit: 'distinct-owner', formula: 'min(10-10*affected/eligible, affected?9:10)' },
    unexplained.map(f => finding('errorHandling', 'unexplainedPanicPath', f, 'Review an unexplained panic-prone operation; syntax does not prove its receiver type or a reachable failure.')),
    ['result-return-spelling', 'question-mark-propagation', 'panic-extraction-spelling', 'documented-intent']) : unavailable('errorHandling', 'No recognized fallible implementation population.');
  const asyncOwners = owners.filter(f => f.asyncOwner), blocked = asyncOwners.filter(f => f.operations.some(o => o.kind === 'blockingCall' && !o.documented));
  const rate = asyncOwners.length ? blocked.length / asyncOwners.length : 0;
  const asyncScore = rate < .01 ? 10 : rate < .02 ? 9 : rate < .05 ? 8 : rate <= .1 ? 6 : rate <= .15 ? 4 : rate <= .2 ? 2 : 0;
  result.performanceAsync = asyncOwners.length ? dimension('performanceAsync', asyncScore,
    'Async/Blocking Usage: recognized fully-qualified standard blocking calls in owned async bodies. Deferred synchronous closures add no penalty; unknown receiver and helper calls remain unassessed.',
    { eligibleOwners: asyncOwners.length, affectedOwners: blocked.length, affectedRate: rate },
    blocked.map(f => finding('performanceAsync', 'blockingInAsync', f, 'Review blocking standard-library syntax in an async owner.')),
    ['async-functions-and-blocks', 'qualified-std-blocking-catalogue', 'documented-intent'], ['transitive-call-flow', 'runtime-throughput']) : unavailable('performanceAsync', 'No production async owners.');
  const unsafe = owners.filter(f => f.operations.some(o => o.kind === 'unsafeBlock'));
  const undocumented = unsafe.filter(f => f.operations.some(o => o.kind === 'unsafeBlock' && !o.documented));
  result.security = owners.length ? dimension('security', undocumented.length ? Math.min(9, round(10 - 10 * undocumented.length / unsafe.length)) : 10,
    'Partial Security: rationale at unsafe source boundaries. Documented unsafe operations are intentional and not penalized. This does not establish memory safety, application security or absence of vulnerabilities.',
    { unsafeOwners: unsafe.length, undocumentedOwners: undocumented.length },
    undocumented.map(f => finding('security', 'undocumentedUnsafe', f, 'Document the safety invariant for this unsafe boundary.')),
    ['unsafe-block-rationale'], ['unsafe-ffi-signatures', 'authentication', 'taint-analysis', 'secret-detection']) : unavailable('security', 'No production implementation bodies.');
  const tests = measurements.functions.filter(f => f.test && f.population === 'test');
  const active = tests.filter(f => !f.ignored && !f.operations.some(o => ['todo', 'unimplemented'].includes(o.detail)));
  const assertions = active.filter(f => f.assertions > 0);
  result.testing = dimension('testing', tests.length ? round((8 * active.length + 2 * assertions.length) / tests.length) : 0,
    'Partial Testing: test attributes, ignored/placeholders and direct assertion macros. Does not execute tests or measure coverage; custom test frameworks and assertion helpers may be unrecognized.',
    { recognizedTests: tests.length, activeTests: active.length, assertionBearingTests: assertions.length, execution: 'notPerformed', coverage: 'notMeasured' }, [],
    ['test-attributes', 'ignore-attributes', 'direct-assertion-macros'], ['doctest-execution', 'custom-test-frameworks']);
  const docs = measurements.documentation;
  result.documentation = docs.length ? dimension('documentation', round(docs.reduce((n, d) => n + (d.readme ? 4 : 0) + (d.usage ? 3 : 0) + (d.testing ? 3 : 0), 0) / docs.length),
    'Partial Documentation: substantive README and discoverable usage/testing guidance per selected crate. Does not establish prose correctness or API documentation completeness.',
    { packages: docs, publicBodies: owners.filter(f => f.public).length, documentedPublicBodies: owners.filter(f => f.public && f.documented).length }, [], ['crate-readme', 'usage-testing-guidance']) : unavailable('documentation', 'No selected crates.');
  const modules = measurements.files.filter(f => f.category === 'production' && owners.some(o => o.file === f.file));
  const hotspots = modules.filter(m => m.imports.length > 10), worst = Math.max(0, ...modules.map(m => m.imports.length / 10));
  result.architecture = modules.length ? dimension('architecture', round(10 - Math.min(6, 12 * hotspots.length / modules.length) - Math.min(4, 2 * Math.max(0, worst - 1))),
    'Partial Architecture: implementation import-target concentration per source file. Reexports are excluded. Import spelling does not establish runtime coupling or a SOLID defect.',
    { eligibleModules: modules.length, hotspots: hotspots.length, worstRatio: worst, modules: modules.map(m => ({ file: m.file, imports: m.imports })) }, [], ['implementation-use-targets'], ['macro-generated-dependencies', 'type-resolution']) : unavailable('architecture', 'No production implementation modules.');
  const deps = measurements.dependencies;
  result.dependencyManagement = deps.status === 'available' ? { ...dimension('dependencyManagement', deps.advisories.length ? 2 : deps.warnings.length ? 8 : 10,
    'Partial Dependency Management: selected Cargo.lock graph and RustSec advisories when requested. Any known advisory caps at 2; audit warnings cap at 8. No runtime reachability or compatibility claim.',
    { packages: deps.packages.length, advisories: deps.advisories.length, warnings: deps.warnings.length, reason: deps.reason }, [], ['selected-lock-graph', 'rustsec-if-requested'], ['private-registry-health', 'upgrade-compatibility']), dependencyEvidence: deps } :
    { ...unavailable('dependencyManagement', deps.reason), dependencyEvidence: deps };
  return result;
}
