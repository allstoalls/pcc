"""Binary32 inverse math respects the owned C ABI and active rounding mode."""

import os
import subprocess
import sys

import pytest

from pcc import build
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


@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
@pytest.mark.integration
def test_linux_binary32_inverse_math(tmp_path, pcc_runtime_archive):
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


@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64", "aarch64", "arm64"))
@pytest.mark.integration
def test_linux_binary32_sine_cosine_and_tangent(tmp_path, monkeypatch, pcc_runtime_archive):
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
    source = tmp_path / "trig.c"
    source.write_text(r'''
#include <math.h>
#include <stdint.h>
#include <string.h>
static uint32_t bits(float f) { uint32_t x; memcpy(&x, &f, 4); return x; }
static const struct { float x; uint32_t sine, cosine, tangent; } rows[] = {
    {0x1.0000000000000p-1f, 0x3ef57744u, 0x3f60a940u, 0x3f0bda7bu},
    {0x1.0000000000000p+0f, 0x3f576aa4u, 0x3f0a5140u, 0x3fc75923u},
    {-0x1.8000000000000p+1f, 0xbe1081c3u, 0xbf7d7026u, 0x3e11f7b9u},
    {0x1.9000000000000p+6f, 0xbf01a12eu, 0x3f5cc0eeu, 0xbf1653a7u},
    {0x1.4f8b580000000p-17f, 0x3727c5acu, 0x3f800000u, 0x3727c5acu},
    {0x1.5af1d80000000p+66f, 0x3f281569u, 0x3f411723u, 0x3f5ed890u},
};
int main(void) {
    for (unsigned i = 0; i < sizeof rows / sizeof rows[0]; i++) {
        volatile float x = rows[i].x;
        if (bits(sinf(x)) != rows[i].sine) return 10 + i;
        if (bits(cosf(x)) != rows[i].cosine) return 20 + i;
        if (bits(tanf(x)) != rows[i].tangent) return 30 + i;
    }
    volatile float zero = -0.0f;
    return bits(sinf(zero)) == 0x80000000u && bits(tanf(zero)) == 0x80000000u ? 0 : 40;
}
''', encoding="utf-8")
    artifact = build(source, kind="exe", backend="self", out_dir=tmp_path / "output", use_compile_cache=False)
    result = subprocess.run([artifact.output_path], capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, (result.returncode, result.stdout, result.stderr)
