"""os.dup, os.fstat, os.stat_result and os.supports_dir_fd in the owned os.

Python Library Reference, ``os`` (File Descriptor Operations and Files and
Directories): ``os.dup(fd)`` returns a new non-inheritable descriptor;
``os.fstat(fd)`` returns an ``os.stat_result`` whose ten tuple items are
st_mode, st_ino, st_dev, st_nlink, st_uid, st_gid, st_size and the integer
access, modification and change times, with the float and nanosecond times,
st_blksize, st_blocks and st_rdev (and on macOS st_flags, st_gen and
st_birthtime) as attributes; ``os.supports_dir_fd`` holds the functions that
accept ``dir_fd``. The Go frontend's locked source plan reads every original
file this way, descriptor-relative (pcc.frontends.go.source_plan), which made
it a strict no-libpython stub inside native pcc1.

The fstat record is the pcc.unsafe.fstat_fields intrinsic: each target's own
struct stat (Darwin arm64, Linux x86-64, Linux AArch64) normalized to i64
slots. The first test checks the record's source offsets against those C
layouts; the second runs a native program against CPython.
"""
from __future__ import annotations

import ast
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

_STDLIB = Path(__file__).resolve().parents[2] / "pcc" / "stdlib"

# (sys.platform, machine, triple, kernel call, struct stat byte offsets of
# st_mode, st_ino, st_dev, st_nlink, st_uid, st_gid, st_size, atime s/ns,
# mtime s/ns, ctime s/ns, st_blksize, st_blocks, st_rdev[, st_flags, st_gen,
# birthtime s/ns]).
LAYOUTS = [
    ("linux", "x86_64", "x86_64-unknown-linux-gnu", r'"syscall"[^\n]*\(i64 5,',
     [24, 8, 0, 16, 28, 32, 48, 72, 80, 88, 96, 104, 112, 56, 64, 40]),
    ("linux", "aarch64", "aarch64-unknown-linux-gnu", r'"svc #0"[^\n]*\(i64 80,',
     [16, 8, 0, 20, 24, 28, 48, 72, 80, 88, 96, 104, 112, 56, 64, 32]),
    ("darwin", "arm64", "arm64-apple-darwin", r"call i32 \(i32, ptr\) @fstat\(",
     [4, 8, 0, 6, 16, 20, 96, 32, 40, 48, 56, 64, 72, 112, 104, 24, 116, 120, 80, 88]),
]


@pytest.mark.usefixtures("host_compiler")
@pytest.mark.parametrize("platform,machine,triple,call,offsets", LAYOUTS,
                         ids=[row[2] for row in LAYOUTS])
def test_fstat_record_reads_each_target_struct_stat(platform, machine, triple, call,
                                                     offsets, tmp_path, monkeypatch):
    from pcc.frontends.python import pipeline
    from pcc.frontends.python.codegen.unsafe_lowering import UnsafeIntrinsicMixin

    monkeypatch.setattr(UnsafeIntrinsicMixin, "_target_sys_platform_text", lambda self: platform)
    monkeypatch.setattr(UnsafeIntrinsicMixin, "_target_machine_text", lambda self: machine)
    source = tmp_path / "fstat_record.py"
    source.write_text(
        "from pcc import i64\n"
        "from pcc.extern import c_abi_export, c_ptr\n"
        "from pcc.unsafe import fstat_fields\n"
        "__pcc_freestanding__ = True\n"
        "@c_abi_export('probe')\n"
        "def probe(fd: i64, out: c_ptr) -> i64:\n"
        "    return fstat_fields(fd, out)\n",
        encoding="utf-8",
    )
    target = tmp_path / "fstat_record.ll"
    pipeline.compile_python(str(source), str(target), emit_llvm_only=True,
                            python_library=True, target_triple=triple)
    body = re.search(r"^define [^\n]*@probe\(.*?^}", target.read_text(), re.M | re.S).group(0)
    assert re.search(call, body)
    read = [int(value) for value in
            re.findall(r"getelementptr i8, ptr %unsafe\.fstat\.ptr[\w.]*, i64 (\d+)", body)]
    written = [int(value) for value in re.findall(r"getelementptr i8, ptr %out, i64 (\d+)", body)]
    assert read == offsets
    assert written == [8 * index for index in range(len(offsets))]
    # The record is read only after the call succeeded.
    assert body.index("unsafe.fstat.success") < body.index("getelementptr i8, ptr %out")


