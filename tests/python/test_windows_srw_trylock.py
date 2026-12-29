"""The Windows SRW try-acquire result occupies AL, not EAX."""
from pathlib import Path
import platform
import re
import sys


ROOT = Path(__file__).resolve().parents[2]
TARGET = "x86_64-pc-windows-msvc"


def test_srw_trylock_rejects_the_wider_bool_signature():
    from pcc.frontends.python.pipeline_freestanding import freestanding_allowed_external_symbols

    name = "TryAcquireSRWLockExclusive"
    source = (ROOT / "pcc/runtime/py/freestanding_windows_threads.py").read_text()
    wide = source.replace('(c_ptr,), c_uint8)', '(c_ptr,), c_int)')
    assert name in freestanding_allowed_external_symbols(source)
    assert name not in freestanding_allowed_external_symbols(wide)


def _trylock_image(tmp_path):
    from pcc.backend.coff_x86_64 import assemble, parse_object
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.backend.pe_x86_64 import link_executable
    from pcc.frontends.python.owned_runtime_build import (
        _compile_runtime_module,
        runtime_ir_passes,
    )
    from pcc.ir.optimization.driver import optimize_ir

    runtime = ROOT / "pcc/runtime"
    module = "freestanding_windows_threads"
    output = tmp_path / "threads.ll"
    _compile_runtime_module(module, str(runtime / "py" / (module + ".py")), str(output), TARGET)
    ir = optimize_ir(output.read_text(), runtime_ir_passes(str(runtime)))
    threads = parse_object(emit_owned_object(ir, TARGET))
    # The stand-in returns the caller's bit pattern without dereferencing
    # the argument. A failed try with nonzero upper bits must return EBUSY.
    # The unrelated allocator and clock imports are unreachable traps.
    probe = assemble("""
.intel_syntax noprefix
.text
.globl TryAcquireSRWLockExclusive
TryAcquireSRWLockExclusive:
    mov rax, rcx
    ret
.globl malloc
malloc:
.globl free
free:
.globl pcc_thread_objects_end
pcc_thread_objects_end:
.globl pcc_platform_wall_time_us
pcc_platform_wall_time_us:
    ud2
.globl pcc_windows_start
pcc_windows_start:
    sub rsp, 40
    mov ecx, 256
    call pthread_mutex_trylock
    cmp rax, 16
    jne .Lbad
    mov ecx, 257
    call pthread_mutex_trylock
    cmp rax, 0
    jne .Lbad
    mov ecx, 0
    call ExitProcess
.Lbad:
    mov ecx, 1
    call ExitProcess
""")
    return ir, link_executable([threads, probe])


def test_windows_trylock_uses_only_the_boolean_result_byte(tmp_path):
    ir, image = _trylock_image(tmp_path)
    assert image[:2] == b"MZ"
    assert re.search(r'\bcall i8\b[^\n]*@TryAcquireSRWLockExclusive\(', ir)
    if sys.platform == "win32" and platform.machine().lower() in ("amd64", "x86_64"):
        from tests.python.process_timeout import run_process_group_timeout

        exe = tmp_path / "trylock.exe"
        exe.write_bytes(image)
        result = run_process_group_timeout([str(exe)], cwd=tmp_path, timeout=15)
        assert result.returncode == 0, (result.stdout, result.stderr)
