"""Compile the same C extension and Python entry with CPython and owned pcc."""
import os
from pathlib import Path
import platform
import subprocess
import sys
import sysconfig

ROOT = Path(__file__).resolve().parents[2]
# pipeline_self_backend_link.native_extension_exports_supported: elsewhere the
# compiler refuses a program that imports a C extension.
NO_EXTENSION_LOADER = (None if sys.platform == "darwin" and platform.machine() == "arm64"
                       or sys.platform == "linux" and platform.machine() in ("x86_64", "aarch64")
                       else "requires the owned Darwin arm64 or Linux extension loader")
NO_SHARED_LINKER = NO_EXTENSION_LOADER


def run_probe(command, cwd, expected):
    run = subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=30)
    actual = (run.returncode, run.stdout, run.stderr)
    assert actual == (0, expected, ""), actual


def module_directory(site, package):
    """Where the extension belongs: in ``site``, or in a package of it with an ``__init__``."""
    if package is None:
        return site
    directory = site / package
    directory.mkdir()
    (directory / "__init__.py").write_text("level = 'package'\n")
    return directory


def run_reference(tmp_path, name, source_text, program, expected, package=None):
    source = tmp_path / (name + ".c")
    source.write_text(source_text)
    command = [os.environ.get("CC", "cc"), "-shared", "-fPIC", "-pthread",
               "-I" + sysconfig.get_paths()["include"], str(source), "-o",
               str(module_directory(tmp_path, package) / (name + ".so"))]
    if sys.platform == "darwin":
        command.extend(["-undefined", "dynamic_lookup"])
    subprocess.run(command, check=True, timeout=30)
    run_probe([sys.executable, "-c", program], tmp_path, expected)


def module_exports(name, defined, prefix):
    """The functions of the extension that the loader looks for, of those it defines."""
    names = (prefix + "PyModExport_" + name, prefix + "PyInit_" + name)
    return [one for one in names if one in defined]


def extension_library(source, name, symbols, runtime_archive, work):
    """The extension as a shared library that pcc compiles and links.

    ``symbols`` are C API functions that it has to take from the program, as
    the macOS linker spells them.
    """
    from pcc import build

    artifact = build(source, kind="object", backend="self", use_compile_cache=False,
                     out_dir=work / "obj", include_dirs=[
                         ROOT / "pcc/include/python", ROOT / "pcc/runtime/include"])
    capi = set(Path(str(runtime_archive) + ".capi_syms").read_text().splitlines())
    if sys.platform == "darwin":
        from pcc.backend.macho_exec import _external_symbol_state
        from pcc.backend.macho_shared import link_shared_library

        objects = [Path(artifact.output_path).read_bytes()]
        defined, imports = _external_symbol_state(objects)
        assert symbols <= imports & capi
        return link_shared_library(
            objects, target="arm64-apple-darwin", identity=name,
            host_import_symbols=sorted(imports & capi), export_symbols=module_exports(name, defined, "_"))
    from pcc.backend.elf_shared import link_shared_library
    from pcc.backend.elf_x86_64 import _global_state
    from pcc.backend.linux_c_library import c_library_names
    from pcc.backend.owned_object_emit import assemble_position_independent
    from pcc.frontends.python.pipeline_targets import host_target_triple

    obj = assemble_position_independent(artifact.ir_text, host_target_triple())
    defined, imports = map(set, _global_state([obj]))
    assert {symbol[1:] for symbol in symbols} <= imports & capi
    return link_shared_library(
        [obj], export_symbols=module_exports(name, defined, ""),
        host_import_symbols=(*sorted(imports & capi), *c_library_names(obj.machine)))


def run_native(tmp_path, name, source_text, program, expected, symbols, pcc_runtime_archive, monkeypatch,
               package=None):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / (name + ".c")
    source.write_text(source_text)
    library = extension_library(source, name, symbols, pcc_runtime_archive, tmp_path)
    site = tmp_path / "site"
    site.mkdir()
    (module_directory(site, package) / (name + ".so")).write_bytes(library)
    main, binary = tmp_path / "main.py", tmp_path / "main"
    main.write_text(program)
    monkeypatch.setenv("PCC_PACKAGE_SITE", str(site))
    monkeypatch.setenv("PCC_SELF_LINK", "pcc")
    compile_python(str(main), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    run_probe([str(binary)], tmp_path, expected)
