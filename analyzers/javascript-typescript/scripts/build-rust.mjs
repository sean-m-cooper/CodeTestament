import fs from 'node:fs';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';

const root = fileURLToPath(new URL('../../rust/', import.meta.url));
const toolchain = process.env.CODETESTAMENT_RUST_TOOLCHAIN;
const result = spawnSync('cargo', [...(toolchain ? ['+' + toolchain] : []), 'build', '--locked', '--release', '--target', 'wasm32-wasip1', '--manifest-path', root + 'Cargo.toml'],
  { cwd: root, stdio: 'inherit', windowsHide: true });
if (result.status !== 0) { console.error('Building the packaged parser requires Rust and rustup target add wasm32-wasip1.'); process.exit(result.status ?? 2); }
const destination = new URL('../dist/rust/', import.meta.url);
fs.mkdirSync(destination, { recursive: true });
fs.copyFileSync(root + 'target/wasm32-wasip1/release/codetestament-rust-facts.wasm', new URL('codetestament-rust-facts.wasm', destination));
for (const file of ['README.md', 'SCORING.md', 'Cargo.toml', 'Cargo.lock']) fs.copyFileSync(root + file, new URL(file, destination));
// The binary redistributes these crates; ship their actual license notices with it.
const metadata = spawnSync('cargo', [...(toolchain ? ['+' + toolchain] : []), 'metadata', '--locked', '--offline', '--format-version', '1', '--manifest-path', root + 'Cargo.toml'],
  { cwd: root, encoding: 'utf8', windowsHide: true, maxBuffer: 16 * 1024 * 1024 });
if (metadata.status !== 0) throw new Error('Cannot collect Rust dependency license metadata: ' + metadata.stderr);
const notices = ['# Bundled Rust parser dependency licenses\n'];
for (const pkg of JSON.parse(metadata.stdout).packages.filter(p => p.source).sort((a,b) => a.name.localeCompare(b.name))) {
  const directory = path.dirname(pkg.manifest_path);
  const files = fs.readdirSync(directory).filter(name => /^(LICENSE|COPYING|COPYRIGHT)([._-]|$)/i.test(name) && fs.statSync(path.join(directory,name)).isFile());
  if (pkg.license_file && !files.includes(pkg.license_file)) files.push(pkg.license_file);
  if (!files.length) throw new Error('Missing redistribution license notice for ' + pkg.name);
  notices.push(`## ${pkg.name} ${pkg.version}\n\nLicense: ${pkg.license ?? 'see notices'}\n`);
  for (const file of files) notices.push(`### ${file}\n\n${fs.readFileSync(path.resolve(directory,file),'utf8')}\n`);
}
fs.writeFileSync(new URL('THIRD_PARTY_LICENSES.md',destination),notices.join('\n'));