PROGRAM = r'''import os
import stat
import sys


def read_original(rootfd, relative, size):
    # pcc.frontends.go.source_plan._read_original's descriptor walk.
    parts = relative.split("/")
    fd = os.dup(rootfd)
    try:
        for part in parts[:-1]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
        raw = os.open(parts[-1], os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=fd)
        with os.fdopen(raw, "rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size != size:
                raise ValueError("nonregular or wrong-size original source")
            return stream.read(size + 1)
    finally:
        os.close(fd)


root = sys.argv[1]
os.mkdir(os.path.join(root, "src"))
with open(os.path.join(root, "src", "a.go"), "wb") as handle:
    handle.write(b"package a\n")
print(hasattr(os, "O_NOFOLLOW"), hasattr(os, "O_DIRECTORY"))
print(os.open in os.supports_dir_fd, os.mkdir in os.supports_dir_fd)
rootfd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
print(read_original(rootfd, "src/a.go", 10))
try:
    read_original(rootfd, "src/a.go", 3)
except ValueError as error:
    print("ValueError", error)
copy = os.dup(rootfd)
first, second = os.fstat(rootfd), os.fstat(copy)
print(copy != rootfd, stat.S_ISDIR(first.st_mode), first.st_ino == second.st_ino,
      first.st_dev == second.st_dev, first == second)
print(len(first), type(first).__name__, first.n_sequence_fields, first.n_unnamed_fields,
      first.n_fields == os.stat_result.n_fields)
print(isinstance(first.st_mtime, float), first[8] == int(first.st_mtime),
      first.st_mtime_ns // 1000000000 == first[8], first.st_size >= 0,
      first.st_nlink >= 2, isinstance(first.st_blksize, int))
print(repr(first).startswith("os.stat_result(st_mode="), sys.platform != "darwin"
      or isinstance(first.st_birthtime, float))
os.close(copy)
os.close(rootfd)
for bad in (os.dup, os.fstat):
    try:
        bad(-1)
    except OSError as error:
        print(bad.__name__, type(error).__name__, error.errno, error.strerror)
made = os.stat_result(tuple(range(10)))
print(made, made.st_atime, made.st_blksize, made[7])
try:
    os.stat_result((1, 2, 3))
except TypeError as error:
    print("TypeError", error)
'''


@pytest.mark.pcc_gate(platforms=("linux", "darwin"))  # O_DIRECTORY
def test_native_fd_operations_match_cpython(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "fd_operations.py"
    source.write_text(PROGRAM, encoding="utf-8")
    reference_root = tmp_path / "reference"
    reference_root.mkdir()
    reference = subprocess.run([sys.executable, str(source), str(reference_root)],
                               capture_output=True, text=True, timeout=60)
    assert reference.returncode == 0, reference.stderr
    assert reference.stdout.splitlines()[:3] == ["True True", "True True", "b'package a\\n'"]
    executable = tmp_path / "fd_operations"
    compile_python(str(source), str(executable), ir_scaffold_mode="on", backend="self")
    native_root = tmp_path / "native"
    native_root.mkdir()
    environment = dict(os.environ)
    environment.pop("LC_ALL", None)
    result = subprocess.run([str(executable), str(native_root)], capture_output=True,
                            text=True, timeout=60, env=environment)
    assert (result.returncode, result.stderr) == (0, "")
    assert result.stdout.splitlines() == reference.stdout.splitlines()


_WORDS = (-9223372036854775808, -9223372036854775807, -2, -1, 0, 1, 9223372036854775807)


def test_stat_words_become_unsigned(tmp_path):
    """The stat record carries signed 64-bit patterns of unsigned C fields.
    No file system has to have such a device or inode number."""
    from pcc.frontends.python.pipeline import compile_python

    text = (_STDLIB / "posix.py").read_text(encoding="utf-8")
    helpers = [ast.get_source_segment(text, node) for node in ast.parse(text).body
               if isinstance(node, ast.FunctionDef) and node.name in ("_unsigned", "_device")]
    assert len(helpers) == 2
    source = tmp_path / "words.py"
    source.write_text("\n\n\n".join(helpers) + "\n\n\nfor value in " + repr(_WORDS)
                      + ":\n    print(_unsigned(value), _device(value))\n", encoding="utf-8")
    expected = [f"{value & 2 ** 64 - 1} {-1 if value == -1 else value & 2 ** 64 - 1}" for value in _WORDS]
    reference = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60)
    assert reference.stdout.splitlines() == expected
    executable = tmp_path / "words"
    compile_python(str(source), str(executable), ir_scaffold_mode="on", backend="self")
    result = subprocess.run([str(executable)], capture_output=True, text=True, timeout=60)
    assert (result.returncode, result.stderr) == (0, "")
    assert result.stdout.splitlines() == expected


@pytest.mark.parametrize("triple", ("x86_64-unknown-linux-gnu", "x86_64-pc-windows-msvc"))
def test_stat_unsigned_helper_emits_owned_x64_object(triple, tmp_path):
    from pcc.backend.self_backend_parse import parse_self_backend_module
    from pcc.backend.target_objects import emit_x86_64_streamed_module
    from pcc.frontends.python import pipeline

    # Compile the production helper bodies, not a replacement implementation.
    # A wide machine immediate used to fail at the real x64 object writer.
    os_source = (_STDLIB / "nt.py").read_text(encoding="utf-8")
    tree = ast.parse(os_source)
    selected = [
        node for node in tree.body
        if (isinstance(node, ast.FunctionDef) and node.name in ("_unsigned_64", "_stat_device"))
        or (isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "_stat_unsigned64_object"
            for target in node.targets
        ))
    ]
    assert len(selected) == 3
    source = tmp_path / "unsigned_stat.py"
    source.write_text(
        "from pcc.extern import c_int64, c_obj, extern\n"
        + "\n\n".join(ast.get_source_segment(os_source, node) for node in selected) + "\n",
        encoding="utf-8",
    )
    target = tmp_path / "unsigned_stat.ll"
    pipeline.compile_python(str(source), str(target), emit_llvm_only=True,
                            python_library=True, target_triple=triple)
    ir = target.read_text()
    assert re.search(r"call ptr \(i64\) @PyLong_FromUInt64\(i64 ", ir)
    assert "18446744073709551616" not in ir
    object_bytes = emit_x86_64_streamed_module(parse_self_backend_module(ir)).encode_object()
    assert b"PyLong_FromUInt64" in object_bytes
    if triple.endswith("windows-msvc"):
        assert object_bytes[:2] == b"\x64\x86"
    else:
        assert object_bytes[:4] == b"\x7fELF"
