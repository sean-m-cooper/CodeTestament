"""Offline declaration and lock observations. Do not execute build files or retain URLs."""
from collections import defaultdict
from configparser import ConfigParser, Error as ConfigError
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
import tomllib
from urllib.parse import urlsplit

from duplication import digest
from source_facts import linked, MAX_FILE_BYTES

# Pure Python wheel, also available to the isolated (-I -S) packaged interpreter.
sys.path.insert(0, str(Path(__file__).with_name("packaging-25.0-py3-none-any.whl")))
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
from packaging.version import Version


def read(path):
    if linked(path) or not path.is_file() or path.stat().st_size > MAX_FILE_BYTES:
        raise ValueError("Unsupported dependency input")
    return path.read_text(encoding="utf-8-sig")


def reference(req):
    if req.url is None:
        return "constrained" if req.specifier else "unconstrained"
    url = urlsplit(req.url)
    if not url.hostname or not url.path or any(c.isspace() for c in req.url):
        raise ValueError("Invalid direct reference")
    if url.scheme in ("http", "git+http"):
        return "insecure-url"
    if url.scheme in ("git+https", "git+ssh"):
        pinned = re.search(r"@[a-fA-F0-9]{40}$", url.path)
    elif url.scheme == "https":
        pinned = re.fullmatch(r"sha256=[a-fA-F0-9]{64}", url.fragment)
    else:
        raise ValueError("Unsupported reference")
    return "immutable-url" if pinned else "mutable-url"


def requirement(text):
    req = Requirement(text)
    return {"name": canonicalize_name(req.name), "kind": reference(req)}


def declarations(root):
    pyproject = root / "pyproject.toml"
    cfg = root / "setup.cfg"
    if pyproject.exists() or linked(pyproject):
        text = read(pyproject)
        data = tomllib.loads(text)
        project = data.get("project")
        if project is None and "dependency-groups" in data and not cfg.exists():
            project = {}
        if project is not None:
            if not isinstance(project, dict) or "dependencies" in project.get("dynamic", []):
                raise ValueError("Dynamic dependencies")
            return (pyproject.name, text, project.get("dependencies", []),
                    project.get("optional-dependencies", {}), data.get("dependency-groups", {}),
                    data.get("build-system", {}).get("requires", []))
        if not cfg.exists():
            raise ValueError("Unsupported project metadata")
    if not cfg.exists() and not linked(cfg):
        return None
    text = read(cfg)
    parser = ConfigParser(interpolation=None)
    parser.read_string(text)
    if parser.defaults() or "options" not in parser or "install_requires" not in parser["options"]:
        raise ValueError("Unsupported setup.cfg")
    def lines(value):
        return [line.strip() for line in value.splitlines() if line.strip()]
    return (cfg.name, text, lines(parser["options"]["install_requires"]),
            {key: lines(value) for key, value in parser["options.extras_require"].items()}
            if "options.extras_require" in parser else {}, {}, [])


def group_rows(runtime, extras, groups, builds):
    if not isinstance(extras, dict) or not isinstance(groups, dict):
        raise ValueError("Unsupported dependency groups")
    for scope, entries in (("runtime", {"": runtime}), ("extra", extras),
                           ("group", groups), ("build", {"": builds})):
        for group, items in sorted(entries.items()):
            if not isinstance(items, list):
                raise ValueError("Unsupported dependency group")
            for item in items:
                if scope == "group" and isinstance(item, dict) and set(item) == {"include-group"}:
                    if item["include-group"] not in groups:
                        raise ValueError("Unknown dependency group")
                    yield scope, group, None, item["include-group"]
                elif isinstance(item, str):
                    yield scope, group, Requirement(item), None
                else:
                    raise ValueError("Invalid declaration")


LOCK_FILES = ("uv.lock", "poetry.lock", "pylock.toml")


def lock_packages(file, lock):
    """Only consume layouts with known group and marker semantics."""
    if file == "uv.lock":
        if type(lock.get("version")) is not int or lock["version"] != 1:
            raise ValueError("Unsupported uv lock")
    elif file == "poetry.lock":
        if lock["metadata"]["lock-version"] != "2.1":
            raise ValueError("Unsupported Poetry lock")
    elif lock.get("lock-version") != "1.0" or "environments" in lock:
        raise ValueError("Unsupported or environment-specific pylock")
    packages = lock["packages" if file == "pylock.toml" else "package"]
    if not isinstance(packages, list):
        raise ValueError("Unsupported lock inventory")
    return packages


