"""Path.stat and os.stat use real, exact platform metadata (not float rounding)."""
from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess
import sys

import pytest

from test_native_os_fstat_dup import LAYOUTS


@pytest.mark.parametrize("platform,machine,triple,_call,offsets", LAYOUTS, ids=[row[2] for row in LAYOUTS])
@pytest.mark.parametrize("follow", [True, False])
def test_path_stat_record_target_layout(platform, machine, triple, _call, offsets, follow, tmp_path, monkeypatch):
    from pcc.frontends.python import pipeline
    from pcc.frontends.python.codegen.unsafe_lowering import UnsafeIntrinsicMixin

    monkeypatch.setattr(UnsafeIntrinsicMixin, "_target_sys_platform_text", lambda self: platform)
    monkeypatch.setattr(UnsafeIntrinsicMixin, "_target_machine_text", lambda self: machine)
    intrinsic = "stat_fields" if follow else "lstat_fields"
    source = tmp_path / "stat_probe.py"
    source.write_text(
        "from pcc import i64\n"
        "from pcc.extern import c_abi_export, c_ptr\n"
        f"from pcc.unsafe import {intrinsic}\n"
        "__pcc_freestanding__ = True\n"
        "@c_abi_export('probe')\n"
        "def probe(path: c_ptr, out: c_ptr) -> i64:\n"
        f"    return {intrinsic}(path, out)\n",
        encoding="utf-8",
    )
    target = tmp_path / "stat_probe.ll"
    pipeline.compile_python(str(source), str(target), emit_llvm_only=True,
                            python_library=True, target_triple=triple)
    body = re.search(r"^define [^\n]*@probe\(.*?^}", target.read_text(), re.M | re.S).group(0)
    if platform == "linux" and machine == "x86_64":
        assert re.search(r'"syscall"[^\n]*\(i64 '+("4" if follow else "6")+",", body)
    elif platform == "linux":
        line = next(line for line in body.splitlines() if '"svc #0"' in line)
        assert "i64 79, i64 -100," in line and ("i64 0," if follow else "i64 256,") in line
    else:
        assert ("@stat(" if follow else "@lstat(") in body
        assert "@__error(" in body
    read = [int(value) for value in re.findall(r"getelementptr i8, ptr %unsafe\.stat\.ptr[\w.]*, i64 (\d+)", body)]
    written = [int(value) for value in re.findall(r"getelementptr i8, ptr %out, i64 (\d+)", body)]
    assert read == offsets
    assert written == [8 * index for index in range(len(offsets))]
    assert body.index("unsafe.stat.success") < body.index("getelementptr i8, ptr %out")
    assert "@open(" not in body and "@fstat(" not in body


@pytest.mark.parametrize("mtime", [1700000000123456789, -876543211])
def test_host_providers_preserve_full_ns_and_path_semantics(tmp_path, mtime):
    from pcc.stdlib import os as owned_os
    from pcc.stdlib import pathlib as owned_pathlib
    target = tmp_path / "target"
    target.write_bytes(b"exact")
    os.utime(target, ns=(mtime, mtime))
    actual = os.stat(target)
    # Filesystems may limit precision: use the actual stored integer.
    assert owned_pathlib.Path(str(target)).stat().st_mtime_ns == actual.st_mtime_ns
    assert owned_os.stat(target).st_mtime_ns == actual.st_mtime_ns
    assert owned_os.stat(os.fsencode(target)).st_mode == actual.st_mode
    if os.name != "nt":
        link = tmp_path / "link"
        link.symlink_to(target)
        assert owned_os.stat(link).st_ino == actual.st_ino
        assert owned_os.lstat(link).st_ino == os.lstat(link).st_ino
        link.unlink()
    with pytest.raises(FileNotFoundError) as info:
        owned_os.stat(tmp_path/"missing")
    assert info.value.errno == 2
    with pytest.raises(ValueError):
        owned_os.stat("bad\x00path")


_PROGRAM = '''
import os
import sys
from pathlib import Path

root = sys.argv[1]
target = root + "/target"
print(Path(target).stat().st_mtime_ns)
print(Path(target).stat().st_size)
print(Path(target).stat().st_mode & 0o170000)
if sys.platform != "win32":
    a = os.stat(target)
    b = os.stat(target.encode())
    c = os.stat(Path(target))
    print(a.st_mtime_ns, a.st_atime_ns, a.st_ctime_ns, a.st_ino, a.st_dev, a.st_size, a.st_mode)
    print(a == b == c)
    print(os.stat(root + "/link").st_ino == a.st_ino)
    print(os.lstat(root + "/link").st_mode & 0o170000)
    print(os.stat(root + "/link", follow_symlinks=False).st_mode & 0o170000)
    print(os.stat(root + "/fifo").st_mode & 0o170000)
    with open(target, "rb") as stream:
        print(os.fstat(stream.fileno()).st_mtime_ns == a.st_mtime_ns)
    try:
        os.stat(root + "/missing")
    except FileNotFoundError as e:
        print(e.errno, e.filename == root + "/missing")
    try:
        os.stat("bad\x00path")
    except ValueError:
        print("nul")
'''


@pytest.mark.integration
def test_native_path_stat_exact_ns_and_nonblocking_metadata(tmp_path, pcc_runtime_archive):
    """Run native on same files as CPython, including FIFO and dangling errors."""
    from pcc.frontends.python.pipeline import compile_python
    root = tmp_path / "same-input"
    root.mkdir()
    target = root / "target"
    target.write_bytes(b"exact")
    os.utime(target, ns=(1700000000765432100, 1700000000123456789))
    if os.name != "nt":
        (root / "link").symlink_to(target)
        os.mkfifo(root/"fifo")
    source = tmp_path/"path-stat.py"
    source.write_text(_PROGRAM.replace("\x00", "\\x00"))
    reference = subprocess.run([sys.executable,str(source),str(root)], capture_output=True,text=True,timeout=30)
    assert reference.returncode == 0, reference.stderr
    executable = tmp_path/"path-stat"
    compile_python(str(source),str(executable),backend="self",ir_scaffold_mode="on")
    result = subprocess.run([str(executable),str(root)],capture_output=True,text=True,timeout=30)
    assert (result.returncode,result.stderr)==(0,""),result.stderr
    assert result.stdout==reference.stdout
