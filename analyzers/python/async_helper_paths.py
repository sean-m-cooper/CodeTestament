"""Trace bounded local synchronous helpers with explicit callback execution context."""

import ast
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from async_fields import InstanceFields
from async_inheritance import Inheritance
from async_adapters import Adapters, AdapterCalls
from async_provenance import ContextCalls, before
import async_usage as usage
from review_cli import run

POLICY = "python/async-local-helper-paths-review-v1"
MAX_DEPTH = 3
MAX_STEPS = 100000


def partial_callback(value):
    if value and value["status"] in {"inline-partial-syntax", "stored-partial-syntax"}:
        callback = value["partial"]["callback"]
        return callback["reference"] if callback else None
    return None


# These targets describe syntax only. Built-ins can invoke user-defined code.
EXTRA_BUILTINS = set("anext aiter memoryview map vars slice divmod ConnectionResetError ConnectionError ExceptionGroup BaseExceptionGroup".split())
VALUE_METHODS = {
    "str": {"join", "encode", "format", "upper", "lower", "startswith", "endswith", "split", "strip", "replace"},
    "bytes": {"join", "decode", "startswith", "endswith", "split", "strip", "replace"},
    "bytearray": {"append", "extend", "clear", "decode", "join"},
    "list": {"append", "extend", "clear", "insert", "pop", "remove", "sort", "reverse", "copy"},
    "dict": {"get", "items", "keys", "values", "update", "pop", "clear", "setdefault", "copy"},
    "set": {"add", "update", "intersection", "issubset", "discard", "remove", "clear", "pop", "copy"},
}
LITERAL_TYPES = {ast.JoinedStr: "str", ast.List: "list", ast.ListComp: "list", ast.Dict: "dict",
                 ast.DictComp: "dict", ast.Set: "set", ast.SetComp: "set"}


class ResolutionCalls(ContextCalls):
    """Retain the lexical shadow set while locating additional helper targets."""
    def __init__(self, bindings, node, owner, provenance):
        super().__init__(bindings, node, owner, provenance)
        self.resolved = {}
        self.values = dict(provenance.assignments[self.scope])
        self.values.update({s.target.id: s for s in self.scope.direct if isinstance(s, ast.AnnAssign)
                            and isinstance(s.target, ast.Name) and s.value is not None})

    def value_type(self, value, shadowed):
        if isinstance(value, ast.Constant) and isinstance(value.value, (str, bytes)):
            return type(value.value).__name__
        if (isinstance(value, ast.Call) and isinstance(value.func, ast.Name) and value.func.id in VALUE_METHODS
                and "builtins" not in self.bindings.mutated_modules
                and self.bindings.resolve(value.func, self.scope, shadowed=shadowed)[1] == "no-lexical-import"):
            return value.func.id
        return LITERAL_TYPES.get(type(value))

    def builtin(self, func, reason, shadowed):
        # A literal's type does not depend on lexical bindings or reflective writes.
        if (isinstance(func, ast.Name) and reason == "no-lexical-import" and func.id in EXTRA_BUILTINS
                and "builtins" not in self.bindings.mutated_modules):
            return "builtin-name", "builtins." + func.id
        if not isinstance(func, ast.Attribute):
            return None
        value = func.value
        if isinstance(value, ast.Name):
            assignment = self.values.get(value.id)
            if (reason != "non-import-or-ambiguous-binding" or not assignment
                    or len(self.scope.bindings[value.id]) != 1 or not before(assignment, func)
                    or usage.dotted(func) in self.provenance.writes):
                return None
            kind = self.value_type(assignment.value, frozenset())
            origin = "local-value-method"
        else:
            kind = self.value_type(value, shadowed)
            origin = "literal-method"
        if kind and func.attr in VALUE_METHODS[kind]:
            return origin, f"builtins.{kind}.{func.attr}"
        return None

    def record(self, node, context, shadowed, parent):
        super().record(node, context, shadowed, parent)
        call = self.rows[-1]
        if call["category"] != "unresolved-call":
            return
        reason = call["binding"]["reason"]
        builtin = self.builtin(node.func, reason, shadowed)
        if builtin:
            self.resolved[call["id"]] = {"status": "identified-call", "reason": builtin[0], "target": builtin[1]}
        elif reason == "non-import-or-ambiguous-binding":
            link = self.provenance.async_declaration(node.func, self.scope)
            if link:
                self.resolved[call["id"]] = link


