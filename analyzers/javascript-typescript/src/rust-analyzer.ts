import fs from 'node:fs';
import path from 'node:path';
import { isDeepStrictEqual } from 'node:util';
import { validateSourceFacts, type SourceFacts } from '#source-facts/contract.mjs';
import { hash, invocationIds, type Evidence, type Dimension } from './evidence.js';
import { dimensionKeys } from './scorecard-contract.js';
import { rustProject, relative, contained } from './rust-project.js';
import { rustDependencies } from './rust-dependencies.js';
import { rustParse } from './rust-parser.js';
import { rustDimensions, rustRuleset, rustVersion, type RustMeasurements, type RustFunction } from './rust-scoring.js';

export interface RustOptions { project: string; runId?: string; auditId?: string; dependencyMetadata?: boolean }
function sourceFacts(m: RustMeasurements, complete: boolean): SourceFacts {
  return { schemaVersion: 1, language: 'rust', producer: { name: 'codetestament-rust-facts', version: rustVersion, parser: m.parser, parserVersion: m.parserVersion },
    measurementPolicy: rustRuleset, status: complete ? 'complete' : 'incomplete',
    capabilities: { functionComplexity: 'available', coverage: 'unsupported', maintainability: 'unsupported' },
    scope: { description: 'Production Rust syntax; exclusive function/closure/async bodies, all written cfg alternatives.', excludes: ['tests', 'support', 'generated', 'macro-expansion', 'compiler-type-resolution'] },
    diagnostics: complete ? [] : m.gaps.map(message => ({ code: 'rustParse', message })),
    functions: m.functions.filter(f => f.population === 'production').map(f => ({ id: f.id, file: f.file, member: f.member, line: f.line,
      ownership: 'exclusive-function-body', complexity: { value: f.complexity, baseline: 1, decisions: f.decisions } })) };
}
function dimensions(measurements: RustMeasurements, complete: boolean) {
  const result = rustDimensions(measurements);
  if (!complete) for (const key of dimensionKeys) result[key] = { status: 'failed', findings: [], basis: 'Rust analysis incomplete; partial measurements are diagnostic only.' };
  result.codeQuality.rustMeasurements = measurements;
  result.codeQuality.sourceFacts = sourceFacts(measurements, complete);
  return result;
}
export async function analyzeRust(options: RustOptions): Promise<Evidence> {
  const ids = invocationIds(options.runId, options.auditId), project = await rustProject(options.project);
  const files = project.files.filter(f => ['production', 'test'].includes(f.category));
  const parsed = await rustParse({ files });
  const testPrefixes = parsed.flatMap((row: any) => (row.testModules ?? []).map((name: string) =>
    path.posix.join(path.posix.dirname(row.file), ['lib.rs', 'main.rs', 'mod.rs'].includes(path.posix.basename(row.file)) ? '' : path.posix.basename(row.file, '.rs'), name)));
  for (const row of parsed) if (testPrefixes.some((prefix: string) => row.file === prefix + '.rs' || row.file.startsWith(prefix + '/'))) {
    for (const fn of row.functions) fn.population = 'test';
    files.find(f => f.file === row.file)!.category = 'test';
  }
  const functions: RustFunction[] = [], counts = new Map<string, number>();
  for (const row of parsed) for (const fn of row.functions) {
    const identity = `${row.file}|${fn.member.replace(/@\d+:\d+/g, '@body')}`, occurrence = counts.get(identity) ?? 0;
    counts.set(identity, occurrence + 1);
    functions.push({ ...fn, file: row.file, id: hash(`${identity}|${occurrence}`) });
  }
  const gaps = [...project.gaps, ...parsed.flatMap((f: any) => f.diagnostics.map((message: string) => `${f.file}: ${message}`))];
  const documentation = project.packages.map(p => {
    const directory = path.dirname(p.manifest_path);
    const candidates = [p.readme ? path.resolve(directory, p.readme) : null, ...['README.md', 'README.rst', 'README'].map(n => path.join(directory, n)), path.join(project.root, 'README.md')].filter(Boolean) as string[];
    const readme = candidates.find(f => contained(project.root, f) && fs.existsSync(f) && !fs.lstatSync(f).isSymbolicLink() && fs.statSync(f).isFile());
    const text = readme ? fs.readFileSync(readme, 'utf8') : '';
    return { package: p.name, readme: text.replace(/[#*\s]/g, '').length >= 40,
      usage: /\b(usage|example|install|getting started|quickstart)\b/i.test(text), testing: /\b(test|testing|contribut|verification|cargo test)\w*/i.test(text) };
  });
  const measurements: RustMeasurements = { version: 1, parser: 'syn', parserVersion: '2.0.110', functions,
    files: parsed.map((f: any) => ({ file: f.file, category: files.find(i => i.file === f.file)!.category,
      contentSha256: files.find(i => i.file === f.file)!.contentSha256, imports: f.imports, macros: f.macros, conditionalItems: f.conditionalItems })),
    documentation, dependencies: await rustDependencies(project, !!options.dependencyMetadata), gaps };
  const complete = !gaps.length;
  return { schemaVersion: 3, generatedAtUtc: new Date().toISOString(), tool: { name: 'CodeTestament.Rust', version: rustVersion, ecosystem: 'rust' },
    subject: { root: project.root, entryPoint: project.entryPoint, name: project.packages.map(p => p.name).sort().join(','), variant: 'source' },
    filters: { totalUnits: project.files.length, analyzedUnits: files.length, skipped: [...project.excluded,
      ...project.files.filter(f => !files.includes(f)).map(f => ({ name: f.file, reason: f.category }))] },
    population: { types: 0, members: functions.filter(f => f.population === 'production').length },
    dimensions: dimensions(measurements, complete),
    analysis: { ...ids, status: complete ? 'complete' : 'incomplete', ruleset: rustRuleset, calibration: 'uncalibrated',
      configurationFingerprint: hash(JSON.stringify([rustRuleset, 'written-cfg-union', project.packages.map(p => relative(project.root, p.manifest_path)).sort(), !!options.dependencyMetadata])),
      diagnostics: gaps.map(message => ({ kind: 'rustSource', message })), suppressions: [] } };
}
/** Offline replay validation prevents altered scores/populations from being accepted by the shared reader. */
export function validateRustEvidence(evidence: Evidence) {
  if (evidence.tool.ecosystem !== 'rust') return;
  if (evidence.tool.name !== 'CodeTestament.Rust' || evidence.tool.version !== rustVersion || evidence.analysis.ruleset !== rustRuleset) throw new Error('Unsupported Rust producer or policy.');
  const m = evidence.dimensions.codeQuality.rustMeasurements as RustMeasurements;
  if (!m || m.version !== 1 || m.parser !== 'syn' || m.parserVersion !== '2.0.110' || !Array.isArray(m.functions) || !Array.isArray(m.files) || !Array.isArray(m.gaps)) throw new Error('Missing Rust measurements.');
  const safe = (file: string) => typeof file === 'string' && !!file && !file.includes('\\') && !file.startsWith('/') && !file.split('/').includes('..') && !/^[A-Za-z]:/.test(file);
  const ids = new Set<string>();
  for (const f of m.files) if (!safe(f.file) || !/^[a-f0-9]{64}$/.test(f.contentSha256) || !Array.isArray(f.imports) || new Set(f.imports).size !== f.imports.length) throw new Error('Invalid Rust file inventory.');
  for (const f of m.functions) {
    if (!/^[a-f0-9]{64}$/.test(f.id) || ids.has(f.id) || !m.files.some(i => i.file === f.file) || !['production', 'test'].includes(f.population)) throw new Error('Invalid Rust function identity/population.');
    ids.add(f.id);
    for (const value of [f.asyncOwner, f.public, f.documented, f.test, f.ignored, f.fallible])
      if (typeof value !== 'boolean') throw new Error('Invalid Rust function classification.');
    for (const [name, value] of Object.entries({ complexity: f.complexity, statements: f.statements, line: f.line, tokenCount: f.tokenCount, uniqueTokens: f.uniqueTokens, assertions: f.assertions, macroCalls: f.macroCalls, ...f.decisions }))
      if (!Number.isSafeInteger(value) || value < (['complexity', 'line'].includes(name) ? 1 : 0)) throw new Error('Invalid Rust measurement: ' + name);
    if (f.complexity !== 1 + Object.values(f.decisions).reduce((a, b) => a + b, 0) || f.uniqueTokens > f.tokenCount) throw new Error('Rust measurement totals disagree.');
    if (!Array.isArray(f.operations) || f.operations.some(o => !['unsafeBlock', 'panicExtraction', 'panicMacro', 'blockingCall'].includes(o.kind) || typeof o.documented !== 'boolean' || !Number.isSafeInteger(o.line) || o.line < 1)) throw new Error('Invalid Rust operations.');
  }
  const complete = evidence.analysis.status === 'complete';
  if (complete !== (m.gaps.length === 0)) throw new Error('Rust completion and diagnostics disagree.');
  const facts = sourceFacts(m, complete); validateSourceFacts(facts);
  if (evidence.population.members !== facts.functions.length || evidence.population.types !== 0 ||
      !isDeepStrictEqual(evidence.dimensions, dimensions(m, complete))) throw new Error('Rust evidence differs from recomputed decisions or population.');
}
