import fs from 'node:fs';
import os from 'node:os';
import { spawnSync } from 'node:child_process';
import type { RustProject } from './rust-project.js';
import { rustParse } from './rust-parser.js';

export interface RustDependencies {
  status: 'available' | 'unavailable'; reason: string; lockSha256?: string;
  packages: { name: string; version: string; source?: string }[];
  advisories: { id: string; package: string; version: string; url?: string }[];
  warnings: { kind: string; package: string; version: string }[];
  database?: unknown; mode: 'offline' | 'rustsec';
}
export async function rustDependencies(project: RustProject, query: boolean): Promise<RustDependencies> {
  const result: RustDependencies = { status: 'unavailable', reason: '', lockSha256: project.lockSha256, packages: [], advisories: [], warnings: [], mode: query ? 'rustsec' : 'offline' };
  const fail = (reason: string) => ({ ...result, reason });
  const declarations = project.packages.flatMap(p => p.dependencies);
  if (!declarations.length && !project.lock) return { ...result, status: 'available', reason: 'No declared dependencies; no registry query required.' };
  if (!project.lock || ![3, 4].includes(project.lock.version) || !Array.isArray(project.lock.package)) return fail('A supported Cargo.lock v3/v4 is required.');
  const packages = project.lock.package as { name: string; version: string; source?: string; dependencies?: string[] }[];
  const selected = new Set<number>();
  function walk(index: number) {
    if (selected.has(index)) return; selected.add(index);
    for (const dependency of packages[index].dependencies ?? []) {
      const [name, version] = dependency.split(' ');
      const candidates = packages.map((p, i) => ({ p, i })).filter(({ p }) => p.name === name && (!version || p.version === version));
      if (candidates.length !== 1) throw new Error('Ambiguous or missing lock dependency: ' + dependency);
      walk(candidates[0].i);
    }
  }
  try {
    for (const pkg of project.packages) {
      const index = packages.findIndex(p => p.name === pkg.name && p.version === pkg.version && !p.source);
      if (index < 0) throw new Error('Selected crate is absent from Cargo.lock: ' + pkg.name);
      walk(index);
      const direct = (packages[index].dependencies ?? []).map(reference => reference.split(' '));
      for (const dep of pkg.dependencies) {
        const candidates = packages.filter(p => p.name === dep.name && direct.some(([name, version]) => p.name === name && (!version || p.version === version)));
        if (!candidates.length) throw new Error('Declared dependency is absent from lock: ' + dep.name);
        const matches = await rustParse({ versionChecks: candidates.map(p => ({ requirement: dep.req, version: p.version })) });
        if (!matches.some(Boolean)) throw new Error('Lockfile does not satisfy manifest range: ' + dep.name);
      }
    }
  } catch (error) { return fail(String(error)); }
  result.packages = [...selected].map(i => packages[i]).map(({ name, version, source }) => ({ name, version, ...(source ? { source } : {}) }));
  const external = result.packages.filter(p => p.source);
  if (!external.length) return { ...result, status: 'available', reason: 'Selected lock graph has no external packages.' };
  if (external.some(p => p.source !== 'registry+https://github.com/rust-lang/crates.io-index')) return fail('Private/git/alternate-registry health is unavailable; no clean score is inferred.');
  if (!query) return fail('Cargo.lock inventory is available. Request --dependency-metadata with cargo-audit installed for RustSec assessment.');
  const before = fs.readFileSync(project.lockPath);
  // cargo-audit is a separate, explicit prerequisite. No automatic installation or target build.
  const child = spawnSync('cargo', ['audit', '--json', '--file', project.lockPath], { cwd: os.tmpdir(), encoding: 'utf8', windowsHide: true, timeout: 180_000, maxBuffer: 32 * 1024 * 1024 });
  if (!fs.readFileSync(project.lockPath).equals(before)) return fail('Cargo.lock changed during the audit; discard this assessment.');
  if (child.error || ![0, 1].includes(child.status ?? -1)) return fail('RustSec query failed: ' + (child.error?.message ?? child.stderr.slice(0, 1200)));
  return rustAuditReport(result, child.stdout);
}
/** Validate the audit envelope before assigning any clean dependency score. */
export function rustAuditReport(inventory: RustDependencies, stdout: string): RustDependencies {
  const result = { ...inventory, advisories: [] as RustDependencies['advisories'], warnings: [] as RustDependencies['warnings'] };
  try {
    const report = JSON.parse(stdout);
    if (!report.database || !Array.isArray(report.vulnerabilities?.list) || typeof report.vulnerabilities.found !== 'boolean' ||
        report.vulnerabilities.count !== report.vulnerabilities.list.length || report.vulnerabilities.found !== (report.vulnerabilities.count > 0)) throw new Error('Invalid cargo-audit report');
    const relevant = (p: any) => result.packages.some(x => x.name === p?.name && x.version === p?.version);
    for (const row of report.vulnerabilities.list) {
      if (typeof row.advisory?.id !== 'string' || typeof row.package?.name !== 'string' || typeof row.package?.version !== 'string') throw new Error('Incomplete RustSec advisory');
      if (relevant(row.package)) result.advisories.push({ id: row.advisory.id, package: row.package.name, version: row.package.version, url: row.advisory.url });
    }
    for (const [kind, rows] of Object.entries(report.warnings ?? {})) {
      if (!Array.isArray(rows)) throw new Error('Invalid audit warnings');
      for (const row of rows) {
        if (typeof row.package?.name !== 'string' || typeof row.package?.version !== 'string') throw new Error('Incomplete RustSec warning');
        if (relevant(row.package)) result.warnings.push({ kind, package: row.package.name, version: row.package.version });
      }
    }
    result.database = report.database;
    return { ...result, status: 'available', reason: 'RustSec assessment of the selected locked graph; not runtime reachability or upgrade safety.' };
  } catch (error) { return { ...result, status: 'unavailable', reason: String(error), advisories: [], warnings: [] }; }
}
