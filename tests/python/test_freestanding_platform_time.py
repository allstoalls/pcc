import pytest
from pathlib import Path
import platform
import subprocess
import sys

from tests.runtime_make_support import python_make_assignment
from pcc.frontends.python import pipeline
from tests.owned_c_execution import run_assembler


REPO_ROOT = Path(__file__).resolve().parents[2]
PLATFORM_SOURCE = (
    REPO_ROOT / "pcc" / "runtime" / "py" / "freestanding_platform_time.py"
)


def _compile_platform_ir(tmp_path: Path, target: str | None = None) -> Path:
    out = tmp_path / "freestanding_platform_time.ll"
    pipeline.compile_python(
        str(PLATFORM_SOURCE),
        str(out),
        emit_llvm_only=True,
        python_library=True,
        target_triple=target,
    )
    return out


def _build_platform_object(tmp_path: Path, *, self_backend: bool) -> Path:
    llvm_ir = _compile_platform_ir(tmp_path)
    obj = tmp_path / ("platform_time_self.o" if self_backend else "platform_time.o")
    source = llvm_ir
    if self_backend:
        from pcc.backend.self_backend_dispatch import emit_self_asm

        source = tmp_path / "platform_time.s"
        source.write_text(
            emit_self_asm(llvm_ir.read_text(encoding="utf-8")),
            encoding="utf-8",
        )
    build = run_assembler(
        ["clang", "-c", str(source), "-o", str(obj)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert build.returncode == 0, build.stdout + build.stderr
    return obj


def _run_time_harness(tmp_path: Path, name: str, obj: Path) -> None:
    harness = tmp_path / (name + ".c")
    executable = tmp_path / name
    harness.write_text(
        r"""
#include <stdint.h>
#include <sys/time.h>

int64_t pcc_platform_wall_time_us(void);
int64_t pcc_platform_monotonic_us(void);
int64_t pcc_platform_sleep_ns(int64_t ns);

int main(void) {
    struct timeval tv;
    if (gettimeofday(&tv, 0) != 0) return 1;
    int64_t expected = (int64_t)tv.tv_sec * 1000000 + tv.tv_usec;
    int64_t actual = pcc_platform_wall_time_us();
    int64_t delta = actual > expected ? actual - expected : expected - actual;
    if (delta > 2000000) return 2;
    int64_t before = pcc_platform_monotonic_us();
    if (pcc_platform_sleep_ns(5000000) != 0) return 3;
    int64_t after = pcc_platform_monotonic_us();
    if (before <= 0 || after - before < 3000) return 4;
    return 0;
}
""",
        encoding="utf-8",
    )
    link = subprocess.run(
        ["clang", str(harness), str(obj), "-o", str(executable)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert link.returncode == 0, link.stdout + link.stderr
    run = subprocess.run(
        [str(executable)], capture_output=True, text=True, timeout=30
    )
    assert run.returncode == 0, run.stdout + run.stderr


# The C harness and the object checks are written for ELF and Mach-O hosts.
@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_platform_time_llvm_matches_host_and_sleeps(tmp_path):
    _run_time_harness(
        tmp_path,
        "platform_time_llvm",
        _build_platform_object(tmp_path, self_backend=False),
    )


# The C harness and the object checks are written for ELF and Mach-O hosts.
@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_platform_time_self_matches_host_and_sleeps(tmp_path):
    _run_time_harness(
        tmp_path,
        "platform_time_self",
        _build_platform_object(tmp_path, self_backend=True),
    )


_KERNEL_CLOCK_HARNESS = r"""
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/auxv.h>
#include <time.h>

extern void *pcc_platform_kernel_clock[1];
void pcc_platform_find_kernel_clock(void *image);
int64_t pcc_platform_wall_time_ns(void);
int64_t pcc_platform_monotonic_ns(void);

static int64_t now(clockid_t kind) {
    struct timespec value;
    clock_gettime(kind, &value);
    return (int64_t)value.tv_sec * 1000000000 + value.tv_nsec;
}

static int refuses(void *) { return -22; }

static int runs_between(int code) {
    int64_t before = now(CLOCK_MONOTONIC), wall = now(CLOCK_REALTIME);
    int64_t read = pcc_platform_monotonic_ns(), read_wall = pcc_platform_wall_time_ns();
    if (read < before || now(CLOCK_MONOTONIC) < read) return code;
    if (read_wall < wall || now(CLOCK_REALTIME) < read_wall) return code + 1;
    return 0;
}

int main(void) {
    unsigned char *image = (unsigned char *)getauxval(AT_SYSINFO_EHDR);
    int failed = runs_between(1);
    if (failed) return failed;
    if (image == 0) return 0;
    /* Neither a file of another kind nor one without a symbol table has it. */
    unsigned char *copy = calloc(1, 65536);
    pcc_platform_find_kernel_clock(copy);
    if (pcc_platform_kernel_clock[0]) return 3;
    memcpy(copy, image, 64);
    memset(copy + 56, 0, 2);
    pcc_platform_find_kernel_clock(copy);
    if (pcc_platform_kernel_clock[0]) return 4;
    pcc_platform_find_kernel_clock(image);
    if (pcc_platform_kernel_clock[0] == 0) return 5;
    failed = runs_between(6);
    if (failed) return failed;
    /* What it refuses is asked of the kernel itself. */
    pcc_platform_kernel_clock[0] = (void *)refuses;
    return runs_between(8);
}
"""


@pytest.mark.pcc_gate(platforms=("linux",))
@pytest.mark.parametrize("self_backend", [False, True])
def test_the_clock_that_linux_maps_is_found_and_read(tmp_path, self_backend):
    harness = tmp_path / "kernel_clock.c"
    executable = tmp_path / "kernel_clock"
    harness.write_text(_KERNEL_CLOCK_HARNESS, encoding="utf-8")
    link = subprocess.run(
        ["clang", str(harness), str(_build_platform_object(tmp_path, self_backend=self_backend)), "-o", str(executable)],
        capture_output=True, text=True, timeout=30,
    )
    assert link.returncode == 0, link.stdout + link.stderr
    run = subprocess.run([str(executable)], capture_output=True, text=True, timeout=30)
    assert run.returncode == 0, (run.returncode, run.stdout + run.stderr)


# The C harness and the object checks are written for ELF and Mach-O hosts.
@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_platform_time_object_has_only_named_darwin_boundary(tmp_path):
    obj = _build_platform_object(tmp_path, self_backend=False)
    undefined = subprocess.run(
        ["nm", "-u", str(obj)], capture_output=True, text=True, timeout=30
    )
    assert undefined.returncode == 0, undefined.stdout + undefined.stderr
    if sys.platform == "darwin":
        assert set(undefined.stdout.split()) - {"U"} == {"_clock_gettime", "_nanosleep"}
    else:
        assert sys.platform.startswith("linux") and platform.machine() in ("x86_64", "aarch64")
        assert not undefined.stdout.strip()


@pytest.mark.usefixtures("host_compiler")
def test_linux_platform_time_uses_raw_syscalls(tmp_path):
    from pcc.backend.self_backend_dispatch import emit_self_asm

    target = "x86_64-unknown-linux-gnu"
    ir_text = _compile_platform_ir(tmp_path, target).read_text(encoding="utf-8")
    declarations = [line for line in ir_text.splitlines() if line.startswith("declare ")]
    for symbol in ("clock_gettime", "gettimeofday", "nanosleep", "time"):
        assert all("@" + symbol + "(" not in line for line in declarations)
    assert "syscall" in emit_self_asm(ir_text, target)


def test_runtime_archive_plan_selects_platform_time_object():
    runtime_dir = REPO_ROOT / "pcc" / "runtime"
    plan = subprocess.run(
        ["make", "-B", "-n", python_make_assignment(), "libpy_runtime_pcc_py.a"],
        cwd=runtime_dir,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert plan.returncode == 0, plan.stdout + plan.stderr
    archive_line = next(
        line
        for line in plan.stdout.splitlines()
        if "ar rcs libpy_runtime_pcc_py.a.tmp" in line
    )
    assert "build_py/freestanding_platform_time.o" in archive_line


def test_runtime_archive_c_helpers_consume_platform_time(
    pcc_runtime_archive,
):
    undefined = subprocess.run(
        ["nm", "-A", "-u", str(pcc_runtime_archive)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert undefined.returncode == 0, undefined.stdout + undefined.stderr
    helper_names = ("pcc_threads.o", "py_runtime_log.o", "py_process_timeout.o")
    helper_lines = [
        line
        for line in undefined.stdout.splitlines()
        if any((":" + name + ":") in line for name in helper_names)
    ]
    forbidden = ("clock_gettime", "gettimeofday", "nanosleep", "time")
    assert not any(
        line.rstrip().split()[-1].lstrip("_") in forbidden for line in helper_lines
    )
    assert any("pcc_platform_monotonic_us" in line for line in helper_lines)