class FilePaths:
    def __init__(self, tree, owners, file, budget, inheritance=None, package=None):
        self.inheritance = inheritance
        self.bindings = usage.Bindings(tree, file, package)
        self.owners, self.file, self.budget = owners, file, budget
        self.provenance = Adapters(self.bindings, owners, file)
        self.fields = InstanceFields(self.provenance, VALUE_METHODS)
        self.nodes, self.cache, self.resolved = {}, {}, {}
        for node in self.bindings.scopes:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                key = usage.digest(f"{file}|{node.lineno}|{node.col_offset}|{type(node).__name__}")
                if key in owners:
                    self.nodes[key] = node

    def spend(self, amount=1):
        self.budget[0] += amount
        if self.budget[0] > MAX_STEPS:
            raise ValueError("Local helper measurement/traversal budget exceeded.")

    def measure(self, key):
        if key not in self.cache:
            node, owner = self.nodes[key], self.owners[key]
            contextual = ResolutionCalls(self.bindings, node, owner, self.provenance)
            measurement, contexts = contextual.measure(node)
            adapter = AdapterCalls(self.bindings, node, owner, self.provenance)
            if adapter.measure(node) != measurement:
                raise ValueError("Local helper call measurements disagree.")
            self.resolved.update(contextual.resolved)
            self.spend(len(measurement["calls"]))
            self.cache[key] = measurement, {row["callId"]: row for row in contexts}, adapter.observations
        return self.cache[key]

    def follow(self, reference, path, execution, visited, traces):
        # Callback references alone cannot establish Psycopg 2 connection mode.
        if (reference and reference["status"] in {"import-spelling", "client-method"}
                and reference.get("target") in usage.BLOCKING and reference["target"] != "psycopg2.connect"):
            traces.append({"path": path, "executionContext": execution, "status": "blocking-candidate",
                           "reason": "catalogue-callback-import-spelling", "target": reference["target"]})
            return
        if not reference or reference["status"] not in {"local-definition", "decorated-wrapper-syntax"}:
            traces.append({"path": path, "executionContext": execution, "status": "unresolved",
                           "reason": (reference or {}).get("reason", "unsupported-callback"), "target": None})
            return
        key = reference["definition"]["ownerId"]
        link_reason = {"unique-same-class-method": "same-class-method",
                       "local-constructor-method": "constructed-method"}.get(reference.get("reason"), "bounded-lexical-definition")
        proof = {}
        if reference.get("reason") in {"qualified-async-method", "later-async-function"}:
            link_reason = reference["reason"]
        if "field" in reference:
            link_reason = "instance-field-method"
            proof["field"] = reference["field"]
        if "relativeImport" in reference:
            link_reason = "relative-function"
            proof["relativeImport"] = reference["relativeImport"]
        if "inheritance" in reference:
            link_reason = "inherited-method"
            proof["inheritance"] = reference["inheritance"]
        if isinstance(self.nodes.get(key), ast.AsyncFunctionDef):
            # The callee already has its own async row. Do not traverse it here.
            traces.append({"path": path, "executionContext": execution, "status": "async-owner-link",
                           "reason": link_reason, "target": None, "targetOwnerId": key, **proof})
            return
        reason = None
        if key in visited:
            reason = "recursive-or-repeated-owner"
        elif len(visited) - 1 >= MAX_DEPTH:
            reason = "helper-depth-limit"
        elif not isinstance(self.nodes.get(key), ast.FunctionDef):
            reason = "async-or-unselected-callee"
        elif self.measure(key)[0]["kind"] == "async-generator":
            # Calls.measure also notices yields in synchronous functions. Calling
            # such a function constructs a generator; it does not run its body.
            reason = "generator-body-deferred"
        if reason:
            traces.append({"path": path, "executionContext": execution, "status": "unresolved", "reason": reason, "target": None})
            return
        traces.append({"path": path, "executionContext": execution, "status": "local-helper-link",
                       "reason": link_reason, "target": None, "targetOwnerId": key, **proof})
        self.walk(key, path, execution, visited | {key}, traces)

    def unknown_reason(self, key, binding, local):
        reason = (local or {}).get("reason", binding["reason"])
        if reason not in {"not-a-direct-function-definition", "non-import-or-ambiguous-binding"}:
            return reason
        name, *attributes = binding["syntax"].split(".")
        scope = self.bindings.scopes[self.nodes[key]]
        args = scope.node.args
        if len(scope.bindings.get(name, ())) != 1:
            return reason
        if not any(arg.arg == name for arg in [*args.posonlyargs, *args.args, *args.kwonlyargs]):
            return "local-receiver" if attributes else reason
        if not attributes:
            return "parameter-callable"
        return "unresolved-member" if name in {"self", "cls"} else "parameter-receiver"

    def walk(self, key, prefix, execution, visited, traces):
        measurement, contexts, adapters = self.measure(key)
        for call in measurement["calls"]:
            self.spend()
            lexical, adapter = contexts[call["id"]], adapters[call["id"]]
            mode = "deferred-generator-body" if call["executionContext"] == "deferred-generator-body" else execution
            owner = self.owners[key]
            path = prefix + [{"ownerId": key, "callId": call["id"], "file": self.file,
                              "member": owner["member"], **{name: call[name] for name in ("line", "column", "endLine", "endColumn")}}]
            if call["category"] == "blocking-call-candidate":
                traces.append({"path": path, "executionContext": mode, "status": "blocking-candidate",
                               "reason": "catalogue-import-spelling", "target": call["binding"]["target"]})
                continue
            decorated = adapter["decoratedCallee"]
            if decorated["status"] == "decorated-wrapper-syntax":
                self.follow(decorated, path, self.callback_mode(mode), visited, traces)
                continue
            local = lexical["localCallee"]
            partial = partial_callback(adapter["partialCallee"])
            if (local and local.get("reason") == "unique-same-class-method" and path[0]["file"] != self.file):
                # Base code may dispatch back to a subclass override.
                traces.append({"path": path, "executionContext": mode, "status": "unresolved",
                               "reason": "inherited-virtual-dispatch", "target": None})
            elif local and local["status"] == "local-definition":
                self.follow(local, path, mode, visited, traces)
            elif partial:
                self.follow(partial, path, mode, visited, traces)
            elif call["category"] == "unresolved-call" and not (lexical["storedWrapper"] and
                    lexical["storedWrapper"]["status"] == "stored-wrapper-syntax"):
                reason = self.unknown_reason(key, call["binding"], local)
                identified = self.resolved.get(call["id"])
                if reason == "unresolved-member" and path[0]["file"] == self.file:
                    identified = self.fields.resolve(owner, self.nodes[key], call["binding"]["syntax"])
                if identified:
                    if identified["status"] == "identified-call":
                        traces.append({"path": path, "executionContext": mode, **identified})
                    else:
                        self.follow(identified, path, mode, visited, traces)
                    continue
                resolved = None
                if self.inheritance and path[0]["file"] == self.file:
                    if reason == "unresolved-member":
                        resolved = self.inheritance.resolve(self, key, call["binding"]["syntax"])
                    elif call["binding"]["reason"] == "non-import-or-ambiguous-binding":
                        resolved = self.inheritance.relative_function(self, key, call)
                if resolved:
                    target, link = resolved
                    target.follow(link, path, mode, visited, traces)
                else:
                    traces.append({"path": path, "executionContext": mode, "status": "unresolved",
                                   "reason": reason, "target": None})
            if lexical["callback"]:
                callback = partial_callback(adapter["callbackPartial"]) or lexical["callback"]["reference"]
                # Constructor callbacks are only references, never evidence of an invocation.
                callback_mode = "wrapper-callback-reference" if call["category"] == "offload-wrapper-construction" else self.callback_mode(mode)
                self.follow(callback, path, callback_mode, visited, traces)

    @staticmethod
    def callback_mode(mode):
        return "thread-helper-callback" if mode == "async-body" else mode


