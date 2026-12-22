"""The Linux x86-64 owned runtime tracks both sources of IEEE exception flags."""
import os
import platform
import subprocess
import sys

import pytest

from scripts.verify_nolibpython import check_native_linkage


@pytest.mark.integration
def test_linux_fenv_static(tmp_path, pcc_runtime_archive):
    if not sys.platform.startswith("linux") or platform.machine() not in ("x86_64", "amd64"):
        pytest.skip("requires Linux x86-64's x87 and SSE environment")
    source = tmp_path / "fenv.c"
    source.write_text(r'''
#include <fenv.h>
int main(void) {
    volatile double d_one = 1.0, d_zero = 0.0, dsink;
    volatile long double l_zero = 0.0L, lsink;
    if (feclearexcept(FE_ALL_EXCEPT)) return 1;
    dsink = d_one / d_zero;
    if (fetestexcept(FE_ALL_EXCEPT) != FE_DIVBYZERO) return 2;
    lsink = l_zero / l_zero;
    if (fetestexcept(FE_ALL_EXCEPT) != (FE_DIVBYZERO | FE_INVALID)) return 3;
    if (feclearexcept(FE_DIVBYZERO) || fetestexcept(FE_ALL_EXCEPT) != FE_INVALID) return 4;
    if (feclearexcept(FE_INVALID) || fetestexcept(FE_ALL_EXCEPT)) return 5;
    for (int mask = 0; mask < 64; ++mask) {
        if (feraiseexcept(mask) || fetestexcept(-1) != (mask & FE_ALL_EXCEPT)) return 6;
        if (feclearexcept(mask & (FE_ALL_EXCEPT ^ FE_OVERFLOW))) return 7;
        if (fetestexcept(FE_ALL_EXCEPT) != (mask & FE_OVERFLOW)) return 8;
        if (feclearexcept(-1) || fetestexcept(FE_ALL_EXCEPT)) return 9;
    }
    return 0;
}
''')
    binary = tmp_path / "fenv"
    no_external = dict(os.environ, CC="/nonexistent", CXX="/nonexistent", PCC_NO_AUTO_PCC1="1",
                       PCC_RUNTIME_ARCHIVE=str(pcc_runtime_archive))
    subprocess.run([sys.executable, "-m", "pcc.tools.meson_cc", "c", "-O2", "-o", binary, source],
                   env=no_external, check=True, capture_output=True, timeout=60)
    assert check_native_linkage(binary) == []
    subprocess.run([binary], env=dict(os.environ, PATH="/nonexistent"), check=True, timeout=10)
