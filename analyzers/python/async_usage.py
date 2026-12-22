"""Offline async-body call evidence; no Async/Blocking Usage score or execution."""

import argparse
import ast
from collections import Counter, defaultdict
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import uuid

import async_clients as clients
from async_bindings import Bindings as LexicalBindings, COMPREHENSIONS, DEFINITIONS, dotted
from duplication import digest, read_verified
import source_facts


POLICY = "python/async-owned-calls-review-v1"
MAX_OWNERS = 100000
MAX_CALLS = 100000
BLOCKING = {"time.sleep", "subprocess.run", "subprocess.call", "subprocess.check_call",
            "subprocess.check_output", "os.system", "urllib.request.urlopen"}
FILESYSTEM = {
    "os": "access chmod chown close fdopen fsync fstat getcwd link listdir lstat mkdir makedirs open read readlink remove removedirs rename renames replace rmdir scandir stat statvfs symlink truncate unlink write".split(),
    "os.path": "exists lexists isdir isfile islink ismount getsize getmtime getatime getctime samefile realpath".split(),
    "tempfile": "mkstemp mkdtemp TemporaryFile NamedTemporaryFile TemporaryDirectory".split(),
    "shutil": "copy copy2 copyfile copymode copystat copytree move rmtree disk_usage make_archive unpack_archive".split(),
    "io": "open".split(),
    "builtins": "open".split(),
    "pathlib.Path": "open read_bytes read_text write_bytes write_text stat lstat exists is_file is_dir is_symlink is_mount mkdir rmdir touch unlink rename replace chmod resolve readlink samefile symlink_to hardlink_to".split(),
}
BLOCKING.update(clients.DIRECT | clients.BOUND)
BLOCKING.update(f"{module}.{name}" for module, names in FILESYSTEM.items() for name in names)
BUILTINS = set("len isinstance issubclass str int bool float bytes bytearray dict list set tuple frozenset range enumerate zip sorted reversed iter next getattr hasattr callable type super id object max min sum any all repr abs round Exception RuntimeError ValueError TypeError KeyError AttributeError AssertionError NotImplementedError StopIteration StopAsyncIteration OSError FileNotFoundError".split()) | {"open"}


def dispatcher_package(root, facts):
    """Recognize the selected AnyIO worker implementation without importing it."""
    files = {row["file"]: row for row in facts["selection"]["files"] if row["disposition"] == "analyzed"}
    packages = [p for p in ("anyio", "src/anyio") if f"{p}/to_thread.py" in files]
    if len(packages) != 1:
        return None
    package, = packages
    init = files.get(f"{package}/__init__.py")
    if not init or f"{package}/to_thread/__init__.py" in files:
        return None
    tree = ast.parse(read_verified(root, init))
    namespace = LexicalBindings(tree)
    # The lazy initializer may include a conditional self re-export.
    statements = [*tree.body, *(child for n in tree.body if isinstance(n, ast.If) for child in n.body)]
    exports = [alias for stmt in statements if isinstance(stmt, ast.ImportFrom)
               and stmt.level == 1 and stmt.module is None for alias in stmt.names
               if alias.name == "to_thread" and alias.asname in {None, "to_thread"}]
    names = namespace.scopes[tree].bindings
    if (namespace.dynamic or "to_thread" in namespace.redirected or "__getattr__" in names
            or len(names.get("to_thread", ())) != len(exports) or len(exports) > 1
            or any(attr.attr == "run_sync" for scope in namespace.scopes.values() for attr in scope.mutations)):
        return None
    module = ast.parse(read_verified(root, files[f"{package}/to_thread.py"]))
    bindings = LexicalBindings(module)
    if (bindings.dynamic or "run_sync" in bindings.redirected
            or len(bindings.scopes[module].bindings.get("run_sync", ())) != 1):
        return None
    backend = any(isinstance(n, ast.ImportFrom) and n.level == 1 and n.module == "_core._eventloop"
                  and any(a.name == "get_async_backend" and not a.asname for a in n.names) for n in module.body)
    if not backend or len(bindings.scopes[module].bindings["get_async_backend"]) != 1:
        return None
    worker = next((n for n in module.body if isinstance(n, ast.AsyncFunctionDef) and n.name == "run_sync"), None)
    if (not worker or worker.decorator_list or worker.args.posonlyargs or not worker.args.args
            or "get_async_backend" in bindings.scopes[worker].bindings or "get_async_backend" in bindings.redirected):
        return None
    last = worker.body[-1]
    if not isinstance(last, ast.Return) or not isinstance(last.value, ast.Await):
        return None
    call = last.value.value
    callback = worker.args.args[0].arg
    if (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
            and call.func.attr == "run_sync_in_worker_thread" and isinstance(call.func.value, ast.Call)
            and dotted(call.func.value.func) == "get_async_backend" and call.args
            and dotted(call.args[0]) == callback and len(bindings.scopes[worker].bindings[callback]) == 1
            and sum(isinstance(n, ast.Name) and n.id == callback for n in ast.walk(worker)) == 1):
        return package
    return None