def lock_source(file, pkg):
    """Return eligibility and explicit registry provenance independently."""
    if file == "uv.lock":
        source = pkg["source"]
        registry = source.get("registry") if set(source) == {"registry"} else None
        return bool(registry) and not pkg.get("resolution-markers"), registry
    if file == "poetry.lock":
        groups = pkg.get("groups")
        if (not isinstance(groups, list) or "main" not in groups or pkg.get("optional") is not False
                or "markers" in pkg or "marker" in pkg):
            return False, None
        if "source" not in pkg:
            return True, None
        source = pkg["source"]
        return source.get("type") in ("legacy", "index") and bool(source.get("url")), source.get("url")
    if any(key in pkg for key in ("marker", "vcs", "directory", "archive")):
        return False, None
    wheels, sdist = pkg.get("wheels", []), pkg.get("sdist")
    if not isinstance(wheels, list):
        raise ValueError("Invalid locked wheel inventory")
    artifacts = [*wheels, *([sdist] if sdist is not None else [])]
    for item in artifacts:
        if (not isinstance(item, dict) or not any(item.get(k) for k in ("name", "url", "path"))
                or not isinstance(item.get("hashes"), dict) or not item["hashes"]):
            raise ValueError("Invalid locked artifact")
    return bool(artifacts), pkg.get("index")


def lock_inventory(root):
    paths = [root / file for file in LOCK_FILES if (root / file).exists() or linked(root / file)]
    if not paths:
        return {"status": "missing"}, {}
    if len(paths) != 1:
        return {"status": "unavailable", "reason": "multiple-lockfiles"}, {}
    path = paths[0]
    try:
        text = read(path)
        packages = lock_packages(path.name, tomllib.loads(text))
        by_name = defaultdict(list)
        for pkg in packages:
            name = canonicalize_name(pkg["name"], validate=True)
            version = str(Version(pkg["version"])) if "version" in pkg else None
            eligible, registry = lock_source(path.name, pkg)
            if registry is not None and (not isinstance(registry, str) or not urlsplit(registry).hostname):
                raise ValueError("Invalid registry")
            public = bool(registry and registry.rstrip("/") == "https://pypi.org/simple")
            by_name[name].append((version, public, eligible))
        return {"status": "measured", "file": path.name, "sha256": digest(text), "records": len(packages)}, by_name
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return {"status": "unavailable", "reason": "unsupported-or-unreadable"}, {}


def match(req, records):
    if req.marker:
        return "conditional", None, False
    if req.url:
        return "direct-reference", None, False
    if not records:
        return "not-locked", None, False
    if len(records) != 1:
        return "ambiguous", None, False
    version, public, eligible = records[0]
    if not version or not eligible:
        return "ambiguous", None, False
    if not req.specifier:
        return "unconstrained", version, public
    valid = req.specifier.contains(version, prereleases=True)
    return "compatible" if valid else "incompatible", version, public


def advisory_snapshot(file):
    if not file:
        return None, {}
    try:
        text = read(Path(file))
        obj = json.loads(text)
        if obj["schemaVersion"] != 1 or obj["ecosystem"] != "PyPI" or not isinstance(obj["packages"], list):
            raise ValueError()
        stamp = datetime.strptime(obj["asOfUtc"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        if stamp > datetime.now(timezone.utc) or stamp.strftime("%Y-%m-%dT%H:%M:%SZ") != obj["asOfUtc"]:
            raise ValueError()
        items = {}
        for item in obj["packages"]:
            key = canonicalize_name(item["name"], validate=True), str(Version(item["version"]))
            ids = item["ids"]
            if (key in items or not isinstance(ids, list) or len(set(ids)) != len(ids)
                    or not all(re.fullmatch(r"[a-zA-Z0-9_.-]{1,128}", value) for value in ids)):
                raise ValueError()
            items[key] = sorted(ids)
        return {"sha256": digest(text), "asOfUtc": obj["asOfUtc"]}, items
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        raise ValueError("Invalid or unreadable dated PyPI advisory snapshot") from None


def dependencies(root, advisory_file=None):
    receipt, advisories = advisory_snapshot(advisory_file)
    try:
        source = declarations(root)
        if source is None:
            return {"status": "missing"}
        file, text, *groups = source
        lock, by_name = lock_inventory(root)
        rows, includes = [], []
        for scope, group, req, included in group_rows(*groups):
            if included is not None:
                includes.append({"group": group, "includes": included})
                continue
            name = canonicalize_name(req.name)
            state, version, public = match(req, by_name.get(name))
            rows.append({"name": name, "kind": reference(req), "scope": scope, "group": group,
                         "marker": str(req.marker) if req.marker else None,
                         "specifier": str(req.specifier), "match": state, "version": version,
                         "pypi": public, "advisories": advisories.get((name, version)) if public else None})
        return {"status": "measured", "file": file, "sha256": digest(text), "requirements": rows,
                "includes": includes, "lock": lock, "snapshot": receipt}
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ConfigError, RecursionError):
        return {"status": "unavailable"}
