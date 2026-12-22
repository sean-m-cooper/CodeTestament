import assert from 'node:assert/strict';
import test from 'node:test';
import { checkClientGaps, checkClientPaths } from '../application-client-review.mjs';
import { checkCorpusRun, corpusSamples, corpusSelection } from '../scorecard-selections.mjs';

test('five distinct applications extend the existing eight without counting the historical control', () => {
  assert.equal(corpusSamples().length, 8);
  const applications = corpusSamples('applications');
  const all = corpusSamples('all');
  const [control] = corpusSamples('control');
  assert.equal(applications.length, 5);
  assert.equal(new Set(all.map(sample => sample.url)).size, 13);
  assert.ok(!all.some(sample => sample.id === control.id));
  assert.ok(applications.some(sample => sample.url === control.url && sample.revision !== control.revision));
  for (const sample of [...all, control]) {
    assert.match(sample.revision, /^[a-f0-9]{40}$/);
    assert.match(sample.repository, /^[a-z0-9][a-z0-9.-]*$/);
    assert.ok(sample.include.length);
  }
  assert.throws(() => corpusSamples('missing'), /Choose/);
});

test('application selection keeps Paperless test helpers separate and retains Django scope', () => {
  const selection = id => corpusSelection(corpusSamples('all').find(sample => sample.id === id));
  assert.deepEqual(selection('paperless-ngx').testPaths, ['src/paperless_testing/**']);
  assert.deepEqual(selection('django').productionPaths, ['django/test/**']);
  assert.deepEqual(selection('django').exclude, ['tests/test_runner_apps/tagged/tests_syntax_error.py']);
  assert.deepEqual(selection('open-webui').include, ['backend/open_webui/**', 'tests/**']);
});

test('paired review rejects changed summaries, stale identities and unexpected client observations', () => {
  const sample = corpusSamples('applications')[0];
  const selection = corpusSelection(sample);
  const summary = { id: sample.id, revision: sample.revision, tool: { version: '0.27.0' },
    ruleset: 'python-scoped-nine-v12', runId: 'new', auditId: 'audit', members: 1, selection,
    scores: { codeQuality: 8 } };
  const evidence = { tool: summary.tool, analysis: { status: 'complete', ruleset: summary.ruleset,
    runId: summary.runId, auditId: summary.auditId }, population: { members: 1 },
    dimensions: { codeQuality: { score: 8, sourceFacts: { selection: { options: selection } } } } };
  const runs = new Set();
  checkCorpusRun(sample, summary, evidence, runs);
  assert.throws(() => checkCorpusRun(sample, summary, evidence, runs), /Repeated run ID/);
  for (const change of [{ scores: { codeQuality: 10 } }, { runId: 'old' }, { revision: 'other' }, { selection: {} }])
    assert.throws(() => checkCorpusRun(sample, { ...summary, ...change }, evidence, new Set()));
  const observation = { executionContext: 'async-body', classification: 'scored-signal', target: 'requests.get',
    path: [{ file: 'new.py', line: 4, callId: 'one', ownerId: 'owner' }] };
  assert.throws(() => checkClientPaths('open-webui-v0.6.43', []), /client paths changed/);
  assert.throws(() => checkClientPaths('searxng', [{ eligible: true, observations: [observation] }]), /client paths changed/);
});

test('known client gaps retain their own execution contexts', () => {
  const file = 'backend/open_webui/retrieval/external.py';
  const unresolvedPaths = [[263, 'non-import-or-ambiguous-binding'], [270, 'local-receiver']].map(([line, reason]) =>
    ({ executionContext: 'thread-helper-callback', reason, path: [{ file, line: 294 }, { file, line }] }));
  const functions = [{ file, eligible: true, member: '_retrieve_pgvector', unresolvedPaths }];
  checkClientGaps('open-webui', functions);
  unresolvedPaths[0].executionContext = 'async-body';
  assert.throws(() => checkClientGaps('open-webui', functions), /Review client resolution/);
});
