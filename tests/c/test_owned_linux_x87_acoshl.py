"""Check extended-width acosh and exception state in an owned static ELF."""

import os
import platform
import subprocess
import sys

import pytest

from scripts.verify_nolibpython import check_native_linkage


@pytest.mark.integration
def test_linux_x87_acoshl_static(tmp_path, pcc_runtime_archive):
    if sys.platform != "linux" or platform.machine() != "x86_64":
        pytest.skip("requires the owned x86-64 Linux x87 runtime")
    source = tmp_path / "acoshl.c"
    source.write_text(r'''
#include <errno.h>
#include <fenv.h>
#include <math.h>
#include <string.h>
int main(void) {
    volatile long double below = 0x1.fffffffffffffffep-1L;
    volatile long double one   = 0x1p0L;
    volatile long double above = 0x1.0000000000000002p0L;
    volatile long double large = 0x1.fffffffffffffffep16383L;
    feclearexcept(FE_ALL_EXCEPT);
    errno = 0;
    const long double invalid = acoshl(below);
    if (invalid == invalid || errno != 33 || fetestexcept(FE_ALL_EXCEPT) != FE_INVALID) return 1;
    feclearexcept(FE_ALL_EXCEPT);
    errno = 0;
    const long double zero = acoshl(one);
    char bits[16];
    memcpy(bits, &zero, 16);
    if (zero != 0.0L || (bits[9] & 128) || errno || fetestexcept(FE_ALL_EXCEPT)) return 2;
    const long double near = acoshl(above);
    if (!(near > 0.0L && near < 0x1p-30L) || errno
           || fetestexcept(FE_ALL_EXCEPT) != FE_INEXACT) return 3;
    feclearexcept(FE_ALL_EXCEPT);
    const long double big = acoshl(large);
    if (!(big > 11000.0L && big < 12000.0L) || errno
           || fetestexcept(FE_ALL_EXCEPT) != FE_INEXACT) return 4;
    return 0;
}
''')
    binary = tmp_path / "acoshl"
    env = dict(os.environ, CC="/nonexistent", CXX="/nonexistent",
               PCC_NO_AUTO_PCC1="1", PCC_RUNTIME_ARCHIVE=str(pcc_runtime_archive))
    subprocess.run(
        [sys.executable, "-m", "pcc.tools.meson_cc", "c", "-O2", "-o", binary, source],
        env=env, check=True, capture_output=True, timeout=60,
    )
    assert check_native_linkage(binary) == []
    subprocess.run([binary], env=dict(os.environ, PATH="/nonexistent"), check=True, timeout=10)
