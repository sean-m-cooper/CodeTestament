import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import async_scoring as scoring


class AsyncScoringTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.path = self.root / "work.py"

    def analyze(self, source, **selection):
        self.path.write_text(source, encoding="utf-8")
        result = scoring.analyze(self.root, **selection)
        self.assertEqual(result["status"], "complete", result["diagnostics"])
        return result

    def test_relative_worker_requires_selected_implementation_and_unique_unmodified_import(self):
        package = self.root / "anyio"
        package.mkdir()
        init = package / "__init__.py"
        init.write_text("")
        worker = package / "to_thread.py"
        good = "from ._core._eventloop import get_async_backend\nasync def run_sync(func, *args):\n    return await get_async_backend().run_sync_in_worker_thread(func, args)\n"
        self.path = package / "use.py"
        use = "from . import to_thread\nimport time\nasync def run(): await to_thread.run_sync(time.sleep, 1)\n"
        for source, implementation, initializer, matched in [
            (use, good, "", True),
            (use.replace("run()", "run(to_thread)"), good, "", False),
            (use.replace("from .", "from .."), good, "", False),
            (use + "to_thread.run_sync = other\n", good, "", False),
            (use + "to_thread = other\n", good, "", False),
            (use, good, "to_thread = other", False),
            (use, good, "from . import *", False),
            (use, good.replace("return await", "func()\n    return await"), "", False),
            (use, good.replace("async def", "@decorate\nasync def"), "", False),
            (use, "async def run_sync(func, *args): return func(*args)", "", False),
        ]:
            with self.subTest(source=source, implementation=implementation, initializer=initializer):
                worker.write_text(implementation)
                init.write_text(initializer)
                result = self.analyze(source)
                counts = result["summary"]["observationPathsByClassification"]
                self.assertEqual(counts.get("excluded-execution-context", 0), int(matched))

    def test_additional_targets_respect_shadowing_decorators_and_mutation(self):
        for source in [
            "async def run(anext): await anext()",
            "async def run(values): [anext() for anext in values]",
            "async def run(items): items.append(1)",
            "async def run():\n    items = []\n    items = other\n    items.append(1)",
            "async def run():\n    items.append(1)\n    items = []",
            "async def run():\n    items = []\n    items.append = other\n    items.append(1)",
            "async def run(set): set().add(1)",
            "async def run(): await other()\n@decorate\nasync def other(): pass",
            "async def run(other): await other()\nasync def other(): pass",
            "async def run(): await other()\nasync def other(): pass\nother = target",
            "async def run(): await C.work()\nclass C:\n    async def work(self): pass",
            "async def run(C): await C.work()\nclass C:\n    @staticmethod\n    async def work(): pass",
            "async def run(): await C.work()\nclass C:\n    @classmethod\n    async def work(cls): pass\nC.work = other",
        ]:
            with self.subTest(source=source):
                self.path.write_text(source)
                result = scoring.helpers.analyze(self.root)
                self.assertEqual(result["status"], "complete", result["diagnostics"])
                traces = next(row["traces"] for row in result["functions"] if row["member"] == "run")
                self.assertTrue(traces)
                self.assertEqual({t["status"] for t in traces}, {"unresolved"})

    def test_instance_field_collections_and_helper_context(self):
        self.path.write_text("""
import asyncio
import collections as c
import time

class Store:
    def sync(self):
        time.sleep(1)

class Client:
    def __init__(self):
        self.queue: c.deque = c.deque()
        self.values = {}
        self.store = Store()
    def read(self):
        self.queue.popleft()
        self.store.sync()
    async def run(self):
        self.values.get(time.sleep(2))
        return (self.store.sync() for _ in [0])

def work():
    client = Client()
    client.read()

async def dispatch():
    await asyncio.to_thread(work)
""")
        report = scoring.helpers.analyze(self.root)
        self.assertEqual(report["status"], "complete", report["diagnostics"])
        rows = [t for row in report["functions"] for t in row["traces"]]
        self.assertEqual([(t["target"], t["executionContext"]) for t in rows if t["status"] == "identified-call"],
                         [("builtins.dict.get", "async-body"), ("collections.deque.popleft", "thread-helper-callback")])
        self.assertEqual([t["executionContext"] for t in rows if t["status"] == "blocking-candidate"],
                         ["async-body", "deferred-generator-body", "thread-helper-callback"])

    def test_instance_field_resolution_vetoes(self):
        source = """from collections import deque
class Service:
    def __init__(self, other):
        self.queue = deque()
    async def run(self):
        self.queue.popleft()
"""
        for old, new in [
            ("deque()", "other"), ("deque()", "make_queue()"),
            ("deque()", "deque() if other else other"),
            ("deque()", "deque()\n        self.queue = other"),
            ("deque()", "deque()\n        del self.queue"),
            ("deque()", "deque()\n        other.queue = other"),
            ("deque()", "deque()\n        self.queue.popleft = other"),
            ("deque()", "deque()\n        self.__dict__['queue'] = other"),
            ("deque()", "deque()\n        setattr(self, 'queue', other)"),
            ("self.queue = deque()", "if other: self.queue = deque()"),
            ("self.queue = deque()", "if other: return\n        self.queue = deque()"),
            ("self.queue = deque()", "self.queue = self.alias = deque()"),
            ("class Service:", "class Service(Base):"),
            ("class Service:", "@decorate\nclass Service:"),
            ("class Service:", "class Service:\n    def __getattribute__(self, name): pass"),
            ("class Service:", "class Service:\n    @property\n    def queue(self): pass"),
            ("class Service:", "class Service:\n    def replace(self, q): self.queue = q"),
            ("class Service:", "class Service:\n    queue = descriptor"),
            ("class Service:", "class Service:\n    def __init__(self): pass"),
            ("def __init__", "@decorate\n    def __init__"),
            ("self, other", "self, other, deque"),
            ("class Service:", "deque = factory\nclass Service:"),
            ("async def run(self):", "@classmethod\n    async def run(self):"),
            ("async def run(self):", "async def run(self):\n        self = other"),
            ("self.queue.popleft()", "[self.queue.popleft() for self in others]"),
            ("self.queue.popleft()", "self.queue.popleft_other()"),
            ("self.queue.popleft()", "self.queue.popleft()\nService.__init__ = replacement"),
            ("deque()", "deque()\n        other.popleft = replacement"),
        ]:
            with self.subTest(new=new):
                self.path.write_text(source.replace(old, new))
                report = scoring.helpers.analyze(self.root)
                self.assertEqual(report["status"], "complete", report["diagnostics"])
                self.assertEqual([t["status"] for t in report["functions"][0]["traces"]], ["unresolved"])

    def test_instance_field_same_file_class_requires_unique_plain_constructor_and_method(self):
        source = """class Store:
    def save(self): pass
class Service:
    def __init__(self):
        self.store = Store()
    async def run(self):
        self.store.save()
"""
        for old, new in [
            ("class Store:", "class Store(Base):"), ("class Store:", "class Store:\n    def __new__(cls): pass"),
            ("def save", "@decorator\n    def save"), ("class Service:", "Store = other\nclass Service:"),
            ("def __init__(self)", "def __init__(self, Store)"),
            ("class Service:", "Store.save = replacement\nclass Service:"),
            ("class Store:", "class Store:\n    def __init__(self): self.save = other"),
            ("self.store = Store()", "self.store = other.Store()"),
        ]:
            with self.subTest(new=new):
                self.path.write_text(source.replace(old, new))
                report = scoring.helpers.analyze(self.root)
                self.assertEqual(report["status"], "complete", report["diagnostics"])
                self.assertEqual([t["status"] for t in report["functions"][0]["traces"]], ["unresolved"])

    def test_exact_ladder_boundaries_and_invalid_populations(self):
        cases = [(0, 0, None), (0, 1, 10), (1, 101, 10), (1, 100, 9), (1, 51, 9),
                 (1, 50, 8), (1, 21, 8), (1, 20, 6), (1, 10, 6), (11, 100, 4),
                 (15, 100, 4), (16, 100, 2), (20, 100, 2), (21, 100, 0), (1, 1, 0),
                 (999, 100000, 10), (1999, 100000, 9), (4999, 100000, 8)]
        for affected, eligible, expected in cases:
            with self.subTest(affected=affected, eligible=eligible):
                self.assertEqual(scoring.owner_score(affected, eligible), expected)
        for affected, eligible in [(-1, 1), (1, 0), (2, 1), (False, 1), (0, True), (0.0, 1), (0, -1)]:
            with self.assertRaises(ValueError):
                scoring.owner_score(affected, eligible)

    def test_catalogue_and_aliases_are_scored(self):
        for target in sorted(scoring.usage.BLOCKING):
            module, name = target.rsplit(".", 1)
            with self.subTest(target=target):
                report = self.analyze(f"from {module} import {name} as operation\nasync def run():\n    operation(1)\n")
                self.assertEqual(report["summary"]["score"], 0)
                self.assertEqual(report["summary"]["affectedOwners"], 1)
                self.assertEqual(report["functions"][0]["observations"][0]["target"], target)

    def test_owner_counting_and_population_separation(self):
        self.root.joinpath("test_other.py").write_text("import time\nasync def test_run(): time.sleep(1)\n")
        self.root.joinpath("generated.py").write_text("# Automatically generated\nasync def generated(): pass\n")
        self.root.joinpath("docs").mkdir()
        self.root.joinpath("docs", "support.py").write_text("async def support(): pass\n")
        source = "import time\ndef sync(): time.sleep(1)\nasync def run():\n    time.sleep(1)\n    time.sleep(2)\n"
        source += "".join(f"async def other_{index}(): pass\n" for index in range(49))
        report = self.analyze(source, include_tests=True, include_generated=True, include_support=True)
        self.assertEqual(report["summary"]["eligibleOwners"], 50)
        self.assertEqual(report["summary"]["affectedOwners"], 1)
        self.assertEqual(report["summary"]["score"], 8)
        self.assertEqual(report["summary"]["distinctScoredSourceCalls"], 2)
        self.assertEqual(report["summary"]["excludedOwnersByPopulation"], {"generated": 1, "support": 1, "test": 1})
        self.assertFalse(next(row for row in report["functions"] if row["population"] == "test")["affected"])

    def test_helper_reuse_counts_each_async_root_once(self):
        report = self.analyze("import time\ndef work(): time.sleep(1)\nasync def first():\n    work()\n    work()\nasync def second(): work()\n")
        self.assertEqual(report["summary"]["affectedOwners"], 2)
        self.assertEqual(report["summary"]["eligibleOwners"], 2)
        self.assertEqual(report["summary"]["distinctScoredSourceCalls"], 1)
        self.assertEqual(report["summary"]["observationPathsByClassification"], {"scored-signal": 3})

    def test_direct_instance_helper_keeps_execution_context(self):
        source = """import time, asyncio
class Worker:
    async def run(self): self.read()
    async def deferred(self): await asyncio.to_thread(self.read)
    async def eager(self): await asyncio.to_thread(self.read())
    def read(self): self.wait()
    def wait(self): time.sleep(1)
"""
        report = self.analyze(source)
        self.assertEqual(report["summary"]["affectedOwners"], 2)
        self.assertEqual(report["summary"]["distinctScoredSourceCalls"], 1)
        self.assertEqual([row["affected"] for row in report["functions"]], [True, False, True])

    def test_ambiguous_instance_calls_are_unresolved(self):
        for body, extra in [
            ("self = other; self.read()", ""),
            ("[self.read() for self in workers]", ""),
            ("other.read()", ""),
            ("self.read()", "    def read(self): pass"),
            ("self.read()", "    def configure(self): self.read = lambda: None"),
            ("self.read()", "    def __getattribute__(self, name): return lambda: None"),
            ("self.read()", "Worker.read = other"),
        ]:
            with self.subTest(body=body, extra=extra):
                result = self.analyze(f"import time\nclass Worker:\n    async def run(self): {body}\n"
                                      f"    def read(self): time.sleep(1)\n{extra}\n")
                self.assertEqual(result["summary"]["affectedOwners"], 0)
                self.assertEqual(result["summary"]["ownersWithUnresolvedPaths"], 1)

    def test_filesystem_observations_use_lexical_evidence_and_count_each_owner_once(self):
        result = self.analyze("""import os
from os.path import exists as present
from pathlib import Path as File
class Store:
    async def delete(self, name): self.remove(name)
    def remove(self, name): os.unlink(name)
async def check(filename):
    path = File(filename)
    if present(filename):
        path.read_text()
        File(filename).write_bytes(b"")
        with open(filename) as handle:
            handle.read()
""")
        self.assertEqual(result["summary"]["affectedOwners"], 2)
        self.assertEqual(result["summary"]["distinctScoredSourceCalls"], 5)
        targets = {item["target"] for row in result["functions"] for item in row["observations"]}
        self.assertEqual(targets, {"os.unlink", "os.path.exists", "pathlib.Path.read_text",
                                   "pathlib.Path.write_bytes", "builtins.open"})

    def test_two_conditional_routes_to_shared_filesystem_work_preserve_paths_and_charge_once(self):
        report = self.analyze("""import os
class Store:
    async def aload(self, expired):
        return self.load(expired)
    def load(self, expired):
        if expired:
            return self.create()
        if self.is_missing:
            return self.create()
    def create(self):
        self.save()
    def save(self):
        os.unlink(self.path)
    async def asave(self):
        self.save()
""")
        summary = report["summary"]
        self.assertEqual(summary["observationPathsByClassification"], {"scored-signal": 3})
        self.assertEqual(summary["affectedOwners"], 2)
        self.assertEqual(summary["distinctScoredSourceCalls"], 1)
        routes = [[step["line"] for step in obs["path"]] for row in report["functions"] for obs in row["observations"]]
        self.assertEqual(routes, [[4, 7, 11, 13], [4, 9, 11, 13], [15, 13]])

    def test_eager_socket_setup_and_offloaded_partial_in_the_same_owner(self):
        report = self.analyze("""import os
from functools import partial
from anyio import to_thread
async def prepare(path, mode):
    if path:
        os.stat(path)
        os.unlink(path)
        await to_thread.run_sync(partial(os.chmod, path, mode))
""")
        self.assertEqual(report["summary"]["affectedOwners"], 1)
        self.assertEqual(report["summary"]["distinctScoredSourceCalls"], 2)
        observations = report["functions"][0]["observations"]
        self.assertEqual([(o["target"], o["executionContext"], o["classification"]) for o in observations], [
            ("os.stat", "async-body", "scored-signal"),
            ("os.unlink", "async-body", "scored-signal"),
            ("os.chmod", "thread-helper-callback", "excluded-execution-context"),
        ])

    def test_clients_follow_sync_imports_assignments_and_context_managers(self):
        report = self.analyze("""import requests as r
from requests.api import request as send
from httpx import Client as Sync
from psycopg import Connection
import psycopg2
async def http():
    send("GET", url)
    r.get(url)
    r.Session().post(url)
    with Sync() as c:
        c.send(req)
    session: object = r.session()
    session.request("GET", url)
async def database():
    db = Connection.connect(dsn)
    db.execute(query)
    with db.cursor() as cur:
        cur.executemany(query, rows)
    db.commit()
    psycopg2.connect(dsn, user=user)
""")
        targets = {row["member"]: {o["target"] for o in row["observations"]} for row in report["functions"]}
        self.assertEqual(targets["http"], {"requests.api.request", "requests.get", "requests.Session.post",
                                           "httpx.Client.send", "requests.Session.request"})
        self.assertEqual(targets["database"], {"psycopg.Connection.connect", "psycopg.Connection.execute",
                                               "psycopg.Cursor.executemany", "psycopg.Connection.commit",
                                               "psycopg2.connect"})
        self.assertEqual(report["summary"]["affectedOwners"], 2)

    def test_clients_keep_eager_arguments_and_worker_callbacks_separate(self):
        report = self.analyze("""import asyncio, httpx, requests, psycopg
from functools import partial
def fetch():
    client = httpx.Client()
    return client.get(url)
async def offloaded():
    await asyncio.to_thread(requests.get, url)
    with httpx.Client() as client:
        await asyncio.to_thread(client.get, url)
    await asyncio.to_thread(fetch)
    await asyncio.to_thread(partial(psycopg.connect, dsn))
async def eager():
    await asyncio.to_thread(parse, fetch())
async def deferred():
    return (httpx.get(url) for url in urls)
async def deliberate():
    # Blocking required by local startup protocol
    requests.post(url)
""")
        self.assertEqual([r["member"] for r in report["functions"] if r["affected"]], ["eager"])
        self.assertEqual(report["summary"]["observationPathsByClassification"],
                         {"excluded-execution-context": 5, "scored-signal": 1, "documented-choice": 1})

    def test_clients_reject_async_dynamic_ambiguous_and_mutated_receivers(self):
        for body in [
            "await httpx.AsyncClient().get(url)",
            "await psycopg.AsyncConnection.connect(dsn)",
            "httpx.Client().build_request(method, url)",
            "requests.Session()",
            "client = httpx.Client()\n    client = other\n    client.get(url)",
            "client = requests.Session()\n    client.get = other\n    client.get(url)",
            "client = requests.Session()\n    [client.get(url) for client in clients]",
            "if flag:\n        client = requests.Session()\n    client.get(url)",
            "with httpx.Client() as client:\n        pass\n    client.get(url)",
            "requests = other\n    requests.get(url)",
            "requests.get = other\n    requests.get(url)",
            "from other import Client\n    Client().get(url)",
            "db.execute(query)\n    db.cursor().execute(query)",
            "psycopg2.connect(dsn, async_=True)",
            "psycopg2.connect(dsn, connection_factory=custom)",
            "psycopg2.connect(*args)\n    psycopg2.connect(**kwargs)",
            "partial(psycopg2.connect, async_=True)()",
        ]:
            with self.subTest(body=body):
                source = ("import requests, httpx, psycopg, psycopg2\nfrom functools import partial\n"
                          "async def run(db):\n    " + body)
                self.assertEqual(self.analyze(source)["functions"][0]["observations"], [])

    def test_temporary_creation_direct_versus_offloaded_or_documented(self):
        report = self.analyze("""import asyncio
import tempfile as tmp
from tempfile import mkstemp as create
async def direct():
    create()
    tmp.mkdtemp()
    with tmp.TemporaryDirectory() as directory:
        tmp.NamedTemporaryFile(dir=directory)
        tmp.TemporaryFile()
async def worker():
    await asyncio.to_thread(create)
async def eager():
    await asyncio.to_thread(process, create())
async def deliberate():
    # Blocking required by local startup protocol
    create()
""")
        rows = {o["member"]: o for o in report["functions"]}
        self.assertEqual({o["target"] for o in rows["direct"]["observations"]}, {
            "tempfile.mkstemp", "tempfile.mkdtemp", "tempfile.TemporaryDirectory",
            "tempfile.TemporaryFile", "tempfile.NamedTemporaryFile"})
        self.assertEqual({k for k, row in rows.items() if row["affected"]}, {"direct", "eager"})
        self.assertEqual(report["summary"]["observationPathsByClassification"],
                         {"scored-signal": 6, "excluded-execution-context": 1, "documented-choice": 1})

    def test_conditional_realpath_in_error_message_retains_eager_context(self):
        report = self.analyze("""from os.path import realpath as resolve
from starlette.concurrency import run_in_threadpool
def describe(path):
    return resolve(path)
async def fallback(path):
    result = await run_in_threadpool(resolve, path)
    if not result:
        raise RuntimeError(f"Missing file in {describe(path)}")
""")
        self.assertEqual(report["summary"]["affectedOwners"], 1)
        observations = report["functions"][0]["observations"]
        self.assertEqual([(o["target"], o["classification"], len(o["path"])) for o in observations],
                         [("os.path.realpath", "excluded-execution-context", 1),
                          ("os.path.realpath", "scored-signal", 2)])

    def test_temporary_storage_and_path_lookalikes_stay_unscored(self):
        for source in [
            "import tempfile\nasync def run(): return tempfile.SpooledTemporaryFile()",
            "import tempfile\nasync def run(): return tempfile.gettempdir()",
            "import tempfile\nasync def run(tempfile): return tempfile.TemporaryDirectory()",
            "from tempfile import mkstemp\nasync def run(mkstemp): return mkstemp()",
            "from other import NamedTemporaryFile\nasync def run(): return NamedTemporaryFile()",
            "import os\nasync def run(): return os.path.normpath(name)",
            "import os\nasync def run(): os.fchmod(sock.fileno(), mode)",
            "import os\nos.path.realpath = other\nasync def run(): return os.path.realpath(name)",
        ]:
            with self.subTest(source=source):
                self.assertEqual(self.analyze(source)["functions"][0]["observations"], [])

    def test_filesystem_never_infers_unknown_receivers_or_shadowed_names(self):
        for source in [
            "async def run(open): open(name)",
            "from other import open\nasync def run(): open(name)",
            "async def run(): return [open(name) for open in loaders]",
            "async def run(client): await client.read_text()",
            "from pathlib import Path\nasync def run(Path): Path(name).exists()",
            "from pathlib import Path\nasync def run():\n    p = Path(name)\n    p = other\n    p.unlink()",
            "import os\nasync def run(): return os.path.join(name, other)",
            "import os\nasync def run(os): os.unlink(name)",
            "import os\nasync def run(): return (os.stat(n) for n in items)",
            "import os\nasync def run():\n    # Blocking required by the persistence protocol\n    os.stat(name)",
        ]:
            with self.subTest(source=source):
                self.assertEqual(self.analyze(source)["summary"]["affectedOwners"], 0)

    def test_offloaded_filesystem_and_eager_arguments_are_distinct(self):
        report = self.analyze("""import anyio
import anyio.to_thread
from os import stat
async def sent(): await anyio.to_thread.run_sync(stat, name)
async def eager(): await anyio.to_thread.run_sync(handle, stat(name))
async def opaque(client): await anyio.to_thread.run_sync(client.read, name)
async def dynamic(client): return client.load()
async def simple(items): return len(items)
""")
        summary = report["summary"]
        self.assertEqual(summary["affectedOwners"], 1)
        self.assertEqual(summary["ownersWithUnresolvedEagerPaths"], 1)
        self.assertEqual(summary["unresolvedPathsByContext"], {"thread-helper-callback": 2, "async-body": 1})
        self.assertEqual(summary["observationPathsByClassification"], {"excluded-execution-context": 1, "scored-signal": 1})

    def test_class_helpers_require_two_unshadowed_classmethod_decorators(self):
        source = """import os
class SessionStore:
    @classmethod
    async def aclear(cls): cls.clear()
    @classmethod
    def clear(cls): os.listdir(folder)
"""
        self.assertEqual(self.analyze(source)["summary"]["affectedOwners"], 1)
        for ambiguous in ["classmethod = custom\n" + source, source.replace("@classmethod", "@custom", 1),
                          source.replace("@classmethod", "@staticmethod"), source.replace("@classmethod", ""),
                          source.replace("cls.clear()", "cls = other; cls.clear()")]:
            self.assertEqual(self.analyze(ambiguous)["summary"]["affectedOwners"], 0)

    def test_async_receiver_is_linked_without_inheriting_its_score(self):
        result = self.analyze("""import time
class Worker:
    async def dispatch(self):
        await self.read()
        await self.read()
    async def read(self):
        time.sleep(1)
""")
        self.assertEqual(result["summary"]["affectedOwners"], 1)
        self.assertEqual(result["summary"]["ownersWithUnresolvedPaths"], 0)
        self.assertEqual([r["member"] for r in result["functions"] if r["affected"]], ["Worker.read"])

    def test_async_class_receiver_links_only_its_own_declared_method(self):
        result = self.analyze("""import time
class Other:
    @classmethod
    async def load(cls): time.sleep(1)
class Store:
    @classmethod
    async def load(cls): pass
    @classmethod
    async def run(cls): await cls.load()
class Middleware:
    @property
    def send(self): return self._send
    async def run(self): await self.send()
""")
        rows = {row["member"]: row for row in result["functions"]}
        self.assertEqual(rows["Store.run"]["unresolvedPaths"], [])
        self.assertEqual(rows["Middleware.run"]["unresolvedPaths"][0]["reason"], "unresolved-member")
        self.assertEqual([name for name, row in rows.items() if row["affected"]], ["Other.load"])

    def test_direct_constructor_and_static_receivers_follow_eager_sync_work(self):
        result = self.analyze("""import time
class Worker:
    def read(self): time.sleep(1)
    @staticmethod
    def write(): time.sleep(1)
    async def dispatch(self): self.write()
async def load():
    worker = Worker()
    worker.read()
""")
        self.assertEqual(result["summary"]["affectedOwners"], 2)

    def test_constructed_receiver_requires_unique_unmodified_local_and_class(self):
        source = "import time\nclass Worker:\n    def read(self): time.sleep(1)\n"
        for body in ["w = Worker()\n    w = other\n    w.read()", "w = Worker()\n    w.read = other\n    w.read()",
                     "Worker = other\n    w = Worker()\n    w.read()", "w = factory()\n    w.read()",
                     "w = Worker()\n    [w.read() for w in workers]", "if enabled: w = Worker()\n    w.read()"]:
            with self.subTest(body=body):
                self.assertEqual(self.analyze(source + "async def run():\n    " + body)["summary"]["affectedOwners"], 0)
        for cls in ["@decorator\nclass Worker:", "class Worker(Base):", "class Worker:\n    def __new__(cls): return other"]:
            result = self.analyze(source.replace("class Worker:", cls) + "async def run():\n    w = Worker()\n    w.read()")
            self.assertEqual(result["summary"]["affectedOwners"], 0)

    def test_unrelated_setattr_preserves_dispatch_but_parameter_receivers_stay_unknown(self):
        result = self.analyze("""from asgiref.sync import sync_to_async
def change(obj): setattr(obj, name, value)
async def run(client, fn):
    await sync_to_async(client.save)()
    await client.read()
    await fn()
""")
        self.assertEqual(result["summary"]["unresolvedPathsByContext"],
                         {"async-body": 2, "thread-helper-callback": 1, "wrapper-callback-reference": 1})
        self.assertEqual(result["summary"]["unresolvedPathsByReason"]["reflective-or-cross-scope-binding"], 2)
        plain = self.analyze("async def run(client, fn):\n    await client.read()\n    await fn()")
        reasons = plain["summary"]["unresolvedPathsByReason"]
        self.assertEqual((reasons["parameter-receiver"], reasons["parameter-callable"]), (1, 1))

    def test_reflection_does_not_override_namespace_or_import_vetoes(self):
        for mutation in ["exec(code)", "from plugin import *", "setattr(sync_to_async, name, value)",
                         "def change(x): setattr(x, name, value)\nsync_to_async = other"]:
            source = "from asgiref.sync import sync_to_async\n" + mutation + "\nasync def run(): await sync_to_async(work)()"
            result = self.analyze(source)
            self.assertNotIn("thread-helper-callback", result["summary"]["unresolvedPathsByContext"])

    def test_inherited_calls_preserve_ownership_and_stop_at_virtual_dispatch(self):
        self.root.joinpath("base.py").write_text("""import time
class Parent:
    def save(self): time.sleep(1)
    async def refresh(self): time.sleep(2)
    def delegate(self): self.save()
    def required(self):
        # Synchronous delay required by the external protocol
        time.sleep(3)
""", encoding="utf-8")
        result = self.analyze("""from base import Parent as Base
class Child(Base):
    async def run(self): self.save()
    async def chain(self): await self.refresh()
    async def documented(self): self.required()
class Another(Base):
    def save(self): pass
    async def run(self): self.delegate()
""")
        rows = {row["member"]: row for row in result["functions"]}
        self.assertEqual([name for name, row in rows.items() if row["affected"]], ["Parent.refresh", "Child.run"])
        self.assertEqual(rows["Child.chain"]["unresolvedPaths"], [])
        self.assertEqual(rows["Another.run"]["unresolvedPaths"][0]["reason"], "inherited-virtual-dispatch")
        self.assertEqual(rows["Child.documented"]["observations"][0]["documentation"][0]["file"], "base.py")

    def test_inheritance_vetoes_overrides_rebinding_and_ambiguous_shapes(self):
        self.root.joinpath("base.py").write_text("import time\nclass Base:\n    def save(self): time.sleep(1)\n")
        source = "from base import Base\nclass Child(Base):\n    async def run(self): self.save()\n"
        for change in ["Base = other\nclass Child(Base):", "class Child(Base, Other):",
                       "@transform\nclass Child(Base):", "class Child(Base):\n    save = replacement",
                       "class Child(Base):\n    def save(self): pass", "Base.save = other\nclass Child(Base):",
                       "class Child(Base):\n    def __init__(self): self.save = other"]:
            with self.subTest(change=change):
                self.assertEqual(self.analyze(source.replace("class Child(Base):", change))["summary"]["affectedOwners"], 0)
        self.assertEqual(self.analyze(source, include=["work.py"])["summary"]["affectedOwners"], 0)

    def test_inheritance_requires_one_selected_module_and_preserves_argument_context(self):
        src = self.root / "src"
        src.mkdir()
        base = "import time\nclass Base:\n    def save(self): time.sleep(1)\n"
        (src / "base.py").write_text(base, encoding="utf-8")
        source = """import asyncio
from base import Base
class Child(Base):
    async def eager(self): await asyncio.to_thread(fn, self.save())
    async def dispatched(self): await asyncio.to_thread(self.save)
"""
        result = self.analyze(source)
        self.assertEqual([row["member"] for row in result["functions"] if row["affected"]], ["Child.eager"])
        self.assertEqual(result["summary"]["unresolvedPathsByContext"]["thread-helper-callback"], 2)
        (self.root / "base.py").write_text(base, encoding="utf-8")
        result = self.analyze(source)
        self.assertEqual(result["summary"]["affectedOwners"], 0)
        self.assertEqual(result["summary"]["unresolvedPathsByReason"]["unresolved-member"], 1)

    def test_relative_import_guards_and_execution_context(self):
        pkg = self.root / "pkg"
        pkg.mkdir()
        self.path = pkg / "work.py"
        base = pkg / "tasks.py"
        base.write_text("import time\ndef save(): time.sleep(1)\n", encoding="utf-8")
        source = "from .tasks import save\nasync def run(): save()\n"
        self.assertEqual(self.analyze(source)["summary"]["affectedOwners"], 1)
        for change in ["async def run(save): save()", "async def run(): save = other; save()",
                       "async def run(): [save() for save in items]", "async def run(): return (save() for x in items)",
                       "import asyncio\nasync def run(): await asyncio.to_thread(save)",
                       "save = other\nasync def run(): save()", "from other import *\nasync def run(): save()"]:
            with self.subTest(change=change):
                result = self.analyze("from .tasks import save\n" + change)
                self.assertEqual(result["summary"]["affectedOwners"], 0)
        self.assertEqual(self.analyze(source, include=["pkg/work.py"])["summary"]["affectedOwners"], 0)
        for body in ["@wrapped\ndef save(): time.sleep(1)", "from .other import save",
                     "def save(): time.sleep(1)\nsave = other", "def save(): time.sleep(1); yield 1"]:
            base.write_text("import time\n" + body, encoding="utf-8")
            self.assertEqual(self.analyze(source)["summary"]["affectedOwners"], 0)
        base.write_text("import time\ndef save(): time.sleep(1)\n", encoding="utf-8")
        (pkg / "tasks").mkdir()
        (pkg / "tasks" / "__init__.py").write_text("", encoding="utf-8")
        self.assertEqual(self.analyze(source)["summary"]["affectedOwners"], 0)

    def test_execution_context_matrix(self):
        prefix = "import time\nimport asyncio\nfrom functools import partial\nfrom asgiref.sync import sync_to_async\ndef work():\n    time.sleep(1)\n"
        cases = [
            ("time.sleep(1)", 1), ("work()", 1),
            ("await asyncio.to_thread(work)", 0), ("await asyncio.to_thread(work())", 1),
            ("await asyncio.to_thread(time.sleep, 1)", 0),
            ("await asyncio.to_thread(lambda: time.sleep(1))", 0),
            ("gen = (work() for item in items)", 0), ("gen = (item for item in work())", 1),
            ("p = partial(work)\n    p()", 1), ("p = partial(work)", 0),
            ("wrapped = sync_to_async(work)\n    await wrapped()", 0),
            ("wrapped = sync_to_async(work)", 0),
            ("values = [work() for item in items]", 1),
            ("await asyncio.sleep(1)", 0), ("yield work()", 1),
        ]
        for body, affected in cases:
            with self.subTest(body=body):
                report = self.analyze(prefix + "async def run():\n    " + body + "\n")
                self.assertEqual(report["summary"]["affectedOwners"], affected)
                self.assertEqual(report["summary"]["eligibleOwners"], 1)
                self.assertEqual(report["summary"]["score"], 0 if affected else 10)

    def test_nested_owners_do_not_inherit_blocking_or_intent(self):
        report = self.analyze("import time\nasync def outer():\n    # Blocking is intentional for the outer boundary\n    async def inner():\n        time.sleep(1)\n    def deferred(): time.sleep(1)\n")
        self.assertEqual(report["summary"]["eligibleOwners"], 2)
        self.assertEqual(report["summary"]["affectedOwners"], 1)
        self.assertEqual([row["member"] for row in report["functions"] if row["affected"]], ["outer.inner"])

    def test_adjacent_rationale_is_trusted_but_not_general_comments(self):
        cases = [
            ("# Blocking is intentional because ordering is required\n    time.sleep(1)", 0),
            ("time.sleep(1)  # Synchronous operation required by vendor", 0),
            ("# This sleep is required by the protocol\n    time.sleep(1)", 0),
            ("time.sleep(0)", 1),
            ("# unrelated explanation\n    time.sleep(1)", 1),
            ("# TODO replace this blocking operation\n    time.sleep(1)", 1),
            ("# noqa: blocking is intentional\n    time.sleep(1)", 1),
            ("# time.sleep(1)\n    time.sleep(1)", 1),
            ("# blocking\n    time.sleep(1)", 1),
            ("# Blocking intentionally allowed\n\n    time.sleep(1)", 1),
            ("# Blocking intentionally allowed\n    unrelated()\n    time.sleep(1)", 1),
            ("reason = '# Blocking is intentional'\n    time.sleep(1)", 1),
            ("time.sleep(1); other()  # Blocking intentionally allowed", 1),
            ("# Blocking intentionally allowed\n    if flag:\n        time.sleep(1)", 1),
            ("# Blocking should be avoided\n    time.sleep(1)", 1),
            ("# This call uses synchronous I/O\n    time.sleep(1)", 1),
            ("# Blocking is not intentional\n    time.sleep(1)", 1),
            ("# Replace the required synchronous operation\n    time.sleep(1)", 1),
            ("if flag: time.sleep(1)  # Blocking intentionally allowed", 1),
            ("time.sleep(\n        1\n    )  # Blocking deliberately retained", 0),
            ("résultat = time.sleep(1)  # Blocking deliberately retained", 0),
        ]
        for body, affected in cases:
            with self.subTest(body=body):
                report = self.analyze("import time\nasync def run():\n    " + body + "\n")
                self.assertEqual(report["summary"]["affectedOwners"], affected)
                observation = report["functions"][0]["observations"][0]
                self.assertEqual(bool(observation["documentation"]), not affected)

    def test_rationale_can_apply_to_one_helper_call_path(self):
        report = self.analyze("import time\ndef work():\n    time.sleep(1)\nasync def first():\n    # Blocking intentionally allowed to retain ordering\n    work()\nasync def second():\n    work()\n")
        self.assertEqual(report["summary"]["affectedOwners"], 1)
        self.assertEqual([row["member"] for row in report["functions"] if row["affected"]], ["second"])
        report = self.analyze("import time\ndef work():\n    # Blocking intentionally allowed for this protocol\n    time.sleep(1)\nasync def first(): work()\nasync def second(): work()\n")
        self.assertEqual(report["summary"]["affectedOwners"], 0)
        self.assertEqual(report["summary"]["observationPathsByClassification"], {"documented-choice": 2})

    def test_unknowns_remain_visible_and_do_not_receive_deductions(self):
        sources = [
            "async def run(): receiver.wait()\n",
            "import time\nasync def run(time): time.sleep(1)\n",
            "from other import work\nasync def run(): work()\n",
            "import time\ndef work(): yield time.sleep(1)\nasync def run(): work()\n",
        ]
        for source in sources:
            with self.subTest(source=source):
                report = self.analyze(source)
                self.assertEqual(report["summary"]["affectedOwners"], 0)
                self.assertEqual(report["summary"]["score"], 10)
        # Unrecognized imported calls are also outside the catalogue, even when
        # their import spelling resolves. The score is not all-call coverage.
        report = self.analyze(sources[0])
        self.assertEqual(report["summary"]["ownersWithUnresolvedPaths"], 1)
        self.assertTrue(report["functions"][0]["unresolvedPaths"])

    def test_unavailable_and_incomplete_are_not_tens(self):
        for source in ("", "def run(): pass\n"):
            report = self.analyze(source)
            self.assertEqual(report["summary"]["availability"], "unavailable")
            self.assertIsNone(report["summary"]["score"])
        self.path.unlink()
        self.root.joinpath("test_only.py").write_text("async def test_run(): pass\n")
        report = scoring.analyze(self.root, include_tests=True)
        self.assertEqual(report["summary"]["eligibleOwners"], 0)
        self.assertIsNone(report["summary"]["score"])
        self.path.write_text("async def broken(:\n")
        report = scoring.analyze(self.root)
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual(report["functions"], [])
        self.assertIsNone(report["summary"])

    def test_input_integrity_and_no_mutation(self):
        self.path.write_text("import time\nasync def run(): time.sleep(1)\n")
        facts = scoring.usage.source_facts.analyze(self.root)
        original = scoring.usage.review(self.root, facts)
        base = scoring.helpers.review(self.root, facts, original)
        before = copy.deepcopy([facts, base])
        self.assertEqual(scoring.review(self.root, facts, base)["status"], "complete")
        self.assertEqual([facts, base], before)
        for mutation in ("functions", "summary", "configurationFingerprint", "runId"):
            changed = copy.deepcopy(base)
            changed[mutation] = [] if mutation == "functions" else "tampered"
            report = scoring.review(self.root, facts, changed)
            self.assertEqual(report["status"], "incomplete")
            self.assertIsNone(report["summary"])
            self.assertEqual(report["functions"], [])
        self.path.write_text("async def run(): pass\n")
        self.assertEqual(scoring.review(self.root, facts, base)["status"], "incomplete")

    def test_budgets_fail_closed_or_preserve_explicit_unresolved(self):
        source = "import time\ndef work(): time.sleep(1)\nasync def run(): work()\n"
        self.path.write_text(source)
        with patch.object(scoring, "MAX_NODES", 1):
            report = scoring.analyze(self.root)
            self.assertEqual(report["status"], "incomplete")
            self.assertIsNone(report["summary"])
        with patch.object(scoring.helpers, "MAX_STEPS", 0):
            self.assertEqual(scoring.analyze(self.root)["status"], "incomplete")
        with patch.object(scoring.helpers, "MAX_DEPTH", 0):
            report = scoring.analyze(self.root)
            self.assertEqual(report["status"], "complete")
            self.assertEqual(report["summary"]["affectedOwners"], 0)
            self.assertEqual(report["summary"]["unresolvedPathsByReason"], {"helper-depth-limit": 1})

    def test_cli_fresh_ids_overwrite_protection_and_no_execution(self):
        self.path.write_text("raise RuntimeError('must not execute')\nimport time\nasync def run(): time.sleep(1)\n")
        output = self.root / "report.json"
        command = [sys.executable, str(Path(scoring.__file__)), str(self.root), "--output", str(output)]
        first = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(first.returncode, 0, first.stderr)
        saved = output.read_bytes()
        report = json.loads(saved)
        self.assertEqual(report["summary"]["score"], 0)
        self.assertEqual(subprocess.run(command, capture_output=True).returncode, 2)
        self.assertEqual(output.read_bytes(), saved)
        other = scoring.analyze(self.root)
        self.assertNotEqual(report["runId"], other["runId"])
        self.assertNotEqual(report["auditId"], other["auditId"])


if __name__ == "__main__":
    unittest.main()
