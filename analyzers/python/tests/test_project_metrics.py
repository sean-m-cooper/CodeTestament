import ast
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import project_metrics as metrics


class ProjectMetricsTests(unittest.TestCase):
    def test_references_retain_only_normalized_name_and_integrity_kind(self):
        for url, kind in [
            ("git+https://example.org/repo@" + "a" * 40, "immutable-url"),
            ("https://example.org/archive#sha256=" + "c" * 64, "immutable-url"),
            ("http://example.org/archive#sha256=" + "c" * 64, "insecure-url"),
            ("git+ssh://git@example.org/repo@branch", "mutable-url"),
            ("https://example.org/archive?token=DO_NOT_RETAIN", "mutable-url"),
        ]:
            with self.subTest(kind=kind):
                self.assertEqual(metrics.requirement("My_pkg[cli] @ " + url),
                                 {"name": "my-pkg", "kind": kind})

    def test_missing_dynamic_or_unsupported_inputs_differ_from_explicit_empty_dependencies(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            self.assertEqual(metrics.dependencies(root), {"status": "missing"})
            file = root / "pyproject.toml"
            for value in ['dynamic = ["dependencies"]', 'dependencies = ["dep @ file:///a"]',
                          'dependencies = [1]', 'dependencies = [']:
                file.write_text("[project]\n" + value)
                self.assertEqual(metrics.dependencies(root), {"status": "unavailable"})
            file.write_text("[project]\ndependencies = []")
            result = metrics.dependencies(root)
            self.assertEqual(result["status"], "measured")
            self.assertEqual(result["requirements"], [])

    def test_only_direct_test_checks_count_and_class_level_skips_apply(self):
        tree = ast.parse("""
import unittest as ut
import pytest as pt

class Spec(ut.TestCase):
    def test_active(self): self.assertEqual(1, 1)
    def test_later(self): raise NotImplementedError

@ut.skip("future")
class TestLater:
    def test_ignored(self): assert True

async def test_async():
    with pt.raises(ValueError): await fetch()

def test_nested():
    def helper(): assert False
    helper()
""")
        self.assertEqual([(case["status"], case["assertion"]) for case in metrics.test_cases(tree)],
                         [("active", True), ("placeholder", False), ("skipped", True),
                          ("active", True), ("active", False)])

    def test_security_requires_resolved_api_and_specific_arguments(self):
        tree = ast.parse("""
from subprocess import run as execute
import httpx as client
import yaml
execute(value, shell=True)
execute("constant", shell=True)
execute(value, shell=False)
client.get(url, verify=False)
client.get(url)
yaml.safe_load(data)
yaml.unsafe_load(data)
custom.unsafe_load(data)
""")
        bindings = metrics.import_bindings(tree)
        self.assertEqual([metrics.security_kind(stmt.value, bindings) for stmt in tree.body[3:]],
                         ["dynamicShell", None, None, "disabledTlsVerification", None,
                          None, "unsafeYamlLoader", None])

    def test_type_only_reexports_and_standard_library_imports_do_not_inflate_fan_out(self):
        tree = ast.parse("""
import os.path
from .other import a, b
from api import public as public
if typing.TYPE_CHECKING:
    import type_only
else:
    import runtime as alias
import runtime
""")
        self.assertEqual(metrics.import_targets(tree), [".other", "runtime"])
