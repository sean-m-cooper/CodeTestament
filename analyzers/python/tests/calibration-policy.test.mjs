import fs from 'node:fs';
import assert from 'node:assert/strict';
import test from 'node:test';
import { checkBlockingReview } from '../async-blocking-review.mjs';
import { aggregatePopulation, complexityAnchors } from '../../../shared/source-facts/population.mjs';
const scenarios = JSON.parse(fs.readFileSync(new URL('../../../shared/calibration/corpus/python-complexity-scenarios.json', import.meta.url)));
const rows = groups => groups.flatMap(([value, count], g) => Array.from({ length: count }, (_, i) => ({ id: `${g}-${i}`, value })));

test('Python calibration scenarios preserve the accepted product expectations', () => {
  for (const scenario of scenarios) {
    const result = aggregatePopulation(rows(scenario.groups), complexityAnchors, true, 1);
    assert.equal(result?.score ?? null, scenario.expectedScore, scenario.name);
  }
});

test('additional hotspots reduce the underlying score even when rounded scores tie', () => {
  const score = groups => aggregatePopulation(rows(groups), complexityAnchors, true, 1);
  const first = score([[21, 1], [3, 99]]), second = score([[21, 2], [3, 98]]);
  assert.equal(first.score, second.score);
  assert.ok(second.unroundedScore < first.unroundedScore);
  for (let worst = 21; worst <= 50; worst++) {
    const current = score([[worst, 1], [3, 99]]);
    assert.ok(current.score < 8);
    assert.ok(score([[worst + 1, 1], [3, 99]]).unroundedScore <= current.unroundedScore);
  }
  const ordinaryMean = aggregatePopulation(rows([[40, 1], [3, 99]]), complexityAnchors, true, 100);
  assert.equal(ordinaryMean.score, 9.9);
  assert.equal(score([[40, 1], [3, 99]]).score, 6);
});

test('source review detects missing, repeated and reclassified thread callbacks even with unchanged totals', () => {
  const callback = (file, member, line) => ({
    file, member, eligible: true, affected: false,
    observations: [{ classification: 'excluded-execution-context', executionContext: 'thread-helper-callback',
      target: 'os.stat', path: [{ file, member, line }] }]
  });
  const scoring = {
    functions: [
      callback('starlette/responses.py', 'FileResponse.__call__', 353),
      callback('starlette/staticfiles.py', 'StaticFiles.check_config', 205),
      ...Array.from({ length: 133 }, () => ({ eligible: true, observations: [] }))
    ],
    summary: { affectedOwners: 0, distinctScoredSourceCalls: 0 }
  };
  assert.equal(checkBlockingReview('starlette', scoring, 'python-scoped-nine-v11').excludedCallbacks, 2);
  for (const change of [
    rows => { rows[1] = rows[0]; },
    rows => { rows[0].observations.pop(); },
    rows => { rows[0].observations[0].classification = 'scored-signal'; },
    rows => { rows[0].observations[0].executionContext = 'async-body'; },
    rows => { rows[0].observations[0].path[0].line++; }
  ]) {
    const copy = structuredClone(scoring);
    change(copy.functions);
    assert.throws(() => checkBlockingReview('starlette', copy, 'python-scoped-nine-v11'), /blocking paths changed/);
  }
});

test('FastAPI fallback path is required only under the reviewed extended filesystem policy', () => {
  const file = 'fastapi/routing.py';
  const member = '_FrontendStaticFiles._fallback_response';
  const scoring = {
    functions: Array.from({ length: 80 }, () => ({ file, eligible: true, affected: false, observations: [] })),
    summary: { affectedOwners: 0, distinctScoredSourceCalls: 0 }
  };
  const review = version => checkBlockingReview('fastapi', scoring, 'python-scoped-nine-v' + version);
  assert.equal(review(10).scoredSites, 0);
  assert.throws(() => review(11), /blocking paths changed/);
  assert.throws(() => review(12), /blocking paths changed/);
  assert.throws(() => review(13), /Unreviewed ruleset/);
  scoring.functions[0] = { file, member, eligible: true, affected: true, observations: [{
    classification: 'scored-signal', executionContext: 'async-body', target: 'os.path.realpath',
    path: [{ file, member, line: 2172 }, { file, member: '_FrontendStaticFiles._get_resolved_directory', line: 2089 },
      { file, member: '_get_resolved_absolute_path', line: 2034 }]
  }] };
  scoring.summary = { affectedOwners: 1, distinctScoredSourceCalls: 1 };
  assert.equal(review(11).scoredSites, 1);
  assert.equal(review(12).scoredSites, 1);
  assert.throws(() => review(10), /blocking paths changed/);
});
