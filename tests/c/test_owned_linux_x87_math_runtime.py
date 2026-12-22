"""The owned runtime, not host libm, provides the x87 operations."""
import shutil
import subprocess
from pathlib import Path

import pytest

from pcc.frontends.python.owned_runtime_build import (
    _build_runtime_module,
    runtime_build_config,
    runtime_ir_passes,
    runtime_modules,
)

ROOT = Path(__file__).resolve().parents[2] / "pcc/runtime"
X86 = "x86_64-unknown-linux-gnu"
NAME = "freestanding_linux_x87_math"
ORACLE = r"""
#include <complex.h>
#include <errno.h>
#include <math.h>
#include <string.h>
// This isolated ABI oracle links the x87 object into a GNU process.
// Static PCC runtime integration separately tests the owned errno provider.
void pcc_errno_set(int error) { errno = error; }
int main(void) {
    const unsigned char nan_bits[16] = {
        0x42, 0x77, 0, 0, 0, 0, 0, 0xc0, 0xff, 0x7f, 0, 0, 0, 0, 0, 0
    };
    const long double minus_zero = -0.0L;
    const long double precise = 0x1.0000000000000002p0L;
    long double nan;
    memcpy(&nan, nan_bits, sizeof nan);
    for (int i=0; i<64; ++i) {
        long double _Complex pair = CMPLXL(precise, minus_zero);
        if (creall(pair) != precise || !signbit(cimagl(pair))) return 1;
        pair = CMPLXL(minus_zero, precise);
        if (!signbit(creall(pair)) || cimagl(pair) != precise) return 2;
        if (copysignl(precise, minus_zero) != -precise) return 3;
        if (signbit(copysignl(minus_zero, precise))) return 4;
        long double signed_nan = copysignl(nan, minus_zero);
        unsigned char actual[16];
        memcpy(actual, &signed_nan, sizeof signed_nan);
        if (memcmp(actual, nan_bits, 9) || actual[9] != 0xff) return 5;
    }
    return 0;
}
"""


def test_x87_runtime_build_selection():
    assert NAME in runtime_modules(str(ROOT), X86)
    for triple in ("aarch64-unknown-linux-gnu", "arm64-apple-darwin", "x86_64-pc-windows-msvc"):
        assert NAME not in runtime_modules(str(ROOT), triple)


@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
@pytest.mark.pcc_gate(unavailable=None if shutil.which("gcc") else "requires a Linux x86-64 GCC oracle")
def test_x87_runtime_exports_interoperate_with_gcc(tmp_path):
    gcc = shutil.which("gcc")
    _build_runtime_module(str(ROOT), NAME, X86, str(tmp_path),
                          runtime_ir_passes(str(ROOT)), runtime_build_config())
    oracle = tmp_path / "oracle.c"
    oracle.write_text(ORACLE)
    obj = tmp_path / f"{NAME}.o"
    receipt = obj.with_name(obj.name + ".provenance.json").read_text()
    assert '"uses_host_cc": false' in receipt
    exe = tmp_path / "oracle"
    subprocess.run([gcc, "-O2", "-fno-builtin-creall", "-fno-builtin-cimagl",
                    "-fno-builtin-copysignl", oracle, obj, "-o", exe], check=True)
    subprocess.run([exe], check=True)
