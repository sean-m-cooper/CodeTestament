// Source-reviewed synchronous client observations. The older Open WebUI checkout
// is a positive control, independent of the five application scorecards.
import assert from 'node:assert/strict';

const direct = (file, method, lines) => lines.map(line => [file, method, line]);
const via = (file, callers, ...targets) =>
  callers.flatMap(line => targets.map(([method, end]) => [file, method, line, end]));

const control = [
  ...direct('main', 'get', [2290]),
  ...direct('ollama', 'request', [459, 601, 824, 890, 950, 1033, 1115, 1551]),
  ...direct('ollama', 'post', [1761, 1781]),
  ...direct('openai', 'post', [301]),
  ...direct('pipelines', 'post', [231, 282, 482]),
  ...direct('pipelines', 'get', [365, 402, 441]),
  ...direct('pipelines', 'delete', [327]),
  ...direct('images', 'get', [347, 363]),
  ...via('audio', [1250], ['get', 1216], ['get', 1229]),
  ...via('audio', [1358], ['get', 1262], ['get', 1307]),
  ...via('images', [197, 756], ['get', 50], ['post', 57]),
  ...via('images', [564], ['get', 92]),
  ...via('images', [620, 622, 673, 684, 741, 788, 940, 942, 996, 1080], ['get', 474], ['get', 476])
];
const workers = [...direct('images', 'post', [606, 659, 775, 926, 982]), ...direct('images', 'get', [848])];

function requestsPath([file, method, ...lines], worker) {
  const source = 'backend/open_webui/' + (file === 'main' ? '' : 'routers/') + file + '.py';
  return [worker ? 'thread-helper-callback' : 'async-body',
    worker ? 'excluded-execution-context' : 'scored-signal', 'requests.' + method,
    ...lines.map(line => source + ':' + line)];
}

const reviewed = {
  'open-webui-v0.6.43': [...control.map(row => requestsPath(row, false)), ...workers.map(row => requestsPath(row, true))],
  'open-webui': [], mealie: [], freqtrade: [], 'paperless-ngx': [], searxng: []
};

export const clientObservation = item => /^(requests|httpx|psycopg|psycopg2)\./.test(item.target);

export function checkClientPaths(id, functions) {
  assert.ok(Object.hasOwn(reviewed, id), 'Missing application review for ' + id);
  const paths = functions.filter(row => row.eligible).flatMap(row => row.observations.filter(clientObservation));
  const actual = paths.map(item => [item.executionContext, item.classification, item.target,
    ...item.path.map(step => step.file + ':' + step.line)]);
  const signatures = rows => rows.map(row => JSON.stringify(row)).sort();
  assert.deepEqual(signatures(actual), signatures(reviewed[id]), id + ' client paths changed, review source');
  const scored = paths.filter(item => item.classification === 'scored-signal');
  return {
    clientPaths: scored.length,
    clientSites: new Set(scored.map(item => item.path.at(-1).callId)).size,
    clientOwners: new Set(scored.map(item => item.path[0].ownerId)).size,
    excludedClientPaths: paths.filter(item => item.classification === 'excluded-execution-context').length
  };
}

// These reviewed calls currently remain unresolved. Keep their execution
// context visible so a future receiver/import change gets an explicit review.
const gaps = {
  'open-webui': [
    ['retrieval/external.py', '_retrieve_pgvector', [294, 263], 'thread-helper-callback', 'non-import-or-ambiguous-binding'],
    ['retrieval/external.py', '_retrieve_pgvector', [294, 270], 'thread-helper-callback', 'local-receiver']
  ],
  'open-webui-v0.6.43': [
    ['routers/ollama.py', 'download_file_stream', [1662], 'async-body', 'non-import-or-ambiguous-binding']
  ]
};

export function checkClientGaps(id, functions) {
  for (const [file, member, lines, context, reason] of gaps[id] ?? []) {
    const owner = functions.find(row => row.eligible && row.file === 'backend/open_webui/' + file && row.member === member);
    assert.ok(owner, 'Missing reviewed async function ' + member);
    const matches = owner.unresolvedPaths.filter(item => item.path.length === lines.length &&
      item.path.every((step, i) => step.file === owner.file && step.line === lines[i]));
    assert.deepEqual(matches.map(item => [item.executionContext, item.reason]), [[context, reason]],
      'Review client resolution at ' + file + ':' + lines.at(-1));
  }
}
