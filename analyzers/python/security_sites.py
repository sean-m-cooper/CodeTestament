"""Lexical API checks. Retain applicability and unresolved sites without source text."""
import ast

from async_bindings import Bindings, COMPREHENSIONS, DEFINITIONS, dotted

SHELL = {"subprocess." + name for name in ("call", "check_call", "check_output", "run", "Popen")}
IMPLICIT_SHELL = {"os.system", "os.popen", "asyncio.create_subprocess_shell"}
HTTP = {module + "." + name for module in ("requests", "httpx")
        for name in ("get", "post", "head", "delete", "patch", "put", "options", "request")}
HTTP.update({"httpx.stream", "httpx.Client", "httpx.AsyncClient"})
CATALOGUE = {**dict.fromkeys(SHELL | IMPLICIT_SHELL, "dynamicShell"),
             **dict.fromkeys(HTTP, "disabledTlsVerification"),
             **dict.fromkeys(("ssl.create_default_context", "ssl._create_unverified_context"), "unverifiedContext"),
             **dict.fromkeys(("yaml.load", "yaml.load_all", "yaml.safe_load", "yaml.safe_load_all",
                              "yaml.unsafe_load", "yaml.unsafe_load_all"), "unsafeYamlLoader")}


def argument(call, key, position=None):
    if position is not None and len(call.args) > position:
        return call.args[position]
    return next((item.value for item in call.keywords if item.arg == key), None)


def switch(call, key):
    value = argument(call, key)
    if isinstance(value, ast.Constant) and isinstance(value.value, bool):
        return value.value
    if value is not None or any(item.arg is None for item in call.keywords):
        return "unknown"
    return "omitted"


def assess(call, name, resolve):
    if name in HTTP:
        option = switch(call, "verify")
        if option == "unknown":
            return "unresolved", "dynamic-option"
        return ("flagged", "verify-false") if option is False else ("assessed", "verify-enabled-or-default")
    if name in SHELL | IMPLICIT_SHELL:
        option = switch(call, "shell") if name in SHELL else True
        if option == "unknown" or any(isinstance(a, ast.Starred) for a in call.args):
            return "unresolved", "dynamic-option"
        if name == "subprocess.Popen" and len(call.args) > 8:
            return "unresolved", "positional-option"
        if option is not True:
            return "assessed", "shell-disabled-or-default"
        key = "args" if name in SHELL else "command" if name == "os.system" else "cmd"
        command = argument(call, key, 0)
        if command is None:
            return "unresolved", "unknown-command"
        if isinstance(command, ast.Constant):
            return "assessed", "literal-command"
        return "flagged", "nonliteral-command"
    if name.startswith("ssl."):
        if name == "ssl._create_unverified_context":
            return "flagged", "unverified-context"
        return "assessed", "default-context"
    if name.startswith("yaml.unsafe_"):
        return "flagged", "unsafe-loader"
    if name.startswith("yaml.safe_"):
        return "assessed", "safe-loader"
    loader = argument(call, "Loader", 1)
    target = resolve(loader) if loader else None
    if target in {"yaml.SafeLoader", "yaml.CSafeLoader"}:
        return "assessed", "safe-loader"
    if target in {"yaml.UnsafeLoader", "yaml.CUnsafeLoader"}:
        return "flagged", "unsafe-loader"
    return "unresolved", "unknown-loader"


def sites(tree):
    # Avoid constructing a second scope tree for files without relevant imports.
    roots = {name.split(".")[0] for name in CATALOGUE}
    hints = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                if isinstance(node, ast.ImportFrom):
                    target, local = f"{node.module}.{alias.name}", alias.asname or alias.name
                else:
                    local = alias.asname or alias.name.split(".")[0]
                    target = alias.name if alias.asname else local
                if target.split(".")[0] in roots:
                    hints.setdefault(local, set()).add(target)
    if not hints:
        return []
    bindings = Bindings(tree)
    rows = []

    def walk(node, scope, shadowed):
        if isinstance(node, DEFINITIONS):
            # Headers run in the enclosing scope. The body owns its local imports.
            body = [node.body] if isinstance(node, ast.Lambda) else node.body
            for child in ast.iter_child_nodes(node):
                if child not in body:
                    walk(child, scope, shadowed)
            for child in body:
                walk(child, bindings.scopes.get(node), shadowed)
            return
        if isinstance(node, COMPREHENSIONS):
            shadowed = shadowed.union(n.id for g in node.generators for n in ast.walk(g.target)
                                      if isinstance(n, ast.Name))
        if isinstance(node, ast.Call):
            def resolve(expr):
                return bindings.resolve(expr, scope, shadowed=shadowed)[0] if scope else None
            name = resolve(node.func)
            if name in CATALOGUE:
                status, reason = assess(node, name, resolve)
            elif name is None:
                base, _, suffix = (dotted(node.func) or "").partition(".")
                candidates = {target + ("." + suffix if suffix else "") for target in hints.get(base, ())}
                name = next(iter(sorted(candidates & CATALOGUE.keys())), None)
                status, reason = "unresolved", "ambiguous-binding"
            if name in CATALOGUE:
                rows.append({"kind": CATALOGUE[name], "api": name, "status": status, "reason": reason,
                             "line": node.lineno, "column": node.col_offset})
        for child in ast.iter_child_nodes(node):
            walk(child, scope, shadowed)

    walk(tree, bindings.scopes[tree], frozenset())
    return sorted(rows, key=lambda row: (row["line"], row["column"]))
