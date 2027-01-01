#!/usr/bin/env python3
"""Count the NumPy C and C++ sources that pcc compiles to an object.

Use --source for a complete Darwin arm64 build from an unconfigured source
tree, or --build-dir to replay a Meson configuration. The latter defaults to
measuring compilation only. On Darwin arm64 --link-runtime also links every
extension module with the compiler that emitted the objects. With --compiler
the host independently checks each linked image and never supplies it.
It does not import or run NumPy. Supply --cython to regenerate selected Cython
inputs with a native compiler before emitting their objects.

The compiler is host pcc on CPython, or the native executable that --compiler
names, such as pcc1. Both compiler commands run with no programs on PATH.
Both compilers must diagnose a call without a prototype in a
control unit before the census starts. Both exclude such units from the
object count.

Two choices make the numbers comparable between machines:

- The selected PCC compiles the vendored Meson renderer for the scalar
  configuration outside the separate Linux proof. Its template has no
  enabled feature and the per-source SIMD definitions are dropped, so a source
  built for several CPU targets is compiled for its baseline code each time.
- An object that calls a function without a prototype is not a success. pcc
  follows C89 there and assumes ``int``, which loses a floating or pointer
  result, so such a unit is listed as ``implicit``.

Only a configured replay reads compiler flags and platform options from disk.
A Darwin link with Cython replay derives the ordered extension objects from
the original Meson declarations and generates the CPU, public and private
configuration headers in an empty tree using the selected compiler.
Partial probes still require the configured tree's generated files.
"""
from __future__ import annotations

import argparse
import collections
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

CPU_HEADER = "npy_cpu_dispatch_config.h"
# Drop SIMD selections and compiler-specific flags. Preserve the configured
# BLAS interface and symbol suffix so the objects match their link provider.
# NPY_MTARGETS_CURRENT only names the functions of a dispatched unit, and the
# generated dispatch headers refer to those names.
DROPPED_DEFINE = re.compile(r"-D(NPY_HAVE_|_LIBCPP|TOOLCHAIN)")
IMPLICIT = "warning: implicit declaration of function "
UNIT_TIMEOUT = 240
SOURCE_BUILD_DIR = Path("build/pcc-package/meson-build")


def copy_generated(build, destination, *, replay_cython=False, templates=(), regenerated=()):
    """Copy Meson's generated sources and headers, without its products."""
    products = (
        "*.pyx.c", "*.pyx.c.dep", "*.pyx", "*.pxd", "*.pxi", "__init__.py", "__pycache__",
    ) if replay_cython else ()
    # Exclude every previous copy, including headers in per-target folders.
    names = {Path(name).name for name in templates}
    names.update(regenerated)
    if templates:
        # A complete replay owns its metadata after linking. Never
        # present a previous compiler or Python executable to the app.
        names.add("__config__.py")
    shutil.copytree(build, destination, ignore=shutil.ignore_patterns(
        "*.o", "*.so", "*.a", "*.d", "meson-logs", "meson-private", *products, *names))


def use_scalar_configuration(source, generated, *, compiler=None, archive=None, fresh=False):
    from scripts.numpy_meson_renderer import render_scalar_header

    if fresh:
        from scripts.numpy_configured_headers import CPU

        headers = [generated / CPU]
        headers[0].parent.mkdir()
    else:
        headers = sorted(generated.rglob(CPU_HEADER))
        if not headers:
            raise ValueError(f"the Meson build has no {CPU_HEADER}")
        for header in headers:
            if (not header.is_file() or header.is_symlink()
                    or not header.resolve().is_relative_to(generated.resolve())):
                raise ValueError(f"invalid scalar CPU header destination: {header}")
    data, proof = render_scalar_header(
        source, generated.parent / "cpu-renderer", compiler=compiler, archive=archive,
    )
    for header in headers:
        with header.open("xb" if fresh else "wb") as stream:
            stream.write(data)
    proof["headers"] = [header.relative_to(generated).as_posix() for header in headers]
    return proof


def require_build_options(build, expected, *, source_options=None):
    """Do not reuse a capability proof for a different Meson configuration."""
    if source_options is None:
        rows = json.loads((build / "meson-info/intro-buildoptions.json").read_text())
    else:
        rows = [dict(name=name, value=value) for name, value in source_options.items()]
    by_name = {}
    for row in rows:
        name = row["name"]
        if name not in expected:
            continue
        if name in by_name:
            raise ValueError(f"duplicate Meson build option: {name}")
        by_name[name] = row["value"]
    mismatches = [name for name, value in expected.items()
                  if type(by_name.get(name)) is not type(value) or by_name[name] != value]
    if mismatches:
        raise ValueError("NumPy configuration requires matching Meson options: "
                         + ", ".join(mismatches))


