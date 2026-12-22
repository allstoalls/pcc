"""Check extended-width angle calls and exception state in an owned static ELF."""

import os
import platform
import subprocess
import sys

import pytest

from scripts.verify_nolibpython import check_native_linkage


@pytest.mark.integration
def test_linux_x87_angles_static(tmp_path, pcc_runtime_archive):
    if sys.platform != "linux" or platform.machine() != "x86_64":
        pytest.skip("requires the owned x86-64 Linux x87 runtime")
    source = tmp_path / "angles.c"
    source.write_text(r'''
#include <errno.h>
#include <fenv.h>
#include <math.h>
#include <string.h>
static int negative_zero(long double x) {
    char bits[16];
    memcpy(bits, &x, 16);
    return x == 0.0L && (bits[9] & 128) != 0;
}
int main(void) {
    volatile long double inside = 0x1.fffffffffffffffep-1L;
    volatile long double outside = 0x1.0000000000000002p0L;
    volatile long double one = 1.0L;
    volatile long double small = -0x1p-16000L, large = 0x1p16000L;
    volatile long double minus_zero = -0.0L;
    const long double angle = acosl(inside);
    if (!(angle > 0.0L && angle < 0x1p-31L)) return 1;
    feclearexcept(FE_ALL_EXCEPT);
    if (acosl(one) != 0.0L || fetestexcept(FE_ALL_EXCEPT)) return 2;
    errno = 0;
    const long double invalid = acosl(outside);
    if (invalid == invalid || errno != 33 || !(fetestexcept(FE_INVALID))) return 3;
    feclearexcept(FE_ALL_EXCEPT);
    errno = 0;
    if (!negative_zero(atan2l(minus_zero,one)) || errno || fetestexcept(FE_ALL_EXCEPT)) return 4;
    if (atan2l(small,one) != small) return 5;
    feclearexcept(FE_ALL_EXCEPT);
    errno = 0;
    if (!negative_zero(atan2l(small,large)) || errno != 34) return 6;
    if (fetestexcept(FE_UNDERFLOW | FE_INEXACT) != (FE_UNDERFLOW | FE_INEXACT)) return 7;
    return 0;
}
''')
    binary = tmp_path / "angles"
    env = dict(os.environ, CC="/nonexistent", CXX="/nonexistent",
               PCC_NO_AUTO_PCC1="1", PCC_RUNTIME_ARCHIVE=str(pcc_runtime_archive))
    subprocess.run(
        [sys.executable, "-m", "pcc.tools.meson_cc", "c", "-O2", "-o", binary, source],
        env=env, check=True, capture_output=True, timeout=60,
    )
    assert check_native_linkage(binary) == []
    subprocess.run([binary], env=dict(os.environ, PATH="/nonexistent"), check=True, timeout=10)
