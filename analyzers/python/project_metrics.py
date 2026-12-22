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


# Keep only the first supporting line and its kind. Never retain README prose or URLs.
INSTALL = re.compile(r"\b(?:(?:(?:pip3?|pipx|conda)\s+install|(?:uv|poetry)\s+add)\s+[^\s`]+|(?:uv sync|poetry install|pdm install)\b)", re.I)
TEST_RUN = re.compile(
    r"(?:^|\brun\s+|`|\$\s+)(?:(?:uv run|poetry run|pdm run|python3? -m|py -m|coverage run -m)\s+)?"
    r"(?:pytest|unittest|tox|nox|make tests?|python3? (?:manage\.py test|runtests\.py))(?=$|[`.,;]|\s+(?:-|tests?\b|discover\b|to\b|[./]))", re.I)
GUIDE = re.compile(r"(?<!!)\[([^\[\]]{1,120})\]\(([^()\s]+)\)|"
                   r"`([^`<>\n]{1,80})<([^<>\s]+)>`_|"
                   r"(https?://[^\s<>]+|(?:docs?/|\.{1,2}/)[\w./-]+\.(?:txt|md|rst))", re.I)
USAGE_GUIDE = re.compile(r"\b(?:install(?:ation|ing)?|usage|examples?|quick[- ]?start|getting[- ]started|tutorial\d*)\b", re.I)
TEST_GUIDE = re.compile(r"\b(?:testing|running[- ](?:the[- ])?(?:unit[- ])?tests|contribut(?:e|ing|ion))\b", re.I)


def guide_kinds(line):
    for match in GUIDE.finditer(line):
        label, url, rst, target, plain = match.groups()
        dest = (url or target or plain).rstrip(".,")
        if dest in ("", "#") or re.search(r"(?:shields\.io|/badge[s]?/|\.(?:svg|png|jpg)(?:\?|$))", dest, re.I):
            continue
        if ":" in dest and not dest.startswith(("http://", "https://")):
            continue
        value = (label or rst or "") + " " + dest
        if USAGE_GUIDE.search(value):
            yield "usage"
        if TEST_GUIDE.search(value):
            yield "testing"


RST_CODE = re.compile(r"\.\.\s+(?:code-block|code|sourcecode)::\s*(python3?|py|pycon)", re.I)
RST_COMMENT = re.compile(r"^\.\.(?:$|\s+(?!\w[\w-]*::|_|[|[]))")


def readme_lines(text):
    """Track directive indentation and options without interpreting or executing markup."""
    in_comment = False
    fence = block = None
    python_block = False
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if in_comment or "<!--" in line:
            in_comment = "-->" not in line
            continue
        if not line:
            if block == "options":
                block = "python"
            continue
        indent = len(raw) - len(raw.lstrip())
        if block and indent <= base_indent:
            block = None
        if len(line) > 4096 or block == "comment":
            continue
        if block == "options":
            if not line.startswith(":"):
                block = "comment"
            continue
        if not fence and not block:
            if RST_CODE.fullmatch(line):
                base_indent, block = indent, "options"
                continue
            if RST_COMMENT.match(line) or line.startswith((".. image::", ".. badge::", ".. figure::")):
                base_indent, block = indent, "comment"
                continue
        if not block and line.startswith(("```", "~~~")):
            if fence is None:
                fence = line[:3]
                python_block = line[3:].strip().lower() in ("python", "py", "pycon")
            elif line.startswith(fence):
                fence, python_block = None, False
            continue
        yield number, re.sub(r"!\[[^\]]*\]\([^)]*\)", "", line), python_block or block == "python"


def readme_signals(text):
    signals = {}
    for number, line, python_block in readme_lines(text):
        if INSTALL.search(line) or line.startswith((">>> import ", ">>> from ")) or (
                python_block and line.startswith(("import ", "from "))):
            signals.setdefault("usage", {"kind": "command", "line": number})
        if TEST_RUN.search(line):
            signals.setdefault("testing", {"kind": "command", "line": number})
        for key in guide_kinds(line):
            signals.setdefault(key, {"kind": "guide", "line": number})
        if len(signals) == 2:
            break
    return {key: signals.get(key) for key in ("usage", "testing")}


def documentation(root):
    for name in ("README.md", "README.rst", "README.txt", "README", "readme.md", "readme.rst"):
        if not (root / name).exists() and not linked(root / name):
            continue
        try:
            text = checked(root, name).read_text(encoding="utf-8-sig")
        except (OSError, ValueError):
            return {"status": "unavailable"}
        signals = readme_signals(text)
        return {"status": "measured", "file": name, "sha256": digest(text),
                "substantive": len(re.sub(r"[\W_]", "", text)) >= 40,
                "usage": bool(signals["usage"]), "testing": bool(signals["testing"]), "signals": signals}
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
    return {"status": "complete", "version": 4, "runId": run_id, "auditId": audit_id,
            "selectionFingerprint": facts["selection"]["configurationFingerprint"],
            "modules": modules, "tests": tests,
            "documentation": {"status": "single-file"} if single else documentation(root),
            "dependencies": {"status": "single-file"} if single else dependencies(root, advisory_file)}