def uncertainty(reason):
    if reason in {"parameter-receiver", "parameter-callable"}:
        return "parameter-dispatch"
    if reason in {"dynamic-callee-expression", "inherited-virtual-dispatch", "non-name-reference"}:
        return "dynamic-expression"
    if reason in {"helper-depth-limit", "recursive-or-repeated-owner", "generator-body-deferred",
                  "definition-outside-selected-owners", "decorated-definition", "definition-not-before-reference"}:
        return "analysis-boundary"
    if reason in {"local-receiver", "unresolved-member", "not-a-direct-function-definition", "no-local-definition"}:
        return "unresolved-local"
    if reason == "import-spelling-only":
        return "imported-reference"
    return "ambiguous-binding"


def selected_roots(records):
    roots = set()
    for file in records:
        parts = file.split("/")
        roots.add(parts[0].removesuffix(".py"))
        if parts[0] == "src" and len(parts) > 1:
            roots.add(parts[1].removesuffix(".py"))
    return roots


def resolution_summary(items, originals, traces, unknown):
    eager = [t for t in unknown if t["executionContext"] == "async-body"]
    affected = {t["path"][0]["ownerId"] for t in eager}
    direct = [call for row in items for call in originals[row["id"]]["measurement"]["calls"]
              if call["executionContext"] == "async-body" and call["category"] == "offload-call"]
    return {
        "bodiesWithoutUnresolvedEagerPaths": len(items) - len(affected),
        "unresolvedEagerPaths": len(eager),
        "distinctUnresolvedEagerSourceCalls": len({t["path"][-1]["callId"] for t in eager}),
        "unresolvedPathsByContext": dict(sorted(Counter(t["executionContext"] for t in unknown).items())),
        "directEagerThreadDispatchCalls": len(direct),
        "relativeWorkerDispatchCalls": sum(c["binding"]["reason"] == "relative-worker-dispatch" for c in direct),
        "identifiedEagerPathsByReason": dict(sorted(Counter(t["reason"] for t in traces
            if t["executionContext"] == "async-body" and t["status"] in
            {"identified-call", "async-owner-link", "local-helper-link"}).items())),
    }


