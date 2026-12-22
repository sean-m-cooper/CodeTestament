import ast
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import testing_signals as signals


def collect(source, helpers=None, filename="tests/test_cases.py"):
    index = signals.TestInventory()
    rows = index.index(ast.parse(source), filename)
    for path, body in (helpers or {}).items():
        index.index(ast.parse(body), path)
    index.resolve()
    return {r["member"]: r for r in rows}


class TestingSignalsTests(unittest.TestCase):
    def test_fixture_disabled_class_constructor_and_local_testcase(self):
        rows = collect("""
import pytest as pt
from unittest import TestCase as Base
@pt.fixture
def test_factory(): return object()
class TestDisabled:
    __test__ = False
    def test_case(self): pass
class TestHelper:
    def __init__(self): pass
    def test_case(self): pass
class Parent(Base): pass
class Child(Parent):
    def test_real(self): self.assertEqual(result, 4)
""")
        self.assertEqual(list(rows), ["Child.test_real"])
        self.assertEqual(collect("def test_util(): pass", filename="tests/conftest.py"), {})
        self.assertEqual(collect("__test__ = False\ndef test_a(): pass"), {})

    def test_conditional_and_literal_skips(self):
        rows = collect("""
import pytest
import unittest
@pytest.mark.skipif(False, reason="never")
def test_a(): assert ok
@unittest.skipUnless(True, "enabled")
def test_b(): assert ok
@unittest.skipIf(condition, "dynamic")
def test_c(): assert ok
@pytest.mark.skipif(True, reason="always")
def test_d(): assert ok
def test_e(): pytest.skip("later")
""")
        self.assertEqual([r["status"] for r in rows.values()], ["active", "active", "conditional", "skipped", "skipped"])
        self.assertEqual(collect("import pytest\npytestmark = pytest.mark.skip\ndef test_a(): pass")["test_a"]["status"], "skipped")

    def test_trivial_checks_and_unreachable_bodies(self):
        rows = collect("""
def test_true(): assert True
def test_compare(): assert value == value
def test_tuple(): assert (actual, expected)
def test_literal(): assert 1 == 1
def test_dead():
    return
    assert actual
def test_unused():
    def check(): assert result
    run()
def test_self(self): self.assertEqual(1, 1)
""")
        self.assertTrue(all(r["check"] == "none" for r in rows.values()))
        self.assertEqual(rows["test_self"]["status"], "placeholder")
        self.assertEqual(rows["test_true"]["status"], "placeholder")

    def test_context_manager_mock_and_browser_checks(self):
        rows = collect("""
from pytest import raises as expect_error
def test_context():
    with expect_error(ValueError): parse()
def test_bare(): expect_error(ValueError)
def test_mock(): client.send.assert_called_once_with(payload)
class TestPage:
    def test_action(self): self.expect(row).to_have_text("ready")
""")
        self.assertEqual([r["check"] for r in rows.values()], ["direct", "none", "direct", "direct"])

    def test_delegation_stays_bounded_and_uses_only_resolved_selected_helpers(self):
        rows = collect("""
from .helpers import check as verify
def test_import(): verify(value)
def test_shadow(verify): verify(value)
def test_local():
    def check(): assert x
    check()
def test_nested_uninvoked():
    def check(): assert x
    run()
def test_cycle(): loop()
def loop(): loop()
def test_deep(): first()
def first(): second()
def second(): third()
def third(): assert ok
def test_name(): assert_nothing()
def assert_nothing(): run()
class TestClass:
    def _verify(self): assert self.result
    def test_verify(self): self._verify()
""", {"tests/helpers.py": "from .details import check_detail\ndef check(v): check_detail(v)",
      "tests/details.py": "def check_detail(v): assert v"})
        self.assertEqual({k for k, row in rows.items() if row["assertion"]},
                         {"test_import", "test_local", "TestClass.test_verify"})
        self.assertEqual(rows["test_import"]["helper"], {"file": "tests/details.py", "line": 1, "member": "check_detail"})

    def test_relative_package_guard_requires_assertion_context(self):
        rows = collect("""
from . import assert_output, parse
def test_guard(): assert_output(data)
def test_parse(): parse(data)
""", {"tests/__init__.py": "def assert_output(x): parse(x)\ndef parse(x):\n    if x: raise ValueError"})
        self.assertEqual(rows["test_guard"]["check"], "delegated")
        self.assertEqual(rows["test_parse"]["check"], "none")
