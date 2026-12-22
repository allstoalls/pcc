"""Scalar x87 values use the SysV variadic overflow stack area."""
import os
import shutil
import subprocess
import sys

import pytest


PROVIDER = r"""
#include <stdarg.h>
long double mixed(int i, int j, int k, int l, int m, int n, long double fixed, ...) {
    va_list ap;
    va_start(ap, fixed);
    if (i != 1 || j != 2 || k != 3 || l != 4 || m != 5 || n != 6 || fixed != 0x1.0000000000000002p0L)
        return -1.0L;
    int a = va_arg(ap, int);
    long double b = va_arg(ap, long double);
    long c = va_arg(ap, long);
    long double d = va_arg(ap, long double);
    if (a != 7 || b != 0x1.0000000000000004p0L || c != 4294967296L || d != 0x1p16000L)
        return -2.0L;
    for (int t = 1; t <= 10; t++) if (va_arg(ap,double) != (double)t) return -3.0L;
    long double e = va_arg(ap, long double);
    va_end(ap);
    return e;
}
"""
CALLER = r"""
long double mixed(int, int, int, int, int, int, long double, ...);
typedef long double (*callback)(int,int,int,int,int,int,long double,...);
long double via(callback f) {
    return f(1,2,3,4,5,6,0x1.0000000000000002p0L,7,0x1.0000000000000004p0L,
        4294967296L,0x1p16000L,1.,2.,3.,4.,5.,6.,7.,8.,9.,10.,0x1.0000000000000006p0L);
}
int main(void) {
    long double r = mixed(1,2,3,4,5,6,0x1.0000000000000002p0L,7,0x1.0000000000000004p0L,
        4294967296L,0x1p16000L,1.,2.,3.,4.,5.,6.,7.,8.,9.,10.,0x1.0000000000000006p0L);
    if (r != 0x1.0000000000000006p0L) return 1;
    if (via(mixed) != r) return 2;
    return 0;
}
"""


@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
@pytest.mark.pcc_gate(unavailable=None if shutil.which("gcc") else "needs a Linux x86-64 GNU ABI oracle")
@pytest.mark.parametrize("opt", ["-O0", "-O2"])
def test_x87_varargs_interoperate(tmp_path, opt):
    gcc = shutil.which("gcc")
    for filename, text in (("caller", CALLER), ("provider", PROVIDER)):
        source = tmp_path / (filename + ".c")
        source.write_text(text)
        pcc_obj = tmp_path / (filename + "-pcc.o")
        gcc_obj = tmp_path / (filename + "-gcc.o")
        subprocess.run([gcc, opt, "-c", source, "-o", gcc_obj], check=True)
        flags = [opt]
        subprocess.run([sys.executable, "-m", "pcc", "--target=x86_64-unknown-linux-gnu",
                        "--backend=self", "--no-cache", *flags, "--emit-obj", pcc_obj, source],
                       env=dict(os.environ, PCC_NO_AUTO_PCC1="1", CC="/nonexistent", CXX="/nonexistent"),
                       check=True, capture_output=True, timeout=60)
    for left, right in (("gcc", "pcc"), ("pcc", "gcc")):
        exe = tmp_path / (left + "-to-" + right)
        subprocess.run([gcc, tmp_path / ("caller-" + left + ".o"),
                        tmp_path / ("provider-" + right + ".o"), "-o", exe], check=True)
        subprocess.run([exe], check=True, timeout=10)
