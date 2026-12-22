// Run against validated scorecard-corpus.mjs outputs, without executing checkout code.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { checkBlockingReview } from './async-blocking-review.mjs';

const [dist, ...directories] = process.argv.slice(2);
assert.ok(dist && directories.length, 'Supply installed dist and the combined or two split corpus output directories.');
const { validateEvidence } = await import(pathToFileURL(path.resolve(dist, 'evidence-tools.js')));
const read = file => JSON.parse(fs.readFileSync(file, 'utf8'));
const samples = ['python-selection.json', 'python-async-selection.json'].flatMap(name =>
  read(new URL('../../shared/calibration/corpus/' + name, import.meta.url)).samples);
assert.equal(new Set(samples.map(sample => sample.id)).size, 8, 'Expected all eight pinned projects');
const runs = new Set();
let ruleset;
for (const sample of samples) {
  const { id } = sample;
  const matches = directories.filter(dir => fs.existsSync(path.join(dir, id + '.summary.json')));
  assert.equal(matches.length, 1, 'Expected one run for ' + id);
  const summary = read(path.join(matches[0], id + '.summary.json'));
  const evidence = read(path.join(matches[0], id + '.json'));
  validateEvidence(evidence);
  ruleset ??= evidence.analysis.ruleset;
  assert.equal(evidence.analysis.ruleset, ruleset, 'Mixed corpus rulesets');
  assert.equal(summary.ruleset, ruleset);
  assert.equal(summary.id, id);
  assert.equal(summary.revision, sample.revision);
  assert.equal(evidence.analysis.status, 'complete');
  assert.equal(evidence.analysis.runId, summary.runId);
  assert.equal(evidence.analysis.auditId, summary.auditId);
  assert.ok(!runs.has(summary.runId), 'Repeated run ID');
  runs.add(summary.runId);
  const selection = evidence.dimensions.codeQuality.sourceFacts.selection.options;
  assert.deepEqual(selection, summary.selection);
  assert.deepEqual(selection, {
    include: [...sample.include, 'tests/**'],
    exclude: id === 'django' ? ['tests/test_runner_apps/tagged/tests_syntax_error.py'] : [],
    testPaths: [], productionPaths: sample.productionPaths,
    includeTests: false, includeSupport: false, includeGenerated: false
  });
  console.log(JSON.stringify(checkBlockingReview(id, evidence.dimensions.performanceAsync.asyncScoring, ruleset)));
}
