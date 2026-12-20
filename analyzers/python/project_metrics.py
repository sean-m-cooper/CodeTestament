"""Static measurements for the Python scorecard. Never import project modules."""

import ast
from collections import defaultdict
from pathlib import Path
import re
import sys
import error_handling_continuations as continuations
import tokenize
from dependency_health import dependencies, requirement
from security_sites import sites

from duplication import digest, read_verified
from source_facts import linked, MAX_FILE_BYTES, OWNERS
from source_selection import generated_source
from testing_signals import TestInventory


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
    security, volumes = sites(tree), []
    for node in ast.walk(tree):
        if isinstance(node, OWNERS):
            key = digest(f"{record['file']}|{node.lineno}|{node.col_offset}|{type(node).__name__}")
            if key in owners:
                volumes.append({"id": key, **volume_inputs(node)})
    return {"file": record["file"], "sha256": record["contentSha256"], "imports": import_targets(tree),
            "security": security, "volumes": volumes, "emptyHandlers": empty_dispositions(source, tree, record, owners, total)}


def test_cases(tree):
    inventory = TestInventory()
    rows = inventory.index(tree, "test_example.py")
    inventory.resolve()
    return rows


def test_row(root, record, inventory):
    file = record["file"]
    try:
        path = checked(root, file)
        with tokenize.open(path) as handle:
            source = handle.read()
        if record["contentSha256"] and digest(source) != record["contentSha256"]:
            raise ValueError("Test source changed")
        generated = generated_source(source)
        cases = [] if generated else inventory.index(ast.parse(source), file, record["reason"] == "explicit-test-path")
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


def collect(target, facts, run_id, audit_id, advisory_file=None):
    root = Path(target).resolve()
    single = root.is_file()
    if single:
        if advisory_file:
            raise ValueError("Advisory snapshots require project scope")
        root = root.parent
    owners = defaultdict(dict)
    for fn in facts["functions"]:
        if fn["population"] == "production":
            owners[fn["file"]][fn["id"]] = fn
    modules, tests, total = [], [], [0]
    inventory = TestInventory()
    for record in facts["selection"]["files"]:
        if record["category"] == "production" and record["disposition"] == "analyzed":
            modules.append(production_row(root, record, owners[record["file"]], total))
        elif record["category"] == "test" and record["reason"] in {"test-path-convention", "explicit-test-path"}:
            tests.append(test_row(root, record, inventory))
    inventory.resolve()
    return {"status": "complete", "version": 3, "runId": run_id, "auditId": audit_id,
            "selectionFingerprint": facts["selection"]["configurationFingerprint"],
            "modules": modules, "tests": tests,
            "documentation": {"status": "single-file"} if single else documentation(root),
            "dependencies": {"status": "single-file"} if single else dependencies(root, advisory_file)}
