"""os.lseek, os.pipe, os.chdir, os.removedirs and errno in the owned os.

The native program is compared with CPython. The other tests check what one
host cannot: the kernel calls of each target, and the open flags whose values
differ between Linux machines.
"""
import errno
import os
import re
import subprocess
import sys

import pytest

from pcc.frontends.python.codegen.native_os import native_os_descriptor_constant

PROGRAM = r'''
import errno
import os
import sys


def attempt(function, *args):
    try:
        return function(*args)
    except (OSError, OverflowError, TypeError, ValueError) as error:
        return type(error).__name__, errno.errorcode.get(getattr(error, "errno", None))


os.chdir(sys.argv[1])
descriptor = os.open("data", os.O_RDWR | os.O_CREAT | os.O_EXCL, 0o600)
os.write(descriptor, b"0123456789")
print(os.SEEK_SET, os.SEEK_CUR, os.SEEK_END)
print(os.lseek(descriptor, 3, os.SEEK_SET), os.read(descriptor, 2), os.lseek(descriptor, -4, os.SEEK_CUR))
print(os.lseek(descriptor, -1, os.SEEK_END), os.read(descriptor, 9), os.lseek(descriptor, 1 << 40, os.SEEK_SET))
print(attempt(os.lseek, descriptor, -1, os.SEEK_SET), attempt(os.lseek, descriptor, 0, 99))
print(attempt(os.lseek, -1, 0, 0), attempt(os.lseek, descriptor, 1 << 70, 0), attempt(os.lseek, "x", 0, 0))
os.close(descriptor)

reader, writer = os.pipe()
print(reader != writer, os.write(writer, b"abc"), os.read(reader, 2), attempt(os.lseek, reader, 0, 0))
os.close(writer)
print(os.read(reader, 5), os.read(reader, 5))
os.close(reader)
print(attempt(os.read, reader, 1))

os.makedirs("a/b/\u4e09")
os.chdir("a/b")
os.chdir(b"\xe4\xb8\x89")
print(os.path.basename(os.getcwd()), attempt(os.chdir, "missing"), attempt(os.chdir, "../../../data"))
print(attempt(os.chdir, "a\0b"), attempt(os.chdir, 1.5))
os.chdir(os.path.join("..", "..", ".."))
try:
    os.chdir("missing")
except OSError as error:
    print(error.filename, error.errno == errno.ENOENT)
print(attempt(os.rmdir, "a"), attempt(os.chdir, "n" * 300))
os.mkdir("a/keep")
os.removedirs("a/b/\u4e09")
print(os.listdir("a"), attempt(os.removedirs, "a"))
os.removedirs("a/keep/")
print(os.listdir("."))
'''


@pytest.mark.integration
def test_descriptor_calls_match_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "descriptors.py"
    source.write_text(PROGRAM, encoding="utf-8")
    binary = tmp_path / "descriptors"
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    results = []
    for number, command in enumerate(([sys.executable, str(source)], [str(binary)])):
        root = tmp_path / str(number)
        root.mkdir()
        results.append(subprocess.run([*command, str(root)], capture_output=True, text=True, timeout=60))
    expected, ran = results
    assert expected.returncode == 0, expected.stderr
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, expected.stdout, "")


@pytest.mark.parametrize("triple,calls", [
    ("arm64-apple-darwin", [r"@pipe\(ptr", r"@chdir\(ptr"]),
    ("aarch64-unknown-linux-gnu", [r'"svc #0"[^\n]*\(i64 59,[^\n]*i64 524288', r'"svc #0"[^\n]*\(i64 49,']),
    ("x86_64-unknown-linux-gnu", [r'"syscall"[^\n]*\(i64 293,[^\n]*i64 524288', r'"syscall"[^\n]*\(i64 80,']),
])
def test_each_target_uses_its_own_kernel_call(triple, calls, tmp_path):
    from pcc.frontends.python import pipeline

    source = tmp_path / "calls.py"
    source.write_text(
        "from pcc import i64\n"
        "from pcc.extern import c_abi_export, c_ptr\n"
        "from pcc.unsafe import change_directory, open_pipe\n"
        "__pcc_freestanding__ = True\n"
        "@c_abi_export('probe')\n"
        "def probe(pair: c_ptr, path: c_ptr) -> i64:\n"
        "    return open_pipe(pair) + change_directory(path)\n",
        encoding="utf-8",
    )
    target = tmp_path / "calls.ll"
    pipeline.compile_python(str(source), str(target), emit_llvm_only=True, python_library=True, target_triple=triple)
    body = re.search(r"^define [^\n]*@probe\(.*?^}", target.read_text(), re.M | re.S).group(0)
    for call in calls:
        assert len(re.findall(call, body)) == 1, body


def test_open_flags_that_differ_between_linux_machines():
    for machine in ("aarch64", "arm64"):
        assert native_os_descriptor_constant("O_DIRECTORY", "linux", machine) == 0o40000
        assert native_os_descriptor_constant("O_NOFOLLOW", "linux", machine) == 0o100000
        assert native_os_descriptor_constant("O_CLOEXEC", "linux", machine) == 0o2000000
    assert native_os_descriptor_constant("O_DIRECTORY", "linux", "x86_64") == 0o200000
    assert native_os_descriptor_constant("O_NOFOLLOW", "linux", "x86_64") == 0o400000


# A Windows program keeps the runtime's own numbers, which are those of Linux.
@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_errno_names_match_this_platform():
    path = os.path.join(os.path.dirname(__file__), "..", "..", "pcc", "stdlib", "errno.py")
    names = {}
    with open(path) as stream:
        exec(stream.read(), names)
    constants = {name: value for name, value in names.items() if re.fullmatch("E[A-Z0-9]+", name)}
    assert len(constants) > 80
    assert constants == {name: getattr(errno, name) for name in constants}
    assert names["errorcode"] == {value: errno.errorcode[value] for value in constants.values()}