def _install_linux_config_headers(generated, proof_dir, public, private):
    if (public.get("status") != "PUBLIC_HEADER_EMITTED"
            or private.get("status") != "PRIVATE_HEADERS_EMITTED"):
        raise ValueError("owned Linux configuration did not prove both public and private headers")
    rows = (
        (proof_dir / "public-config/_numpyconfig.h",
         generated / "numpy/_core/_numpyconfig.h", public["header_sha256"]),
        (proof_dir / "private-config/config.h",
         generated / "numpy/_core/config.h", private["generated_sha256"]["config.h"]),
        (proof_dir / "private-config" / CPU_HEADER,
         generated / "meson_cpu" / CPU_HEADER, private["generated_sha256"][CPU_HEADER]),
    )
    installed = {}
    for source, destination, digest in rows:
        data = source.read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("verified Linux configuration header changed: " + source.name)
        if destination.is_symlink() or not destination.is_file():
            raise ValueError("Meson did not produce expected headers: " + destination.name)
        installed[destination] = (data, digest)
    for destination, (data, _) in installed.items():
        destination.write_bytes(data)
    return {path: digest for path, (_, digest) in installed.items()}


def use_owned_linux_configuration(source, build, generated, proof_dir, archive):
    """Replay only the stock target-proved x86-64 configuration, not host probes."""
    from scripts import numpy_source_config
    from scripts.numpy_private_config_plan import OPTIONS, plan
    from scripts.numpy_source_frontier import (
        MANIFEST, attempt_host_units, initial_report, verify_source,
    )
    if not numpy_source_config.host_supported():
        raise ValueError("owned Linux configuration requires an x86-64 Linux host")
    require_build_options(build, OPTIONS)
    manifest = json.loads(MANIFEST.read_text())
    # The Meson reference may be outside the checkout. Authenticate its
    # configuration inputs too; let the frontier verify the complete vendored tree.
    plan(source, manifest)
    numpy_source_config.plan(source, manifest)
    proof = initial_report(manifest)
    proof["source"] = verify_source(ROOT, manifest)
    proof_dir.mkdir()
    attempt_host_units(ROOT, manifest, proof_dir, proof, runtime_archive=archive, languages=())
    (proof_dir / "result.json").write_text(json.dumps(proof, indent=1) + "\n")
    private = proof["host_pcc_generated_private_config"]
    installed = _install_linux_config_headers(
        generated, proof_dir, proof["host_pcc_generated_inputs"], private,
    )
    return installed, private["admission"]["archive_sha256"]


def _macos_sdk_defines(tokens, build):
    """Recover the SDK availability level lost when replaying with owned headers.

    Availability.h derives this ceiling from the SDK, independently of the
    deployment target. NumPy checks it before choosing its Fortran ABI.
    """
    macro = "__MAC_OS_X_VERSION_MAX_ALLOWED"
    if any(flag.split("=", 1)[0] in ("-D" + macro, "-U" + macro) for flag in tokens):
        return []
    paths = []
    for i, flag in enumerate(tokens):
        if flag == "-isysroot" and i + 1 < len(tokens):
            paths = [tokens[i + 1]]
            break
        if flag == "-F" and i + 1 < len(tokens):
            paths.append(tokens[i + 1])
        elif flag.startswith("-F") and len(flag) > 2:
            paths.append(flag[2:])
    versions = set()
    for path in paths:
        root = build / path
        sdk = next((p for p in (root, *root.parents) if p.suffix == ".sdk"), None)
        if sdk is None or not (sdk / "SDKSettings.json").is_file():
            continue
        settings = json.loads((sdk / "SDKSettings.json").read_text())
        if not settings.get("CanonicalName", "").startswith("macosx"):
            continue
        version = settings.get("Version", "")
        if not re.fullmatch(r"[0-9]+\.[0-9]{1,2}(?:\.[0-9]{1,2})?", version):
            raise ValueError(f"invalid macOS SDK version in {sdk}")
        major, minor, patch = (list(map(int, version.split("."))) + [0])[:3]
        versions.add(major * 10000 + minor * 100 + patch)
    if len(versions) > 1:
        raise ValueError("conflicting macOS SDK versions in compile command")
    return [f"-D{macro}={versions.pop()}"] if versions else []


