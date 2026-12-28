"""Ordered object and source inventory for NumPy 2.4.4 on Darwin arm64.

Only the pinned Meson expressions used in the scalar replay are admitted.
Read no compile commands, generated headers, target lists or Ninja edges
when expanding these rules. The configured compiler remains responsible
for its platform options, the reference ABI and the flags of each unit.
"""
from __future__ import annotations

import ast
from dataclasses import dataclass, field
import json
from pathlib import Path
import re

from scripts import numpy_meson_dispatch as dispatch, numpy_meson_extensions as modules
from scripts.numpy_source_frontier import inventory_digest


@dataclass(frozen=True)
class CompileGroup:
    position: int
    outputs: tuple[str, ...]
    includes: tuple[str, ...]
    dependencies: tuple[str, ...]
    c_args: tuple[str, ...]
    cpp_args: tuple[str, ...]
    variant: str


@dataclass(frozen=True)
class ApiGenerator:
    """A script or a module run with numpy/_core on its Python search path."""
    module: str | None
    inputs: tuple[str, ...]
    outputs: tuple[str, ...]
    prerequisite: str | None


@dataclass(frozen=True)
class ObjectPlan:
    links: dict[str, tuple[str, tuple[str, ...], tuple[str, ...]]]
    # Each translation unit names an input below either the generated or source root.
    inputs: dict[str, tuple[bool, str]]
    templates: dict[str, str] = field(default_factory=dict)
    api_generators: dict[str, ApiGenerator] = field(default_factory=dict)
    cython: dict[Path, tuple[list[str], Path]] = field(default_factory=dict)
    groups: dict[str, CompileGroup] = field(default_factory=dict)

    @property
    def api_targets(self):
        return {script: job.outputs for script, job in self.api_generators.items()}


def _arguments(body):
    """The selected calls have one keyword per line. Inspect only the AST."""
    expression = re.sub(r"^( +)(\w+) *:", r"\1\2=", body, flags=re.M)
    call = ast.parse("rule(" + expression + ")", mode="eval").body
    options = {kw.arg: kw.value for kw in call.keywords}
    if len(options) != len(call.keywords) or None in options:
        raise ValueError("unexpected or duplicate NumPy Meson option")
    return call.args, options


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
                rf"^{item.id} = ((?:(?:multiarray|umath)_gen_headers \+ )?(?:\[[^\n]*\]|\[.*?^\]))$",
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
        if name.endswith((".c", ".cc", ".cpp", ".pyx", ".src")):
            yield name
        elif not name.endswith((".h", ".inc")):
            raise ValueError(f"unknown NumPy source kind: {name}")


def _objects(plan, target, sources, position, kwargs, row=(), variant=""):
    """Meson generates objects for built files first, then ordinary sources."""
    package = Path(target).parent.as_posix()
    generated, regular = [], []
    for name in sources:
        if name.endswith(".pyx"):
            relative = package + "/" + name + ".c"
        elif name.endswith(".src"):
            relative = Path(name).stem
            destination = target + ".p/" + relative
            if destination in plan.templates:
                raise ValueError(f"duplicate NumPy template output: {destination}")
            plan.templates[destination] = package + "/" + name
            if relative.endswith((".h", ".inc")):
                continue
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
    def words(key):
        if key not in kwargs:
            return ()
        return tuple(item.id if isinstance(item, ast.Name) else ast.literal_eval(item)
                     for item in _flatten(kwargs[key], row))

    outputs = tuple(generated + regular)
    plan.groups[target] = CompileGroup(
        position, outputs, words("include_directories"), words("dependencies"),
        words("c_args"), words("cpp_args"), variant,
    )
    return outputs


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

    def add(owner, header, files, baseline, features, position, kwargs):
        if header in visited:
            raise ValueError(f"duplicate NumPy dispatch header: {header}")
        visited.add(header)
        # The arm64 minimum already supplies ASIMD (including NEON).
        # Targets without a baseline may still need an explicit ASIMD object.
        selected = ["baseline"] if baseline else []
        selected.extend(f for f in dispatch.DETECT if f in features and not (baseline and f == minimum))
        for feature in selected:
            archive = f"numpy/_core/lib{header}_{feature}.a"
            members = _objects(plan, archive, _files(core, files), position, kwargs, variant=feature)
            variants.setdefault(owner, {}).setdefault(feature, []).extend(members)

    for call in re.finditer(r"^(\w+) = mod_features\.multi_targets\((.*?)^\)$", core, re.M | re.S):
        owner, body = call.groups()
        (header, files), kwargs = _arguments(body)
        if isinstance(kwargs["dispatch"], ast.Name):
            features = _simd_options(rules)
            baseline = "BASELINE" in features
        else:
            features = [item.id for item in kwargs["dispatch"].elts]
            baseline = "baseline" in kwargs
        add(owner, ast.literal_eval(header), files, baseline, features, call.start(), kwargs)

    for loop in re.finditer(r"^foreach gen_mtargets : \[(.*?)^\]\n(.*?)^endforeach$", core, re.M | re.S):
        table, body = loop.groups()
        arguments, = re.findall(r"^  mtargets = mod_features\.multi_targets\((.*?)^  \)$", body, re.M | re.S)
        _, kwargs = _arguments(arguments)
        owner, = re.findall(r"^ +(\w+)\.extend\(mtargets\)$", body, re.M)
        headers, = re.findall(r"gen_mtargets\[0\], (\w+) \+ gen_mtargets\[1\]", body)
        baseline = bool(re.search(r"^ +baseline: CPU_BASELINE,", body, re.M))
        for header, expression, flags in re.findall(
            r"^  \[\n    '(\w+\.dispatch\.h)',\n    ([^\n]+),\n(.*?)^  \],$", table, re.M | re.S
        ):
            # The only conditional arm64 entries are guarded by use_highway.
            features = re.findall(r"\b\w+\b", re.sub(r"#[^\n]*", "", flags))
            files = ast.parse(headers + " + " + expression, mode="eval").body
            add(owner, header, files, baseline, features, loop.start(), kwargs)
    if visited != set(re.findall(r"'(\w+\.dispatch\.h)'", core)):
        raise ValueError("incomplete NumPy dispatch source tables")
    return {key: tuple(o for f in ("baseline", *dispatch.DETECT) for o in members.get(f, ()))
            for key, members in variants.items()}


