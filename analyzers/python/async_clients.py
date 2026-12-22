"""Recognize synchronous client operations from lexical imports and local construction."""

import ast

from async_bindings import dotted


HTTP = set("request get post put patch delete head options".split())
DIRECT = {f"{module}.{method}" for module in ("requests", "requests.api", "httpx") for method in HTTP}
DIRECT.update({"psycopg.connect", "psycopg.Connection.connect", "psycopg2.connect"})
CONSTRUCTORS = {
    "requests.Session": "requests.Session", "requests.sessions.Session": "requests.Session",
    "requests.session": "requests.Session", "requests.sessions.session": "requests.Session",
    "httpx.Client": "httpx.Client",
    "psycopg.connect": "psycopg.Connection", "psycopg.Connection.connect": "psycopg.Connection",
}
METHODS = {
    "requests.Session": HTTP | {"send"},
    "httpx.Client": HTTP | {"send"},
    "psycopg.Connection": {"execute", "commit", "rollback"},
    "psycopg.Cursor": {"execute", "executemany"},
}
BOUND = {f"{receiver}.{method}" for receiver, methods in METHODS.items() for method in methods}
METHOD_NAMES = set().union(*METHODS.values())


def default_psycopg2(call):
    # The fourth positional argument can select asynchronous mode. Custom
    # factories and unpacking prevent us from establishing the default.
    return (len(call.args) <= 1 and not any(isinstance(arg, ast.Starred) for arg in call.args)
            and all(kw.arg not in {None, "async", "async_", "connection_factory"} for kw in call.keywords))


def constructions(scope):
    """Only unconditional assignments and synchronous with statements in this body."""
    for stmt in scope.direct:
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1:
            yield stmt.targets[0], stmt.value, None
        elif isinstance(stmt, ast.AnnAssign):
            yield stmt.target, stmt.value, None
        elif isinstance(stmt, ast.With):
            for item in stmt.items:
                yield item.optional_vars, item.context_expr, stmt


class ClientCalls:
    def __init__(self, bindings, scope):
        self.bindings, self.scope = bindings, scope
        self.locals = {name.id: (call, block) for name, call, block in constructions(scope)
                       if isinstance(name, ast.Name) and isinstance(call, ast.Call)
                       and len(scope.bindings[name.id]) == 1 and name.id not in bindings.redirected}

    def construction(self, value, use, shadowed):
        if isinstance(value, ast.Call):
            return value
        if not isinstance(value, ast.Name) or value.id in shadowed or dotted(use) in self.bindings.client_writes:
            return None
        call, block = self.locals.get(value.id, (None, None))
        if not call or (call.end_lineno, call.end_col_offset) >= (use.lineno, use.col_offset):
            return None
        if block and not (block.body[0].lineno <= use.lineno <= block.end_lineno):
            return None
        return call

    def receiver(self, node, shadowed):
        call = self.construction(node.value, node, shadowed)
        if not call:
            return None
        if isinstance(call.func, ast.Attribute) and call.func.attr == "cursor":
            origin = self.construction(call.func.value, call.func, shadowed)
            if not origin:
                return None
            target, _ = self.bindings.resolve(origin.func, self.scope, shadowed=shadowed)
            if CONSTRUCTORS.get(target) == "psycopg.Connection":
                return "psycopg.Cursor"
            return None
        target, _ = self.bindings.resolve(call.func, self.scope, shadowed=shadowed)
        return CONSTRUCTORS.get(target)

    def method(self, node, shadowed):
        if not isinstance(node, ast.Attribute) or node.attr not in METHOD_NAMES:
            return None
        receiver = self.receiver(node, shadowed)
        if receiver and node.attr in METHODS[receiver]:
            return f"{receiver}.{node.attr}"
        return None
