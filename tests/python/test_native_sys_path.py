"""sys.path is one list for every module of a native program.

The modules of a program read the same list, see what another module puts
into it and see a list that another module assigns to the name.
"""
from __future__ import annotations

from importlib import metadata
import os
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.mark.parametrize("platform,raw,absolute,expected", [
    ("win32", r"sub\main.py", r"C:\work\sub\main.py", r"C:\work\sub"),
    ("win32", "C:/main.py", "C:\\main.py", "C:\\"),
    ("win32", r"\\server\share\main.py", r"\\server\share\main.py", r"\\server\share"),
    ("win32", "script.py", r"\\?\D:\第二\main.py", r"\\?\D:\第二"),
    ("win32", r"C:\first/two\app.py", None, r"C:\first/two"),
    ("linux", "link.py", r"/app/real\name.py", "/app"),
    ("darwin", "entry.py", "/entry.py", "/"),
    ("linux", "missing.py", None, ""),
])
def test_sys_path_first_uses_the_target_script_directory(platform, raw, absolute, expected):
    from tests.python.owned_runtime_model import Obj, Runtime

    runtime = Runtime()
    runtime.load(Path(__file__).resolve().parents[2] / "pcc/runtime/py/py_os_substrate.py")
    arg = runtime.cstr(raw)
    buffers = []

    def full_path(path, output, capacity):
        assert platform == "win32" and path is arg
        buffers.append(output)
        if absolute is None:
            return None
        size = len(absolute.encode()) + 1
        assert size <= capacity
        runtime.memcpy(output, runtime.cstr(absolute), size)
        return output

    def realpath(path):
        assert platform != "win32" and path is arg
        return runtime.cstr(absolute) if absolute is not None else None

    runtime.ns.update(
        target_sys_platform=lambda: runtime.cstr(platform),
        py_program_mode=lambda: 1,
        py_program_argv=lambda i: (arg,)[i],
        windows_full_path=full_path,
        py_path_realpath=realpath,
        py_os_getcwd_str=lambda: Obj("str", "other directory"),
    )
    assert runtime.ns["_sys_path_first"]().value == expected
    assert len(buffers) == int(platform == "win32")
    assert all(p.memory.freed for p in buffers)
    assert not arg.memory.freed


@pytest.mark.parametrize("failure", ["", "copy", "normalize", "append"])
def test_site_cursor_uses_target_separator_and_releases_snapshot(failure):
    from tests.python.owned_runtime_model import Obj, Runtime

    runtime = Runtime()
    source = Path(__file__).resolve().parents[2] / "pcc/runtime/py/py_os_substrate.py"
    runtime.load(source)
    snapshot = runtime.cstr(r" ;C:\one;;D:\two;C:\one; ")
    error = Obj("exception", (19, "allocation failed"))

    def copy(name, output):
        assert runtime.raw(name) == b"PCC_PACKAGE_SITE"
        if failure == "copy":
            return -1
        runtime.write(output, 0, snapshot)
        return 0

    def normalize(path):
        assert not snapshot.memory.freed
        if failure == "normalize" and path.value == r"D:\two":
            runtime.error = error
            return None
        return path

    def append(items, item):
        if failure == "append" and item.value == r"D:\two":
            runtime.error = error
            return
        runtime.list_append(items, item)

    runtime.ns.update(
        target_sys_platform=lambda: runtime.cstr("win32"),
        _sys_path_first=lambda: Obj("str", r"C:\app"),
        pcc_platform_getenv_copy=copy,
        py_list_contains=lambda items, item: int(any(v.value == item.value for v in items.value)),
        py_list_append=append,
        py_str_strip=lambda path: Obj("str", path.value.strip()),
        py_str_byte_len=lambda path: len(path.value.encode()),
        py_os_path_expanduser=lambda path: path,
        py_os_path_abspath=normalize,
    )
    result = runtime.ns["py_sys_path_new"]()
    if failure:
        assert result is None
        assert runtime.error.value[0] == 19
        if failure != "copy":
            assert runtime.error is error
    else:
        assert [path.value for path in result.value] == [r"C:\app", r"C:\one", r"D:\two"]
        assert runtime.error is None
    assert snapshot.memory.freed == (failure != "copy")
    assert not runtime.frames and not runtime.leases

_READER = '''
import sys


def current():
    return sys.path


def assign(value):
    sys.path = value
'''