def _codegen_files(core):
    """NumPy 2.5.5 uses one local package for all four module invocations."""
    from scripts import numpy_api_targets as api
    from scripts.numpy_source_api import GENAPI, LEDGER, PREFIX

    assignments = re.findall(r"^ *(codegen_files|codegen_env) *\+?=", core, re.M)
    if not assignments:
        return ()
    if assignments != ["codegen_files", "codegen_env"]:
        raise ValueError("unexpected NumPy code generator declarations")
    files, = re.findall(r"^codegen_files = (\[.*?^\])$", core, re.M | re.S)
    env, = re.findall(r"^codegen_env = (\{.*?^\})$", core, re.M | re.S)
    if ast.unparse(ast.parse(env, mode="eval")) != "{'PYTHONPATH': meson.current_source_dir()}":
        raise ValueError("unexpected NumPy code generator search path")
    inputs = tuple(api.CORE + name for name in ast.literal_eval(files))
    required = {*api.TARGETS, GENAPI, LEDGER, PREFIX + "__init__.py", PREFIX + "ufunc_docstrings.py"}
    if len(inputs) != len(required) or set(inputs) != required:
        raise ValueError("unexpected NumPy code generator dependencies")
    return inputs


def _custom_targets(plan, rules):
    """Read generator declarations independently of whole-release admission."""
    from scripts import numpy_api_targets as api
    from scripts.numpy_source_api import MULTIARRAY, PREFIX, UMATH

    core = rules["numpy/_core/meson.build"]
    shared = _codegen_files(core)
    producers = {}
    for binding, body in re.findall(r"^(\w+) = custom_target\((.*?)^\)$", core, re.M | re.S):
        args, kwargs = _arguments(body)
        if "output" not in kwargs or not isinstance(kwargs.get("command"), ast.List):
            raise ValueError("missing NumPy target command or output")
        inputs = ()
        if "input" in kwargs:
            inputs = tuple(api.CORE + ast.literal_eval(item) for item in _flatten(kwargs["input"], ()))
        outputs = tuple(ast.literal_eval(item) for item in _flatten(kwargs["output"], ()))
        command = kwargs["command"].elts
        if len(command) < 4:
            raise ValueError("incomplete NumPy target command")
        if ast.unparse(command[0]) == "src_file_cli":
            if len(inputs) != 1 or outputs != (Path(inputs[0]).stem,) or not inputs[0].endswith(".h.src"):
                raise ValueError("unexpected shared NumPy template")
            plan.templates[api.CORE + outputs[0]] = inputs[0]
            continue
        if (ast.unparse(command[0]) != "py" or binding in producers or len(args) != 1
                or not outputs or ast.literal_eval(args[0]) != Path(outputs[0]).stem):
            raise ValueError("unexpected NumPy API target")
        options = set(kwargs) - {"output", "command", "install", "install_dir", "install_tag"}
        module = None
        if shared:
            if (options != {"depend_files", "env"}
                    or ast.unparse(kwargs["depend_files"]) != "codegen_files"
                    or ast.unparse(kwargs["env"]) != "codegen_env"):
                raise ValueError("unexpected NumPy module generator inputs")
            module = ast.literal_eval(command[2])
            if not isinstance(module, str) or not re.fullmatch(r"code_generators\.\w+", module):
                raise ValueError("unexpected NumPy generator module")
            source = api.CORE + module.replace(".", "/") + ".py"
            inputs = shared
            expected = ("-m", module)
        else:
            if not inputs or options != {"input"}:
                raise ValueError("unexpected NumPy script generator inputs")
            source = inputs[0]
            extra = (PREFIX + "ufunc_docstrings.py",) if source == api.DOC else ()
            if inputs != (source, *extra):
                raise ValueError(f"unexpected NumPy generator inputs: {source}")
            expected = ("@INPUT0@" if extra else "@INPUT@",)
        if source not in api.TARGETS or source in plan.api_generators:
            raise ValueError(f"unexpected NumPy generator: {source}")
        expected += ("-o", "@OUTPUT@" if len(outputs) == 1 else "@OUTDIR@")
        prerequisite = None
        if source == MULTIARRAY:
            if producers.get(ast.unparse(command[-1])) != UMATH:
                raise ValueError("missing NumPy multiarray dependency")
            prerequisite, = plan.api_generators[UMATH].outputs
            command = command[:-1]
            expected += ("--ignore",)
        if tuple(map(ast.literal_eval, command[1:])) != expected:
            raise ValueError(f"unexpected NumPy generator command: {source}")
        producers[binding] = source
        plan.api_generators[source] = ApiGenerator(module, inputs, outputs, prerequisite)
    if list(plan.api_targets.items()) != list(api.TARGETS.items()):
        raise ValueError("unexpected NumPy API generator order or products")


