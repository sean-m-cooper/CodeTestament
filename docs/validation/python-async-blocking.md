# Python Async/Blocking Usage source review

We checked all 33 scored paths and eight excluded callback observations in
the [eight Python 0.25.0 scorecards](python-0.25.0.md). The 33 paths lead
to 14 distinct synchronous filesystem calls. Each has a plausible eager
route from the reported async body. All eight exclusions pass the
operation to a worker. We found no false positives under the
[static scoring policy](../../analyzers/python/ASYNC_SCORING.md).

| Project | Affected / eligible | Scored paths | Distinct scored calls | Excluded callbacks | Score |
| --- | ---: | ---: | ---: | ---: | ---: |
| Django | 6 / 266 | 31 | 12 | 0 | 8 |
| AnyIO | 1 / 379 | 2 | 2 | 6 | 10 |
| Starlette | 0 / 135 | 0 | 0 | 2 | 10 |
| FastAPI | 0 / 80 | 0 | 0 | 0 | 10 |
| HTTPX | 0 / 47 | 0 | 0 | 0 | 10 |
| aiohttp | 0 / 256 | 0 | 0 | 0 | 10 |
| Requests and HTTPie | No eligible async bodies | 0 | 0 | 0 | — |
| **Total** | **7 / 1,163** | **33** | **14** | **8** | — |

These results describe the observed calls in the pinned revisions. We did
not measure duration, exercise branches, or establish that every relevant
operation was found. The scored sites come from just two files.

## Django

All six affected methods belong to the [file session backend](https://github.com/django/django/blob/dab0a5c47f159eb58472110dcbc10bd4a9b01adb/django/contrib/sessions/backends/file.py#L18-L226).
Each async method invokes synchronous code directly. The backend selection,
session state and error conditions determine which operations run.

| Async method | Paths | Why the call is counted |
| --- | ---: | --- |
| `aload` | 15 | Opens a file, can check the modification time or delete a session, and has two separate branches that create a session. |
| `acreate` | 6 | Calls `create`, which enters the synchronous save path. |
| `asave` | 6 | Calls `save` directly. |
| `aexists` | 1 | Calls `os.path.exists` through `exists`. |
| `adelete` | 1 | Calls `os.unlink` through `delete`. |
| `aclear_expired` | 2 | Can check the storage directory on a cache miss and list it during cleanup. |

Six calls inside [save](https://github.com/django/django/blob/dab0a5c47f159eb58472110dcbc10bd4a9b01adb/django/contrib/sessions/backends/file.py#L123-L184)
account for 24 paths. Two routes start at `aload` through lines 95 and
102. The others start at `acreate` and `asave`. Cleanup at line 182
depends on whether the move succeeded. The comment about atomic replacement
explains the file update strategy. It does not describe a decision to
block the async caller. Each affected method counts once, giving 6/266
or 2.26% and a score of 8.

## AnyIO and Starlette

AnyIO's [Unix socket setup](https://github.com/agronholm/anyio/blob/f1a3414779fe762f05995071aa8d793d97a88eb1/src/anyio/_core/_sockets.py#L903-L948)
calls `os.stat` for filesystem paths and `os.unlink` if the path
refers to an existing socket. The later worker dispatch for binding and
permission changes does not move those earlier calls to a worker.
This is a conditional setup path. The evidence gives no reason to
assume a frequent or costly delay. Affected usage of 1/379 (0.26%)
falls within the score of 10.

The five [AnyIO path operations](https://github.com/agronholm/anyio/blob/f1a3414779fe762f05995071aa8d793d97a88eb1/src/anyio/_core/_fileio.py#L566-L951)
and the permission change at socket setup line 943 pass a callable or
a partial to `to_thread.run_sync`. Starlette does the same for
`os.stat` in [FileResponse](https://github.com/Kludex/starlette/blob/96d5023c55b29224edb8d684868c49f681d079a9/starlette/responses.py#L353)
and [StaticFiles](https://github.com/Kludex/starlette/blob/96d5023c55b29224edb8d684868c49f681d079a9/starlette/staticfiles.py#L205).
All eight observations retain their worker context. The mixed AnyIO
method still contributes once for its two eager calls.

## Catalogue coverage

A separate in-memory experiment reproduced the recorded production
contributions for all eight projects using the installed 0.25.0 helper
traversal. We then added two targets to `async_usage.BLOCKING` for the
experiment only and repeated the traversal and intent checks.

| Candidate | Additional eager paths | Additional excluded callbacks |
| --- | ---: | ---: |
| `tempfile.mkstemp` | 4 from Django's save operation at line 165 | 1 in [AnyIO's worker wrapper](https://github.com/agronholm/anyio/blob/f1a3414779fe762f05995071aa8d793d97a88eb1/src/anyio/_core/_tempfile.py#L564) |
| `os.fchmod` | 1 on a socket descriptor during Linux setup at line 938 | 0 |

The affected method IDs and scores stayed identical. Temporary-file
creation is a clear candidate for the next catalogue review. The socket
example merits separate consideration because a descriptor alone does
not establish a filesystem path. The trial was limited to these two names.
No production catalogue or ladder changed.

## Repeat the check

Use the installed distribution and original evidence directories from the
[validation run](python-0.25.0.md#reproduction). A combined directory also works.

```sh
node --max-old-space-size=4096 analyzers/python/verify-async-corpus.mjs <installed-dist> <original-output> <extended-output>
```

The verifier validates each artifact, its invocation and pinned summary,
then compares the complete set of production observations with
[reviewed paths](../../analyzers/python/async-blocking-review.mjs).
A new or missing path requires source review. A mismatch alone does not
prove an analyzer regression. This offline check uses the supplied
artifacts. For the original review, we also verified clean pinned
checkouts and checked source hashes before inspecting the calls.
