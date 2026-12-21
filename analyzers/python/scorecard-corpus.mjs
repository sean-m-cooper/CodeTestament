// Replay a locally installed candidate on pinned checkouts without running target code.
import { execFileSync } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import assert from 'node:assert/strict';
import { pathToFileURL } from 'node:url';

const [dist, repositories, output, group = 'all'] = process.argv.slice(2);
assert.ok(['all', 'original', 'extended'].includes(group), 'Choose all, original or extended.');
assert.ok(dist && repositories && output, 'Supply installed dist, clone parent and new output directory.');
fs.mkdirSync(output);
const { validateEvidence } = await import(pathToFileURL(path.resolve(dist, 'evidence-tools.js')));
const readSamples = name => JSON.parse(fs.readFileSync(new URL('../../shared/calibration/corpus/' + name, import.meta.url))).samples;
const samples = [
  ...(group === 'extended' ? [] : readSamples('python-selection.json')),
  ...(group === 'original' ? [] : readSamples('python-async-selection.json'))
];
assert.equal(new Set(samples.map(sample => sample.id)).size, samples.length);
const auditId = randomUUID();
for (const sample of samples) {
  const root = path.resolve(repositories, sample.repository);
  const git = (...args) => execFileSync('git', args, { cwd: root, encoding: 'utf8' }).trim();
  const clean = () => {
    assert.equal(git('rev-parse', 'HEAD'), sample.revision);
    assert.equal(git('status', '--porcelain'), '');
  };
  clean();
  const runId = randomUUID();
  const artifact = path.resolve(output, sample.id + '.json');
  const args = ['--project', root, '--scorecard-output', artifact, '--run-id', runId, '--audit-id', auditId,
    ...[...sample.include, 'tests/**'].flatMap(pattern => ['--include', pattern]),
    ...sample.productionPaths.flatMap(pattern => ['--production-path', pattern])];
  // Django's test_discover_runner.py imports this deliberately invalid syntax fixture.
  if (sample.id === 'django') args.push('--exclude', 'tests/test_runner_apps/tagged/tests_syntax_error.py');
  execFileSync(process.execPath, [path.resolve(dist, 'python-cli.js'), ...args], { timeout: 1_800_000, stdio: 'inherit' });
  const evidence = JSON.parse(fs.readFileSync(artifact, 'utf8'));
  validateEvidence(evidence);
  assert.equal(evidence.analysis.status, 'complete');
  assert.equal(evidence.analysis.runId, runId);
  assert.equal(evidence.analysis.auditId, auditId);
  assert.equal(evidence.subject.root, fs.realpathSync.native(root));
  clean();
  const scores = Object.fromEntries(Object.entries(evidence.dimensions).map(([key, d]) => [key, d.score ?? d.basis]));
  const summary = { id: sample.id, revision: sample.revision, auditId, runId, tool: evidence.tool,
    selection: evidence.dimensions.codeQuality.sourceFacts.selection.options,
    ruleset: evidence.analysis.ruleset, members: evidence.population.members, scores };
  fs.writeFileSync(path.join(output, sample.id + '.summary.json'), JSON.stringify(summary, null, 2) + '\n', { flag: 'wx' });
  console.log(JSON.stringify(summary));
}
