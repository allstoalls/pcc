"""Ordered object and source inventory for NumPy 2.4.4 on Darwin arm64.

Only the pinned Meson expressions used in the scalar replay are admitted.
Read no compile commands, generated headers, target lists or Ninja edges
when expanding these rules. The configured compiler remains responsible
for its platform options, the reference ABI and the flags of each unit.
"""
from __future__ import annotations

import ast
from dataclasses import dataclass
import json
from pathlib import Path
import re

from scripts import numpy_meson_dispatch as dispatch, numpy_meson_extensions as modules
from scripts.numpy_source_frontier import inventory_digest


@dataclass(frozen=True)
class ObjectPlan:
    links: dict[str, tuple[str, tuple[str, ...], tuple[str, ...]]]
    # Each translation unit names an input below either the generated or source root.
    inputs: dict[str, tuple[bool, str]]


def _arguments(body):
    """The selected calls have one keyword per line. Inspect only the AST."""
    expression = re.sub(r"^( +)(\w+):", r"\1\2=", body, flags=re.M)
    call = ast.parse("rule(" + expression + ")", mode="eval").body
    return call.args, {kw.arg: kw.value for kw in call.keywords}


def _flatten(node, row):
    if isinstance(node, ast.List):
        for item in node.elts:
            yield from _flatten(item, row)
    elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        yield from _flatten(node.left, row)
        yield from _flatten(node.right, row)
    elif isinstance(node, ast.Subscript) and ast.unparse(node.value) == "gen":
        yield from _flatten(row[ast.literal_eval(node.slice)], row)
    else:
        yield node


def _files(text, node, row=()):
    """Expand lists in the have_blas and have_lapack branches of this build."""
    for item in _flatten(node, row):
        if ast.unparse(item) in {
            "config_h", "_numpyconfig_h", "npy_math_internal_h", "src_umath_doc_h",
            "src_ufunc_api[1]", "src_numpy_api[1]", "_cython_tree", "_cython_tree_random",
        }:
            continue
        if isinstance(item, ast.Name):
            custom = re.search(rf"^{item.id} = custom_target\([^\n]*\n  output: '([^']+\.pyx)'", text, re.M)
            if custom:
                yield custom[1]
                continue
            # Top-level lists include the empty lapack_lite_sources. Only
            # the BLAS branch adds sources on this profile.
            group = re.search(
                rf"^{item.id} = (?:(?:multiarray|umath)_gen_headers \+ )?(\[[^\n]*\]|\[.*?^\])$",
                text, re.M | re.S,
            )
            if not group:
                raise ValueError(f"unknown NumPy source list: {item.id}")
            yield from _files(text, ast.parse(group[1], mode="eval").body)
            extra = re.search(rf"^if have_blas\n  {item.id} \+= (\[.*?^  \])$", text, re.M | re.S)
            if extra:
                yield from _files(text, ast.parse(extra[1], mode="eval").body)
            continue
        if isinstance(item, ast.Call) and ast.unparse(item.func) in ("src_file.process", "fs.copyfile"):
            item, = item.args
        name = ast.literal_eval(item)
        if name.removesuffix(".src").endswith((".c", ".cc", ".cpp", ".pyx")):
            yield name
        elif not name.removesuffix(".src").endswith((".h", ".inc")):
            raise ValueError(f"unknown NumPy source kind: {name}")


def _objects(plan, target, sources):
    """Meson generates objects for built files first, then ordinary sources."""
    package = Path(target).parent.as_posix()
    generated, regular = [], []
    for name in sources:
        if name.endswith(".pyx"):
            relative = package + "/" + name + ".c"
        elif name.endswith(".src"):
            relative = Path(name).stem
        else:
            relative = None
        if relative:
            member = "meson-generated_" + relative
            origin = True, target + ".p/" + relative
        else:
            member = name
            origin = False, package + "/" + name
        output = target + ".p/" + member.replace("/", "_") + ".o"
        if output in plan.inputs:
            raise ValueError(f"duplicate NumPy object: {output}")
        plan.inputs[output] = origin
        (generated if relative else regular).append(output)
    return tuple(generated + regular)


def _simd_options(rules):
    values, = re.findall(r"option\('test-simd', type: 'array',\s+value: (\[.*?\]),",
                         rules["meson.options"], re.S)
    return ast.literal_eval(values)


def _multitargets(plan, rules):
    """Match the stock features module's baseline-first link_whole ordering."""
    core = rules["numpy/_core/meson.build"]
    minimum, = re.findall(r"'aarch64': \[(\w+)\]", rules["meson_cpu/meson.build"])
    variants = {}
    visited = set()

    def add(owner, header, files, baseline, features):
        if header in visited:
            raise ValueError(f"duplicate NumPy dispatch header: {header}")
        visited.add(header)
        # The arm64 minimum already supplies ASIMD (including NEON).
        # Targets without a baseline may still need an explicit ASIMD object.
        selected = ["baseline"] if baseline else []
        selected.extend(f for f in dispatch.DETECT if f in features and not (baseline and f == minimum))
        for feature in selected:
            archive = f"numpy/_core/lib{header}_{feature}.a"
            members = _objects(plan, archive, _files(core, files))
            variants.setdefault(owner, {}).setdefault(feature, []).extend(members)

    for owner, body in re.findall(r"^(\w+) = mod_features\.multi_targets\((.*?)^\)$", core, re.M | re.S):
        (header, files), kwargs = _arguments(body)
        if isinstance(kwargs["dispatch"], ast.Name):
            features = _simd_options(rules)
            baseline = "BASELINE" in features
        else:
            features = [item.id for item in kwargs["dispatch"].elts]
            baseline = "baseline" in kwargs
        add(owner, ast.literal_eval(header), files, baseline, features)

    for table, body in re.findall(r"^foreach gen_mtargets : \[(.*?)^\]\n(.*?)^endforeach$", core, re.M | re.S):
        owner, = re.findall(r"^ +(\w+)\.extend\(mtargets\)$", body, re.M)
        baseline = bool(re.search(r"^ +baseline: CPU_BASELINE,", body, re.M))
        for header, expression, flags in re.findall(
            r"^  \[\n    '(\w+\.dispatch\.h)',\n    ([^\n]+),\n(.*?)^  \],$", table, re.M | re.S
        ):
            # The only conditional arm64 entries are guarded by use_highway.
            features = re.findall(r"\b\w+\b", re.sub(r"#[^\n]*", "", flags))
            add(owner, header, ast.parse(expression, mode="eval").body, baseline, features)
    if visited != set(re.findall(r"'(\w+\.dispatch\.h)'", core)):
        raise ValueError("incomplete NumPy dispatch source tables")
    return {key: tuple(o for f in ("baseline", *dispatch.DETECT) for o in members.get(f, ()))
            for key, members in variants.items()}


