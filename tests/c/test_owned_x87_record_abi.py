"""Records that hold long double pass between pcc and GCC by the SysV ABI.

A record around a sole long double returns in st(0); a larger one is written
where the caller says. As arguments, named or variable, all of them are on the
stack, and a variable argument that nothing reads still moves the list on.
"""
import os
import shutil
import subprocess
import sys

import pytest

TYPES = r"""
#include <stdarg.h>
struct sole {long double v;}; struct nested {struct sole inner;}; struct boxed {long double v[1];};
struct pair {long double v[2];}; struct tagged {long double v; int tag;}; struct small {int a, b, c;};
struct sole sole(long double v); struct nested nested(long double v); struct boxed boxed(long double v);
struct pair pair(long double v); struct tagged tagged(long double v, int tag);
long double fixed(int a, struct sole s, double b, struct nested n, struct boxed x, struct pair p,
                  struct tagged t, int c);
long double variable(int n, ...);
"""
PROVIDER = TYPES + r"""
struct sole sole(long double v) { struct sole r = {v}; return r; }
struct nested nested(long double v) { struct nested r; r.inner = sole(v + 1); return r; }
struct boxed boxed(long double v) { struct boxed r; r.v[0] = v + 2; return r; }
struct pair pair(long double v) { struct pair r = {{v + 3, v + 4}}; return r; }
struct tagged tagged(long double v, int tag) { struct tagged r = {v + 5, tag}; return r; }
long double fixed(int a, struct sole s, double b, struct nested n, struct boxed x, struct pair p,
                  struct tagged t, int c) {
    return a + s.v * 2 + b * 3 + n.inner.v * 5 + x.v[0] * 7 + p.v[0] * 11 + p.v[1] * 13
        + t.v * 17 + t.tag * 19 + c * 23;
}
long double variable(int n, ...) {
    va_list ap;
    long double total = 0;
    va_start(ap, n);
    while (n--) {
        total += va_arg(ap, struct sole).v;
        total = total * 2 + va_arg(ap, int);
        total = total * 2 + va_arg(ap, struct boxed).v[0];
        total = total * 2 + va_arg(ap, double);
        (void)va_arg(ap, struct small);
        struct pair p = va_arg(ap, struct pair);
        total = total * 2 + p.v[0] - p.v[1] * 3;
        (void)va_arg(ap, struct tagged);
        struct tagged t = va_arg(ap, struct tagged);
        total = total * 2 + t.v + t.tag;
    }
    va_end(ap);
    return total;
}
"""
CALLER = TYPES + r"""
#include <stdio.h>
#define X 0x1.0000000000000002p0L
int main(void) {
    struct sole (*via)(long double) = sole;
    for (int i = 0; i < 20; i++) { sole(X); nested(X); boxed(X); pair(X); tagged(X, 3); }  /* st(0) stays free */
    struct sole s = via(X);
    struct nested n = nested(X);
    struct boxed b = boxed(X);
    struct pair p = pair(X);
    struct tagged t = tagged(X, 9);
    struct small m = {1, 2, 3};
    printf("%La %La %La %La %La %La %d\n", s.v, n.inner.v, b.v[0], p.v[0], p.v[1], t.v, t.tag);
    printf("%La\n", fixed(1, s, 2.5, n, b, p, t, 4));
    printf("%La\n", variable(2, s, 7, b, 1.5, m, p, t, t, s, 8, b, 2.5, m, p, t, t));
    printf("%La\n", variable(1, (struct sole){4.0L}, 7, (struct boxed){{0}}, 1.5, m, p, t, t));
    return 0;
}
"""


@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
@pytest.mark.pcc_gate(unavailable=None if shutil.which("gcc") else "needs a Linux x86-64 GNU ABI oracle")
@pytest.mark.parametrize("opt", ["-O0", "-O2"])
def test_long_double_records_interoperate(tmp_path, opt):
    gcc = shutil.which("gcc")
    for name, text in (("caller", CALLER), ("provider", PROVIDER)):
        source = tmp_path / (name + ".c")
        source.write_text(text)
        subprocess.run([gcc, opt, "-c", source, "-o", tmp_path / (name + "-gcc.o")], check=True)
        subprocess.run([sys.executable, "-m", "pcc", "--target=x86_64-unknown-linux-gnu", "--backend=self",
                        "--no-cache", opt, "--emit-obj", tmp_path / (name + "-pcc.o"), source],
                       env=dict(os.environ, PCC_NO_AUTO_PCC1="1", CC="/nonexistent", CXX="/nonexistent"),
                       check=True, capture_output=True, timeout=60)
    outputs = {}
    for left in ("gcc", "pcc"):
        for right in ("gcc", "pcc"):
            program = tmp_path / (left + "-to-" + right)
            subprocess.run([gcc, tmp_path / f"caller-{left}.o", tmp_path / f"provider-{right}.o", "-o", program],
                           check=True)
            outputs[left, right] = subprocess.run([program], check=True, capture_output=True, timeout=10).stdout
    assert set(outputs.values()) == {outputs["gcc", "gcc"]}