def summarize(rows, originals, records):
    roots = selected_roots(records)
    def counts(items):
        traces = [trace for row in items for trace in row["traces"]]
        blocking = [trace for trace in traces if trace["status"] == "blocking-candidate"]
        unknown = [t for t in traces if t["status"] == "unresolved"]
        imports = Counter("selected-root" if c["binding"]["target"].split(".")[0] in roots else "outside-selected-roots"
                          for row in items for c in originals[row["id"]]["measurement"]["calls"]
                          if c["category"] == "other-import-call" and c["executionContext"] == "async-body")
        return {"asyncFunctions": len(items),
            "resolution": resolution_summary(items, originals, traces, unknown),
            "otherEagerImportsByScope": dict(sorted(imports.items())),
            "relativeFunctionLinks": sum(t["reason"] == "relative-function" for t in traces),
            "inheritedMethodLinks": sum(t["reason"] == "inherited-method" for t in traces),
            "unresolvedPathsByKind": dict(sorted(Counter(t["kind"] for t in unknown).items())),
            "unresolvedEagerPathsByKind": dict(sorted(Counter(t["kind"] for t in unknown
                if t["executionContext"] == "async-body").items())), "availability": "available" if items else "unavailable",
            "functionsWithDirectOrHelperCandidates": sum(any(trace["status"] == "blocking-candidate" and
                trace["executionContext"] == "async-body" for trace in row["traces"]) for row in items) if items else None,
            "candidatePathsByContext": dict(sorted(Counter(trace["executionContext"] for trace in blocking).items())),
            "unresolvedPathsByReason": dict(sorted(Counter(trace["reason"] for trace in traces if trace["status"] == "unresolved").items())),
            "asyncOwnerLinks": sum(trace["status"] == "async-owner-link" for trace in traces),
            "candidatePaths": len(blocking),
            "localHelperLinks": sum(trace["status"] == "local-helper-link" for trace in traces),
            "distinctBlockingSourceCalls": len({trace["path"][-1]["callId"] for trace in blocking})}
    return {**counts(rows), "populations": {population: counts([row for row in rows if row["population"] == population])
        for population in sorted({row["population"] for row in rows})}}


