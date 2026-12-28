"""Owned ELF probes with a real admitted runtime closure; no host linker/libc."""
from __future__ import annotations

import json
import os
import platform
import stat
import struct
import subprocess
import sys
import time
from pathlib import Path

import pytest

from pcc.backend.elf_x86_64 import parse_relocatable, parse_static_executable
from pcc.backend.owned_object_emit import emit_owned_object
from tests.owned_runtime_c_fixture import link_c_harness, runtime_ir

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "pcc/runtime/py/freestanding_linux_libc.py"
TARGETS = ("x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu")


def _object(source: Path, directory: Path, target: str) -> tuple[str, bytes]:
    output = directory / (source.stem + "." + target + ".ll")
    runtime_ir(source, output, target)
    text = output.read_text()
    data = emit_owned_object(text, target)
    output.with_suffix(".o").write_bytes(data)
    return text, data


@pytest.mark.parametrize("target", TARGETS)
def test_linux_file_exports_have_owned_cross_target_abi(tmp_path, target):
    from pcc.frontends.python.owned_runtime_build import runtime_modules

    text, data = _object(SOURCE, tmp_path, target)
    assert "define external i32 @chmod(ptr " in text
    assert "define external i32 @utime(ptr " in text
    assert "define external i32 @poll(ptr " in text
    assert "define external ptr @__errno_location()" in text
    obj = parse_relocatable(data)
    defined = {symbol.name for symbol in obj.symbols if symbol.section_index != 0}
    undefined = {symbol.name for symbol in obj.symbols if symbol.section_index == 0 and symbol.name}
    assert {"chmod", "utime", "poll", "__errno_location"} <= defined
    assert undefined == {
        "pcc_errno_set", "pcc_platform_abort", "malloc", "free", "fflush",
        "__fini_array_start", "__fini_array_end",
        "pcc_errno_linux_c_locale_message", "strtol", "pcc_errno_location", "pcc_platform_getenv",
        "pcc_platform_cpu_count",
    }
    assert "freestanding_linux_libc" in runtime_modules(str(ROOT / "pcc/runtime"), target)


@pytest.mark.pcc_gate(probe=lambda: sys.platform.startswith("linux") and platform.machine() in ("x86_64", "amd64"))
def test_linux_poll_reports_ready_expired_and_invalid_waits(tmp_path):
    # This probe needs the real libc/errno/TLS archive closure, not a
    # replacement errno sink. Use the C ABI directly: a pollfd and pipe
    # descriptors have C layout, not byte offsets into raw Python buffers.
    source = '''
#include <errno.h>
#include <poll.h>
#include <stddef.h>
#include <stdint.h>
#include <unistd.h>

int main(void) {
    int pair[2];
    struct pollfd entry;
    int64_t output[3];
    char byte = 'A';
    if (pipe(pair) != 0) return 1;
    entry.fd = pair[0];
    entry.events = POLLIN;
    entry.revents = 0;
    errno = 123;
    output[0] = poll(&entry, 1, 1);
    if (errno != 123 || entry.revents != 0) return 2;
    if (write(pair[1], &byte, 1) != 1) return 3;
    int ready = poll(&entry, 1, -1);
    if (errno != 123) return 4;
    output[1] = ready * 65536L + entry.revents;
    int refused = poll(NULL, 1, 0);
    int number = errno;
    output[2] = refused * 1000L - number;
    if (write(1, output, sizeof(output)) != sizeof(output)) return 5;
    if (close(pair[0]) != 0 || close(pair[1]) != 0) return 6;
    return 0;
}
'''
    # An expired wait, POLLIN on the written pipe, then EFAULT.
    harness = tmp_path / "poll_probe.c"
    harness.write_text(source)
    executable = tmp_path / "poll_probe"
    link_c_harness(harness, executable)
    parse_static_executable(executable.read_bytes())
    run = subprocess.run([str(executable)], capture_output=True, timeout=30)
    assert run.returncode == 0, (run.returncode, run.stdout, run.stderr)
    assert run.stderr == b""
    assert struct.unpack("<qqq", run.stdout) == (0, 65537, -1014)


