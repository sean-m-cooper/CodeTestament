// Compare two complete runs of the same pinned application sources.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { checkCorpusRun, corpusSamples } from './scorecard-selections.mjs';
import { checkClientGaps, checkClientPaths, clientObservation } from './application-client-review.mjs';

const [dist, beforeDir, afterDir, group = 'applications'] = process.argv.slice(2);
assert.ok(dist && beforeDir && afterDir && ['applications', 'control'].includes(group),
  'Supply installed 0.27.0 dist, 0.26.0 output, 0.27.0 output and optionally control.');
const { validateEvidence } = await import(pathToFileURL(path.resolve(dist, 'evidence-tools.js')));
const runs = new Set();
const audits = new Map();

function readRun(dir, sample, version, ruleset) {
  const read = suffix => JSON.parse(fs.readFileSync(path.join(dir, sample.id + suffix), 'utf8'));
  const evidence = read('.json');
  const summary = read('.summary.json');
  validateEvidence(evidence);
  checkCorpusRun(sample, summary, evidence, runs);
  assert.equal(summary.tool.version, version);
  assert.equal(summary.ruleset, ruleset);
  if (!audits.has(version)) audits.set(version, summary.auditId);
  assert.equal(summary.auditId, audits.get(version), 'Mixed audit IDs in ' + dir);
  const { performanceAsync: score, ...others } = summary.scores;
  const { functions, configuration, summary: counts } = evidence.dimensions.performanceAsync.asyncScoring;
  return { score, others, functions, counts, ladder: configuration.ladder,
    inventory: evidence.dimensions.codeQuality.sourceFacts.selection.files };
}

for (const sample of corpusSamples(group)) {
  const before = readRun(beforeDir, sample, '0.26.0', 'python-scoped-nine-v11');
  const after = readRun(afterDir, sample, '0.27.0', 'python-scoped-nine-v12');
  assert.equal(new Set(audits.values()).size, 2, 'Each version requires a fresh audit');
  assert.deepEqual(before.inventory, after.inventory, sample.id + ' selected source changed');
  assert.deepEqual(before.others, after.others, sample.id + ' non-async scores changed');
  assert.deepEqual(before.ladder, after.ladder);
  assert.equal(before.functions.length, after.functions.length);
  for (const [index, previous] of before.functions.entries()) {
    const current = after.functions[index];
    assert.equal(previous.id, current.id);
    assert.equal(previous.eligible, current.eligible);
    if (!previous.eligible) continue;
    assert.deepEqual(previous.observations, current.observations.filter(item => !clientObservation(item)),
      sample.id + ' pre-existing blocking observations changed for ' + previous.member);
  }
  checkClientGaps(sample.id, after.functions);
  const review = checkClientPaths(sample.id, after.functions);
  console.log(JSON.stringify({ id: sample.id, eligible: after.counts.eligibleOwners,
    before: before.score, after: after.score, affectedBefore: before.counts.affectedOwners,
    affectedAfter: after.counts.affectedOwners, ...review }));
}
