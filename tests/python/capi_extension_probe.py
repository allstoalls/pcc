"""Compile the same C extension and Python entry with CPython and owned pcc."""
import os
from pathlib import Path
import platform
import subprocess
import sys
import sysconfig

ROOT = Path(__file__).resolve().parents[2]
NO_SHARED_LINKER = (None if sys.platform == "darwin" and platform.machine() == "arm64"
                    else "requires owned Darwin arm64 shared libraries")
# pipeline_self_backend_link.native_extension_exports_supported: elsewhere the
# compiler refuses a program that imports a C extension.
NO_EXTENSION_LOADER = (None if sys.platform == "darwin" and platform.machine() == "arm64"
                       else "requires the owned Darwin arm64 extension loader")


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


def run_native(tmp_path, name, source_text, program, expected, symbols, pcc_runtime_archive, monkeypatch,
               package=None):
    from pcc import build
    from pcc.backend.macho_exec import _external_symbol_state
    from pcc.backend.macho_shared import link_shared_library
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / (name + ".c")
    source.write_text(source_text)
    artifact = build(source, kind="object", backend="self", use_compile_cache=False,
                     out_dir=tmp_path / "obj", include_dirs=[
                         ROOT / "utils/fake_libc_include", ROOT / "pcc/runtime/include"])
    objects = [Path(artifact.output_path).read_bytes()]
    _, imports = _external_symbol_state(objects)
    capi = set(Path(str(pcc_runtime_archive) + ".capi_syms").read_text().splitlines())
    assert symbols <= imports & capi
    site = tmp_path / "site"
    site.mkdir()
    (module_directory(site, package) / (name + ".so")).write_bytes(link_shared_library(
        objects, target="arm64-apple-darwin", identity=name,
        host_import_symbols=sorted(imports & capi), export_symbols=["_PyInit_" + name]))
    main, binary = tmp_path / "main.py", tmp_path / "main"
    main.write_text(program)
    monkeypatch.setenv("PCC_PACKAGE_SITE", str(site))
    monkeypatch.setenv("PCC_SELF_LINK", "pcc")
    compile_python(str(main), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    run_probe([str(binary)], tmp_path, expected)
