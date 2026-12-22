"""Bounded, static test evidence. Never load a project or expand parameterizations."""
import ast
from collections import Counter
from pathlib import PurePosixPath

from async_bindings import Scope, dotted
from source_selection import import_bindings, resolve


FUNCTION = (ast.FunctionDef, ast.AsyncFunctionDef)
DEFERRED = (*FUNCTION, ast.ClassDef, ast.Lambda)
FIXTURES = {"pytest.fixture", "pytest.yield_fixture", "pytest_asyncio.fixture"}
MOCK = {"assert_called", "assert_called_once", "assert_called_with", "assert_called_once_with",
        "assert_any_call", "assert_has_calls", "assert_not_called", "assert_awaited",
        "assert_awaited_once", "assert_awaited_with", "assert_awaited_once_with",
        "assert_any_await", "assert_has_awaits", "assert_not_awaited"}


def decorators(node, bindings):
    for item in node.decorator_list:
        target = item.func if isinstance(item, ast.Call) else item
        yield resolve(target, bindings), item


def skip_state(entries):
    conditional = False
    for name, item in entries:
        if name in {"pytest.mark.skip", "unittest.skip"}:
            return "skipped"
        if name in {"pytest.mark.skipif", "unittest.skipIf", "unittest.skipUnless"}:
            condition = item.args[0] if isinstance(item, ast.Call) and item.args else None
            if not isinstance(condition, ast.Constant) or type(condition.value) is not bool:
                conditional = True
            elif condition.value != (name == "unittest.skipUnless"):
                return "skipped"
    return "conditional" if conditional else "active"


def disabled(node):
    return any(isinstance(stmt, ast.Assign) and isinstance(stmt.value, ast.Constant)
               and stmt.value.value is False and any(dotted(t) == "__test__" for t in stmt.targets)
               for stmt in node.body)


def cases(tree, bindings):
    if disabled(tree):
        return
    bases = set()
    module_marks = []
    for stmt in tree.body:
        if isinstance(stmt, ast.Assign) and any(dotted(t) == "pytestmark" for t in stmt.targets):
            marks = stmt.value.elts if isinstance(stmt.value, (ast.List, ast.Tuple)) else [stmt.value]
            module_marks.extend((resolve(m.func if isinstance(m, ast.Call) else m, bindings), m) for m in marks)
    for node in tree.body:
        marks = module_marks
        if isinstance(node, ast.ClassDef):
            parents = {dotted(base) or "" for base in node.bases} | {resolve(base, bindings) or "" for base in node.bases}
            unittest = bool(parents & bases) or any(base.endswith("TestCase") for base in parents)
            if unittest:
                bases.add(node.name)
            if disabled(node) or not (unittest or node.name.startswith("Test")):
                continue
            if not unittest and any(isinstance(n, FUNCTION) and n.name in {"__init__", "__new__"} for n in node.body):
                continue
            parent, children = node.name, node.body
            marks = [*module_marks, *decorators(node, bindings)]
        else:
            parent, children = "", [node]
        for fn in children:
            if not isinstance(fn, FUNCTION) or not fn.name.startswith("test"):
                continue
            entries = list(decorators(fn, bindings))
            if any(name in FIXTURES for name, _ in entries):
                continue
            yield parent, fn, skip_state([*marks, *entries])


def meaningful(expr):
    """Require a nonconstant operand. A bare self-comparison is not evidence."""
    if isinstance(expr, ast.Compare) and len(expr.ops) == 1:
        if isinstance(expr.left, ast.Name) and dotted(expr.left) == dotted(expr.comparators[0]):
            return False
    if isinstance(expr, ast.Tuple) and expr.elts:
        return False
    return any(isinstance(n, (ast.Name, ast.Call, ast.Attribute, ast.Subscript, ast.Await))
               for n in ast.walk(expr))


def inert(stmt):
    if isinstance(stmt, (ast.Pass, ast.Return)) and (not getattr(stmt, "value", None) or isinstance(stmt.value, ast.Constant)):
        return True
    if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant):
        return True
    if isinstance(stmt, ast.Assert):
        return not meaningful(stmt.test)
    if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Call):
        call = stmt.value
        if dotted(call.func) in {"self.assertEqual", "self.assertTrue", "self.assertFalse", "self.assertIs"}:
            return not call_check(call, {}, set())
    if isinstance(stmt, ast.Raise):
        return dotted(stmt.exc.func if isinstance(stmt.exc, ast.Call) else stmt.exc) == "NotImplementedError"
    return False


def call_check(call, bindings, contexts):
    name = resolve(call.func, bindings)
    if name in {"pytest.raises", "pytest.warns", "pytest.deprecated_call"}:
        return call in contexts or len(call.args) >= 2
    if not isinstance(call.func, ast.Attribute):
        return False
    owner, method = call.func.value, call.func.attr
    if method in MOCK:
        return True
    if isinstance(owner, ast.Call) and (dotted(owner.func) == "self.expect" or
                                       resolve(owner.func, bindings) == "playwright.sync_api.expect" or
                                       resolve(owner.func, bindings) == "playwright.async_api.expect"):
        return method.startswith(("to_", "not_to_"))
    if dotted(owner) not in {"self", "cls"} or not method.startswith("assert"):
        return False
    if method in {"assertRaises", "assertWarns", "assertRaisesRegex", "assertWarnsRegex"}:
        return call in contexts or len(call.args) >= (3 if method.endswith("Regex") else 2)
    if method in {"assertEqual", "assertNotEqual", "assertIs", "assertIsNot"} and len(call.args) >= 2:
        left, right = call.args[:2]
        if isinstance(left, ast.Name) and dotted(left) == dotted(right):
            return False
        return meaningful(left) or meaningful(right)
    if method in {"assertTrue", "assertFalse", "assertIsNone", "assertIsNotNone"}:
        return bool(call.args) and meaningful(call.args[0])
    return True


