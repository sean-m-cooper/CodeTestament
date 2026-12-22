"""Bounded source links for async calls; never follow or execute callback bodies."""

import ast

from async_bindings import dotted
import async_usage as usage


def shape(node):
    if isinstance(node, ast.Name):
        return "name"
    if isinstance(node, ast.Attribute):
        return "attribute-path" if dotted(node) else "attribute-on-expression"
    return {ast.Call: "call-result", ast.Subscript: "subscript", ast.Lambda: "lambda"}.get(type(node), "other-expression")


def unresolved(reason):
    return {"status": "unresolved", "reason": reason, "definition": None}


def before(definition, use):
    return (definition.end_lineno, definition.end_col_offset) < (use.lineno, use.col_offset)


class Provenance:
    def __init__(self, bindings, owners, file):
        self.bindings, self.owners, self.file = bindings, owners, file
        self.definitions, self.assignments = {}, {}
        self.module = next(scope for scope in bindings.scopes.values() if isinstance(scope.node, ast.Module))
        self.constructors = {node.name: bindings.scopes[node] for node in self.module.direct
                             if isinstance(node, ast.ClassDef)}
        self.classes = {method: scope for scope in bindings.scopes.values()
                        if isinstance(scope.node, ast.ClassDef)
                        for method in scope.direct if isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef))}
        self.writes = {dotted(attr) for scope in bindings.scopes.values() for attr in scope.mutations}
        for scope in bindings.scopes.values():
            self.definitions[scope] = {node.name: node for node in scope.direct
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
            self.assignments[scope] = {node.targets[0].id: node for node in scope.direct
                if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)}

    def veto(self, name, shadowed):
        if name in shadowed:
            return "comprehension-local-binding"
        if self.bindings.dynamic or name in self.bindings.redirected:
            return "reflective-or-cross-scope-binding"
        return None

    def reference(self, node, scope, shadowed):
        # An import match is still only spelling; a local link is only a declaration.
        target, reason = self.bindings.resolve(node, scope, shadowed=shadowed)
        if target:
            return {"status": "import-spelling", "reason": reason, "target": target, "definition": None}
        if not isinstance(node, ast.Name):
            return unresolved("non-name-reference")
        veto = self.veto(node.id, shadowed)
        if veto:
            return unresolved(veto)
        while scope:
            if node.id in scope.bindings:
                if len(scope.bindings[node.id]) != 1:
                    return unresolved("rebound-or-ambiguous-name")
                definition = self.definitions[scope].get(node.id)
                if definition is None:
                    return unresolved("not-a-direct-function-definition")
                if definition.decorator_list:
                    return unresolved("decorated-definition")
                if not before(definition, node):
                    return unresolved("definition-not-before-reference")
                key = usage.digest(f"{self.file}|{definition.lineno}|{definition.col_offset}|{type(definition).__name__}")
                owner = self.owners.get(key)
                if owner is None:
                    return unresolved("definition-outside-selected-owners")
                return {"status": "local-definition", "reason": "unique-direct-lexical-definition",
                        "definition": {"ownerId": key, "file": self.file, "member": owner["member"],
                                       "functionKind": type(definition).__name__, **usage.extent(definition)}}
            scope = scope.parent
        return unresolved("no-local-definition")

    def method_kind(self, method, cls):
        if not method.decorator_list:
            return "instance"
        if len(method.decorator_list) != 1 or "builtins" in self.bindings.mutated_modules:
            return None
        decorator = method.decorator_list[0]
        kind = dotted(decorator)
        if kind in {"classmethod", "staticmethod"} and self.bindings.resolve(decorator, cls)[1] == "no-lexical-import":
            return kind
        return None

    def method_reference(self, cls, call, kind, reason):
        if (cls.node.decorator_list or cls.node.keywords or len(cls.bindings.get(call.attr, ())) != 1
                or "__getattribute__" in cls.bindings or dotted(call) in self.writes
                or f"{cls.node.name}.{call.attr}" in self.writes or f"self.{call.attr}" in self.writes):
            return None
        method = self.definitions[cls].get(call.attr)
        if not method or self.method_kind(method, cls) not in {kind, "staticmethod"}:
            return None
        function_kind = type(method).__name__
        key = usage.digest(f"{self.file}|{method.lineno}|{method.col_offset}|{function_kind}")
        if key not in self.owners:
            return None
        return {"status": "local-definition", "reason": reason,
                "definition": {"ownerId": key, "file": self.file, "member": self.owners[key]["member"],
                               "functionKind": function_kind, **usage.extent(method)}}

    def async_declaration(self, func, scope):
        """Link a direct class-qualified method or later module async declaration."""
        name = dotted(func)
        if not name or name.count(".") > 1:
            return None
        root = name.split(".")[0]
        while scope is not self.module:
            if not scope or root in scope.bindings:
                return None
            scope = scope.parent
        if len(self.module.bindings.get(root, ())) != 1:
            return None
        if isinstance(func, ast.Attribute):
            cls = self.constructors.get(root)
            if cls:
                link = self.method_reference(cls, func, "classmethod", "qualified-async-method")
                if link and link["definition"]["functionKind"] == "AsyncFunctionDef":
                    return link
        else:
            definition = self.definitions[self.module].get(root)
            if (isinstance(definition, ast.AsyncFunctionDef) and not definition.decorator_list
                    and definition.lineno > func.lineno):
                key = usage.digest(f"{self.file}|{definition.lineno}|{definition.col_offset}|AsyncFunctionDef")
                if key in self.owners:
                    return {"status": "local-definition", "reason": "later-async-function",
                            "definition": {"ownerId": key}}
        return None

    def constructed_method(self, call, scope, name, owner):
        """A prior unique local assignment from a plain module-level class."""
        assignment = self.assignments[scope].get(name)
        if not assignment or not before(assignment, call):
            return None
        creation = assignment.value
        if not isinstance(creation, ast.Call) or not isinstance(creation.func, ast.Name):
            return None
        class_name = creation.func.id
        cls = self.constructors.get(class_name)
        if (not cls or cls.node.bases or "__new__" in cls.bindings or class_name in self.bindings.redirected
                or len(self.module.bindings[class_name]) != 1 or not before(cls.node, creation)):
            return None
        while scope is not self.module:
            if not scope or class_name in scope.bindings:
                return None
            scope = scope.parent
        link = self.method_reference(cls, call, "instance", "local-constructor-method")
        if link:
            link["constructionCallId"] = usage.fingerprint([owner, usage.extent(creation)])
        return link

    def receiver_method(self, call, scope, shadowed, owner):
        if not isinstance(call, ast.Attribute) or not isinstance(call.value, ast.Name):
            return None
        name = call.value.id
        if len(scope.bindings.get(name, ())) != 1 or self.veto(name, shadowed):
            return None
        if name not in {"self", "cls"}:
            return self.constructed_method(call, scope, name, owner)
        cls = self.classes.get(scope.node)
        args = scope.node.args
        positional = [*args.posonlyargs, *args.args]
        kind = "instance" if name == "self" else "classmethod"
        if not cls or not positional or positional[0].arg != name or self.method_kind(scope.node, cls) != kind:
            return None
        return self.method_reference(cls, call, kind, "unique-same-class-method")

    def wrapper(self, node, scope, shadowed, context, owner_id):
        veto = self.veto(node.id, shadowed)
        if veto:
            return unresolved(veto), None
        if context != "async-body":
            return unresolved("deferred-execution-context"), None
        if len(scope.bindings.get(node.id, [])) != 1:
            return unresolved("not-a-unique-same-owner-binding"), None
        assignment = self.assignments[scope].get(node.id)
        if assignment is None or not isinstance(assignment.value, ast.Call):
            return unresolved("not-a-direct-wrapper-assignment"), None
        if not before(assignment, node):
            return unresolved("assignment-not-before-use"), None
        construction = assignment.value
        target, _ = self.bindings.resolve(construction.func, scope)
        if target != usage.WRAPPER:
            return unresolved("unmatched-wrapper-constructor"), None
        if not construction.args or isinstance(construction.args[0], ast.Starred):
            return unresolved("unresolved-argument-layout"), None
        location = usage.extent(construction)
        return {"status": "stored-wrapper-syntax", "reason": "unique-direct-same-owner-assignment",
                "definition": {"name": node.id, "assignment": usage.extent(assignment),
                               "constructionCallId": usage.fingerprint([owner_id, location]),
                               "construction": location, "importTarget": target}}, construction.args[0]


