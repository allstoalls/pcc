"""The system calls for datagrams, child processes and pipes compile for every
target. The programs of test_native_asyncio_package.py run them."""

from pathlib import Path

import pytest

from pcc.backend.owned_object_emit import emit_owned_object
from tests.owned_runtime_c_fixture import runtime_ir

RUNTIME = Path(__file__).resolve().parents[2] / "pcc" / "runtime" / "py"
WINDOWS = "x86_64-pc-windows-msvc"

LEAVES = '''"""System-call leaves."""

from pcc import i64
from pcc.extern import c_abi_export, c_ptr
from pcc.unsafe import pidfd_open, socket_recvfrom, socket_sendto, spawn_process_redirect, write_no_sigpipe

__pcc_freestanding__ = True


@c_abi_export("leaf_pidfd_open")
def leaf_pidfd_open(pid: i64) -> i64:
    return pidfd_open(pid, 0)


@c_abi_export("leaf_sendto")
def leaf_sendto(fd: i64, data: c_ptr, size: i64, address: c_ptr, length: i64) -> i64:
    return socket_sendto(fd, data, size, 0, address, length)


@c_abi_export("leaf_recvfrom")
def leaf_recvfrom(fd: i64, data: c_ptr, size: i64, address: c_ptr, length: c_ptr) -> i64:
    return socket_recvfrom(fd, data, size, 0, address, length)


@c_abi_export("leaf_write")
def leaf_write(fd: i64, data: c_ptr, size: i64) -> i64:
    return write_no_sigpipe(fd, data, size)


@c_abi_export("leaf_spawn")
def leaf_spawn(name: c_ptr, argv: c_ptr, environment: c_ptr, directory: c_ptr, given: i64, flags: i64) -> i64:
    return spawn_process_redirect(name, argv, environment, directory, given, -1, -1, flags, -1)
'''


@pytest.mark.parametrize("target", [
    "arm64-apple-darwin", "x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu", WINDOWS,
])
def test_leaves_compile(target, tmp_path):
    source = tmp_path / "leaves.py"
    source.write_text(LEAVES, encoding="utf-8")
    text = runtime_ir(source, tmp_path / "leaves.ll", target).read_text(encoding="utf-8")
    for name in ("pidfd_open", "sendto", "recvfrom", "write", "spawn"):
        assert f"@leaf_{name}(" in text
    assert emit_owned_object(text, target)


@pytest.mark.parametrize("name", ["freestanding_windows_socket", "freestanding_windows_process"])
def test_windows_adapters_compile(name, tmp_path):
    text = runtime_ir(RUNTIME / f"{name}.py", tmp_path / "adapter.ll", WINDOWS).read_text(encoding="utf-8")
    assert emit_owned_object(text, WINDOWS)