def observations(fn, bindings):
    """Collect direct checks and candidate calls without inheriting nested declarations."""
    contexts, calls = set(), []
    guarded = False
    end = next((i + 1 for i, n in enumerate(fn.body) if isinstance(n, (ast.Return, ast.Raise))), len(fn.body))
    stack = [(stmt, False) for stmt in reversed(fn.body[:end])]
    while stack:
        n, conditional = stack.pop()
        if isinstance(n, DEFERRED):
            continue
        if isinstance(n, ast.If) and isinstance(n.test, ast.Constant):
            stack.extend((stmt, conditional) for stmt in reversed(n.body if n.test.value else n.orelse))
            continue
        if isinstance(n, (ast.With, ast.AsyncWith)):
            contexts.update(x.context_expr for x in n.items)
        if isinstance(n, ast.Assert) and meaningful(n.test):
            return True, False, []
        if isinstance(n, ast.Call):
            if call_check(n, bindings, contexts):
                return True, False, []
            if conditional and (resolve(n.func, bindings) == "pytest.fail" or dotted(n.func) == "self.fail"):
                return True, False, []
            calls.append(n)
        if conditional and isinstance(n, ast.Raise) and n.exc:
            guarded = True
        stack.extend((child, conditional or isinstance(n, ast.If)) for child in ast.iter_child_nodes(n))
    return False, guarded, calls


def module_name(file):
    parts = PurePosixPath(file).with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def imported_helpers(tree, file):
    package = PurePosixPath(file).parent.parts
    imports = {}
    names = Scope(tree, None).bindings
    for node in tree.body:
        if not isinstance(node, ast.ImportFrom) or node.level > len(package):
            continue
        prefix = package[:len(package) + 1 - node.level] if node.level else ()
        target = ".".join((*prefix, node.module)) if node.module else ".".join(prefix)
        for item in node.names:
            local = item.asname or item.name
            if len(names[local]) == 1:
                imports[local] = target, item.name
    return imports


def called_helpers(fn, calls, module, parent, imports):
    scope = Scope(fn, None)
    nested = {n.name: n for n in fn.body if isinstance(n, FUNCTION)}
    for call in calls:
        if isinstance(call.func, ast.Name):
            name = call.func.id
            if name in nested and len(scope.bindings[name]) == 1 and nested[name].lineno < call.lineno:
                yield module, parent + fn.name + ".<locals>." + name
            elif name not in scope.bindings:
                yield imports.get(name, (module, name))
        elif parent and isinstance(call.func, ast.Attribute) and dotted(call.func.value) == "self":
            yield module, parent + call.func.attr


class TestInventory:
    """Index only selected, read-verified test files. Resolve at most two helper calls."""
    def __init__(self):
        self.helpers = {}
        self.pending = []
        self.modules = Counter()

    def index(self, tree, file, explicit=False):
        module = module_name(file)
        self.modules[module] += 1
        bindings = import_bindings(tree)
        imports = imported_helpers(tree, file)
        filename = PurePosixPath(file).name
        collect = explicit or filename.startswith("test") or filename.endswith("_test.py")
        found = {fn: (parent, status) for parent, fn, status in cases(tree, bindings)} if collect else {}
        rows = []
        for node in tree.body:
            parent, children = (node.name + ".", node.body) if isinstance(node, ast.ClassDef) else ("", [node])
            for fn in children:
                if not isinstance(fn, FUNCTION):
                    continue
                key = module, parent + fn.name
                direct, guarded, calls = observations(fn, bindings)
                edges = list(called_helpers(fn, calls, module, parent, imports)) if calls else []
                entry = (file, fn.lineno, direct, guarded, edges)
                self.helpers[key] = entry if key not in self.helpers else None
                for child in fn.body:
                    if isinstance(child, FUNCTION):
                        subkey = module, parent + fn.name + ".<locals>." + child.name
                        checked, guard, _ = observations(child, bindings)
                        self.helpers[subkey] = (file, child.lineno, checked, guard, []) if subkey not in self.helpers else None
                if fn not in found:
                    continue
                _, status = found[fn]
                if status == "active" and all(inert(stmt) for stmt in fn.body):
                    status = "placeholder"
                first = fn.body[1] if len(fn.body) > 1 and ast.get_docstring(fn) is not None else fn.body[0]
                if status == "active" and isinstance(first, ast.Expr) and isinstance(first.value, ast.Call):
                    if resolve(first.value.func, bindings) == "pytest.skip" or dotted(first.value.func) == "self.skipTest":
                        status = "skipped"
                check = "direct" if direct and status == "active" else "none"
                row = {"member": key[1], "line": fn.lineno, "status": status,
                       "assertion": check == "direct", "check": check, "helper": None}
                rows.append(row)
                if status == "active" and not direct:
                    self.pending.append((row, edges))
        return rows

    def resolve(self):
        for row, edges in self.pending:
            for key in edges:
                helper = self.find(key, 2, False)
                if helper:
                    row.update(check="delegated", assertion=True, helper=helper)
                    break

    def find(self, key, depth, assertion_helper):
        entry = self.helpers.get(key)
        if not entry or self.modules[key[0]] != 1 or key[1].split(".")[-1].startswith("test"):
            return None
        file, line, checked, guard, edges = entry
        assertion_helper |= key[1].split(".")[-1].startswith(("assert_", "expect_"))
        if checked or (guard and assertion_helper):
            return {"file": file, "line": line, "member": key[1]}
        if depth > 1:
            for child in edges:
                target = self.find(child, depth - 1, assertion_helper)
                if target:
                    return target
        return None
