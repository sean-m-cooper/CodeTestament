import assert from 'node:assert/strict';
import fs from 'node:fs';

const manifests = {
  original: 'python-selection.json',
  extended: 'python-async-selection.json',
  applications: 'python-applications.json'
};

const groups = {
  original: ['original'], extended: ['extended'], core: ['original', 'extended'],
  applications: ['applications'], all: Object.keys(manifests), control: ['applications']
};

export function corpusSamples(group = 'core') {
  assert.ok(Object.hasOwn(groups, group), 'Choose core, original, extended, applications, control or all.');
  const samples = groups[group].flatMap(name => {
    const url = new URL('../../shared/calibration/corpus/' + manifests[name], import.meta.url);
    const manifest = JSON.parse(fs.readFileSync(url, 'utf8'));
    return group === 'control' ? manifest.controls : manifest.samples;
  });
  assert.equal(new Set(samples.map(sample => sample.id)).size, samples.length);
  return samples;
}

export function corpusSelection(sample) {
  // Django imports this deliberately invalid syntax fixture from its test runner tests.
  return {
    include: [...sample.include, 'tests/**'].sort(),
    exclude: sample.id === 'django' ? ['tests/test_runner_apps/tagged/tests_syntax_error.py'] : [],
    testPaths: sample.testPaths ?? [], productionPaths: sample.productionPaths,
    includeTests: false, includeSupport: false, includeGenerated: false
  };
}

export function dimensionScores(evidence) {
  return Object.fromEntries(Object.entries(evidence.dimensions).map(([key, d]) => [key, d.score ?? d.basis]));
}

export function checkCorpusRun(sample, summary, evidence, runs) {
  assert.equal(summary.id, sample.id);
  assert.equal(summary.revision, sample.revision);
  assert.equal(evidence.analysis.status, 'complete');
  assert.equal(evidence.analysis.runId, summary.runId);
  assert.equal(evidence.analysis.auditId, summary.auditId);
  assert.equal(evidence.analysis.ruleset, summary.ruleset);
  assert.deepEqual(evidence.tool, summary.tool);
  assert.equal(evidence.population.members, summary.members);
  assert.deepEqual(dimensionScores(evidence), summary.scores);
  assert.deepEqual(evidence.dimensions.codeQuality.sourceFacts.selection.options, summary.selection);
  assert.deepEqual(summary.selection, corpusSelection(sample));
  assert.ok(!runs.has(summary.runId), 'Repeated run ID');
  runs.add(summary.runId);
}
