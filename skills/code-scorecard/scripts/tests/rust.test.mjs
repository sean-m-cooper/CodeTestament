import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import assert from 'node:assert/strict';
import test from 'node:test';
import { spawnSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { discover } from '../run-scorecard.mjs';

test('installed Rust package supports discovery, nine scores, source safety and compatible gates', { timeout: 180_000 }, () => {
  const archive = process.env.SCORECARD_NPM_PACKAGE;
  assert.ok(archive, 'Supply the local 0.9.10 candidate.');
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'rust-skill-'));
  try {
    const root = path.join(temp, 'repo'); fs.mkdirSync(path.join(root, 'src'), { recursive: true });
    fs.writeFileSync(path.join(root, 'Cargo.toml'), '[package]\nname="fixture"\nversion="0.1.0"\nedition="2024"\n');
    fs.writeFileSync(path.join(root, 'src/lib.rs'), 'pub async fn run()->Result<(),E>{Ok(())} #[cfg(test)] mod tests{#[test] fn works(){assert!(true)}}');
    fs.writeFileSync(path.join(root, 'build.rs'), 'fn main(){panic!("Target build scripts must never run")}');
    fs.writeFileSync(path.join(root, 'README.md'), '# Fixture\nA substantive usage example for this crate. Run cargo test for testing.');
    assert.deepEqual(discover(root, 'rust'), [path.join(root, 'Cargo.toml')]);
    const runner = fileURLToPath(new URL('../run-scorecard.mjs', import.meta.url));
    const invoke = extra => {
      const child = spawnSync(process.execPath, [runner, '--repo', root, '--ecosystem', 'rust', '--npm-tool', 'codetestament@0.9.10',
        '--npm-package', archive, '--cache', path.join(temp, 'cache'), ...extra], { encoding: 'utf8', timeout: 150_000, windowsHide: true });
      assert.equal(child.status, 0, child.stderr + child.stdout);
      return JSON.parse(child.stdout).results[0];
    };
    const first = invoke([]), inspected = JSON.parse(fs.readFileSync(first.artifacts.inspection, 'utf8'));
    assert.equal(inspected.usable, true); assert.equal(first.status, 'complete'); assert.equal(first.fresh, true);
    assert.equal(inspected.evidence.tool.name, 'CodeTestament.Rust'); assert.equal(inspected.evidence.tool.version, '0.1.0');
    assert.equal(Object.values(inspected.evidence.dimensions).filter(d => d.status === 'scored').length, 9);
    assert.equal(fs.existsSync(path.join(root, 'Cargo.lock')), false);
    assert.equal(fs.existsSync(path.join(root, 'target')), false);
    const second = invoke(['--baseline', first.artifacts.evidence, '--max-score-drop', '0']);
    assert.equal(second.comparisonExitCode, 0); assert.notEqual(second.runId, first.runId);
    const bad = structuredClone(inspected.evidence); bad.analysis.runId = second.runId;
    bad.dimensions.testing.score = 0;
    const changed = path.join(temp, 'changed.json'); fs.writeFileSync(changed, JSON.stringify(bad));
    const evidence = path.join(first.tooling.analyzer.cache, 'node_modules/codetestament/dist/evidence-cli.js');
    const rejected = spawnSync(process.execPath, [evidence, '--input', changed], { encoding: 'utf8', windowsHide: true });
    assert.equal(rejected.status, 2);
    // A nested member's canonical root is its workspace even in an exported tree without .git.
    fs.writeFileSync(path.join(root, 'Cargo.toml'), '[workspace]\nmembers=["member"]\nresolver="2"\n');
    fs.mkdirSync(path.join(root,'member','src'),{recursive:true});
    fs.writeFileSync(path.join(root,'member','Cargo.toml'),'[package]\nname="member"\nversion="0.1.0"\n');
    fs.writeFileSync(path.join(root,'member','src','lib.rs'),'pub fn member(){}');
    const member=invoke(['--entry-point','member/Cargo.toml']);
    assert.equal(member.status,'complete');
  } finally { fs.rmSync(temp, { recursive: true, force: true }); }
});
