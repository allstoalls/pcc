"""Measure direct uses of top-level from-imports in a frozen worker plan.

This is a shadow analysis. No result authorizes replacing a live import.
Even an unmodified spelling can refer to another value after a callback,
deserialization, an extension call, or a write through a namespace alias.
Rows count syntactic call sites, including shadows and unreachable code.
"""
from __future__ import annotations

import argparse
import ast
from collections import Counter, defaultdict
from dataclasses import dataclass, field
import hashlib
from importlib.util import resolve_name
import json
from pathlib import Path


def read_sources(manifest, expected):
    from pcc.frontends.python.pipeline_frontend_workers import read_worker_manifest

    plan = read_worker_manifest(str(manifest))
    if plan["job_kind"] != "codegen" or expected < 1 or len(plan["module_names"]) != expected:
        raise ValueError("expected a complete codegen module plan")
    sources = {}
    for name, source in zip(plan["module_names"], plan["src_paths"], strict=True):
        if not name or name in sources:
            raise ValueError("ambiguous module name")
        path = Path(source)
        sources[name] = (path.read_bytes().decode("utf-8"), path.name == "__init__.py")
    return sources


@dataclass
class Facts:
    imports: dict = field(default_factory=dict)
    definitions: dict = field(default_factory=dict)
    edges: set = field(default_factory=set)
    hazards: set = field(default_factory=set)
    assignments: Counter = field(default_factory=Counter)
    calls: Counter = field(default_factory=Counter)
    keywords: Counter = field(default_factory=Counter)
    escaped: set = field(default_factory=set)
    mutations: set = field(default_factory=set)


def _origin(node, package):
    name = node.module or ""
    if not node.level:
        return name
    try:
        return resolve_name("." * node.level + name, package)
    except ImportError:
        return ""


def _scan(name, text, package):
    tree = ast.parse(text, filename=name)
    info = Facts()
    aliases = defaultdict(set)
    direct = set(tree.body)
    # Only count an unconditional, top-level from-import. A second import
    # into the same name blocks attribution to a single provider.
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module != "__future__":
            for alias in node.names:
                if alias.name != "*":
                    info.imports.setdefault(alias.asname or alias.name,
                                            (_origin(node, package), alias.name))
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            kind = "class" if isinstance(node, ast.ClassDef) else "function"
            info.definitions[node.name] = "decorated" if node.decorator_list else kind

    # Count same-spelling locals conservatively. This includes nested
    # scopes, match captures, parameters and exception targets.
    receivers = set()
    uses = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            origin = _origin(node, package) if isinstance(node, ast.ImportFrom) else ""
            if origin:
                info.edges.add(origin)
            for alias in node.names:
                if alias.name == "*":
                    info.hazards.add("namespace")
                    continue
                imported = alias.name if not origin else origin + "." + alias.name
                info.edges.add(imported)
                local = alias.asname or alias.name.split(".")[0]
                info.assignments[local] += 1
                aliases[local].add(imported if alias.asname or origin else local)
                if imported == "sys.modules":
                    info.hazards.add("registry")
                if imported in {"builtins.globals", "builtins.locals", "builtins.vars",
                                "builtins.eval", "builtins.exec"}:
                    info.hazards.add("namespace")
                if imported in {"builtins.__import__", "importlib.import_module", "importlib.reload"}:
                    info.hazards.add("dynamic_import")
                if imported in {"builtins.setattr", "builtins.delattr"}:
                    info.hazards.add("dynamic_attribute")
                if node not in direct:
                    info.hazards.add("nested_import")
        elif isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef, ast.ExceptHandler)):
            if node.name:
                info.assignments[node.name] += 1
        elif isinstance(node, ast.arg):
            info.assignments[node.arg] += 1
        elif isinstance(node, (ast.TypeVar, ast.TypeVarTuple, ast.ParamSpec)):
            info.assignments[node.name] += 1
        elif isinstance(node, (ast.MatchAs, ast.MatchStar, ast.MatchMapping)):
            target = node.rest if isinstance(node, ast.MatchMapping) else node.name
            if target:
                info.assignments[target] += 1
        elif isinstance(node, ast.Name):
            if isinstance(node.ctx, ast.Load):
                uses.append(node)
                if node.id in {"globals", "vars", "locals", "exec", "eval"}:
                    info.hazards.add("namespace")
                if node.id in {"__import__", "reload", "import_module"}:
                    info.hazards.add("dynamic_import")
            else:
                info.assignments[node.id] += 1
        elif isinstance(node, ast.Attribute):
            if node.attr != "__dict__":
                receivers.add(node.value)
            if isinstance(node.ctx, ast.Load):
                uses.append(node)
            if isinstance(node.ctx, (ast.Store, ast.Del)):
                info.mutations.add(node.attr)
            if node.attr == "modules":
                info.hazards.add("registry")
            if node.attr in {"__dict__", "__globals__", "f_globals", "f_locals"}:
                info.hazards.add("namespace")
            if node.attr in {"__import__", "reload", "import_module"}:
                info.hazards.add("dynamic_import")
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            callee = node.func.id
            if callee in info.imports:
                info.calls[callee] += 1
                info.keywords[callee] += bool(node.keywords)
            if callee in {"setattr", "delattr"}:
                if (len(node.args) >= 2 and isinstance(node.args[1], ast.Constant)
                        and isinstance(node.args[1].value, str)):
                    info.mutations.add(node.args[1].value)
                else:
                    info.hazards.add("dynamic_attribute")
    # Resolve aliases after scanning the whole module. A use in a function
    # body can precede the import in AST walk order. Passing pkg.submodule
    # as a value also exposes it, even without a direct submodule alias.
    for node in uses:
        if node in receivers:
            continue
        tail = ""
        while isinstance(node, ast.Attribute):
            tail = "." + node.attr + tail
            node = node.value
        if isinstance(node, ast.Name):
            for origin in aliases.get(node.id, ()):
                info.escaped.add(origin + tail)
    return info


