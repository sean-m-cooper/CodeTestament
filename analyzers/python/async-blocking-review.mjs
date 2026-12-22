// Source-reviewed paths for the pinned Python corpus. See docs/validation/python-async-blocking.md and python-0.26.0.md.
// Each signature includes the intermediate call sites so two routes to one operation stay distinct.
import assert from 'node:assert/strict';

const session = 'django/contrib/sessions/backends/file.py';
const sockets = 'src/anyio/_core/_sockets.py';
const files = 'src/anyio/_core/_fileio.py';
const eager = (file, target, ...steps) => [file, 'async-body', 'scored-signal', target, ...steps];
const worker = (file, target, step) => [file, 'thread-helper-callback', 'excluded-execution-context', target, step];
const store = (target, ...steps) => eager(session, target, ...steps.map(step => 'SessionStore.' + step));
const saveRoutes = [
  ['aload:108', 'load:95', 'create:114'],
  ['aload:108', 'load:102', 'create:114'],
  ['acreate:121', 'create:114'],
  ['asave:187']
];
const savePaths = saveRoutes.flatMap(prefix => [
  [138, 'os.open'], [139, 'os.close'], [171, 'os.write'], [173, 'os.close'],
  [178, 'shutil.move'], [182, 'os.unlink']
].map(([line, target]) => store(target, ...prefix, 'save:' + line)));

const reviewed = {
  django: [
    ...savePaths,
    store('builtins.open', 'aload:108', 'load:82'),
    store('os.stat', 'aload:108', 'load:98', '_expiry_date:75', '_last_modification:66'),
    store('os.unlink', 'aload:108', 'load:101', 'delete:201'),
    store('os.unlink', 'adelete:206', 'delete:201'),
    store('os.path.exists', 'aexists:193', 'exists:190'),
    store('os.path.isdir', 'aclear_expired:226', 'clear_expired:210', '_get_storage_path:37'),
    store('os.listdir', 'aclear_expired:226', 'clear_expired:213')
  ],
  anyio: [
    eager(sockets, 'os.stat', 'setup_unix_local_socket:912'),
    eager(sockets, 'os.unlink', 'setup_unix_local_socket:923'),
    worker(sockets, 'os.chmod', 'setup_unix_local_socket:943'),
    worker(files, 'os.chmod', 'Path.chmod:571'),
    worker(files, 'os.link', 'Path.hardlink_to:658'),
    worker(files, 'os.path.ismount', 'Path.is_mount:723'),
    worker(files, 'os.readlink', 'Path.readlink:871'),
    worker(files, 'os.stat', 'Path.stat:946')
  ],
  starlette: [
    worker('starlette/responses.py', 'os.stat', 'FileResponse.__call__:353'),
    worker('starlette/staticfiles.py', 'os.stat', 'StaticFiles.check_config:205')
  ],
  requests: [], httpie: [], fastapi: [], httpx: [], aiohttp: []
};

const temporary = 'src/anyio/_core/_tempfile.py';
const additionalPaths = {
  django: saveRoutes.map(prefix => store('tempfile.mkstemp', ...prefix, 'save:165')),
  anyio: [
    worker(temporary, 'tempfile.mkstemp', 'mkstemp:564'),
    worker(temporary, 'tempfile.mkdtemp', 'mkdtemp:599')
  ],
  fastapi: [eager('fastapi/routing.py', 'os.path.realpath', '_FrontendStaticFiles._fallback_response:2172',
    '_FrontendStaticFiles._get_resolved_directory:2089', '_get_resolved_absolute_path:2034')]
};

const eligible = { requests: 0, httpie: 0, django: 266, starlette: 135, anyio: 379, fastapi: 80, httpx: 47, aiohttp: 256 };

export function checkBlockingReview(id, scoring, ruleset) {
  assert.ok(['python-scoped-nine-v10', 'python-scoped-nine-v11', 'python-scoped-nine-v12'].includes(ruleset), 'Unreviewed ruleset ' + ruleset);
  assert.ok(Object.hasOwn(reviewed, id), 'No source review for ' + id);
  const owners = scoring.functions.filter(row => row.eligible);
  assert.equal(owners.length, eligible[id], id + ' production async population changed');
  const paths = owners.flatMap(row => row.observations.map(item => {
    assert.ok(item.path.every(step => step.file === row.file), id + ' cross-file path needs review');
    return [row.file, item.executionContext, item.classification, item.target,
      ...item.path.map(step => step.member + ':' + step.line)];
  }));
  const signatures = rows => rows.map(row => row.join(' | ')).sort();
  const additions = ruleset !== 'python-scoped-nine-v10' ? additionalPaths[id] ?? [] : [];
  assert.deepEqual(signatures(paths), signatures([...reviewed[id], ...additions]), id + ' blocking paths changed, review source');
  const scored = paths.filter(row => row[2] === 'scored-signal');
  const sites = new Set(scored.map(row => row[0] + ':' + row.at(-1)));
  const affected = new Set(scored.map(row => row[4].split(':')[0]));
  assert.deepEqual(owners.filter(row => row.affected).map(row => row.member).sort(), [...affected].sort());
  assert.equal(scoring.summary.affectedOwners, affected.size);
  assert.equal(scoring.summary.distinctScoredSourceCalls, sites.size);
  return { id, eligible: owners.length, affected: affected.size, scoredPaths: scored.length,
    scoredSites: sites.size, excludedCallbacks: paths.length - scored.length };
}
