"""Focused source for the import-safe developer/build-tool stdlib batch."""
from __future__ import annotations

import cProfile as host_cprofile
import compileall as host_compileall
import os
import subprocess
import sys
from pathlib import Path
from profiling import tracing as host_tracing

import pytest

from pcc.stdlib import cProfile as port_cprofile
from pcc.stdlib import compileall as port_compileall
from pcc.stdlib.profiling import tracing as port_tracing


def test_devtool_public_exports_match_cpython():
    assert port_cprofile.__all__ == host_cprofile.__all__
    assert port_tracing.__all__ == host_tracing.__all__
    assert port_compileall.__all__ == host_compileall.__all__


def _write_zipapp_source(root):
    root.mkdir()
    (root / "__main__.py").write_text(
        "from demo import value\nprint(value())\n", encoding="utf-8"
    )
    (root / "demo.py").write_text(
        "def value():\n    return 'zipapp-ok'\n", encoding="utf-8"
    )
    package = root / "package"
    package.mkdir()
    (package / "data.txt").write_bytes(b"developer tool payload\n")


def test_compileall_reports_no_cpython_bytecode_honestly(tmp_path):
    missing = tmp_path / "missing.py"
    assert port_compileall.compile_file(missing, quiet=2) is True
    assert host_compileall.compile_file(missing, quiet=2) is True

    non_python = tmp_path / "README"
    non_python.write_text("source data", encoding="utf-8")
    assert port_compileall.compile_file(non_python, quiet=2) is True
    assert host_compileall.compile_file(non_python, quiet=2) is True

    source = tmp_path / "module.py"
    source.write_text("VALUE = 42\n", encoding="utf-8")
    assert port_compileall.compile_file(source, quiet=2) is False
    assert not (tmp_path / "__pycache__").exists()

    empty = tmp_path / "empty"
    empty.mkdir()
    assert port_compileall.compile_dir(empty, quiet=2) is True
    assert host_compileall.compile_dir(empty, quiet=2) is True
    missing_dir = tmp_path / "missing-dir"
    assert port_compileall.compile_dir(missing_dir, quiet=2) is True
    assert host_compileall.compile_dir(missing_dir, quiet=2) is True

    nested = tmp_path / "nested"
    nested.mkdir()
    child = nested / "child"
    child.mkdir()
    (child / "module.py").write_text("VALUE = 7\n", encoding="utf-8")
    assert port_compileall.compile_dir(nested, maxlevels=0, quiet=2) is True
    assert host_compileall.compile_dir(nested, maxlevels=0, quiet=2) is True
    assert port_compileall.compile_dir(nested, maxlevels=-1, quiet=2) is True
    with pytest.raises(NotImplementedError, match="symlink destination"):
        port_compileall.compile_file(
            child / "module.py", quiet=2, limit_sl_dest=nested
        )


def test_cprofile_import_state_and_sampling_boundary():
    # CPython 3.15's cProfile re-exports profiling.tracing's run, runctx and
    # Profile; label stays in profiling.tracing.
    assert port_cprofile.Profile is port_tracing.Profile
    assert port_cprofile.Profile().getstats() == host_cprofile.Profile().getstats()
    assert port_cprofile.Profile().clear() is None
    assert hasattr(port_cprofile, "label") == hasattr(host_cprofile, "label")
    assert port_tracing.label("native") == host_tracing.label("native")
    with pytest.raises(NotImplementedError, match="profiling events"):
        port_cprofile.Profile().enable()
    with pytest.raises(NotImplementedError, match="profiling events"):
        port_cprofile.runctx("pass", {}, {})


@pytest.mark.parametrize("module_name", ["cProfile", "compileall", "zipapp"])
def test_devtool_ports_are_selected_by_recursive_stdlib_registry(module_name):
    from pcc.frontends.python import pipeline

    source = pipeline._locate_native_stdlib_module_source(module_name)
    assert source is not None
    assert Path(source).as_posix().endswith("/pcc/stdlib/" + module_name + ".py")
    assert module_name not in pipeline._NATIVE_BUILTIN_IMPORTS