def _cyclic(graph):
    """Conservatively include lazy imports when finding cycles."""
    cyclic = set()
    for name in graph:
        visited = set()
        pending = list(graph[name])
        while pending:
            target = pending.pop()
            if target == name:
                cyclic.add(name)
                break
            if target not in visited:
                visited.add(target)
                pending.extend(graph[target] - visited)
    return cyclic


def analyze(sources):
    """List direct identifier calls and the visible obstacles to specialization."""
    modules = {}
    hazards = defaultdict(list)
    digest = hashlib.sha256()
    for name in sorted(sources):
        text, is_package = sources[name]
        digest.update(name.encode() + b"\0" + bytes([is_package]) + hashlib.sha256(text.encode()).digest())
        info = _scan(name, text, name if is_package else name.rpartition(".")[0])
        modules[name] = info
        for key in sorted(info.hazards):
            hazards[key].append(name)

    cycles = _cyclic({k: v.edges & modules.keys() for k, v in modules.items()})
    escaped = set().union(*(m.escaped for m in modules.values())) & modules.keys()
    mutations = set().union(*(m.mutations for m in modules.values()))
    rows = []
    for module, consumer in modules.items():
        for local, calls in sorted(consumer.calls.items()):
            owner, name = consumer.imports[local]
            provider = modules.get(owner)
            kind = provider.definitions.get(name, "unresolved") if provider else "unresolved"
            reasons = set()
            for side, mod, symbol in (("consumer", consumer, local), ("provider", provider, name)):
                if mod is None:
                    continue
                if mod.assignments[symbol] > 1:
                    reasons.add(side + "_write")
                if "namespace" in mod.hazards:
                    reasons.add(side + "_namespace")
            if kind not in ("function", "class"):
                reasons.add(kind)
            if module in cycles or owner in cycles:
                reasons.add("import_cycle")
            if module in escaped or owner in escaped:
                reasons.add("module_escape")
            # Over-count writes to unrelated objects of unknown type.
            if name in mutations or local in mutations:
                reasons.add("attribute_write")
            rows.append(dict(module=module, local=local, provider=owner, name=name,
                             kind=kind, calls=calls, keyword_calls=consumer.keywords[local],
                             blockers=sorted(reasons)))
    return {
        "schema": "pcc.import-binding-census.v1",
        "policy": "retain_live_lookup",
        "modules": len(modules),
        "source_sha256": digest.hexdigest(),
        "sites": sum(row["calls"] for row in rows),
        "locally_unwritten_sites": sum(row["calls"] for row in rows if not row["blockers"]),
        "cycles": sorted(cycles),
        "escaped": sorted(escaped),
        "hazards": dict(hazards),
        "rows": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--modules", type=int, required=True)
    args = parser.parse_args()
    print(json.dumps(analyze(read_sources(args.manifest, args.modules)), sort_keys=True))


if __name__ == "__main__":
    main()