def _cython_jobs(plan, rules, source):
    """Use the vendored compiler's dependency and default arguments for Cython 3.2.4."""
    from scripts import numpy_cython_inputs as cython

    tree = ast.parse(rules[modules.CYTHON_COMPILER])
    methods = {node.name: node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}
    depfiles = methods["get_dependency_gen_args"].body[0]
    always = methods["get_always_args"].body[0]
    random = rules["numpy/random/meson.build"]
    extra, = re.findall(r"^  cython_args \+= (.+)$", random, re.M)
    flags = [*ast.literal_eval(depfiles.body[0].value), *ast.literal_eval(always.value),
             "-3", *ast.literal_eval(extra)]
    for generated, name in plan.inputs.values():
        if not generated or not name.endswith(".pyx.c"):
            continue
        input_name = name.split(".p/", 1)[1].removesuffix(".c")
        staged = input_name in cython.COPIES or input_name in cython.TEMPLATES
        plan.cython[Path(name)] = flags, Path(input_name) if staged else source / input_name


def _expand(source, rules, suffix):
    if not re.fullmatch(r"\.cpython-3\d+-darwin\.so", suffix):
        raise ValueError("unsupported NumPy reference ABI")
    plan = ObjectPlan({}, {})
    _custom_targets(plan, rules)
    variants = _multitargets(plan, rules)
    archives = {}
    declarations = modules.declarations(rules)
    for package in dict.fromkeys(path.rsplit("/", 1)[0] for path in declarations):
        text = rules[package + "/meson.build"]
        for call in re.finditer(r"^( *)(\w+) = static_library\((.*?)^\1\)$", text, re.M | re.S):
            (name, files), kwargs = _arguments(call[3])
            target = f"{package}/lib{ast.literal_eval(name)}.a"
            archives[call[2]] = target, _objects(plan, target, _files(text, files), call.start(), kwargs)

    for module, decl in declarations.items():
        package, name = module.rsplit("/", 1)
        target = module + suffix
        (files,), kwargs = _arguments(decl.body)
        text = rules[package + "/meson.build"]
        objects = _objects(plan, target, _files(text, files, decl.row), decl.position, kwargs, decl.row)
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
    _cython_jobs(plan, rules, source)
    return plan


def source_plan(source, suffix):
    """Expand installed modules, static libraries and objects without a build tree."""
    return _expand(source, modules.source_rules(source), suffix)


def require_options(build, rules, *, source_options=None):
    from scripts.numpy_compile_census import require_build_options
    from scripts.numpy_private_abi import OPTIONS

    require_build_options(build, {
        **OPTIONS, "disable-highway": False, "cpu-baseline": "min", "cpu-baseline-detect": "auto",
        "cpu-dispatch": "max", "test-simd": _simd_options(rules),
        "cython_language": "c", "cython_version": "3", "cython_args": [],
        "blas-order": ["auto"], "lapack-order": ["auto"], "blas-symbol-suffix": "auto",
    }, source_options=source_options)


def configured_plan(build):
    """Bind this source plan to the configured ABI and supported scalar profile."""
    rules = modules.source_rules(build.parents[2])
    require_options(build, rules)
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
    return _expand(build.parents[2], rules, ".cpython-" + python[0]["version"].replace(".", "") + "-darwin.so")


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