@pytest.mark.integration
def test_devtool_imports_and_zipapp_match_cpython_no_libpython(tmp_path):
    source_tree = tmp_path / "compiled-app"
    _write_zipapp_source(source_tree)
    archive_path = tmp_path / "compiled-app.pyz"
    generated_tree = tmp_path / "compiled-generated"
    generated_tree.mkdir()
    (generated_tree / "worker.py").write_text(
        "def main():\n    print('compiled-generated')\n", encoding="utf-8"
    )
    generated_archive = tmp_path / "compiled-generated.pyz"
    missing_path = tmp_path / "never-created.py"
    compile_source = tmp_path / "native-compile.py"
    compile_source.write_text("VALUE = 99\n", encoding="utf-8")
    empty_compile_dir = tmp_path / "empty-compile-dir"
    empty_compile_dir.mkdir()
    source = '''\
import cProfile
import compileall
import profiling.tracing
import zipapp
import zipfile

print("cprofile-empty", cProfile.Profile().getstats())
print("cprofile-label", profiling.tracing.label("native"))
print("compileall-missing", compileall.compile_file(%(missing)r, quiet=2))
print("compileall-empty", compileall.compile_dir(%(empty_dir)r, quiet=2))
print("compileall-source", compileall.compile_file(%(compile_source)r, quiet=2))
zipapp.create_archive(
    %(source_tree)r,
    %(archive_path)r,
    interpreter="/usr/bin/env python3",
    compressed=True,
)
print("interpreter", zipapp.get_interpreter(%(archive_path)r))
with zipfile.ZipFile(%(archive_path)r) as archive:
    for name in sorted(archive.namelist()):
        info = archive.getinfo(name)
        print("member", name, info.compress_type, archive.read(name))
zipapp.create_archive(
    %(generated_tree)r,
    %(generated_archive)r,
    main="worker:main",
)
with zipfile.ZipFile(%(generated_archive)r) as archive:
    print("generated-main", archive.read("__main__.py"))
''' % {
        "missing": str(missing_path),
        "empty_dir": str(empty_compile_dir),
        "compile_source": str(compile_source),
        "source_tree": str(source_tree),
        "archive_path": str(archive_path),
        "generated_tree": str(generated_tree),
        "generated_archive": str(generated_archive),
    }
    src = tmp_path / "devtool_probe.py"
    src.write_text(source, encoding="utf-8")
    executable = tmp_path / "devtool_probe"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    env.pop("PCC_RUNTIME_CC", None)

    build = subprocess.run(
        [
            "uv",
            "run",
            "pcc",
            "--backend",
            "self",
            "--ir-scaffold=on",
            str(src),
            "-o",
            str(executable),
        ],
        text=True,
        capture_output=True,
        timeout=900,
        env=env,
    )
    assert build.returncode == 0, build.stdout + build.stderr
    assert "PCC-PY-COMPILE-001" not in build.stdout + build.stderr

    no_host_env = env.copy()
    no_host_env["PCC_HOST_PYTHON"] = "/usr/bin/false"
    no_host_env["PATH"] = str(tmp_path / "no-host-python")
    actual = subprocess.run(
        [str(executable)],
        text=True,
        capture_output=True,
        timeout=120,
        env=no_host_env,
    )
    assert actual.returncode == 0, actual.stdout + actual.stderr
    assert not (tmp_path / "__pycache__").exists()
    expected = subprocess.run(
        [sys.executable, str(src)],
        text=True,
        capture_output=True,
        timeout=120,
        env=env,
    )
    assert expected.returncode == 0, expected.stdout + expected.stderr
    assert "compileall-source False\n" in actual.stdout
    assert "compileall-source True\n" in expected.stdout
    assert actual.stdout.replace(
        "compileall-source False\n", "compileall-source True\n"
    ) == expected.stdout
