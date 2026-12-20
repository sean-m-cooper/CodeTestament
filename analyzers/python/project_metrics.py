"""Static measurements for the Python scorecard. Never import project modules."""

import ast
from collections import defaultdict
from pathlib import Path
import re
import sys
import error_handling_continuations as continuations
import tokenize
import tomllib

from duplication import digest, read_verified
from source_facts import linked, MAX_FILE_BYTES, OWNERS
from source_selection import generated_source, import_bindings, resolve


def owned_nodes(function):
    """Visit implementation syntax once, excluding docstrings and deferred definitions."""
    body = [function.body] if isinstance(function, ast.Lambda) else function.body
    if not isinstance(function, ast.Lambda) and ast.get_docstring(function) is not None:
        body = body[1:]
    stack = list(body)
    while stack:
        node = stack.pop()
        if isinstance(node, OWNERS + (ast.ClassDef,)):
            continue
        yield node
        stack.extend(ast.iter_child_nodes(node))


def volume_inputs(function):
    tokens = []
    for node in owned_nodes(function):
        if isinstance(node, ast.Name):
            tokens.append(("name", node.id))
        elif isinstance(node, ast.Attribute):
            tokens.append(("attr", node.attr))
        elif isinstance(node, ast.Constant):
            tokens.append(("literal", type(node.value), node.value))
        elif isinstance(node, (ast.operator, ast.unaryop, ast.cmpop, ast.boolop)):
            tokens.append(type(node))
    return {"tokens": len(tokens), "unique": len(set(tokens))}


def import_targets(tree):
    """Static fan-out by module spelling. Ignore type-checking blocks and re-export aliases."""
    targets = set()
    stack = [tree]
    while stack:
        node = stack.pop()
        if isinstance(node, ast.If) and isinstance(node.test, (ast.Name, ast.Attribute)) and ast.unparse(node.test) in ("TYPE_CHECKING", "typing.TYPE_CHECKING"):
            stack.extend(node.orelse)
            continue
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for item in node.names:
                if item.name == item.asname:
                    continue
                if isinstance(node, ast.Import):
                    targets.add(item.name)
                elif node.module != "__future__":
                    targets.add("." * node.level + (node.module or item.name))
        stack.extend(ast.iter_child_nodes(node))
    return sorted(target for target in targets if target.partition(".")[0] not in sys.stdlib_module_names)


def security_kind(call, bindings):
    name = resolve(call.func, bindings)
    flags = {item.arg: item.value.value for item in call.keywords if isinstance(item.value, ast.Constant)}
    if name in {"subprocess.run", "subprocess.call", "subprocess.Popen", "subprocess.check_call",
                "subprocess.check_output"} and flags.get("shell") is True:
        command = call.args[0] if call.args else next((kw.value for kw in call.keywords if kw.arg == "args"), None)
        if command and not isinstance(command, ast.Constant):
            return "dynamicShell"
    if name and re.fullmatch(r"(?:requests|httpx)\.(?:get|post|put|patch|delete|head|options|request|stream|Client|AsyncClient)", name):
        if flags.get("verify") is False:
            return "disabledTlsVerification"
    if name == "yaml.unsafe_load":
        return "unsafeYamlLoader"
    return None


def empty_dispositions(source, tree, record, owners, total):
    """Only unexplained fallthrough is actionable. Ambiguous control flow stays visible."""
    if not any(isinstance(node, ast.ExceptHandler) for node in ast.walk(tree)):
        return []
    visitor = continuations.ContinuationVisitor(source, record, owners, tree,
        continuations.dispositions.Paths(), continuations.ContinuationPaths(), total)
    visitor.visit(tree)
    empty = {row["id"] for row in visitor.rows if row["classification"] == "undocumented-no-op"}
    return [{"id": row["handlerId"], "classification": row["classification"],
             "reasons": row["originalReasons"], "continuation": row["continuation"]["reason"]}
            for row in visitor.extensions if row["handlerId"] in empty]


def production_row(root, record, owners, total):
    source = read_verified(root, record)
    tree = ast.parse(source)
    bindings = import_bindings(tree)
    security, volumes = [], []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and (kind := security_kind(node, bindings)):
            security.append({"kind": kind, "line": node.lineno, "column": node.col_offset})
        if isinstance(node, OWNERS):
            key = digest(f"{record['file']}|{node.lineno}|{node.col_offset}|{type(node).__name__}")
            if key in owners:
                volumes.append({"id": key, **volume_inputs(node)})
    return {"file": record["file"], "sha256": record["contentSha256"], "imports": import_targets(tree),
            "security": security, "volumes": volumes, "emptyHandlers": empty_dispositions(source, tree, record, owners, total)}


def skipped(node, bindings):
    for decorator in node.decorator_list:
        fn = decorator.func if isinstance(decorator, ast.Call) else decorator
        if resolve(fn, bindings) in {"pytest.mark.skip", "unittest.skip"}:
            return True
    return False


def placeholder_case(fn):
    body = fn.body[1:] if ast.get_docstring(fn) is not None else fn.body
    for statement in body:
        if isinstance(statement, ast.Pass) or isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Constant):
            continue
        if isinstance(statement, ast.Return) and (statement.value is None or isinstance(statement.value, ast.Constant)):
            continue
        if isinstance(statement, ast.Raise):
            error = statement.exc.func if isinstance(statement.exc, ast.Call) else statement.exc
            if isinstance(error, ast.Name) and error.id == "NotImplementedError":
                continue
        return False
    return True


