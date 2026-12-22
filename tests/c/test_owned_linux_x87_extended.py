"""Owned long-double and float math respects the owned C ABI and active rounding mode."""

import os
import platform
import subprocess
import sys

import pytest

from pcc.backend.elf_x86_64 import emit_relocatable
from pcc.backend.x86_64_asm_driver import assemble_file
from scripts.verify_nolibpython import check_native_linkage


ROUND_CONTROL = r'''
.intel_syntax noprefix
.text
.globl probe_set_round
.type probe_set_round,@function
probe_set_round:
  sub rsp, 16
  fnstcw WORD PTR [rsp]
  movzx r10d, WORD PTR [rsp]
  and r10d, 62463
  mov eax, edi
  shl eax, 10
  or r10d, eax
  mov WORD PTR [rsp], r10w
  fldcw WORD PTR [rsp]
  stmxcsr DWORD PTR [rsp + 4]
  mov r10d, DWORD PTR [rsp + 4]
  and r10d, -24577
  mov eax, edi
  shl eax, 13
  or r10d, eax
  mov DWORD PTR [rsp + 4], r10d
  ldmxcsr DWORD PTR [rsp + 4]
  add rsp, 16
  xor eax, eax
  ret
'''


@pytest.mark.integration
def test_linux_extended_angle_log_and_rounding(tmp_path, pcc_runtime_archive):
    if sys.platform != "linux" or platform.machine() != "x86_64":
        pytest.skip("requires the owned Linux x86-64 executable")
    source = tmp_path / "extended.c"
    source.write_text(r'''

#include <errno.h>
#include <fenv.h>
#include <math.h>
#include <stdint.h>
#include <string.h>
extern int probe_set_round(int index);
int main(void) {
    volatile long double below=0x1.fffffffffffffffep-1L;
    volatile long double above=0x1.0000000000000002p0L;
    volatile long double huge=0x1p16000L;
    volatile long double tiny=0x1p-16445L;
    volatile long double minus_three_halves=-1.5L;
    volatile float three_halves=1.5f;
    if (probe_set_round(0)) return 1;
    feclearexcept(FE_ALL_EXCEPT);
    errno=0;
    if (!(asinl(below) < 1.57079632679489661923L) ||
        fetestexcept(FE_ALL_EXCEPT) != FE_INEXACT) return 2;
    feclearexcept(FE_ALL_EXCEPT);
    const long double invalid = asinl(above);
    if (invalid == invalid || errno != 33 ||
        fetestexcept(FE_ALL_EXCEPT) != FE_INVALID) return 3;
    feclearexcept(FE_ALL_EXCEPT);
    errno=0;
    if (log2l(huge) != 16000.0L || errno || fetestexcept(FE_ALL_EXCEPT) != FE_INEXACT) return 4;
    if (!(logl(huge) > 11000.0L && logl(huge) < 11200.0L)) return 5;
    if (probe_set_round(2)) return 6;
    feclearexcept(FE_ALL_EXCEPT);
    if (asinl(tiny) != 0x1p-16444L || atanl(-tiny) != -0.0L || errno ||
        fetestexcept(FE_ALL_EXCEPT) != (FE_INEXACT | FE_UNDERFLOW)) return 7;
    feclearexcept(FE_ALL_EXCEPT);
    if (rintl(minus_three_halves) != -1.0L || rintf(three_halves) != 2.0f ||
        fetestexcept(FE_ALL_EXCEPT) != FE_INEXACT) return 8;
    return 0;
}
''')
    rounding = tmp_path / "round.o"
    rounding.write_bytes(emit_relocatable(assemble_file(ROUND_CONTROL)))
    binary = tmp_path / "extended"
    env = dict(os.environ, CC="/nonexistent", CXX="/nonexistent",
               PCC_NO_AUTO_PCC1="1", PCC_RUNTIME_ARCHIVE=str(pcc_runtime_archive))
    subprocess.run(
        [sys.executable, "-m", "pcc.tools.meson_cc", "c", "-O2", "-o", binary, source, rounding],
        env=env, check=True, capture_output=True, timeout=60,
    )
    assert check_native_linkage(binary) == []
    subprocess.run([binary], env={"PATH": "/nonexistent"}, check=True, timeout=10)