def review(target, facts, base):
    configuration = {"policy": POLICY, "asyncConfigurationFingerprint": base["configurationFingerprint"],
                     "maxHelperDepth": MAX_DEPTH, "maxSteps": MAX_STEPS}
    report = {"schemaVersion": 1, "artifactKind": "experimental-python-async-helper-paths",
        "producer": {"name": "codemetrics-ai/python-async-helper-paths", "version": "0.1.0-experimental"},
        "generatedAtUtc": datetime.now(timezone.utc).isoformat(), "runId": base["runId"], "auditId": base["auditId"],
        "policy": POLICY, "configuration": configuration, "configurationFingerprint": usage.fingerprint(configuration),
        "asyncRowsSha256": usage.fingerprint(base["functions"]), "subject": base["subject"], "selection": facts["selection"],
        "sourceFactsProducer": facts["producer"], "sourceFactsPolicy": facts["measurementPolicy"],
        "status": "incomplete", "diagnostics": [], "functions": [], "summary": None,
        "scope": "Bounded local helpers and one explicit base class or relative function import. Links identify declarations only."}
    try:
        fresh = usage.review(target, facts, run_id=base["runId"], audit_id=base["auditId"])
        stable = lambda value: {key: item for key, item in value.items() if key != "generatedAtUtc"}
        if fresh["status"] != "complete" or stable(fresh) != stable(base):
            raise ValueError("Async input is incomplete, stale, or inconsistent.")
        target = Path(target).absolute()
        root = target if target.is_dir() else target.parent
        owners = {row["id"]: row for row in facts["functions"]}
        originals = {row["id"]: row for row in base["functions"] if row["status"] == "observed"}
        rows, budget = [], [0]
        records = {row["file"]: row for row in facts["selection"]["files"] if row["disposition"] == "analyzed"}

        package = usage.dispatcher_package(root, facts)

        def load(file):
            tree = ast.parse(usage.read_verified(root, records[file]))
            return FilePaths(tree, owners, file, budget, inheritance, package)

        inheritance = Inheritance(records, load)
        for file in records:
            paths = load(file)
            for key, node in paths.nodes.items():
                if not isinstance(node, ast.AsyncFunctionDef):
                    continue
                if paths.measure(key)[0] != originals[key]["measurement"]:
                    raise ValueError("Original async calls changed during helper analysis.")
                traces = []
                paths.walk(key, [], "async-body", {key}, traces)
                for trace in traces:
                    if trace["status"] == "unresolved":
                        trace["kind"] = uncertainty(trace["reason"])
                row = {name: originals[key][name] for name in ("id", "file", "member", "line", "population", "sourceSha256")}
                rows.append({**row, "traces": traces, "disposition": "review-only"})
        if {row["id"] for row in rows} != set(originals):
            raise ValueError("Async owners changed during helper analysis.")
        rows.sort(key=lambda row: (row["file"], row["line"], row["id"]))
        report.update(status="complete", functions=rows, summary=summarize(rows, originals, records))
    except (OSError, SyntaxError, UnicodeError, ValueError, RecursionError, KeyError, TypeError) as error:
        report["diagnostics"].append({"code": "async-helper-analysis", "message": str(error)})
    return report


def analyze(target, *, run_id=None, audit_id=None, **selection):
    facts = usage.source_facts.analyze(target, **selection)
    base = usage.review(target, facts, run_id=run_id, audit_id=audit_id)
    return review(target, facts, base)


if __name__ == "__main__":
    raise SystemExit(run(analyze, __doc__))
