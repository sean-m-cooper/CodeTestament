import ast
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import project_metrics as metrics


class ProjectMetricsTests(unittest.TestCase):
    def test_readme_requires_guidance_and_preserves_line_evidence(self):
        for line in ("# Installation\nA test client. 100% test coverage.", "pytest is supported",
                     "![Testing](https://ci.invalid/testing/badge.svg)", "[Installation](#)",
                     "<!-- run pytest -->", "A list of examples for testing contributions."):
            self.assertEqual(metrics.readme_signals(line), {"usage": None, "testing": None})
        for usage, tests in [("$ python -m pip install lib", "Run pytest to check changes"),
                             ("[Quick start](guide.md)", "[Contributing](CONTRIBUTING.md)"),
                             ("See ``docs/intro/install.txt``", "`Testing <tests.rst>`_"),
                             (">>> import lib", "python -m unittest discover")]:
            result = metrics.readme_signals(f"{usage}\n\n{tests}")
            self.assertEqual(result["usage"]["line"], 1)
            self.assertEqual(result["testing"]["line"], 3)
        self.assertEqual(metrics.readme_signals("```python\nimport lib\n```")["usage"]["line"], 2)

    def test_rst_examples_preserve_first_import_and_end_on_dedent(self):
        for directive in ("code:: py", "code-block:: python", "sourcecode:: Python3"):
            text = f"Example\n\n.. {directive}\n   :linenos:\n\n   # Client\n   import lib\n\nRun pytest to check changes."
            result = metrics.readme_signals(text)
            self.assertEqual(result["usage"], {"kind": "command", "line": 7})
            self.assertEqual(result["testing"], {"kind": "command", "line": 9})
        for sample in (".. code:: python\n\n    pass\n\nfrom the introduction",
                       ".. code-block:: text\n\n    import lib", ".. code:: python\n    import lib",
                       ".. code-block:: python\n    :caption: import lib\n\n    pass",
                       ".. hidden\n\n    .. code:: python\n\n        import lib",
                       "~~~text\n.. code:: python\n\n   import lib\n~~~"):
            self.assertIsNone(metrics.readme_signals(sample)["usage"], sample)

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
    def test_active(self): self.assertEqual(value, 1)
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
                         [("active", True), ("placeholder", False), ("skipped", False),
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
        rows = metrics.sites(tree)
        self.assertEqual([r["kind"] for r in rows if r["status"] == "flagged"],
                         ["dynamicShell", "disabledTlsVerification", "unsafeYamlLoader"])
        self.assertEqual(len(rows), 7)

    def test_scoped_imports_unknown_options_and_shadowing(self):
        tree = ast.parse("""
import requests
def other(requests):
    requests.get(url, verify=False)
def load():
    from httpx import get as fetch
    fetch(url, verify=False)
    requests.get(url, verify=False)
    requests.post(url, **options)
    requests.get(url, verify=flag)
    return [requests.get(url) for requests in items]
""")
        self.assertEqual([r["status"] for r in metrics.sites(tree)],
                         ["unresolved", "flagged", "flagged", "unresolved", "unresolved", "unresolved"])

    def test_catalogue_distinguishes_safe_explicit_and_unknown_loaders(self):
        tree = ast.parse("""
import yaml
import ssl
import os
from asyncio import create_subprocess_shell
yaml.load(data, Loader=yaml.SafeLoader)
yaml.load(data, Loader=custom)
yaml.load(data, Loader=yaml.UnsafeLoader)
ssl.create_default_context()
ssl._create_unverified_context()
os.system(command)
create_subprocess_shell("fixed")
""")
        self.assertEqual([r["status"] for r in metrics.sites(tree)],
                         ["assessed", "unresolved", "flagged", "assessed", "flagged", "flagged", "assessed"])

    def test_marker_validation_and_url_path_are_distinct_from_vcs_revision(self):
        with self.assertRaises(ValueError):
            metrics.requirement("example>=1; invalid-marker")
        self.assertEqual(metrics.requirement("one @ https://example.org/pkg@" + "a"*40)["kind"], "mutable-url")
        self.assertEqual(metrics.requirement("one @ https://example.org/pkg?x=1&sha256=" + "a"*64)["kind"], "mutable-url")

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

    def test_poetry_and_pylock_only_use_unique_unconditional_records(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "pyproject.toml").write_text('[project]\ndependencies=["foo>=2"]')
            def check(filename, content, state, public=False):
                (root / filename).write_text(content)
                report = metrics.dependencies(root)
                row = report["requirements"][0]
                self.assertEqual(row["match"], state, report)
                self.assertEqual(row["pypi"], public)
                return report["lock"]
            poetry = '[[package]]\nname="Foo"\nversion="2.1"\noptional=false\ngroups=["main"]\n'
            meta = '[metadata]\nlock-version="2.1"\n'
            for entry in [poetry + 'markers="x"\n', poetry.replace('main', 'dev'), poetry + poetry,
                          poetry.replace('false', 'true'), poetry + 'source={type="git",url="https://example.org"}\n']:
                check('poetry.lock', entry + meta, "ambiguous")
            check('poetry.lock', poetry + meta, "compatible")
            check('poetry.lock', poetry + meta.replace('2.1', '2.0'), "not-locked")
            (root / 'poetry.lock').unlink()
            base = 'lock-version="1.0"\n'
            wheel = '[[packages]]\nname="foo"\nversion="1"\nwheels=[{name="foo.whl",hashes={sha256="' + "e"*64 + '"}}]\n'
            check('pylock.toml', base + wheel, "incompatible")
            check('pylock.toml', base + wheel + 'index="https://pypi.org/simple/"', "incompatible", True)
            check('pylock.toml', base + wheel + 'index="https://private.invalid/simple"', "incompatible")
            for extra in ['marker="x"', 'archive={}', 'vcs={}', 'directory={}', wheel]:
                check('pylock.toml', base + wheel + extra, "ambiguous")
            for invalid in ['bad', base + 'environments=["x"]\n' + wheel, base + wheel.replace('hashes', 'unknown')]:
                self.assertEqual(check('pylock.toml', invalid, "not-locked")["status"], "unavailable")
            self.assertEqual(check('poetry.lock', poetry + meta, "not-locked")["reason"], "multiple-lockfiles")