def read_units(build, generated, defines=()):
    """Return the recorded C and C++ compilations, reading generated files from the copy."""
    from scripts.numpy_head_gate import _is_historical_core_surface

    def relocate(name):
        path = os.path.normpath(build / name)
        inside = path == str(build) or path.startswith(str(build) + os.sep)
        return str(generated) + path[len(str(build)):] if inside else path

    units = []
    for entry in json.loads((build / "compile_commands.json").read_text()):
        tokens = shlex.split(entry["command"])
        source = relocate(entry["file"])
        if not source.endswith((".c", ".cc", ".cpp", ".cxx")):
            continue
        if not any(token == "-c" for token in tokens):
            continue
        includes = [relocate(token[2:]) for token in tokens if token.startswith("-I")]
        units.append({
            "output": entry["output"],
            "source": source,
            "language": "C" if source.endswith(".c") else "C++",
            "group": "core" if _is_historical_core_surface(entry["output"]) else "other",
            "includes": [path for path in dict.fromkeys(includes) if "Python.framework" not in path],
            "defines": [token for token in tokens
                        if token.startswith("-D") and not DROPPED_DEFINE.match(token)]
                       + _macos_sdk_defines(tokens, build) + ["-D" + define for define in defines],
        })
    return units


def compile_unit(unit, objects, python_includes, target, compiler=None):
    generated = unit.get("cython")
    if generated is not None and generated["status"] != "generated":
        return {"source": unit["source"], "output": unit["output"],
                "language": unit["language"], "group": unit["group"],
                "status": "generation-failed", "implicit": [], "error": generated["error"]}
    product = objects / unit["output"]
    product.parent.mkdir(parents=True, exist_ok=True)
    if product.exists() or product.is_symlink():
        raise ValueError("compile output already exists: " + str(product))
    source = Path(unit["source"])
    source_hash = hashlib.sha256(source.read_bytes()).hexdigest() if source.is_file() else None
    command = [
        *([str(compiler)] if compiler else [sys.executable, "-m", "pcc"]),
        f"--target={target}",
        "--backend=self", "--no-cache", "--emit-obj", str(product),
        *(f"--cpp-arg=-I{path}" for path in [*python_includes, *unit["includes"]]),
        *(f"--cpp-arg={define}" for define in unit["defines"]),
        unit["source"],
    ]
    # No compiler to delegate to: every object here comes from pcc.
    env = dict(os.environ, PYTHONPATH=str(ROOT), PYTHONDONTWRITEBYTECODE="1",
               PCC_NO_AUTO_PCC1="1", PCC_DISABLE_PARALLEL="1",
               PATH="/nonexistent",
               PCC_REPO_ROOT=str(ROOT), PCC_SOURCE_ROOT=str(ROOT),
               CC="/nonexistent", CXX="/nonexistent")
    if compiler:
        env.pop("PYTHONPATH")
    try:
        ran = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True,
                             timeout=UNIT_TIMEOUT)
        lines, code = ran.stderr.splitlines(), ran.returncode
    except subprocess.TimeoutExpired:
        lines, code = [f"Error: no result after {UNIT_TIMEOUT} seconds"], None
    implicit = sorted({line.removeprefix(IMPLICIT) for line in lines if line.startswith(IMPLICIT)})
    messages = [line for line in lines if line.strip() and not line.startswith(IMPLICIT)]
    product.with_name(product.name + ".log").write_text("\n".join([shlex.join(command), *messages]) + "\n")
    built = code == 0 and product.is_file() and not product.is_symlink() and product.stat().st_size > 0
    if built and (not source_hash or hashlib.sha256(source.read_bytes()).hexdigest() != source_hash):
        raise ValueError("source changed during compilation: " + str(source))
    if code == 0 and not built:
        messages.append("error: no fresh object from compiler")
    errors = [line for line in messages if re.search("error", line, re.IGNORECASE)] or messages
    return {
        "output": unit["output"], "source": unit["source"],
        "language": unit["language"], "group": unit["group"],
        "source_sha256": source_hash,
        "object_sha256": hashlib.sha256(product.read_bytes()).hexdigest() if built else None,
        "returncode": code,
        "status": "failed" if not built else "implicit" if implicit else "object",
        "implicit": implicit,
        "error": "" if built else (errors[-1] if errors else f"pcc exited with {code}"),
    }


