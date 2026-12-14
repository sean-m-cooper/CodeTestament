import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { rustParse } from './rust-parser.js';
import { hash } from './evidence.js';

export interface RustFile { file: string; source: string; category: 'production' | 'test' | 'support' | 'generated'; contentSha256: string }
export interface RustProject { root: string; entryPoint: string; packages: any[]; files: RustFile[]; excluded: { name: string; reason: string }[]; lock?: any; lockSha256?: string; lockPath: string; manifests: { file: string; contentSha256: string }[]; gaps: string[] }
export const relative = (root: string, file: string) => path.relative(root, file).split(path.sep).join('/');
export function contained(root: string, file: string) { const rel = path.relative(root, file); return rel !== '..' && !rel.startsWith('..' + path.sep) && !path.isAbsolute(rel); }
export async function rustProject(project: string): Promise<RustProject> {
  let entryPoint = path.resolve(project);
  if (fs.lstatSync(entryPoint).isSymbolicLink()) throw new Error('Linked Rust entry points are unsupported.');
  if (fs.statSync(entryPoint).isDirectory()) entryPoint = path.join(entryPoint, 'Cargo.toml');
  if (path.basename(entryPoint) !== 'Cargo.toml') throw new Error('Rust requires Cargo.toml or a crate/workspace directory.');
  entryPoint = fs.realpathSync.native(entryPoint);
  // Run outside the target so its .cargo/config cannot inject aliases/wrappers or redirect tools.
  const metadata = spawnSync('cargo', ['metadata', '--format-version', '1', '--no-deps', '--offline', '--locked', '--manifest-path', entryPoint],
    { cwd: os.tmpdir(), encoding: 'utf8', windowsHide: true, timeout: 60_000, maxBuffer: 32 * 1024 * 1024 });
  if (metadata.error || metadata.status !== 0) throw new Error(`Cargo metadata unavailable: ${metadata.error?.message ?? metadata.stderr.slice(0, 2000)}. Install Cargo; target code is not built.`);
  const data = JSON.parse(metadata.stdout), workspace = fs.realpathSync.native(data.workspace_root);
  const requested = data.packages.find((p: any) => fs.realpathSync.native(p.manifest_path) === entryPoint);
  const packages = entryPoint === path.join(workspace, 'Cargo.toml') ? data.packages : requested ? [requested] : [];
  if (!packages.length) throw new Error('No selected Cargo workspace members.');
  let root = workspace;
  for (let current = workspace; ; current = path.dirname(current)) {
    if (fs.existsSync(path.join(current, '.git'))) { root = current; break; }
    if (current === path.dirname(current)) break;
  }
  const result: RustProject = { root, entryPoint, packages, files: [], excluded: [], manifests: [], gaps: [], lockPath: path.join(workspace, 'Cargo.lock') };
  const seen = new Set<string>(), roots = new Set(packages.map((p: any) => path.dirname(p.manifest_path)));
  const supportRoots = new Set(packages.filter((p: any) => p.targets.every((t: any) => t.kind.every((k: string) => ['bench','example','test','custom-build'].includes(k)))).map((p: any) => path.dirname(p.manifest_path)));
  const supportTargets = new Set(packages.flatMap((p: any) => p.targets.filter((t: any) => t.kind.some((k: string) => ['bench','example','custom-build'].includes(k))).map((t: any) => path.resolve(t.src_path))));
  const testTargets = new Set(packages.flatMap((p: any) => p.targets.filter((t: any) => t.kind.includes('test')).map((t: any) => path.resolve(t.src_path))));
  function visit(directory: string, packageRoot: string) {
    if (!contained(root, directory)) throw new Error('Selected Rust source is outside repository root.');
    for (const entry of fs.readdirSync(directory, { withFileTypes: true }).sort((a, b) => a.name.localeCompare(b.name, 'en'))) {
      const full = path.join(directory, entry.name), file = relative(root, full);
      if (entry.isSymbolicLink()) { result.excluded.push({ name: file, reason: 'symlink not followed' }); continue; }
      if (entry.isDirectory()) {
        if (['target', '.git', '.scorecard', 'node_modules', 'vendor', 'fixtures', 'testdata', 'TestResults'].includes(entry.name) || (full !== packageRoot && roots.has(full))) {
          result.excluded.push({ name: file, reason: 'build/vendor/fixture output or separately selected member' }); continue;
        }
        if (fs.existsSync(path.join(full, 'Cargo.toml')) && !roots.has(full)) { result.excluded.push({name:file,reason:'unselected nested crate'}); continue; }
        visit(full, packageRoot);
      } else if (entry.isFile() && entry.name.endsWith('.rs') && !seen.has(full)) {
        seen.add(full);
        const source = fs.readFileSync(full, 'utf8');
        const category = testTargets.has(full) ? 'test' : supportRoots.has(packageRoot) || supportTargets.has(full) ? 'support' : /(?:^|\/)(?:tests)(?:\/)/.test(relative(packageRoot, full)) ? 'test' :
          entry.name === 'build.rs' || /^(examples|benches)\//.test(relative(packageRoot, full)) ? 'support' :
          /@generated|<auto-generated>|automatically generated/i.test(source.slice(0, 500)) ? 'generated' : 'production';
        result.files.push({ file, source, category, contentSha256: hash(source) });
      }
    }
  }
  for (const pkg of packages) {
    const manifest = fs.realpathSync.native(pkg.manifest_path);
    if (!contained(root, manifest)) throw new Error('Workspace members outside the repository are unsupported.');
    result.manifests.push({ file: relative(root, manifest), contentSha256: hash(fs.readFileSync(manifest, 'utf8')) });
    visit(path.dirname(manifest), path.dirname(manifest));
    for (const target of pkg.targets) if (!contained(path.dirname(manifest), target.src_path)) result.gaps.push('Target outside its crate directory: ' + relative(root, target.src_path));
  }
  if (fs.existsSync(result.lockPath)) {
    const text = fs.readFileSync(result.lockPath, 'utf8'); result.lock = await rustParse({ manifestText: text }); result.lockSha256 = hash(text);
  }
  return result;
}
