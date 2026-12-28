"""Expand the installed py.extension_module calls of stock NumPy 2.4.4.

The complete Darwin scalar build selects the Accelerate LP64 interface.
Meson's suffix is only a key into the existing object graph. The PCC site
always uses its own extension ABI.
"""
from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path
import re

from scripts.numpy_source_frontier import inventory_digest

RULES = (
    "meson.build", "numpy/meson.build", "numpy/_core/meson.build",
    "numpy/fft/meson.build", "numpy/linalg/meson.build", "numpy/random/meson.build",
)
RULES_SHA256 = "89ad6a47d1cbcec69f71eca17383ed240447d3647d198496cc5f5766c549880d"
ACCELERATE = ("-framework", "Accelerate")
_PROVIDER_FLAGS = {"-DACCELERATE_NEW_LAPACK", "-DHAVE_CBLAS", "-DBLAS_SYMBOL_SUFFIX=$NEWLAPACK"}
_EXTENSION = re.compile(
    r"^(?P<indent> *)py\.extension_module\((?P<name>[^,\n]+),\n(?P<body>.*?)^(?P=indent)\)$",
    re.MULTILINE | re.DOTALL,
)


def _names(text, call):
    """Read a literal name or the name column of the enclosing foreach table."""
    expression = call["name"]
    if not call["indent"]:
        return [ast.literal_eval(expression)]
    header = text[:call.start()].splitlines()[-1]
    loop = re.fullmatch(r"foreach (\w+): (\w+)", header)
    if not loop or expression != loop[1] + "[0]":
        raise ValueError("unexpected NumPy extension loop")
    table = re.search(r"^" + loop[2] + r" = (\[.*?^\])$", text[:call.start()], re.M | re.S)
    if not table:
        raise ValueError("missing NumPy extension table")
    # Stock rows also contain Meson calls such as fs.copyfile(). Only the
    # first element is a name. Never evaluate source or execute a generator.
    rows = ast.parse(table[1], mode="eval").body
    return [ast.literal_eval(row.elts[0]) for row in rows.elts]


def source_plan(source):
    """Return installed module paths and dependencies in source order."""
    rules = {}
    for name in RULES:
        path = source / name
        if path.resolve() != path or not path.is_file():
            raise ValueError(f"missing or indirect NumPy extension rule: {name}")
        rules[name] = path.read_bytes()
    if inventory_digest({n: hashlib.sha256(b).hexdigest() for n, b in rules.items()}) != RULES_SHA256:
        raise ValueError("changed NumPy extension rules")
    modules = {}
    subdirs = re.findall(r"^subdir\('(\w+)'\)$", rules["numpy/meson.build"].decode(), re.M)
    for directory in subdirs:
        package = "numpy/" + directory
        text = rules[package + "/meson.build"].decode()
        calls = list(_EXTENSION.finditer(text))
        if not calls or len(calls) != text.count("py.extension_module("):
            raise ValueError(f"incomplete NumPy extension declarations: {package}")
        for call in calls:
            body = call["body"]
            if "install: true," not in body or f"subdir: '{package}'," not in body:
                raise ValueError(f"unexpected NumPy installation directory: {package}")
            dependencies, = re.findall(r"^ +dependencies: (.+),$", body, re.M)
            libraries = re.findall(r"\b(?:blas|lapack)_dep\b", dependencies)
            for name in _names(text, call):
                module = f"{package}/{name}"
                if not re.fullmatch(r"\w+", name) or module in modules:
                    raise ValueError(f"invalid or duplicate NumPy extension: {module}")
                modules[module] = tuple(libraries)
    return modules


def link_plan(build):
    """Combine the source inventory with the configured suffix and object edges."""
    from scripts.numpy_head_gate import _collect_object_closure, _ninja_edges

    modules = source_plan(build.parents[2])
    edges = _ninja_edges(build / "build.ninja")
    targets = {path for path in edges if path.endswith(".so")}
    suffixes = {path[path.index("."):] for path in targets}
    if len(suffixes) != 1:
        raise ValueError("missing or inconsistent NumPy extension suffix")
    suffix, = suffixes
    if not re.fullmatch(r"\.[\w-]+\.so", suffix) or targets != {key + suffix for key in modules}:
        raise ValueError("Ninja extension targets differ from NumPy source")
    links = {}
    for module, libraries in modules.items():
        target = module + suffix
        outputs = _collect_object_closure(target, edges)
        if not outputs:
            raise ValueError(f"empty NumPy extension: {target}")
        links[target] = (Path(module).name, outputs, ACCELERATE if libraries else ())
    return links


def check_consumers(links, units):
    """Require the compilation of each module to match its own link provider."""
    direct = {target: set() for target in links}
    for unit in units:
        output = unit["output"]
        if ".so.p/" not in output:
            continue
        target = output.partition(".so.p/")[0] + ".so"
        if target not in direct or output in direct[target]:
            raise ValueError(f"unexpected NumPy extension object: {output}")
        direct[target].add(output)
        flags = {d for d in unit["defines"] if d.split("=")[0] in (
            "-DACCELERATE_NEW_LAPACK", "-DHAVE_CBLAS", "-DBLAS_SYMBOL_SUFFIX",
        )}
        if flags != (_PROVIDER_FLAGS if links[target][2] else set()):
            raise ValueError(f"NumPy BLAS compiler definitions differ: {output}")
    for target, (_, objects, _) in links.items():
        if not direct[target] or direct[target] != {o for o in objects if ".so.p/" in o}:
            raise ValueError(f"NumPy extension objects differ: {target}")


def evidence(links):
    """Bind source order, output names, ordered objects and framework arguments."""
    encoded = json.dumps(list(links.items()), separators=(",", ":")).encode()
    return dict(rules_sha256=RULES_SHA256, links_sha256=hashlib.sha256(encoded).hexdigest())