def require_implicit_diagnostics(directory, target, compiler):
    """Reject a compiler that silently accepts calls with an unknown ABI."""
    directory.mkdir()
    source = directory / "diagnostic.c"
    source.write_text(
        "extern double declared(double);\n"
        "double probe(double x) { return declared(x) + undeclared_probe(x); }\n")
    unit = {"source": str(source), "output": "diagnostic.o", "group": "probe",
            "language": "C", "defines": [], "includes": []}
    row = compile_unit(unit, directory, [], target, compiler)
    if row["status"] != "implicit" or row["implicit"] != ["undeclared_probe"]:
        raise ValueError(f"compiler failed the implicit declaration probe: {row}")


def summarize(rows):
    """Return {"core C": {"object": n, "total": n}, ...}."""
    table = {}
    for row in rows:
        cell = table.setdefault(f"{row['group']} {row['language']}", {"object": 0, "total": 0})
        cell["total"] += 1
        cell["object"] += row["status"] == "object"
    return table


def core_inputs(outputs, rows, directory):
    """Only use successful objects from this run, in Meson's link order."""
    compiled = {row["output"]: row for row in rows}
    if len(compiled) != len(rows):
        raise ValueError("duplicate compile output")
    objects, missing = [], []
    for name in outputs:
        if name not in compiled:
            raise ValueError("link input was not measured: " + name)
        if compiled[name]["status"] != "object":
            missing.append(name)
        else:
            image = (directory / name).read_bytes()
            if not image or hashlib.sha256(image).hexdigest() != compiled[name].get("object_sha256"):
                raise ValueError("link input differs from emitted object: " + name)
            objects.append(image)
    return objects, missing


def extension_modules(build):
    """Return [(Meson's output path, module name)] for every extension of the configured build."""
    targets = json.loads((build / "meson-info/intro-targets.json").read_text())
    return [(Path(target["filename"][0]).resolve().relative_to(build.resolve()).as_posix(), target["name"].split(".")[0])
            for target in targets if target.get("type") == "shared module"]


def core_framework_args(build, module_target):
    """Read the selected module's explicit framework dependencies from Meson."""
    targets = json.loads((build / "meson-info/intro-targets.json").read_text())
    module = (build / module_target).resolve()
    matches = [t for t in targets if t.get("type") == "shared module"
               and any(Path(name).resolve() == module for name in t.get("filename", []))]
    if len(matches) != 1:
        raise ValueError("expected exactly one Meson target for " + module_target)
    args = []
    for group in matches[0]["target_sources"]:
        if "linker" not in group:
            continue
        params = group["parameters"]
        for i, arg in enumerate(params):
            if arg == "-framework":
                if i + 1 == len(params):
                    raise ValueError("missing framework name for " + module_target)
                args.extend((arg, params[i + 1]))
    return args


def native_link_image(compiler, archive, paths, destination, target, link_args, reference):
    """Pass only measured objects to the native driver. Publish its own verified bytes."""
    from scripts.bootstrap_parity import native_environment

    if not paths or destination.exists() or destination.is_symlink():
        raise ValueError("expected measured objects and a fresh extension path")
    with tempfile.TemporaryDirectory(dir=destination.parent) as scratch:
        directory = Path(scratch)
        image = directory / destination.name
        command = [
            str(compiler), "--backend=self", f"--target={target}", "--emit-shared", str(image),
            *(f"--link-arg={arg}" for arg in (*paths[1:], *link_args)), str(paths[0]),
        ]
        env = native_environment(dict(
            os.environ, PCC_REPO_ROOT=str(ROOT), PCC_SOURCE_ROOT=str(ROOT),
            PCC_RUNTIME_ARCHIVE=str(archive), PCC_NO_AUTO_PCC1="1", PCC_TEST_NO_NATIVE_PROVISIONING="1",
        ), directory)
        env.pop("PYTHONPATH", None)
        env.pop("PYTHONHOME", None)
        result = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True, timeout=UNIT_TIMEOUT)
        if result.returncode:
            raise ValueError(f"native extension link failed ({result.returncode}): {result.stderr[-1000:]}")
        if image.is_symlink() or not image.is_file():
            raise ValueError("native linker did not emit a regular file")
        data = image.read_bytes()
        if not data or data != reference:
            raise ValueError("native extension differs from the independent host link: "
                             + hashlib.sha256(data).hexdigest())
        os.replace(image, destination)