_PROGRAM = '''
import gc
import sys

import path_reader

first = sys.path
print(first is sys.path, first is path_reader.current(), type(first).__name__, isinstance(first[0], str))
start = len(first)
sys.path[:0] = ["front", "second"]
sys.path.append("back")
gc.collect()
print(len(path_reader.current()) - start, path_reader.current()[:2], path_reader.current()[-1])
del sys.path[0]
print(path_reader.current()[0], len(first) - start)
sys.path = ["assigned"]
gc.collect()
print(sys.path, path_reader.current(), first is sys.path, len(first) - start)
path_reader.assign(first)
print(sys.path is first, sys.path[-1])
'''


@pytest.mark.integration
def test_every_module_reads_and_changes_one_sys_path(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    (tmp_path / "path_reader.py").write_text(_READER, encoding="utf-8")
    source = tmp_path / "main.py"
    source.write_text(_PROGRAM, encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, "-B", str(source)], capture_output=True, text=True, timeout=60, cwd=tmp_path,
    )
    assert expected.returncode == 0, expected.stderr[-2000:]
    assert expected.stdout.splitlines() == [
        "True True list True",
        "3 ['front', 'second'] back",
        "second 2",
        "['assigned'] ['assigned'] False 2",
        "True back",
    ]
    binary = tmp_path / "main.out"
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60, cwd=tmp_path)
    assert (native.returncode, native.stderr) == (0, "")
    assert native.stdout == expected.stdout


_SITES = '''
import gc
import os
import sys
from importlib.metadata import PackageNotFoundError, version
from pcc.extern import c_obj, c_str, extern

extension = extern("py_native_extension_path", (c_str,), c_obj)


def lookup(name):
    try:
        return version(name)
    except PackageNotFoundError as error:
        return type(error).__name__


def main():
    original = sys.path
    gc.collect()
    print(original is sys.path, len(original))
    for path in original[1:]:
        print(path)
    print(lookup("sample-pcc-site"), lookup("pcc-in-script"), lookup("host-only-pcc"))
    found = extension("probe_site")
    print(os.path.normpath(found) if found is not None else "missing")
    del original[1:2]
    gc.collect()
    print(lookup("sample-pcc-site"))


main()
'''


def _install_metadata(site, name, version):
    info = site / f"{name}-{version}.dist-info"
    info.mkdir(parents=True)
    (info / "METADATA").write_text(
        f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n", encoding="utf-8",
    )


@pytest.mark.integration
def test_only_explicit_package_sites_follow_script(tmp_path, python_program_compiler, pcc_runtime_archive):
    """importlib.metadata.DistributionFinder.Context.path defaults to sys.path."""
    root = tmp_path.resolve()
    first, second, host = root / "first site", root / "第二", root / "host"
    _install_metadata(root, "pcc_in_script", "1.0")
    _install_metadata(first, "pcc_in_script", "2.0")
    _install_metadata(first, "sample_pcc_site", "3.1")
    _install_metadata(second, "sample_pcc_site", "3.2")
    _install_metadata(host, "host_only_pcc", "9.9")
    for folder in (first, second, host):
        (folder / "probe_site.so").touch()
    source = root / "main.py"
    source.write_text(_SITES, encoding="utf-8")
    binary = root / ("main.exe" if os.name == "nt" else "main.bin")
    python_program_compiler(
        str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive),
    )
    env = dict(os.environ, HOME=str(root), USERPROFILE=str(root),
               PYTHONPATH=str(host), PYTHONHOME=str(host), PATH=str(host))
    env.pop("PCC_PACKAGE_SITE", None)
    missing = "PackageNotFoundError"
    for raw, sites in [
        (None, []),
        (os.pathsep.join(["", " ", ""]), []),
        (os.pathsep.join(["", " first site ", " ", "./first site/.", "~/第二", str(root), ""]),
         [first, second]),
        (os.pathsep.join([str(second), str(first), str(second)]), [second, first]),
    ]:
        if raw is not None:
            env["PCC_PACKAGE_SITE"] = raw
        native = subprocess.run([str(binary)], cwd=root, env=env, text=True, encoding="utf-8",
                                capture_output=True, timeout=35)
        assert (native.returncode, native.stderr) == (0, ""), (raw, native.stderr)
        roots = [str(root), *map(str, sites)]
        versions = [d.version for d in metadata.distributions(name="sample-pcc-site", path=roots)]
        script = next(metadata.distributions(name="pcc-in-script", path=roots)).version
        assert native.stdout.splitlines() == [
            f"True {len(roots)}", *roots[1:],
            f"{versions[0] if versions else missing} {script} {missing}",
            str(sites[0] / "probe_site.so") if sites else "missing",
            versions[1] if len(versions) > 1 else missing,
        ], raw
