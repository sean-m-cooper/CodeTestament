// Run against validated scorecard-corpus.mjs outputs, without executing checkout code.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { corpusSamples, checkCorpusRun } from './scorecard-selections.mjs';
import { checkBlockingReview } from './async-blocking-review.mjs';

const [dist, ...directories] = process.argv.slice(2);
assert.ok(dist && directories.length, 'Supply installed dist and the combined or two split corpus output directories.');
const { validateEvidence } = await import(pathToFileURL(path.resolve(dist, 'evidence-tools.js')));
const read = file => JSON.parse(fs.readFileSync(file, 'utf8'));
const samples = corpusSamples('core');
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
  checkCorpusRun(sample, summary, evidence, runs);
  console.log(JSON.stringify(checkBlockingReview(id, evidence.dimensions.performanceAsync.asyncScoring, ruleset)));
}