def _expand(rules, suffix):
    if not re.fullmatch(r"\.cpython-3\d+-darwin\.so", suffix):
        raise ValueError("unsupported NumPy reference ABI")
    plan = ObjectPlan({}, {})
    variants = _multitargets(plan, rules)
    archives = {}
    declarations = modules.declarations(rules)
    for package in dict.fromkeys(path.rsplit("/", 1)[0] for path in declarations):
        text = rules[package + "/meson.build"]
        for call in re.finditer(r"^( *)(\w+) = static_library\((.*?)^\1\)$", text, re.M | re.S):
            (name, files), _ = _arguments(call[3])
            target = f"{package}/lib{ast.literal_eval(name)}.a"
            archives[call[2]] = target, _objects(plan, target, _files(text, files))

    for module, decl in declarations.items():
        package, name = module.rsplit("/", 1)
        target = module + suffix
        (files,), kwargs = _arguments(decl.body)
        text = rules[package + "/meson.build"]
        objects = _objects(plan, target, _files(text, files, decl.row))
        dependencies = {}
        if "link_with" in kwargs:
            for library in _flatten(kwargs["link_with"], decl.row):
                if isinstance(library, ast.Name):
                    path, members = archives[library.id]
                elif isinstance(library, ast.Call) and library.func.attr == "static_lib":
                    path = f"{package}/lib{ast.literal_eval(library.args[0])}.a"
                    members = variants[library.func.value.id]
                else:
                    raise ValueError(f"unknown NumPy archive: {ast.unparse(library)}")
                dependencies[path] = members
        # Ninja writes implicit archive prerequisites in sorted path order.
        objects += tuple(obj for path in sorted(dependencies) for obj in dependencies[path])
        plan.links[target] = name, objects, modules.ACCELERATE if decl.dependencies else ()
    if set(plan.inputs) != {obj for _, objects, _ in plan.links.values() for obj in objects}:
        raise ValueError("unlinked NumPy source object")
    return plan


def source_plan(source, suffix):
    """Expand installed modules, static libraries and objects without a build tree."""
    return _expand(modules.source_rules(source), suffix)


def configured_plan(build):
    """Bind this source plan to the configured ABI and supported scalar profile."""
    from scripts.numpy_compile_census import require_build_options
    from scripts.numpy_private_abi import OPTIONS

    rules = modules.source_rules(build.parents[2])
    require_build_options(build, {
        **OPTIONS, "disable-highway": False, "cpu-baseline": "min", "cpu-baseline-detect": "auto",
        "cpu-dispatch": "max", "test-simd": _simd_options(rules),
    })
    dependencies = json.loads((build / "meson-info/intro-dependencies.json").read_bytes())
    python = [d for d in dependencies if d["name"].startswith("python-")]
    if (len(python) != 1 or not re.fullmatch(r"3\.\d+", python[0]["version"])
            or python[0]["name"] != "python-" + python[0]["version"]):
        raise ValueError("missing or ambiguous NumPy reference ABI")
    accelerate = [d for d in dependencies if d["name"] == "accelerate"]
    if (len(accelerate) != 1 or accelerate[0]["type"] != "system"
            or tuple(accelerate[0]["link_args"][-2:]) != modules.ACCELERATE
            or "-DACCELERATE_NEW_LAPACK" not in accelerate[0]["compile_args"]):
        raise ValueError("expected NumPy's configured Accelerate interface")
    return _expand(rules, ".cpython-" + python[0]["version"].replace(".", "") + "-darwin.so")


def check_sources(plan, source, generated, units):
    """The recorded compiler flags may not choose or redirect a translation unit."""
    seen = set()
    for unit in units:
        output = unit["output"]
        if output in seen or output not in plan.inputs:
            raise ValueError(f"unexpected or duplicate NumPy object: {output}")
        seen.add(output)
        built, name = plan.inputs[output]
        expected = (generated if built else source) / name
        if (Path(unit["source"]) != expected or expected.resolve() != expected
                or (not built and not expected.is_file())):
            raise ValueError(f"wrong NumPy source for {output}: expected {expected}")
    if seen != set(plan.inputs):
        raise ValueError(f"missing NumPy objects: {sorted(set(plan.inputs) - seen)}")
    modules.check_consumers(plan.links, units)


def evidence(plan):
    return dict(modules.evidence(plan.links), inputs_sha256=inventory_digest(plan.inputs))