class Bindings(LexicalBindings):
    """Distinct bare imports of a package and its submodules bind the same root."""
    def __init__(self, tree, file="", package=None):
        super().__init__(tree)
        self.client_writes = {dotted(write) for scope in self.scopes.values() for write in scope.mutations}
        self.dispatchers = {}
        if not package or not file.startswith(package + "/") or self.dynamic:
            return
        module = self.scopes[tree]
        level = file[len(package):].count("/")
        if any(attr.attr == "run_sync" for s in self.scopes.values() for attr in s.mutations):
            return
        for stmt in module.direct:
            if not isinstance(stmt, ast.ImportFrom) or stmt.level != level or stmt.module:
                continue
            for alias in stmt.names:
                name = alias.asname or alias.name
                if alias.name == "to_thread" and len(module.bindings[name]) == 1:
                    self.dispatchers[name] = stmt.lineno

    def relative_dispatch(self, node, scope):
        if not isinstance(node, ast.Attribute) or node.attr != "run_sync" or not isinstance(node.value, ast.Name):
            return False
        name = node.value.id
        if name not in self.dispatchers or node.lineno <= self.dispatchers[name]:
            return False
        while scope and name not in scope.bindings:
            scope = scope.parent
        return scope is not None and isinstance(scope.node, ast.Module) and "anyio" not in self.mutated_modules

    def reflective_veto(self, node, scope):
        # Only recover direct dispatch imports when reflection writes solely to
        # function-local objects. Never infer a module attribute or method here.
        if not self.dynamic or not isinstance(node, ast.Name):
            return self.dynamic
        if not hasattr(self, "_local_writes_only"):
            self._local_writes_only = all(
                not s.namespace_dynamic and all(
                    isinstance(s.node, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and name not in self.redirected and name in s.bindings
                    and all(binding is None for binding in s.bindings[name])
                    for name in s.attribute_targets)
                for s in self.scopes.values())
        if not self._local_writes_only:
            return True
        while scope and node.id not in scope.bindings:
            scope = scope.parent
        entry = self.import_binding(scope, node.id) if scope else None
        return not entry or entry[0] not in OFFLOAD | {WRAPPER}

    def import_binding(self, scope, root):
        entries = scope.bindings[root]
        if len(entries) > 1 and all(entry and entry[0] == root for entry in entries):
            names = {alias.name for stmt in scope.direct if isinstance(stmt, ast.Import)
                     for alias in stmt.names if not alias.asname and alias.name.split(".")[0] == root}
            if len(names) == len(entries):
                return root, max(entry[1] for entry in entries)
        return super().import_binding(scope, root)


OFFLOAD = {"asyncio.to_thread", "anyio.to_thread.run_sync", "starlette.concurrency.run_in_threadpool"}
WRAPPER = "asgiref.sync.sync_to_async"


def fingerprint(value):
    return digest(json.dumps(value, sort_keys=True, separators=(",", ":")))


def extent(node):
    return {"line": node.lineno, "column": node.col_offset, "endLine": node.end_lineno, "endColumn": node.end_col_offset}


class Calls:
    def __init__(self, bindings, node, owner):
        self.bindings, self.scope, self.owner = bindings, bindings.scopes[node], owner
        self.clients = clients.ClientCalls(bindings, self.scope)
        self.path_assignments = {stmt.targets[0].id: stmt.value for stmt in self.scope.direct
                                 if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1
                                 and isinstance(stmt.targets[0], ast.Name) and isinstance(stmt.value, ast.Call)}
        self.rows = []
        self.awaits = Counter()
        self.yields = 0

    def resolve(self, node, shadowed):
        target, reason = self.bindings.resolve(node, self.scope, shadowed=shadowed)
        return {"syntax": dotted(node), "target": target, "status": "import-matched" if target else "unresolved", "reason": reason}

    def path_method(self, node, shadowed):
        if not isinstance(node, ast.Attribute) or node.attr not in FILESYSTEM["pathlib.Path"]:
            return None
        value = node.value
        if isinstance(value, ast.Name):
            name = value.id
            if (name in shadowed or name in self.bindings.redirected or
                    len(self.scope.bindings.get(name, ())) != 1 or
                    any(dotted(write) == dotted(node) for write in self.scope.mutations)):
                return None
            value = self.path_assignments.get(name)
            if value is None or (value.end_lineno, value.end_col_offset) >= (node.lineno, node.col_offset):
                return None
        if not isinstance(value, ast.Call):
            return None
        target, _ = self.bindings.resolve(value.func, self.scope, shadowed=shadowed)
        if target == "pathlib.Path":
            return f"pathlib.Path.{node.attr}"
        return None

    def callee(self, node, shadowed):
        binding = self.resolve(node, shadowed)
        if (binding["reason"] == "non-import-or-ambiguous-binding"
                and self.bindings.relative_dispatch(node, self.scope)):
            return {**binding, "target": "anyio.to_thread.run_sync",
                    "status": "import-matched", "reason": "relative-worker-dispatch"}
        if (binding["reason"] == "no-lexical-import" and binding["syntax"] in BUILTINS
                and "builtins" not in self.bindings.mutated_modules):
            return {**binding, "target": "builtins." + binding["syntax"],
                    "status": "builtin", "reason": "unshadowed-builtin"}
        if not binding["target"]:
            client = self.clients.method(node, shadowed)
            if client:
                return {**binding, "target": client, "status": "client-method", "reason": "synchronous-client-constructor"}
            method = self.path_method(node, shadowed)
            if method:
                return {**binding, "target": method, "status": "path-method", "reason": "path-constructor"}
        return binding

    def callback(self, call, shadowed):
        value = call.args[0] if call.args and not isinstance(call.args[0], ast.Starred) else None
        if value is None:
            return {"kind": "unresolved-argument-layout", "binding": None}
        binding = self.resolve(value, shadowed)
        if not binding["target"] and (method := self.clients.method(value, shadowed)):
            binding.update(target=method, status="client-method", reason="synchronous-client-constructor")
        return {"kind": type(value).__name__, "binding": binding,
                "evaluation": "eager-call-expression" if isinstance(value, ast.Call) else "callback-expression-only"}

    def record(self, node, context, shadowed, parent):
        binding = self.callee(node.func, shadowed)
        target = binding["target"]
        category = "other-import-call" if target else "unresolved-call"
        callback = None
        if target == "psycopg2.connect" and not clients.default_psycopg2(node):
            binding = {**binding, "status": "conditional-driver", "reason": "connection-mode-unverified"}
        elif target in BLOCKING:
            category = "blocking-call-candidate"
        elif binding["status"] == "builtin":
            category = "other-builtin-call"
        elif target in OFFLOAD or target == WRAPPER:
            category = "offload-call" if target in OFFLOAD else "offload-wrapper-construction"
            callback = self.callback(node, shadowed)
        elif isinstance(node.func, ast.Call):
            wrapped = self.resolve(node.func.func, shadowed)
            if wrapped["target"] == WRAPPER and node.func.args and not isinstance(node.func.args[0], ast.Starred):
                category = "offload-wrapped-invocation"
                binding = {**wrapped, "reason": "immediate-import-matched-wrapper-syntax"}
                callback = self.callback(node.func, shadowed)
        location = extent(node)
        self.rows.append({"id": fingerprint([self.owner["id"], location]), **location,
                          "executionContext": context, "category": category, "binding": binding,
                          "directlyAwaited": isinstance(parent, ast.Await), "callback": callback,
                          "disposition": "review-only"})
        if len(self.rows) > MAX_CALLS:
            raise ValueError("Async call population exceeds the call budget.")

    def comprehension(self, node, context, shadowed):
        # Only the first iterable is evaluated when a generator is constructed.
        first, *rest = node.generators
        self.visit(first.iter, context, shadowed, node)
        inner_context = "deferred-generator-body" if isinstance(node, ast.GeneratorExp) else context
        names = {child.id for generator in node.generators for child in ast.walk(generator.target) if isinstance(child, ast.Name)}
        inner_shadowed = shadowed | names
        for condition in first.ifs:
            self.visit(condition, inner_context, inner_shadowed, node)
        for generator in rest:
            self.visit(generator.iter, inner_context, inner_shadowed, node)
            for condition in generator.ifs:
                self.visit(condition, inner_context, inner_shadowed, node)
        for field in ("elt", "key", "value"):
            if hasattr(node, field):
                self.visit(getattr(node, field), inner_context, inner_shadowed, node)

    def visit(self, node, context="async-body", shadowed=frozenset(), parent=None):
        if isinstance(node, DEFINITIONS):
            return
        if isinstance(node, COMPREHENSIONS):
            self.comprehension(node, context, shadowed)
            return
        if isinstance(node, ast.Call):
            self.record(node, context, shadowed, parent)
        elif isinstance(node, ast.Await):
            self.awaits[context] += 1
        elif isinstance(node, (ast.Yield, ast.YieldFrom)):
            self.yields += 1
        # Type aliases and annotations are declaration syntax, not body calls.
        if isinstance(node, ast.TypeAlias):
            return
        if isinstance(node, ast.AnnAssign):
            self.visit(node.target, context, shadowed, node)
            if node.value:
                self.visit(node.value, context, shadowed, node)
            return
        for child in ast.iter_child_nodes(node):
            self.visit(child, context, shadowed, node)

    def measure(self, node):
        for statement in node.body:
            self.visit(statement)
        self.rows.sort(key=lambda row: (row["line"], row["column"], row["endLine"], row["endColumn"]))
        return {"kind": "async-generator" if self.yields else "coroutine",
                "awaitExpressions": dict(sorted(self.awaits.items())), "calls": self.rows}


def population_summary(rows):
    eligible = [row for row in rows if row["status"] == "observed"]
    calls = [call for row in eligible for call in row["measurement"]["calls"]]
    direct = [call for call in calls if call["executionContext"] == "async-body"]
    return {"selectedFunctions": len(rows), "asyncFunctions": len(eligible), "excludedSynchronousFunctions": len(rows) - len(eligible),
            "availability": "available" if eligible else "unavailable",
            "asyncBodyCallExpressions": len(direct) if eligible else None,
            "asyncBodyCallCategories": dict(sorted(Counter(call["category"] for call in direct).items())) if eligible else None,
            "deferredGeneratorCallExpressions": len(calls) - len(direct) if eligible else None,
            "functionsWithBlockingCandidates": sum(any(call["category"] == "blocking-call-candidate" and
                call["executionContext"] == "async-body" for call in row["measurement"]["calls"]) for row in eligible) if eligible else None}


def collect(root, facts):
    if len(facts["functions"]) > MAX_OWNERS:
        raise ValueError("Selected function population exceeds the async owner budget.")
    by_file = defaultdict(dict)
    for function in facts["functions"]:
        by_file[function["file"]][function["id"]] = function
    package = dispatcher_package(root, facts)
    rows, call_count = [], 0
    for record in facts["selection"]["files"]:
        if record["disposition"] != "analyzed":
            continue
        tree = ast.parse(read_verified(root, record), filename=record["file"])
        bindings = Bindings(tree, record["file"], package)
        for node in bindings.scopes:
            if not isinstance(node, source_facts.OWNERS):
                continue
            key = digest(f"{record['file']}|{node.lineno}|{node.col_offset}|{type(node).__name__}")
            owner = by_file[record["file"]].get(key)
            if owner is None:
                continue
            row = {name: owner[name] for name in ("id", "file", "member", "line", "population")}
            row.update(sourceSha256=record["contentSha256"], endLine=node.end_lineno, functionKind=type(node).__name__,
                       disposition="review-only", status="excluded", reason="synchronous-owner", measurement=None)
            if isinstance(node, ast.AsyncFunctionDef):
                row.update(status="observed", reason=None, measurement=Calls(bindings, node, owner).measure(node))
                call_count += len(row["measurement"]["calls"])
                if call_count > MAX_CALLS:
                    raise ValueError("Async call population exceeds the call budget.")
            rows.append(row)
    if {row["id"] for row in rows} != {row["id"] for row in facts["functions"]} or len(rows) != len(facts["functions"]):
        raise ValueError("Selected function population changed during async review.")
    rows.sort(key=lambda row: (row["file"], row["line"], row["id"]))
    return rows, {**population_summary(rows), "populations": {
        population: population_summary([row for row in rows if row["population"] == population])
        for population in sorted({row["population"] for row in rows})}}


def verify_facts(target, facts):
    options = facts["selection"]["options"]
    current = source_facts.analyze(target, include=options["include"], exclude=options["exclude"],
        test_paths=options["testPaths"], production_paths=options["productionPaths"], include_tests=options["includeTests"],
        include_generated=options["includeGenerated"], include_support=options["includeSupport"])
    if current != facts:
        raise ValueError("Source facts or selection changed; collect a fresh source snapshot.")


def review(target, facts, *, run_id=None, audit_id=None):
    target = Path(target).absolute()
    root = target if target.is_dir() else target.parent
    configuration = {"policy": POLICY, "selectionFingerprint": facts["selection"]["configurationFingerprint"],
                     "parserVersion": facts["producer"]["parserVersion"], "maxOwners": MAX_OWNERS, "maxCalls": MAX_CALLS,
                     "blockingCatalogue": sorted(BLOCKING), "offloadCatalogue": sorted(OFFLOAD), "wrapperCatalogue": [WRAPPER]}
    report = {"schemaVersion": 1, "artifactKind": "experimental-python-async-usage-review",
              "producer": {"name": "codemetrics-ai/python-async-usage", "version": "0.1.0-experimental"},
              "generatedAtUtc": datetime.now(timezone.utc).isoformat(),
              "runId": str(uuid.UUID(run_id)) if run_id else str(uuid.uuid4()),
              "auditId": str(uuid.UUID(audit_id)) if audit_id else str(uuid.uuid4()),
              "policy": POLICY, "configuration": configuration, "configurationFingerprint": fingerprint(configuration),
              "subject": {"root": str(root), "entryPoint": str(target)},
              "sourceFactsProducer": facts["producer"], "sourceFactsPolicy": facts["measurementPolicy"],
              "selection": facts["selection"], "status": facts["status"], "diagnostics": list(facts["diagnostics"]),
              "scope": "Selected async bodies, exclusive of nested definitions and declaration expressions. Lexical imports, unshadowed built-ins and bounded Path constructors only; no runtime identity, reachability, duration, offload-success, safety, defect, or score claim. Synchronous owners excluded; deferred generator calls separate. Unmatched calls unresolved.",
              "functions": [], "summary": None}
    if facts["status"] != "complete":
        return report
    try:
        verify_facts(target, facts)
        report["functions"], report["summary"] = collect(root, facts)
    except (OSError, SyntaxError, UnicodeError, ValueError, RecursionError, KeyError, TypeError) as error:
        report["status"] = "incomplete"
        report["diagnostics"].append({"code": "async-usage-analysis", "message": str(error)})
    return report


def analyze(target, *, run_id=None, audit_id=None, **selection):
    return review(target, source_facts.analyze(target, **selection), run_id=run_id, audit_id=audit_id)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target")
    parser.add_argument("--output", type=Path, help="New .json file with an existing parent")
    parser.add_argument("--run-id")
    parser.add_argument("--audit-id")
    for name in ("include", "exclude", "test-path", "production-path"):
        parser.add_argument(f"--{name}", action="append", default=[])
    for name in ("include-tests", "include-generated", "include-support"):
        parser.add_argument(f"--{name}", action="store_true")
    args = parser.parse_args()
    try:
        report = analyze(args.target, run_id=args.run_id, audit_id=args.audit_id, include=args.include, exclude=args.exclude,
            test_paths=args.test_path, production_paths=args.production_path, include_tests=args.include_tests,
            include_generated=args.include_generated, include_support=args.include_support)
        payload = json.dumps(report, indent=2, ensure_ascii=True) + "\n"
        if args.output:
            if args.output.suffix != ".json":
                raise ValueError("Output must be a new .json file.")
            with args.output.open("x", encoding="utf-8") as stream:
                stream.write(payload)
        else:
            sys.stdout.write(payload)
        return 0 if report["status"] == "complete" else 2
    except (OSError, ValueError) as error:
        print(f"Cannot produce async review: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
