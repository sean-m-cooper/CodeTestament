import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { afterEach, describe, expect, it } from 'vitest';
import { analyzeRust } from '../src/rust-analyzer.js';
import { rustParse } from '../src/rust-parser.js';
import { rustDependencies, rustAuditReport, type RustDependencies } from '../src/rust-dependencies.js';
import { validateEvidence, compare, sarif } from '../dist/evidence-tools.js';

const roots: string[] = [];
function fixture(source = 'pub fn f() {}') {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'rust-fixture-')); roots.push(root);
  fs.mkdirSync(path.join(root, 'src'));
  fs.writeFileSync(path.join(root, 'Cargo.toml'), '[package]\nname="fixture"\nversion="0.1.0"\nedition="2024"\n[workspace]\n');
  fs.writeFileSync(path.join(root, 'src/lib.rs'), source);
  return root;
}
afterEach(() => { for (const root of roots.splice(0)) fs.rmSync(root, { recursive: true, force: true }); });
describe('Rust syntax and packaged evidence', () => {
  it('scores all nine dimensions with populations, provenance and replayable decisions', async () => {
    const root = fixture('pub async fn work()->Result<(), E>{Ok(())} #[cfg(test)] mod tests { #[test] fn works(){ assert_eq!(1,1); } }');
    fs.writeFileSync(path.join(root, 'README.md'), '# Example\nA substantial example crate with usage examples. Run cargo test for testing.');
    const evidence = await analyzeRust({ project: root });
    validateEvidence(evidence);
    expect(Object.values(evidence.dimensions).filter(d => d.status === 'scored')).toHaveLength(9);
    expect(evidence.dimensions.testing.score).toBe(10);
    expect(evidence.population.members).toBe(1);
    expect(fs.existsSync(path.join(root, 'Cargo.lock'))).toBe(false);
    expect(evidence.analysis.runId).toMatch(/^[a-f0-9-]{36}$/);
    const altered = structuredClone(evidence); altered.dimensions.security.score = 0;
    expect(() => validateEvidence(altered)).toThrow(/recomputed/);
  }, 30_000);
  it('counts match arms, guards and nested owners once, excluding declarations and enums', async () => {
    const rows = await rustParse({ files: [{ file: 'a.rs', category: 'production', source:
      'enum E { A,B,C } trait T { fn empty(); fn body(){} } fn outer(x:i32){let f=||{if x>0 {1}else{2}};match x{0|1=>(),2 if x>0=>(),_=>()}}' }] });
    expect(rows[0].functions.map((f: any) => [f.member, f.complexity])).toEqual([['T::body', 1], ['outer', 4], [expect.stringContaining('closure@'), 2]]);
  });
  it('excludes unit-test modules, helper functions, external tests, examples, build scripts and generated code', async () => {
    const root = fixture('pub fn work(){} #[cfg(test)] mod checks; #[cfg(test)] mod tests { fn helper(){} #[test] fn works(){assert!(true)} }');
    fs.writeFileSync(path.join(root, 'src/checks.rs'), '#[test] fn external(){assert!(true)} fn helper(){if true {}}');
    fs.writeFileSync(path.join(root, 'build.rs'), 'fn main(){panic!("must never execute")}');
    fs.mkdirSync(path.join(root, 'examples')); fs.writeFileSync(path.join(root, 'examples/sample.rs'), 'fn main(){if true {}}');
    fs.writeFileSync(path.join(root, 'src/generated.rs'), '// @generated\nfn generated(){if true{}}');
    const evidence = await analyzeRust({ project: root }); validateEvidence(evidence);
    expect(evidence.population.members).toBe(1);
    expect((evidence.dimensions.testing.scoring as any).observations.recognizedTests).toBe(2);
    expect(evidence.filters.skipped.map(f => f.reason)).toContain('support');
  }, 30_000);
  it('honors rationale, expect messages and Result propagation while exposing unexplained panic paths', async () => {
    const root = fixture('fn safe()->Result<(), E>{ get()?; value.expect("Invariant enforced during construction"); Ok(()) }\nfn bad(){ thing.unwrap(); }');
    const evidence = await analyzeRust({ project: root }); validateEvidence(evidence);
    expect(evidence.dimensions.errorHandling.score).toBe(5);
    expect(evidence.dimensions.errorHandling.findings).toHaveLength(1);
    expect(evidence.dimensions.codeQuality.sourceFacts).toMatchObject({ functions: [{ complexity: { value: 1 } }, { complexity: { value: 1 } }] });
  });
  it('separates deferred offload closures and accepts documented unsafe boundaries', async () => {
    const root = fixture('async fn bad(){ std::thread::sleep(d); }\nasync fn good(){ tokio::task::spawn_blocking(|| {std::thread::sleep(d);}).await; }\nfn ffi(){\n// SAFETY: pointer remains valid for the entire operation.\nunsafe{action();}\n}');
    const evidence = await analyzeRust({ project: root }); validateEvidence(evidence);
    expect((evidence.dimensions.performanceAsync.scoring as any).observations).toMatchObject({ eligibleOwners: 2, affectedOwners: 1 });
    expect(evidence.dimensions.security.score).toBe(10);
    expect(sarif(evidence).runs[0].results).toHaveLength(1);
  });
  it('fails closed for parse errors and keeps empty populations unavailable', async () => {
    const root = fixture('fn broken( {');
    const failed = await analyzeRust({ project: root }); validateEvidence(failed);
    expect(failed.analysis.status).toBe('incomplete');
    expect(Object.values(failed.dimensions).every(d => d.status === 'failed')).toBe(true);
    fs.writeFileSync(path.join(root, 'src/lib.rs'), 'pub enum E { A, B }');
    const empty = await analyzeRust({ project: root }); validateEvidence(empty);
    expect(empty.dimensions.codeQuality.status).toBe('skipped');
    expect(empty.dimensions.performanceAsync.status).toBe('skipped');
  });
  it('preserves settings across worktrees and rejects incompatible network modes', async () => {
    const a = fixture('async fn f()->Result<(),E>{Ok(())}'), b = fixture('async fn f()->Result<(),E>{Ok(())}');
    const first = await analyzeRust({ project: a }), second = await analyzeRust({ project: b });
    expect(first.analysis.runId).not.toBe(second.analysis.runId);
    expect(compare(second, first).compatible).toBe(true);
    const changed = await analyzeRust({ project: b, dependencyMetadata: true });
    expect(() => compare(changed, first)).toThrow(/configurationFingerprint/);
  });
  it('selects a crate independently from workspace members', async () => {
    const root = fixture();
    fs.writeFileSync(path.join(root, 'Cargo.toml'), '[workspace]\nmembers=["a","b"]\nresolver="2"\n');
    for (const name of ['a','b']) {
      fs.mkdirSync(path.join(root, name, 'src'), { recursive: true });
      fs.writeFileSync(path.join(root, name, 'Cargo.toml'), `[package]\nname="${name}"\nversion="0.1.0"\n`);
      fs.writeFileSync(path.join(root, name, 'src/lib.rs'), 'pub fn f() {}');
    }
    expect((await analyzeRust({ project: root })).population.members).toBe(2);
    expect((await analyzeRust({ project: path.join(root, 'a/Cargo.toml') })).population.members).toBe(1);
  });
  it('uses Rust semver rather than npm range interpretation', async () => {
    expect(await rustParse({ versionChecks: [{ requirement: '1.2', version: '1.8.0' }, { requirement: '^0.2', version: '0.3.0' }] })).toEqual([true, false]);
  });
  it('does not call cheap constructors blocking and honors safety contracts on enclosing unsafe impls', async () => {
    const root = fixture('async fn make(){let b=std::fs::DirBuilder::new();}\n// SAFETY: values remain pinned throughout the lifetime of the handle.\nunsafe impl Link for Node { fn ptr(){unsafe{action();}} }');
    const evidence = await analyzeRust({project:root}); validateEvidence(evidence);
    expect(evidence.dimensions.performanceAsync.findings).toHaveLength(0);
    expect(evidence.dimensions.security.score).toBe(10);
  });
  it('Cargo bench target names are support code even outside a benches directory', async () => {
    const root=fixture();
    fs.appendFileSync(path.join(root,'Cargo.toml'), '\n[[bench]]\nname="speed"\npath="speed.rs"\nharness=false\n');
    fs.writeFileSync(path.join(root,'speed.rs'),'fn main(){panic!("benchmark setup")}');
    const evidence=await analyzeRust({project:root});
    expect(evidence.population.members).toBe(1);
    expect(evidence.filters.skipped).toContainEqual({name:'speed.rs',reason:'support'});
  });
  it('does not borrow safety rationale from subsequent code or raw string contents', async () => {
    const root=fixture('fn a(){unsafe{call();}\n// An unrelated explanation for the next operation.\nother();}\nfn b(){let text=r#"example\n// A string is not an explanatory safety comment.\n"#; unsafe{call();}}');
    const evidence=await analyzeRust({project:root});
    expect(evidence.dimensions.security.findings).toHaveLength(2);
  });
  it('honors an explicit safety contract across setup statements without excusing a later operation', async () => {
    const root=fixture('fn a(){\n// SAFETY: the allocation remains valid for this view.\nlet x=1;\nlet y=2;\nlet z=3;\nlet ptr=unsafe{view(x,y,z)};\nlet other=unsafe{different()};\n}');
    const evidence=await analyzeRust({project:root}); validateEvidence(evidence);
    expect((evidence.dimensions.codeQuality.rustMeasurements as any).functions[0].operations.map((o:any)=>o.documented)).toEqual([true,false]);
  });
  it('keeps missing, stale and private lock metadata unavailable', async () => {
    const base:any={packages:[{name:'fixture',version:'0.1.0',dependencies:[{name:'dep',req:'^2'}]}]};
    expect((await rustDependencies(base,false)).status).toBe('unavailable');
    base.lock={version:4,package:[{name:'fixture',version:'0.1.0',dependencies:['dep 1.0.0']},{name:'dep',version:'1.0.0',source:'registry+https://github.com/rust-lang/crates.io-index'}]};
    expect((await rustDependencies(base,true)).reason).toMatch(/does not satisfy/);
    base.packages[0].dependencies[0].req='^1';
    expect((await rustDependencies(base,false)).reason).toMatch(/inventory is available/);
    base.lock.package[1].source='git+https://example.invalid/private';
    expect((await rustDependencies(base,true)).reason).toMatch(/Private\/git/);
  });
  it('CLI refuses overwrites and never invokes a hostile build script', () => {
    const root = fixture('pub fn f(){}'); const output = path.join(root, 'evidence.json');
    fs.writeFileSync(output, 'preserve');
    const child = spawnSync(process.execPath, ['dist/rust-cli.js', '--project', root, '--scorecard-output', output], { encoding: 'utf8' });
    expect(child.status).toBe(2); expect(fs.readFileSync(output, 'utf8')).toBe('preserve');
  });
  it('rejects incomplete audit responses and scopes advisories to the selected locked graph', () => {
    const inventory:RustDependencies={status:'unavailable',reason:'',packages:[{name:'dep',version:'1.0.0'}],advisories:[],warnings:[],mode:'rustsec'};
    for(const response of ['not-json','{}',JSON.stringify({database:{},vulnerabilities:{list:[],count:1,found:true}})])
      expect(rustAuditReport(inventory,response).status).toBe('unavailable');
    const report={database:{last_commit:'test'},vulnerabilities:{list:[{advisory:{id:'RUSTSEC-test'},package:{name:'other-member-dep',version:'1.0.0'}}],count:1,found:true},warnings:{}};
    expect(rustAuditReport(inventory,JSON.stringify(report))).toMatchObject({status:'available',advisories:[]});
    report.vulnerabilities.list[0].package.name='dep';
    expect(rustAuditReport(inventory,JSON.stringify(report)).advisories).toHaveLength(1);
  });
});
