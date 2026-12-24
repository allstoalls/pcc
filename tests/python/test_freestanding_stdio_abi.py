import ctypes
from pathlib import Path
import subprocess
import sys

import pytest


REPO_ROOT = Path(__file__).resolve().parents[2]


def test_stdio_abi_outputs_are_generated_from_one_spec():
    check = subprocess.run(
        [
            sys.executable,
            str(REPO_ROOT / "scripts" / "gen_freestanding_stdio_abi.py"),
            "--check",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert check.returncode == 0, check.stdout + check.stderr

    from pcc.frontends.python.codegen.freestanding_abi_constants import ABI_CONSTANTS
    from pcc.runtime.freestanding_abi_spec import ABI_SPEC

    assert ABI_CONSTANTS == ABI_SPEC
    assert ABI_CONSTANTS["stdio.file.size"] == 64
    assert ABI_CONSTANTS["stdio.file.fd_offset"] == 8
    assert ABI_CONSTANTS["stdio.file.flags_offset"] == 16
    assert ABI_CONSTANTS["stdio.flag.append"] == 32
    header = (
        REPO_ROOT / "pcc" / "runtime" / "include" / "pcc_stdio_abi.h"
    ).read_text(encoding="utf-8")
    assert "typedef struct PccOwnedFile" in header
    assert "PCC_STDIO_FILE_SIZE 64" in header
    assert "offsetof(PccOwnedFile, fd) == 8" in header
    assert "offsetof(PccOwnedFile, flags) == 16" in header
    assert "offsetof(PccOwnedFile, buffer) == 32" in header
    assert "offsetof(PccOwnedFile, buffer_length) == 48" in header
    assert "int64_t buffer_position;" in header
    assert "PCC_STDIO_FLAG_APPEND 32" in header


def test_freestanding_stdio_consumes_generated_abi_constants():
    source = (
        REPO_ROOT / "pcc" / "runtime" / "py" / "freestanding_stdio.py"
    ).read_text(encoding="utf-8")
    assert "5783538579059651889" not in source
    for name in (
        "stdio.file.magic",
        "stdio.file.size",
        "stdio.file.magic_offset",
        "stdio.file.fd_offset",
        "stdio.file.flags_offset",
        "stdio.file.aux_offset",
        "stdio.file.buffer_offset",
        "stdio.file.buffer_capacity_offset",
        "stdio.file.buffer_length_offset",
        "stdio.file.buffer_position_offset",
        "stdio.flag.readable",
        "stdio.flag.writable",
        "stdio.flag.error",
        "stdio.flag.eof",
        "stdio.flag.standard",
        "stdio.flag.append",
    ):
        assert f'abi_constant("{name}")' in source


@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
@pytest.mark.parametrize("windows", (False, True))
def test_a_long_argument_has_the_width_of_the_platform(tmp_path, windows):
    """``long`` has 32 bits on Windows; the branch it takes runs here."""
    from pcc.frontends.python import pipeline
    from tests.owned_c_execution import run_assembler

    source = (REPO_ROOT / "pcc/runtime/py/freestanding_stdio.py").read_text(encoding="utf-8")
    choice = "0 if load_i8(target_sys_platform(), 0) == 119 else 1"
    assert source.count(choice) == 1
    if windows:
        source = source.replace(choice, choice.replace("==", "!="))
    module = tmp_path / "freestanding_stdio.py"
    module.write_text(source, encoding="utf-8")
    unit = tmp_path / "stdio.ll"
    pipeline.compile_python(str(module), str(unit), emit_llvm_only=True, python_library=True)
    harness = tmp_path / "long.c"
    harness.write_text(r"""
#include <string.h>
int snprintf(char *, unsigned long, const char *, ...);
int main(int count, char **arguments) {
    char text[200];
    snprintf(text, sizeof text, "%ld %lu %lx %lld %zu %d", 0x1fffffffeL, 0x1fffffffeUL,
             0x123456789L, 0x1fffffffeLL, 0x1fffffffeUL, 7);
    return strcmp(text, arguments[1]);
}
""", encoding="utf-8")
    program = tmp_path / "long"
    unit_object = tmp_path / "stdio.o"
    unit_build = run_assembler(["clang", "-c", str(unit), "-o", str(unit_object)],
                               capture_output=True, text=True, timeout=30)
    assert unit_build.returncode == 0, unit_build.stdout + unit_build.stderr
    symbols = subprocess.run(["nm", "-u", str(unit_object)], capture_output=True, text=True, timeout=10)
    assert symbols.returncode == 0, symbols.stderr
    # Formatting into memory calls none of the runtime functions below the module.
    host = ctypes.CDLL(None)
    names = [line.split()[-1].removeprefix("_" if sys.platform == "darwin" else "") for line in symbols.stdout.splitlines()]
    stubs = tmp_path / "stubs.c"
    stubs.write_text("#include <stdlib.h>\n" + "".join(
        f"void {name}(void) {{ abort(); }}\n" for name in names if not hasattr(host, name)), encoding="utf-8")
    build = run_assembler(["clang", str(harness), str(stubs), str(unit_object), "-o", str(program)],
                          capture_output=True, text=True, timeout=30)
    assert build.returncode == 0, build.stdout + build.stderr
    expected = ("-2 4294967294 23456789" if windows else "8589934590 8589934590 123456789")
    expected += " 8589934590 8589934590 7"
    assert subprocess.run([str(program), expected], timeout=30).returncode == 0
