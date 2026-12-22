"""Bounded constructor evidence for a direct self.field.method() call."""

import ast
from collections import Counter

from async_provenance import before
from async_usage import digest, dotted, extent


COLLECTIONS = {
    "collections.deque": set("append appendleft clear copy count extend extendleft index insert pop popleft remove reverse rotate".split()),
    "collections.defaultdict": set("clear copy get items keys pop popitem setdefault update values".split()),
    "collections.OrderedDict": set("clear copy get items keys move_to_end pop popitem setdefault update values".split()),
}
LITERALS = {ast.Dict: "dict", ast.List: "list", ast.Set: "set"}
HOOKS = {"__new__", "__getattr__", "__getattribute__", "__setattr__", "__delattr__"}


def instance_method(node, bindings):
    args = [*node.args.posonlyargs, *node.args.args]
    return (args and args[0].arg == "self" and not node.decorator_list
            and len(bindings.scopes[node].bindings["self"]) == 1)


def assignment_target(stmt):
    if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
        return stmt.targets[0]
    if isinstance(stmt, ast.AnnAssign) and stmt.value is not None:
        return stmt.target
    return None


class InstanceFields:
    def __init__(self, provenance, methods):
        self.p = provenance
        self.methods = methods
        self.index = {}
        # A write through another spelling can be an alias of this instance.
        self.other_writes = {attr.attr for scope in provenance.bindings.scopes.values()
                             for attr in scope.mutations if dotted(attr.value) != "self"}

    def plain_class(self, cls):
        if not cls or cls.node.bases or cls.node.decorator_list or cls.node.keywords:
            return False
        return (HOOKS.isdisjoint(cls.bindings)
                and not any(f"{cls.node.name}.{name}" in self.p.writes for name in HOOKS | {"__init__"}))

    def initializer(self, cls):
        p = self.p
        init = p.definitions[cls].get("__init__")
        if (not isinstance(init, ast.FunctionDef) or not instance_method(init, p.bindings)
                or len(cls.bindings["__init__"]) != 1):
            return {}
        key = digest(f"{p.file}|{init.lineno}|{init.col_offset}|FunctionDef")
        if key not in p.owners:
            return {}
        writes = Counter()
        for node in ast.walk(cls.node):
            if isinstance(node, ast.Attribute):
                if node.attr == "__dict__":
                    return {}
                if not isinstance(node.ctx, ast.Load):
                    writes[dotted(node)] += 1
        fields = {}
        for stmt in init.body:
            # A prior return can leave some instances without this assignment.
            if any(isinstance(n, (ast.Return, ast.Yield, ast.YieldFrom)) for n in ast.walk(stmt)):
                break
            target = assignment_target(stmt)
            if not isinstance(target, ast.Attribute) or dotted(target.value) != "self":
                continue
            if (writes[dotted(target)] == 1 and target.attr not in cls.bindings
                    and target.attr not in self.other_writes):
                fields[target.attr] = (key, init, stmt)
        return fields

    def construction(self, init, value):
        if type(value) in LITERALS:
            return "builtins." + LITERALS[type(value)]
        if not isinstance(value, ast.Call):
            return None
        p = self.p
        scope = p.bindings.scopes[init]
        target, reason = p.bindings.resolve(value.func, scope)
        if target in COLLECTIONS:
            return target
        name = dotted(value.func)
        if not isinstance(value.func, ast.Name):
            return None
        if (reason == "no-lexical-import" and name in self.methods
                and "builtins" not in p.bindings.mutated_modules):
            return "builtins." + name
        cls = p.constructors.get(name)
        if (reason == "non-import-or-ambiguous-binding" and name not in scope.bindings
                and self.plain_class(cls) and len(p.module.bindings[name]) == 1 and before(cls.node, value)):
            return name
        return None

    def resolve(self, owner, node, spelling):
        parts = spelling.split(".")
        if len(parts) != 3 or parts[0] != "self":
            return None
        _, field, method = parts
        p = self.p
        cls = p.classes.get(node)
        if (not self.plain_class(cls) or p.constructors.get(cls.node.name) is not cls
                or len(p.module.bindings[cls.node.name]) != 1 or node.name == "__init__"
                or len(cls.bindings[node.name]) != 1 or not instance_method(node, p.bindings)
                or spelling in p.writes or method in self.other_writes
                or p.veto("self", set())):
            return None
        if cls not in self.index:
            self.index[cls] = self.initializer(cls)
        source = self.index[cls].get(field)
        if not source:
            return None
        key, init, stmt = source
        if p.owners[key]["population"] != owner["population"]:
            return None
        kind = self.construction(init, stmt.value)
        if not kind:
            return None
        proof = {"initializerOwnerId": key, "assignment": extent(stmt), "receiver": spelling, "constructedType": kind}
        if "." in kind:
            methods = COLLECTIONS.get(kind, self.methods.get(kind.removeprefix("builtins."), ()))
            if method in methods:
                return {"status": "identified-call", "reason": "instance-field-collection",
                        "target": f"{kind}.{method}", "field": proof}
            return None
        call = ast.Attribute(value=ast.Attribute(value=ast.Name(id="self"), attr=field), attr=method)
        link = p.method_reference(p.constructors[kind], call, "instance", "instance-field-method")
        if (link and p.owners[link["definition"]["ownerId"]]["population"] == owner["population"]
                and not method.startswith("__")):
            return {**link, "field": proof}
        return None
