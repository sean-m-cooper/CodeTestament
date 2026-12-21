"""Single-hop base classes and relative imports within the verified source selection."""

import ast
from functools import lru_cache

from async_usage import digest


def module_paths(file, statement):
    if statement.level:
        parts = file.split("/")
        if len(parts) <= statement.level:
            return []
        roots = ["/".join(parts[:-statement.level]) + "/"]
    else:
        roots = ["", "src/"]
    return [root + statement.module.replace(".", "/") + suffix
            for root in roots for suffix in (".py", "/__init__.py")]


class Inheritance:
    def __init__(self, records, load):
        self.records = records
        self.load = lru_cache(maxsize=16)(load)

    def relative_function(self, source, key, call):
        """Resolve a direct function or one qualified by a sibling module."""
        spelling = call["binding"]["syntax"]
        name, _, attr = spelling.partition(".")
        if "." in attr or source.provenance.veto(name, set()) or spelling in source.provenance.writes:
            return None
        module = source.provenance.module
        scope = source.bindings.scopes[source.nodes[key]]
        while scope and name not in scope.bindings:
            scope = scope.parent
        if scope is not module or len(module.bindings[name]) != 1:
            return None
        for stmt in module.direct:
            if not (isinstance(stmt, ast.ImportFrom) and stmt.level and stmt.end_lineno < call["line"]):
                continue
            for alias in stmt.names:
                if (alias.asname or alias.name) == name:
                    return self.relative_target(source, key, stmt, alias.name, attr, spelling)

    def relative_target(self, source, key, stmt, imported, attr, spelling):
        parts = source.file.split("/")
        if stmt.level >= len(parts):
            return None
        root = "/".join(parts[:-stmt.level]) + "/"
        if attr:
            # A package attribute can hide a same-named module.
            if stmt.module:
                return None
            init = root + "__init__.py"
            if init not in self.records:
                return None
            package = self.load(init)
            namespace = package.provenance.module.bindings
            if package.bindings.dynamic or imported in namespace or "__getattr__" in namespace:
                return None
            module = imported
        else:
            module = stmt.module
        if module:
            stem = root + module.replace(".", "/")
            candidates = [p for p in (stem + ".py", stem + "/__init__.py") if p in self.records]
        else:
            candidates = [root + "__init__.py"] if root + "__init__.py" in self.records else []
        if len(candidates) != 1 or candidates[0] == source.file:
            return None
        target = self.load(candidates[0])
        scope = target.provenance.module
        member = attr or imported
        fn = target.provenance.definitions[scope].get(member)
        if (not fn or fn.decorator_list or len(scope.bindings[member]) != 1
                or target.provenance.veto(member, set())):
            return None
        owner = digest(f"{target.file}|{fn.lineno}|{fn.col_offset}|{type(fn).__name__}")
        if owner not in target.nodes or target.owners[owner]["population"] != source.owners[key]["population"]:
            return None
        proof = {"module": stmt.module, "level": stmt.level, "importLine": stmt.lineno,
                 "imported": imported, "spelling": spelling}
        return target, {"status": "local-definition", "definition": {"ownerId": owner}, "relativeImport": proof}

    def imported_base(self, source, cls):
        module = source.provenance.module
        node = cls.node
        if (node not in module.direct or len(module.bindings[node.name]) != 1
                or node.decorator_list or node.keywords or len(node.bases) != 1
                or not isinstance(node.bases[0], ast.Name) or "__getattribute__" in cls.bindings):
            return None
        name = node.bases[0].id
        if len(module.bindings.get(name, ())) != 1 or name in source.bindings.redirected:
            return None
        for statement in module.direct:
            if not (isinstance(statement, ast.ImportFrom) and statement.module and statement.end_lineno < node.lineno):
                continue
            for alias in statement.names:
                if (alias.asname or alias.name) != name:
                    continue
                candidates = [p for p in module_paths(source.file, statement) if p in self.records]
                if len(candidates) != 1 or candidates[0] == source.file:
                    return None
                target = self.load(candidates[0])
                base = target.provenance.constructors.get(alias.name)
                if (not base or base.node.bases or target.bindings.dynamic
                        or len(target.provenance.module.bindings[alias.name]) != 1
                        or alias.name in target.bindings.redirected):
                    return None
                return target, base, statement

    def resolve(self, source, key, spelling):
        receiver, sep, member = spelling.partition(".")
        if not sep or "." in member or receiver not in {"self", "cls"} or member.startswith("__"):
            return None
        method = source.nodes[key]
        cls = source.provenance.classes.get(method)
        args = [*method.args.posonlyargs, *method.args.args]
        kind = "instance" if receiver == "self" else "classmethod"
        if (not cls or member in cls.bindings or not args or args[0].arg != receiver
                or source.provenance.method_kind(method, cls) != kind
                or source.provenance.veto(receiver, set())):
            return None
        imported = self.imported_base(source, cls)
        if not imported:
            return None
        target, base, statement = imported
        for name in ("self", "cls", cls.node.name, cls.node.bases[0].id):
            if f"{name}.{member}" in source.provenance.writes:
                return None
        call = ast.Attribute(value=ast.Name(id=receiver), attr=member)
        link = target.provenance.method_reference(base, call, kind, "inherited-method")
        if not link or source.owners[key]["population"] != target.owners[link["definition"]["ownerId"]]["population"]:
            return None
        link["inheritance"] = {"module": statement.module, "level": statement.level,
                               "importLine": statement.lineno, "base": base.node.name, "receiver": spelling}
        return target, link
