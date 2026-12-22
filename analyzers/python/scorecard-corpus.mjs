// Replay a locally installed candidate on pinned checkouts without running target code.
import { execFileSync } from 'node:child_process';
import { randomUUID } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import assert from 'node:assert/strict';
import { pathToFileURL } from 'node:url';
import { corpusSamples, corpusSelection, dimensionScores } from './scorecard-selections.mjs';

const [dist, repositories, output, group] = process.argv.slice(2);
const samples = corpusSamples(group);
assert.ok(dist && repositories && output, 'Supply installed dist, clone parent and new output directory.');
fs.mkdirSync(output);
const { validateEvidence } = await import(pathToFileURL(path.resolve(dist, 'evidence-tools.js')));
const auditId = randomUUID();
for (const sample of samples) {
  const root = path.resolve(repositories, sample.repository);
  const git = (...args) => execFileSync('git', args, { cwd: root, encoding: 'utf8' }).trim();
  const clean = () => {
    assert.equal(git('rev-parse', 'HEAD'), sample.revision);
    assert.equal(git('status', '--porcelain'), '');
  };
  clean();
  // A sparse checkout may be clean while omitting part of the selected source.
  if (sample.sparseDirectories) {
    const paths = git('ls-tree', '-r', '--name-only', 'HEAD', '--', ...sample.sparseDirectories).split('\n');
    for (const file of paths.filter(name => name.endsWith('.py'))) {
      assert.ok(fs.existsSync(path.join(root, file)), 'Missing source in sparse checkout: ' + file);
    }
  }
  const runId = randomUUID();
  const artifact = path.resolve(output, sample.id + '.json');
  const selection = corpusSelection(sample);
  const args = ['--project', root, '--scorecard-output', artifact, '--run-id', runId, '--audit-id', auditId,
    ...selection.include.flatMap(pattern => ['--include', pattern]),
    ...selection.exclude.flatMap(pattern => ['--exclude', pattern]),
    ...selection.testPaths.flatMap(pattern => ['--test-path', pattern]),
    ...selection.productionPaths.flatMap(pattern => ['--production-path', pattern])];
  execFileSync(process.execPath, [path.resolve(dist, 'python-cli.js'), ...args], { timeout: 1_800_000, stdio: 'inherit' });
  const evidence = JSON.parse(fs.readFileSync(artifact, 'utf8'));
  validateEvidence(evidence);
  assert.deepEqual(evidence.dimensions.codeQuality.sourceFacts.selection.options, selection);
  assert.equal(evidence.analysis.status, 'complete');
  assert.equal(evidence.analysis.runId, runId);
  assert.equal(evidence.analysis.auditId, auditId);
  assert.equal(evidence.subject.root, fs.realpathSync.native(root));
  clean();
  const scores = dimensionScores(evidence);
  const summary = { id: sample.id, revision: sample.revision, auditId, runId, tool: evidence.tool,
    selection: evidence.dimensions.codeQuality.sourceFacts.selection.options,
    ruleset: evidence.analysis.ruleset, members: evidence.population.members, scores };
  fs.writeFileSync(path.join(output, sample.id + '.summary.json'), JSON.stringify(summary, null, 2) + '\n', { flag: 'wx' });
  console.log(JSON.stringify(summary));
}