def check_extension_link(name, objects, missing, target, runtime, capi, out, link_args=(), suffix=".dylib",
                         native=None):
    """Compare archive resolution with what a separate extension can import."""
    from pcc.backend.macho_exec import _libsystem_exports_symbol, prepare_executable_object
    from pcc.backend.macho_shared import framework_imports, link_shared_library
    from pcc.frontends.cpp.shared import darwin_shared_inputs

    if not objects and missing:
        # Keep the failed translation units in the census. An empty link
        # would hide their diagnostics behind a generic linker error.
        return dict(owner="native pcc" if native else "host pcc", objects=0, missing=missing,
                    runtime_sha256=hashlib.sha256(runtime).hexdigest(), status="blocked",
                    error="no compiled inputs: " + ", ".join(missing), framework_imports=[],
                    archive_unresolved=[], unavailable_imports=[], defines_init=False)

    def required(merged):
        return {s.name for s in merged.symbols if not s.section_index and not s.weak_reference
                and not _libsystem_exports_symbol(s.name)}

    init = "_PyInit_" + name
    inputs, exports = darwin_shared_inputs(objects, target, export_symbols=(init,))
    # A static resolution check can pull in private runtime definitions.
    # The host also publishes its C library. Darwin extensions bind those
    # functions to the program even when libSystem offers the same names.
    linked = prepare_executable_object(inputs, archives=[runtime])
    archive_imports = required(linked)
    del linked
    extension = prepare_executable_object(inputs, _relinked=True, _python_extension=True)
    from pcc.backend.darwin_c_library import extension_imports
    host = set(extension_imports(extension.symbols, capi))
    imports = required(extension)
    frameworks = set(framework_imports(archive_imports | (imports - host), link_args))
    unresolved = sorted(archive_imports - frameworks)
    unavailable = sorted(imports - host - frameworks)
    has_init = any(s.external and s.section_index and s.name == init for s in extension.symbols)
    result = {
        "owner": "native pcc" if native else "host pcc", "objects": len(objects), "missing": missing,
        "runtime_sha256": hashlib.sha256(runtime).hexdigest(),
        "allocation_support": len(inputs) > len(objects),
        "framework_args": list(link_args), "framework_imports": sorted(imports & frameworks),
        "archive_unresolved": unresolved, "needs_host_capi": sorted(imports & capi),
        "unavailable_imports": unavailable, "defines_init": has_init, "status": "blocked",
    }
    if not missing and has_init and not unresolved and not unavailable:
        image = link_shared_library([extension], target=target, identity=name,
                                    export_symbols=exports, host_import_symbols=sorted(imports & capi),
                                    link_args=link_args)
        out.mkdir(parents=True, exist_ok=True)
        destination = out / (name + suffix)
        if native:
            compiler, archive, paths = native
            try:
                native_link_image(compiler, archive, paths, destination, target, link_args, image)
            except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
                result.update(status="failed", error=str(exc))
                return result
            result["matches_host_link"] = True
        else:
            destination.write_bytes(image)
        result.update(status="linked", image_sha256=hashlib.sha256(destination.read_bytes()).hexdigest())
    return result


def revision():
    def git(*arguments):
        return subprocess.run(["git", "-C", str(ROOT), *arguments], capture_output=True, text=True,
                              check=True).stdout.strip()
    modified = git("status", "--porcelain", "--untracked-files=no", "--", "pcc", "utils", "scripts/numpy*.py")
    return git("rev-parse", "HEAD") + ("-modified" if modified else "")


