"""NumPy 2.4.4 scalar build settings from the Darwin arm64 source declarations.

Select the Accelerate LP64 profile used by the package checks. The Apple
SDK provides availability metadata. No SDK compiler or linker is invoked.
"""
from __future__ import annotations

import ast
from dataclasses import dataclass
import os
from pathlib import Path
import platform
import re

from scripts import numpy_meson_extensions as modules, numpy_meson_objects as objects
from scripts.numpy_source_frontier import digest, inventory_digest


@dataclass(frozen=True)
class Configuration:
    source: Path
    plan: objects.ObjectPlan
    options: dict
    sdk: Path
    settings_sha256: str
    framework_sha256: str
    availability: str
    deployment: str

    def evidence(self):
        return dict(source=str(self.source), sdk=str(self.sdk), settings_sha256=self.settings_sha256,
                    framework_sha256=self.framework_sha256, availability=self.availability,
                    deployment=self.deployment, options_sha256=inventory_digest(self.options))


def _sdk_root():
    specified = os.environ.get("SDKROOT")
    if specified:
        return Path(specified).resolve(strict=True)
    developer = os.environ.get("DEVELOPER_DIR")
    roots = [Path(developer)] if developer else [
        Path("/Applications/Xcode.app/Contents/Developer"), Path("/Library/Developer/CommandLineTools"),
    ]
    for root in roots:
        if root.suffix == ".app":
            root = root / "Contents/Developer"
        for prefix in (root / "Platforms/MacOSX.platform/Developer", root):
            sdk = prefix / "SDKs/MacOSX.sdk"
            if (sdk / "SDKSettings.json").is_file():
                return sdk.resolve(strict=True)
    raise ValueError("set SDKROOT to an installed macOS SDK with Accelerate")


def _options(rules):
    defaults = {}
    for key, value in re.findall(r"^option\('([^']+)', type: '\w+',\s+value: (.*?),\n +description:",
                                 rules["meson.options"], re.M | re.S):
        defaults[key] = value == "true" if value in ("true", "false") else ast.literal_eval(value)
    tree = ast.parse(rules[modules.CYTHON_COMPILER])
    getter, = [node for node in ast.walk(tree)
               if isinstance(node, ast.FunctionDef) and node.name == "get_options"]
    for statement in getter.body:
        if isinstance(statement, ast.Assign) and isinstance(statement.value, ast.Call):
            node = statement.value
            if ast.unparse(node.func) == "self.form_compileropt_key":
                key = ast.literal_eval(node.args[0])
            elif ast.unparse(node.func) == "options.UserComboOption":
                defaults["cython_" + key] = ast.literal_eval(node.args[2])
    defaults["cython_args"] = []
    return defaults


def source_plan(source, limited_api):
    # These names are private object directories. Base them on the selected
    # C API version to keep independent Meson and Cython references comparable.
    # Linked libraries always use the PCC native suffix.
    if not re.fullmatch(r"0x03[0-9a-fA-F]{2}0000", limited_api or ""):
        raise ValueError("the NumPy source build needs a versioned Py_LIMITED_API")
    minor = int(limited_api[4:6], 16)
    return objects.source_plan(source, f".cpython-3{minor}-darwin.so")


def configure(source, limited_api):
    from scripts.numpy_compile_census import _macos_sdk_defines

    rules = modules.source_rules(source)
    options = _options(rules)
    objects.require_options(None, rules, source_options=options)
    plan = source_plan(source, limited_api)
    sdk = _sdk_root()
    settings = sdk / "SDKSettings.json"
    framework = sdk / "System/Library/Frameworks/Accelerate.framework/Accelerate.tbd"
    deployment = os.environ.get("MACOSX_DEPLOYMENT_TARGET") or platform.mac_ver()[0]
    macros = _macos_sdk_defines(["-isysroot", str(sdk)], source)
    if (len(macros) != 1 or int(macros[0].split("=")[1]) < 130300
            or not re.fullmatch(r"\d+\.\d+(?:\.\d+)?", deployment)
            or tuple(map(int, deployment.split(".")[:2])) < (13, 3)
            or not framework.is_file() or not framework.resolve().is_relative_to(sdk)):
        raise ValueError("NumPy Accelerate needs a macOS SDK and deployment target of at least 13.3")
    return Configuration(source, plan, options, sdk, digest(settings), digest(framework), macros[0], deployment)