class ContextCalls(usage.Calls):
    def __init__(self, bindings, node, owner, provenance):
        super().__init__(bindings, node, owner)
        self.provenance, self.contexts = provenance, []

    def record(self, node, context, shadowed, parent):
        super().record(node, context, shadowed, parent)
        call = self.rows[-1]
        local, wrapper, callback = None, None, None
        callback_node = None
        if call["category"] in {"offload-call", "offload-wrapper-construction", "offload-wrapped-invocation"}:
            helper = node.func if call["category"] == "offload-wrapped-invocation" else node
            if helper.args and not isinstance(helper.args[0], ast.Starred):
                callback_node = helper.args[0]
        if call["binding"]["status"] == "unresolved" and isinstance(node.func, ast.Name):
            local = self.provenance.reference(node.func, self.scope, shadowed)
            wrapper, callback_node = self.provenance.wrapper(node.func, self.scope, shadowed, context, self.owner["id"])
        elif call["binding"]["reason"] == "non-import-or-ambiguous-binding":
            local = self.provenance.receiver_method(node.func, self.scope, shadowed, self.owner["id"])
        if callback_node is not None:
            # A stored wrapper's callback was evaluated at construction, outside a use-site comprehension.
            callback_shadowed = frozenset() if wrapper and wrapper["status"] == "stored-wrapper-syntax" else shadowed
            method = self.clients.method(callback_node, callback_shadowed)
            reference = ({"status": "client-method", "reason": "synchronous-client-constructor",
                          "target": method, "definition": None} if method else
                         self.provenance.reference(callback_node, self.scope, callback_shadowed))
            callback = {"kind": type(callback_node).__name__,
                        "evaluation": "eager-call-expression" if isinstance(callback_node, ast.Call) else "callback-expression-only",
                        "reference": reference}
        self.contexts.append({"callId": call["id"], "executionContext": context, "shape": shape(node.func),
                              "unresolvedReason": call["binding"]["reason"] if call["binding"]["status"] == "unresolved" else None,
                              "localCallee": local, "storedWrapper": wrapper, "callback": callback})

    def measure(self, node):
        measurement = super().measure(node)
        by_id = {row["callId"]: row for row in self.contexts}
        return measurement, [by_id[call["id"]] for call in measurement["calls"]]