def test_cases(tree):
    bindings = import_bindings(tree)
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            if not (node.name.startswith("Test") or any(
                (resolve(base, bindings) or ast.unparse(base)).endswith("TestCase") for base in node.bases
            )):
                continue
            parent, children = node.name + ".", node.body
        else:
            parent, children = "", [node]
        for fn in children:
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) or not fn.name.startswith("test"):
                continue
            nodes = list(owned_nodes(fn))
            placeholder = placeholder_case(fn)
            check = any(isinstance(n, ast.Assert) or isinstance(n, ast.Call) and (
                isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name)
                and n.func.value.id == "self" and n.func.attr.startswith("assert")
                or resolve(n.func, bindings) in {"pytest.raises", "pytest.warns"}) for n in nodes)
            status = "skipped" if skipped(node, bindings) or skipped(fn, bindings) else "placeholder" if placeholder else "active"
            yield {"member": parent + fn.name, "line": fn.lineno, "status": status, "assertion": check}


def test_row(root, record):
    file = record["file"]
    try:
        path = checked(root, file)
        with tokenize.open(path) as handle:
            source = handle.read()
        if record["contentSha256"] and digest(source) != record["contentSha256"]:
            raise ValueError("Test source changed")
        generated = generated_source(source)
        cases = [] if generated else list(test_cases(ast.parse(source)))
        return {"file": file, "sha256": digest(source), "status": "generated" if generated else "measured", "cases": cases}
    except (OSError, SyntaxError, UnicodeError, ValueError, RecursionError):
        return {"file": file, "sha256": None, "status": "unavailable", "cases": []}


def checked(root, file):
    path = root / file
    if linked(path) or not path.resolve().is_relative_to(root) or not path.is_file() or path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError("Unavailable project file")
    return path


def documentation(root):
    for name in ("README.md", "README.rst", "README.txt", "README", "readme.md", "readme.rst"):
        if not (root / name).exists() and not linked(root / name):
            continue
        try:
            text = checked(root, name).read_text(encoding="utf-8-sig")
        except (OSError, ValueError):
            return {"status": "unavailable"}
        return {"status": "measured", "file": name, "sha256": digest(text),
                "substantive": len(re.sub(r"[\W_]", "", text)) >= 40,
                "usage": bool(re.search(r"\b(usage|install(?:ation|ing)?|quick[ -]?start|examples?|getting started)\b", text, re.I)),
                "testing": bool(re.search(r"\b(tests?|testing|pytest|contribut(?:e|ing|ions?))\b", text, re.I))}
    return {"status": "missing"}


def requirement(text):
    """Classify the transport and constraints without retaining URLs, credentials or markers."""
    match = re.fullmatch(r"\s*([a-zA-Z0-9](?:[a-zA-Z0-9._-]*[a-zA-Z0-9])?)(?:\[[\w., -]+\])?\s*(.*?)\s*", text)
    if not match:
        raise ValueError("Unsupported dependency")
    name, spec = match.groups()
    if spec.startswith("@"):
        url = spec[1:].strip().split(";", 1)[0].strip()
        if not re.fullmatch(r"(?:git\+)?(?:https?|ssh)://[^/\s]+/[^\s]+", url, re.I):
            raise ValueError("Unsupported reference")
        if re.match(r"^(?:git\+)?http://", url, re.I):
            kind = "insecure-url"
        elif re.search(r"(?:@[a-f0-9]{40}(?:#|$)|[#&]sha256=[a-f0-9]{64}(?:&|$))", url, re.I):
            kind = "immutable-url"
        else:
            kind = "mutable-url"
    else:
        spec = spec.split(";", 1)[0].strip()
        if spec.startswith("(") and spec.endswith(")"):
            spec = spec[1:-1].strip()
        if spec and not re.fullmatch(r"(?:===|==|!=|~=|[<>]=?)\s*[a-zA-Z0-9*][\w.*+!-]*(?:\s*,\s*(?:===|==|!=|~=|[<>]=?)\s*[a-zA-Z0-9*][\w.*+!-]*)*,?", spec):
            raise ValueError("Unsupported constraint")
        kind = "constrained" if spec else "unconstrained"
    return {"name": re.sub(r"[-_.]+", "-", name).lower(), "kind": kind}


def dependencies(root):
    file = "pyproject.toml"
    if not (root / file).exists() and not linked(root / file):
        return {"status": "missing"}
    try:
        text = checked(root, file).read_text(encoding="utf-8-sig")
        project = tomllib.loads(text).get("project")
        if not isinstance(project, dict) or "dependencies" in project.get("dynamic", []):
            return {"status": "unavailable"}
        items = project.get("dependencies")
        if not isinstance(items, list) or not all(isinstance(item, str) for item in items):
            return {"status": "unavailable"}
        return {"status": "measured", "sha256": digest(text), "requirements": [requirement(item) for item in items]}
    except (OSError, ValueError, TypeError, RecursionError):
        return {"status": "unavailable"}


def collect(target, facts, run_id, audit_id):
    root = Path(target).resolve()
    single = root.is_file()
    if single:
        root = root.parent
    owners = defaultdict(dict)
    for fn in facts["functions"]:
        if fn["population"] == "production":
            owners[fn["file"]][fn["id"]] = fn
    modules, tests, total = [], [], [0]
    for record in facts["selection"]["files"]:
        if record["category"] == "production" and record["disposition"] == "analyzed":
            modules.append(production_row(root, record, owners[record["file"]], total))
        elif record["category"] == "test" and record["reason"] in {"test-path-convention", "explicit-test-path"}:
            tests.append(test_row(root, record))
    return {"status": "complete", "version": 1, "runId": run_id, "auditId": audit_id,
            "selectionFingerprint": facts["selection"]["configurationFingerprint"],
            "modules": modules, "tests": tests,
            "documentation": {"status": "single-file"} if single else documentation(root),
            "dependencies": {"status": "single-file"} if single else dependencies(root)}
