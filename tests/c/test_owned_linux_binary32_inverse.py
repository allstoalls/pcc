"""Binary32 inverse math respects the owned C ABI and active rounding mode."""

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
def test_linux_binary32_inverse_math(tmp_path, pcc_runtime_archive):
    if sys.platform != "linux" or platform.machine() != "x86_64":
        pytest.skip("requires the owned Linux x86-64 executable")
    source = tmp_path / "inverse.c"
    source.write_text(r'''

#include <errno.h>
#include <fenv.h>
#include <math.h>
#include <stdint.h>
#include <string.h>
extern int probe_set_round(int index);
static uint32_t bits(float f) { uint32_t x; memcpy(&x, &f, 4); return x; }
int main(void) {
    volatile float tiny=0x1p-149f, one=1.0f, max=0x1.fffffep127f;
    if (probe_set_round(1)) return 1;
    feclearexcept(FE_ALL_EXCEPT);
    errno=0;
    if (bits(asinf(-tiny)) != 0x80000002u || errno ||
        fetestexcept(FE_ALL_EXCEPT) != (FE_UNDERFLOW | FE_INEXACT)) return 2;
    feclearexcept(FE_ALL_EXCEPT);
    if (bits(asinhf(tiny)) != 0 || errno ||
        fetestexcept(FE_ALL_EXCEPT) != (FE_UNDERFLOW | FE_INEXACT)) return 3;
    feclearexcept(FE_ALL_EXCEPT);
    if (bits(atanf(tiny)) != 0 || errno ||
        fetestexcept(FE_ALL_EXCEPT) != (FE_UNDERFLOW | FE_INEXACT)) return 4;
    feclearexcept(FE_ALL_EXCEPT);
    if (bits(atanhf(-tiny)) != 0x80000002u || errno ||
        fetestexcept(FE_ALL_EXCEPT) != (FE_UNDERFLOW | FE_INEXACT)) return 5;
    feclearexcept(FE_ALL_EXCEPT);
    if (bits(atan2f(tiny,one)) != 0 || errno != 34 ||
        fetestexcept(FE_ALL_EXCEPT) != (FE_UNDERFLOW | FE_INEXACT)) return 6;
    if (probe_set_round(2)) return 7;
    feclearexcept(FE_ALL_EXCEPT);
    errno=0;
    if (bits(atan2f(tiny,max)) != 1 || errno ||
        fetestexcept(FE_ALL_EXCEPT) != (FE_UNDERFLOW | FE_INEXACT)) return 8;
    return 0;
}
''')
    rounding = tmp_path / "round.o"
    rounding.write_bytes(emit_relocatable(assemble_file(ROUND_CONTROL)))
    binary = tmp_path / "inverse"
    env = dict(os.environ, CC="/nonexistent", CXX="/nonexistent",
               PCC_NO_AUTO_PCC1="1", PCC_RUNTIME_ARCHIVE=str(pcc_runtime_archive))
    subprocess.run(
        [sys.executable, "-m", "pcc.tools.meson_cc", "c", "-O2", "-o", binary, source, rounding],
        env=env, check=True, capture_output=True, timeout=60,
    )
    assert check_native_linkage(binary) == []
    subprocess.run([binary], env={"PATH": "/nonexistent"}, check=True, timeout=10)
