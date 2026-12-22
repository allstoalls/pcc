"""Check exact x87-width rounding and remainder in the owned static runtime."""
import os
import platform
import subprocess
import sys

import pytest

from scripts.verify_nolibpython import check_native_linkage


@pytest.mark.integration
def test_linux_x87_split_static(tmp_path, pcc_runtime_archive):
    if not sys.platform.startswith("linux") or platform.machine() not in ("x86_64", "amd64"):
        pytest.skip("requires Linux x86-64's x87 long-double ABI")
    source = tmp_path / "split.c"
    source.write_text(r'''
#include <errno.h>
#include <fenv.h>
#include <math.h>
#include <string.h>
static int negative_zero(long double x) {
    unsigned char raw[16];
    memcpy(raw, &x, sizeof raw);
    return x == 0.0L && (raw[9] & 128) != 0;
}
int main(void) {
    struct {
        long double integral;
        unsigned long marker;
    } split = {0.0L, 0x13425abcdUL};
    volatile long double x = -0x1.0000000000000002p0L;
    volatile long double huge = 0x1p16000L;
    volatile long double tiny = -0x1p-16445L;
    volatile long double inf = (long double)INFINITY;
    volatile long double z = -0.0L;
    if (feclearexcept(-1) || floorl(x) != -2.0L) return 1;
    if (fetestexcept(FE_INEXACT) || floorl(tiny) != -1.0L) return 2;
    if (modfl(x, &split.integral) != -0x1p-63L || split.integral != -1.0L) return 3;
    if (split.marker != 0x13425abcdUL || fetestexcept(FE_INEXACT)) return 4;
    if (modfl(tiny, &split.integral) != tiny || !negative_zero(split.integral)) return 5;
    if (!negative_zero(modfl(z, &split.integral)) || !negative_zero(split.integral)) return 6;
    if (fmodl(huge, 3.0L) != 1.0L || fmodl(huge, inf) != huge) return 7;
    if (!negative_zero(fmodl(-12.0L, 2.0L))) return 8;
    errno = 0;
    volatile long double bad = fmodl(huge, z);
    if (bad == bad || errno != 33 || !fetestexcept(FE_INVALID)) return 9;
    return 0;
}
''')
    binary = tmp_path / "split"
    env = dict(os.environ, CC="/nonexistent", CXX="/nonexistent", PCC_NO_AUTO_PCC1="1",
               PCC_RUNTIME_ARCHIVE=str(pcc_runtime_archive))
    subprocess.run([sys.executable, "-m", "pcc.tools.meson_cc", "c", "-O2", "-o", binary, source],
                   env=env, check=True, capture_output=True, timeout=60)
    assert check_native_linkage(binary) == []
    subprocess.run([binary], env=dict(os.environ, PATH="/nonexistent"), check=True, timeout=10)
