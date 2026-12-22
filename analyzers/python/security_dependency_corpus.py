"""Measure rule applicability on the pinned Python scorecards. Read-only, offline."""
import ast
from collections import Counter
from configparser import ConfigParser
import json
from pathlib import Path
import re
import subprocess
import sys
import tomllib

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from duplication import read_verified
from project_metrics import dependencies, requirement
from source_selection import import_bindings, resolve


def family(name):
    """Frozen 0.16.0 API spellings, including calls that do not generate a finding."""
    if name in {"subprocess.run", "subprocess.call", "subprocess.Popen",
                "subprocess.check_call", "subprocess.check_output"}:
        return "shell"
    if name and re.fullmatch(r"(?:requests|httpx)\.(?:get|post|put|patch|delete|head|options|request|stream|Client|AsyncClient)", name):
        return "tls"
    if name == "yaml.unsafe_load":
        return "yaml"


def count_calls(repo, project):
    kinds, modes, findings = Counter(), Counter(), Counter()
    for module in project["modules"]:
        tree = ast.parse(read_verified(repo, {"file": module["file"], "contentSha256": module["sha256"]}))
        bindings = import_bindings(tree)
        sites = []
        recorded = {(s["line"], s["column"]): s["kind"] for s in module["security"]}
        for call in (n for n in ast.walk(tree) if isinstance(n, ast.Call)):
            name = resolve(call.func, bindings)
            group = family(name)
            # The old classifier recorded only findings. Replay those exact positions.
            kind = recorded.get((call.lineno, call.col_offset))
            if kind:
                assert group, "Catalogue changed"
                sites.append({"kind": kind, "line": call.lineno, "column": call.col_offset})
                findings[kind] += 1
            if group:
                kinds[name] += 1
                flag = {"shell": "shell", "tls": "verify"}.get(group)
                keywords = {item.arg: item.value for item in call.keywords}
                if group == 'yaml' or kind:
                    mode = 'flagged'
                elif flag in keywords:
                    option = keywords[flag]
                    if isinstance(option, ast.Constant) and isinstance(option.value, bool):
                        mode = 'explicit-' + str(option.value).lower()
                    else:
                        mode = 'expression'
                elif None in keywords:
                    mode = 'unpacked'
                else:
                    mode = 'omitted'
                modes[group + '/' + mode] += 1
        assert module["security"] == sites
    return dict(kinds), dict(modes), dict(findings)


def inventory(repo, project):
    old = project["dependencies"]
    current = dependencies(repo)
    if old["status"] == "measured":
        assert old["sha256"] == current["sha256"]
        assert old["requirements"] == [{"name": r["name"], "kind": r["kind"]}
                                       for r in current["requirements"] if r["scope"] == "runtime"]
    else:
        assert old["status"] == "missing" and not (repo / "pyproject.toml").exists()
    pyproject = repo / 'pyproject.toml'
    if pyproject.is_file():
        data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
        direct = data["project"]["dependencies"]
        extras = data["project"].get("optional-dependencies", {})
        groups = data.get("dependency-groups", {})
        builds = data.get("build-system", {}).get("requires", [])
    else:
        cfg = ConfigParser(interpolation=None)
        with (repo / 'setup.cfg').open(encoding='utf-8') as f:
            cfg.read_file(f)
        direct = cfg["options"]["install_requires"].strip().splitlines()
        extras = {key: value.strip().splitlines() for key, value in cfg["options.extras_require"].items()}
        groups, builds = {}, []
    direct_kinds = Counter(requirement(item)['kind'] for item in direct)
    lock = repo / 'uv.lock'
    locked = tomllib.loads(lock.read_text(encoding="utf-8"))["package"] if lock.is_file() else []
    return dict(runtime=len(direct), kinds=dict(direct_kinds), extras=sum(map(len,extras.values())),
                groups=sum(map(len,groups.values())), build=len(builds), uvLockRecords=len(locked))


def study(clones, evidence):
    samples = json.loads((HERE.parents[1] / 'shared/calibration/corpus/python-selection.json').read_bytes())["samples"]
    audit_id = None
    seen = set()
    for item in samples:
        repo = (clones / item["repository"]).resolve()
        def git(*args):
            return subprocess.check_output(["git", *args], cwd=repo, text=True).strip()
        assert git("rev-parse", "HEAD") == item["revision"] and not git("status","--porcelain")
        report = json.loads((evidence / (item["id"] + ".json")).read_bytes())
        assert report["tool"] == {"name": "CodeTestament.Python", "version": "0.16.0", "ecosystem": "python"}
        analysis = report["analysis"]
        assert analysis["status"] == "complete" and analysis["ruleset"] == "python-scoped-nine-v1"
        assert Path(report["subject"]["root"]).resolve() == repo
        audit_id = audit_id or analysis["auditId"]
        assert analysis["auditId"] == audit_id and analysis["runId"] not in seen
        seen.add(analysis["runId"])
        dims = report["dimensions"]
        project = dims["architecture"]["projectMetrics"]
        assert project["runId"] == analysis["runId"] and project["auditId"] == audit_id
        selection = dims["codeQuality"]["sourceFacts"]["selection"]
        assert selection["options"]["include"] == [*item["include"], "tests/**"]
        assert selection["options"]["productionPaths"] == item["productionPaths"]
        assert selection["options"]["exclude"] == (["tests/test_runner_apps/tagged/tests_syntax_error.py"]
                                                   if item["id"] == "django" else [])
        assert [(m["file"], m["sha256"]) for m in project["modules"]] == [
            (f["file"], f["contentSha256"]) for f in selection["files"]
            if f["category"] == "production" and f["disposition"] == "analyzed"
        ]
        calls, modes, findings = count_calls(repo, project)
        print(json.dumps(dict(id=item["id"], run=report["analysis"]["runId"], modules=len(project["modules"]),
                              calls=calls, modes=modes, findings=findings, dependencyCounts=inventory(repo, project))))


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 3:
        sys.exit("Use Python 3.12 without -O and supply the clone parent and validated evidence directory.")
    study(Path(sys.argv[1]), Path(sys.argv[2]))