def _arguments(rules):
    """Expand only the preprocessor part of the options supported by the census."""
    package = rules["numpy/meson.build"]
    core = rules["numpy/_core/meson.build"]
    random = rules["numpy/random/meson.build"]
    large, = re.findall(r"^  cflags_large_file_support \+= (\[.*?^  \])$", package, re.M | re.S)
    variables = {"cflags_large_file_support": ast.literal_eval(large)}
    for name, text in (("staticlib_cflags", core), ("staticlib_cppflags", core),
                       ("largefile_define", rules["numpy/fft/meson.build"]),
                       ("c_args_common", core), ("cpp_args_common", core),
                       ("unique_hash_cpp_args", core), ("c_args_random", random)):
        raw, = re.findall(rf"^{name} = ((?:\w+ \+ )?(?:\[[^\n]*\]|\[.*?^\]|\w+))$", text, re.M | re.S)
        flags = []
        for word in objects._flatten(ast.parse(raw, mode="eval").body, ()):
            if isinstance(word, ast.Name):
                flags.extend(variables[word.id])
            else:
                flags.append(ast.literal_eval(word))
        variables[name] = flags
    # The dispatch max_opt entry contains optimization levels, not macros.
    variables["max_opt"] = []
    provider = rules[modules.LINALG_PROVIDER]
    accelerate, = re.findall(r"self\.compile_args \+= \['(-DACCELERATE_NEW_LAPACK)'\]", provider)
    suffix, = re.findall(r"return '(\$NEWLAPACK)' if self\.interface == 'lp64'", provider)
    blas, = re.findall(r"^  _args_blas = (\[.*?\])", package, re.M)
    symbol, = re.findall(r"_args_blas \+= \['([^']+)' \+ blas_symbol_suffix\]", package)
    return variables, [accelerate, *ast.literal_eval(blas), symbol + suffix]


def _includes(source, generated, target, group, core_includes):
    package = Path(target).parent
    paths = [generated / (target + ".p"), generated / package, source / package]

    def add(base, names):
        for name in names:
            relative = base / name
            if relative in (Path("numpy/_core"), Path("numpy/_core/include")):
                paths.append(generated / relative)
            paths.append(source / relative)

    add(package, group.includes)
    if "np_core_dep" in group.dependencies:
        add(Path("numpy/_core"), core_includes)
    if any(path.endswith(".pyx.c.o") for path in group.outputs):
        paths.append(generated / package.parent)
    paths.append(generated / "meson_cpu")
    return [str(path) for path in dict.fromkeys(paths)]


def units(config, generated):
    """Keep Meson declaration order, including generated files before regular files."""
    from scripts.numpy_compile_census import DROPPED_DEFINE
    from scripts.numpy_head_gate import _is_historical_core_surface

    source = config.source
    rules = modules.source_rules(source)
    variables, blas = _arguments(rules)
    core = rules["numpy/_core/meson.build"]
    body, = re.findall(r"^np_core_dep = declare_dependency\((.*?)^\)$", core, re.M | re.S)
    core_includes = ast.literal_eval(objects._arguments(body)[1]["include_directories"])
    plan = config.plan
    packages = list(dict.fromkeys(Path(module).parent for module in plan.links))

    def order(target):
        return packages.index(Path(target).parent), plan.groups[target].position

    result = []
    for target in sorted(plan.groups, key=order):
        group = plan.groups[target]
        includes = _includes(source, generated, target, group, core_includes)
        accelerate = bool({"blas_dep", "lapack_dep"}.intersection(group.dependencies))
        for output in group.outputs:
            built, name = plan.inputs[output]
            language = "C" if name.endswith(".c") else "C++"
            args = group.c_args if language == "C" else group.cpp_args
            defines = list(blas) if accelerate else []
            for arg in args:
                values = [arg] if arg.startswith("-") else variables[arg]
                defines.extend(flag for flag in values if flag.startswith("-D") and not DROPPED_DEFINE.match(flag))
            if group.variant:
                defines.append("-DNPY_MTARGETS_BASELINE" if group.variant == "baseline" else
                               "-DNPY_MTARGETS_CURRENT=" + group.variant)
            if accelerate:
                defines.append(config.availability)
            result.append(dict(
                output=output, source=str((generated if built else source) / name), language=language,
                group="core" if _is_historical_core_surface(output) else "other",
                includes=includes, defines=defines,
            ))
    return result


def compare_units(config, generated, reference_root, reference):
    """Rebase only the source prefix. Check every flag and both source copies."""
    def local(path):
        original = Path(path)
        if original.is_relative_to(reference_root):
            return str(config.source / original.relative_to(reference_root))
        return path

    actual = units(config, generated)
    for derived, recorded in zip(actual, reference, strict=True):
        original = Path(recorded["source"])
        expected = local(recorded["source"])
        if derived != dict(recorded, source=expected, includes=[local(p) for p in recorded["includes"]]):
            raise ValueError(f"NumPy compiler inputs differ from Meson: {recorded['output']}")
        if original != Path(expected) and digest(original) != digest(expected):
            raise ValueError(f"NumPy source differs from reference: {original}")
    return actual