def main(argv=None):
    from pcc.frontends.python.pipeline_targets import host_target_triple
    from pcc.package.build_exec import _materialize_pcc_capi_include, _pcc_runtime_include_dir

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--build-dir", type=Path,
                        help="NumPy's configured Meson build (<source>/build/pcc-package/meson-build)")
    inputs.add_argument("--source", type=Path,
                        help="unconfigured NumPy 2.4.4 source directory for a full Darwin arm64 build")
    parser.add_argument("--out", type=Path, required=True, help="new directory for the result")
    parser.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) // 2))
    parser.add_argument("--only", action="append", default=[], metavar="TEXT",
                        help="compile only units whose output path contains TEXT")
    parser.add_argument("--define", action="append", default=[], metavar="NAME[=VALUE]",
                        help="define a macro in every unit, for example one that NumPy's headers "
                             "let a build override; the report lists them")
    parser.add_argument("--compiler", type=Path, metavar="PCC1",
                        help="native pcc executable to count instead of host pcc")
    parser.add_argument("--cython", type=Path, metavar="EXECUTABLE",
                        help="regenerate selected .pyx.c files using an owned native Cython")
    parser.add_argument("--cython-reference", type=Path, metavar="DIR",
                        help="require byte equality with a separate Cython build directory")
    parser.add_argument("--cython-zstd", type=Path, metavar="LIBRARY",
                        help="stage a target libzstd 1.x only for the native Cython process")
    parser.add_argument("--cython-limited-api", metavar="VERSION",
                        help="define Py_LIMITED_API in the Cython-generated units, for example 0x030e0000")
    parser.add_argument("--link-runtime", type=Path, metavar="ARCHIVE",
                        help="link every extension on Darwin arm64 using a verified pcc runtime, into <out>/site")
    parser.add_argument("--linux-config-runtime", type=Path, metavar="ARCHIVE",
                        help="replace reference Linux config headers with target-proved stock headers")
    options = parser.parse_args(argv)
    if options.linux_config_runtime and options.link_runtime:
        parser.error("owned Linux configuration and Darwin link validation are separate")
    if (options.cython_reference or options.cython_zstd) and not options.cython:
        parser.error("Cython replay options require --cython")
    out = options.out.resolve()
    target = host_target_triple()
    fresh = bool(options.link_runtime and options.cython)
    profile = None
    if options.source:
        if not fresh:
            parser.error("--source requires --link-runtime and --cython")
        source = options.source.resolve(strict=True)
        if out.is_relative_to(source):
            parser.error("place source build output outside the NumPy tree")
        # A relative layout for generated inputs, never created in the source tree.
        build = source / SOURCE_BUILD_DIR
        if options.cython_limited_api is None:
            options.cython_limited_api = "0x030e0000"
    else:
        build = options.build_dir.resolve()
        source = build.parents[2]
    object_plan = None
    archive = compiler_digest = None
    if options.link_runtime:
        from pcc.backend.macho_shared import validate_link_args, validate_target
        from pcc.frontends.python.owned_runtime_build import ensure_target_runtime
        from pcc.package.metadata import current_platform_tag
        from pcc.package.schema import pcc_native_extension_suffix
        from scripts.numpy_head_gate import build_plan, module_link_inputs, validate_plan

        if options.only:
            parser.error("--link-runtime requires the entire census without --only")
        validate_target(target)
        if fresh:
            from scripts import numpy_meson_objects as objects

            if options.source:
                from scripts import numpy_darwin_source as darwin

                profile = darwin.configure(source, options.cython_limited_api)
                object_plan = profile.plan
            else:
                object_plan = objects.configured_plan(build)
            extensions = object_plan.links
        else:
            validate_plan(build_plan(source))
            extensions = {module: (name, module_link_inputs(build, name)[1], core_framework_args(build, module))
                          for module, name in extension_modules(build)}
        for _, _, arguments in extensions.values():
            validate_link_args(arguments)
        archive = Path(ensure_target_runtime(str(ROOT / "pcc/runtime"), target,
                                             explicit_archive=str(options.link_runtime)))
        runtime = archive.read_bytes()
        capi = set(Path(str(archive) + ".capi_syms").read_text().splitlines())
    compiler = options.compiler and options.compiler.resolve(strict=True)
    out.mkdir(parents=True)
    if compiler:
        from scripts.verify_nolibpython import check_native_linkage
        check_native_linkage(compiler)
        compiler_digest = hashlib.sha256(compiler.read_bytes()).hexdigest()
    require_implicit_diagnostics(out / "probe", target, compiler)
    generated = out / "generated"
    from scripts import numpy_api_targets as api, numpy_meson_dispatch as dispatch
    from scripts import numpy_configured_headers as platform_headers, numpy_source_templates as templates
    from scripts import numpy_private_abi as private, numpy_public_abi as abi

    expand_templates = bool(options.link_runtime or (options.cython and not options.only))
    jobs = object_plan.templates if fresh else (templates.destinations(build) if expand_templates else {})
    if fresh:
        (generated / abi.OUTPUT).parent.mkdir(parents=True)
    else:
        regenerated = api.PRODUCTS if expand_templates else ()
        if options.link_runtime:
            regenerated += ("*.dispatch.h",)
        copy_generated(build, generated, replay_cython=options.cython is not None,
                       templates=jobs, regenerated=regenerated)
    owned_headers = {}
    renderer = None
    if options.linux_config_runtime:
        owned_headers, config_runtime = use_owned_linux_configuration(
            source, build, generated, out / "linux-config-proof", options.linux_config_runtime,
        )
    else:
        renderer = use_scalar_configuration(
            source, generated, compiler=compiler, archive=archive, fresh=fresh,
        )
    python_includes = [_materialize_pcc_capi_include(out, execute=True), _pcc_runtime_include_dir()]
    if fresh:
        public = abi.generate(build, out, python_includes, compiler, renderer, profile=profile)
        configuration = private.generate(build, out, python_includes, compiler, archive, renderer, profile=profile)
    if profile:
        units = darwin.units(profile, generated)
        for unit in units:
            unit["defines"].extend("-D" + flag for flag in options.define)
    else:
        units = [unit for unit in read_units(build, generated, options.define)
                 if not options.only or any(text in unit["output"] for text in options.only)]
    if fresh:
        objects.check_sources(object_plan, source, generated, units)
    if options.link_runtime:
        dispatch_headers = dispatch.render(source, generated, units, compiler=compiler, archive=archive)
    if expand_templates:
        api_targets = api.render(
            build, generated, compiler=compiler, archive=archive or options.linux_config_runtime,
            source_plan=object_plan,
        )
        api.check_consumers(source, generated, units)
        src_templates = templates.render_sources(
            build, generated, jobs, compiler=compiler, archive=archive or options.linux_config_runtime,
            source_plan=object_plan,
        )
    if profile:
        from scripts.numpy_head_gate import validate_source_units

        validate_source_units(source, extensions, units)
    elif fresh:
        validate_plan(build_plan(source, source_links=extensions, generated_root=generated))
    if options.cython:
        from scripts.numpy_cython_replay import regenerate

        replay = regenerate(build, generated, units, options.cython,
                            reference=options.cython_reference, limited_api=options.cython_limited_api,
                            zstd=options.cython_zstd, compiler=compiler,
                            archive=archive or options.linux_config_runtime, source_plan=object_plan)
    elif options.cython_limited_api:
        for unit in units:
            if unit["output"].endswith(".pyx.c.o"):
                unit["defines"].append("-DPy_LIMITED_API=" + options.cython_limited_api)
    if fresh:
        platform_headers.check_consumers(source, generated, units, python_includes)
        # Only the full, source-verified package build uses relocatable
        # assertion diagnostics. Keep the ordinary compile inventory intact.
        from scripts.numpy_build_info import assertion_define

        units = [dict(unit, defines=[*unit["defines"], assertion_define(source)])
                 if unit["language"] == "C++" else unit for unit in units]
    with ThreadPoolExecutor(options.jobs) as pool:
        rows = list(pool.map(
            lambda unit: compile_unit(unit, out / "objects", python_includes, target, compiler), units))
    if compiler and hashlib.sha256(compiler.read_bytes()).hexdigest() != compiler_digest:
        raise ValueError("native compiler changed during the census")
    report = {
        "claim": f"{'native' if compiler else 'host'} pcc object emission; no link, import or execution",
        "compiler": compiler and {"path": str(compiler), "sha256": compiler_digest},
        "revision": revision(), "target": target, "configuration": "scalar", "defines": options.define,
        "numpy": source.name, "summary": summarize(rows), "units": rows,
    }
    from scripts.numpy_source_frontier import verify_headers

    if renderer:
        if renderer["compiler_sha256"] != compiler_digest:
            raise ValueError("CPU renderer compiler changed during the census")
        if options.link_runtime and renderer["runtime_sha256"] != hashlib.sha256(runtime).hexdigest():
            raise ValueError("CPU renderer runtime changed during the census")
        verify_headers({generated / path: renderer["header_sha256"] for path in renderer["headers"]})
        report["cpu_renderer"] = renderer
    if owned_headers:
        verify_headers(owned_headers)
        report["owned_linux_config"] = {
            "runtime_sha256": config_runtime,
            "headers": {path.relative_to(generated).as_posix(): digest for path, digest in owned_headers.items()},
        }
    if options.cython:
        report["cython"] = replay
    if expand_templates:
        expected_runtime = renderer["runtime_sha256"] if renderer else config_runtime
        if (src_templates["renderer"]["compiler_sha256"] != compiler_digest
                or src_templates["renderer"]["runtime_sha256"] != expected_runtime):
            raise ValueError("NumPy template renderer compiler or runtime changed")
        verify_headers({generated / dest: src_templates["products"][name] for dest, name in jobs.items()})
        report["source_templates"] = src_templates
        for tool in api_targets["renderers"].values():
            if tool["compiler_sha256"] != compiler_digest or tool["runtime_sha256"] != expected_runtime:
                raise ValueError("NumPy API generator compiler or runtime changed")
        verify_headers({generated / api.CORE / name: value for name, value in api_targets["products"].items()})
        report["api_targets"] = api_targets
    if options.link_runtime:
        tool = dispatch_headers["renderer"]
        if tool["compiler_sha256"] != compiler_digest or tool["runtime_sha256"] != expected_runtime:
            raise ValueError("NumPy dispatch compiler or runtime changed")
        if dispatch.products(generated, dispatch_headers["products"]) != dispatch_headers["products"]:
            raise ValueError("NumPy dispatch products changed")
        dispatch.check_consumers(source, generated, units, dispatch_headers["products"])
        report["dispatch"] = dispatch_headers
        owner = "native" if compiler else "host"
        report["claim"] = f"{owner} pcc object emission and extension links, no import or execution"
        suffix = pcc_native_extension_suffix(current_platform_tag())
        with ProcessPoolExecutor(options.jobs) as pool:
            links = {module: pool.submit(
                check_extension_link, name, *core_inputs(outputs, rows, out / "objects"), target, runtime, capi,
                out / "site" / Path(module).parent, arguments, suffix,
                (compiler, archive, [out / "objects" / path for path in outputs]) if compiler else None,
            ) for module, (name, outputs, arguments) in extensions.items()}
            report["links"] = {module: link.result() for module, link in links.items()}
        if compiler:
            if hashlib.sha256(compiler.read_bytes()).hexdigest() != compiler_digest or archive.read_bytes() != runtime:
                raise ValueError("compiler or runtime changed during extension linking")
            for _, outputs, _ in extensions.values():
                core_inputs(outputs, rows, out / "objects")
        if all(link["status"] == "linked" for link in report["links"].values()):
            from scripts.numpy_build_info import render

            report["build_info"] = render(out, source, report)
    if fresh:
        if profile:
            if darwin.configure(source, options.cython_limited_api) != profile:
                raise ValueError("NumPy source configuration changed during compilation")
            report["source_configuration"] = profile.evidence()
        elif objects.configured_plan(build) != object_plan:
            raise ValueError("NumPy extension plan changed during compilation")
        report["extension_plan"] = objects.evidence(object_plan)
        if public != abi.evidence(build, out, renderer, profile=profile):
            raise ValueError("NumPy public ABI changed during compilation")
        report["public_abi"] = public
        if all(link["status"] == "linked" for link in report["links"].values()):
            private.check_lapack(out, report["links"])
        from scripts.numpy_build_info import _driver
        if configuration != private.evidence(build, out, python_includes, _driver(out, report),
                                              renderer, profile=profile):
            raise ValueError("NumPy private configuration changed during compilation")
        report["private_abi"] = configuration
        platform_headers.check_products(generated, report)
    (out / "census.json").write_text(json.dumps(report, indent=1) + "\n")
    print(f"{source.name}, {target}, " + (f"{compiler} with the headers of " if compiler else "pcc ") + report["revision"])
    for name, cell in sorted(report["summary"].items()):
        print(f"{name}: {cell['object']}/{cell['total']}")
    reasons = collections.Counter(
        "no prototype: " + ", ".join(row["implicit"]) if row["status"] == "implicit" else row["error"]
        for row in rows if row["status"] != "object")
    for reason, count in reasons.most_common():
        print(f"{count:4} {reason[:200]}")
    if options.link_runtime:
        for module, (name, outputs, _) in extensions.items():
            link = report["links"][module]
            if "error" in link:
                print(f"{name}: {link['error']}", file=sys.stderr)
            print(f"{name} link {link['status']}, {link['objects']}/{len(outputs)} objects, "
                  f"{len(link['framework_imports'])} framework imports, "
                  f"{len(link['archive_unresolved'])} unresolved with runtime, "
                  f"{len(link['unavailable_imports'])} unavailable imports")
        if any(link["status"] != "linked" for link in report["links"].values()):
            raise SystemExit(1)
    if options.cython and any(row["status"] == "generation-failed" for row in rows):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