@pytest.mark.pcc_gate(probe=lambda: sys.platform.startswith("linux") and platform.machine() in ("x86_64", "amd64"))
def test_linux_file_exports_execute_mode_time_symlink_and_errno(tmp_path):
    regular = tmp_path / "regular"
    linked = tmp_path / "linked"
    link = tmp_path / "symlink"
    negative = tmp_path / "negative"
    current = tmp_path / "current"
    for path in (regular, linked, negative, current):
        path.write_bytes(b"file")
        path.chmod(0o644)
    # Prove the NULL-times call changes both timestamps from a known old value.
    os.utime(current, ns=(1000000000, 2000000000))
    link.symlink_to(linked)
    directory = tmp_path / "directory"
    directory.mkdir(mode=0o755)
    missing = tmp_path / "missing"
    not_directory = regular / "child"
    # The complete archive owns both file operations and the real errno
    # implementation. Do not merge another copy of libc or shadow its TLS
    # or abort owners: exercise the public C ABI through the owned linker.
    def quoted(path):
        return json.dumps(str(path))

    operations = [
        f"chmod({quoted(regular)}, 416)",
        f"chmod({quoted(link)}, 384)",
        f"chmod({quoted(directory)}, 448)",
        f"chmod({quoted(missing)}, 384)",
        f"chmod({quoted(not_directory)}, 384)",
        "chmod(NULL, 384)",
        f"utime({quoted(regular)}, &positive)",
        f"utime({quoted(link)}, &positive)",
        f"utime({quoted(negative)}, &before_epoch)",
        f"utime({quoted(current)}, NULL)",
        f"utime({quoted(missing)}, &positive)",
        f"utime({quoted(not_directory)}, &positive)",
        "utime(NULL, NULL)",
    ]
    body = "\n".join(
        f"    errno = 123;\n    output[0] = {operation};\n"
        "    output[1] = errno;\n"
        "    if (write(1, output, sizeof(output)) != sizeof(output)) return 2;"
        for operation in operations
    )
    source = f'''
#include <errno.h>
#include <stddef.h>
#include <stdint.h>
#include <sys/stat.h>
#include <unistd.h>
#include <utime.h>

int main(void) {{
    int64_t output[2];
    struct utimbuf positive = {{123456789, 2200000000L}};
    struct utimbuf before_epoch = {{-1, -2}};
{body}
    return 0;
}}
'''
    harness = tmp_path / "file_probe.c"
    harness.write_text(source)
    executable = tmp_path / "file_probe"
    # Preserve the original compile-and-run time bracket. Kernel file
    # timestamps can be coarser than the nanosecond userspace clock.
    before = time.time_ns()
    link_c_harness(harness, executable)
    parse_static_executable(executable.read_bytes())
    run = subprocess.run([str(executable)], capture_output=True, timeout=30)
    after = time.time_ns()
    assert run.returncode == 0, (run.returncode, run.stdout, run.stderr)
    assert run.stderr == b""
    output = run.stdout
    assert list(struct.iter_unpack("<qq", output)) == [
        (0, 123), (0, 123), (0, 123), (-1, 2), (-1, 20), (-1, 14),
        (0, 123), (0, 123), (0, 123), (0, 123), (-1, 2), (-1, 20), (-1, 14),
    ]
    assert stat.S_IMODE(regular.stat().st_mode) == 0o640
    assert stat.S_IMODE(linked.stat().st_mode) == 0o600
    assert stat.S_IMODE(directory.stat().st_mode) == 0o700
    assert link.is_symlink()
    for path in (regular, linked):
        assert path.stat().st_atime_ns == 123456789000000000
        assert path.stat().st_mtime_ns == 2200000000000000000
    assert negative.stat().st_atime_ns == -1000000000
    assert negative.stat().st_mtime_ns == -2000000000
    assert before <= current.stat().st_atime_ns <= after
    assert before <= current.stat().st_mtime_ns <= after
