"""A union goes by value in the registers that the ABI gives all its members together."""
import os
import shutil
import subprocess
import sys

import pytest

from pcc.frontends.c.codegen.c_layout import floating_union_body
from pcc.ir.compat import ir_c as ir

# The type and the initializers of two static objects.
UNIONS = {
    "one_double": ("union {double d; float f;}", "{1.5}, {.f = 2.5f}"),
    "one_float": ("union {float f;}", "{1}, {2}"),
    "two_floats": ("union {float f[2]; float g;}", "{{1, 2}}, {.g = 3}"),
    "point": ("union {double v[2]; struct {double x, y;} p;}", "{{1, 2}}, {.p = {3, 4}}"),
    "mixed_halves": ("union {struct {double a; int b;} p; struct {double c, d;} q;}", "{{1, 2}}, {.q = {3, 4}}"),
    "number_or_bits": ("union {double d; long l;}", "{1}, {.l = 2}"),
    "lanes_or_int": ("union {float f[4]; int i;}", "{{1, 2, 3, 4}}, {.i = 5}"),
    "three_floats": ("union {float f[3];}", "{{1, 2, 3}}, {{4}}"),
    "in_record": ("struct {union {double d; float f;} a; double e;}", "{{1}, 2}, {{.f = 3}, 4}"),
    "floats_in_record": ("struct {float a; union {float f;} b; union {float f[2]; float g;} c;}",
                         "{1, {2}, {{3, 4}}}, {5, {6}, {.g = 7}}"),
    "long_double": ("union {long double v;}", "{1}, {2}"),
    "long_double_parts": ("union {long double v; struct {unsigned long m; unsigned short e;} i;}",
                          "{1}, {.i = {2, 3}}"),
    "three_doubles": ("union {double v[3];}", "{{1, 2, 3}}, {{4}}"),
    "complex": ("union {float _Complex z; float p[2];}", "{.p = {1, 2}}, {.p = {3, 4}}"),
    "floats_or_double": ("union {float f[2]; double d;}", "{{1, __builtin_nanf(\"\")}}, {.d = 2}"),
    "nested": ("union {union {double d; float f;} a; double d;}", "{{1}}, {.d = 2}"),
    "bytes_or_float": ("union {char c[7]; float f;}", "{\"abcdef\"}, {.f = 2}"),
    "doubles_or_float": ("union {double v[2]; float f;}", "{{1, 2}}, {.f = 3}"),
}
# GCC itself reads this one from a wrong place once its caller has put it on the stack.
NOT_VARIABLE = {"long_double_parts"}
HEADER = """
#include <stdarg.h>
unsigned hash(const void *bytes, unsigned count);
#define BYTES(type) (sizeof(type) == 16 && _Alignof(type) == 16 ? 10u : (unsigned)sizeof(type))
#define DECLARE(T) T make_##T(int, double, unsigned char); T pass_##T(T); unsigned variable_##T(int, ...); \\
    unsigned use_##T(int, double, T, float, T, long); extern T global_##T[2];
"""
DEFINE = """
#define DEFINE(T) \\
T make_##T(int a, double b, unsigned char seed) { \\
    T v; unsigned char *c = (unsigned char *)&v; \\
    for (unsigned i = 0; i < sizeof v; i++) c[i] = seed += 7; \\
    return v; \\
} \\
T pass_##T(T v) { return v; } \\
unsigned use_##T(int a, double b, T v, float c, T w, long d) { \\
    return hash(&v, BYTES(T)) * 31 + hash(&w, BYTES(T)) * 7 + a + (int)b * 3 + (int)c * 5 + d * 11; \\
} \\
unsigned variable_##T(int n, ...) { \\
    va_list ap; unsigned total = 0; va_start(ap, n); \\
    while (n--) { \\
        T v = va_arg(ap, T); total = total * 3 + hash(&v, BYTES(T)); \\
        total += va_arg(ap, int); total += (int)va_arg(ap, double); \\
    } \\
    va_end(ap); return total; \\
}
unsigned hash(const void *bytes, unsigned count) {
    const unsigned char *c = bytes; unsigned h = 5381;
    while (count--) h = h * 33 + *c++;
    return h;
}
"""
CHECK = """
#include <stdio.h>
#define CHECK(T) { \\
    T a = make_##T(1, 2, 3), b = make_##T(4, 5, 66), c = pass_##T(b), (*via)(T) = pass_##T; c = via(c); \\
    printf(#T " %u %u %u %u %u %u\\n", hash(&a, BYTES(T)), hash(&c, BYTES(T)), use_##T(6, 7, a, 8, b, 9), \\
           hash(&global_##T[0], BYTES(T)), hash(&global_##T[1], BYTES(T)), (unsigned)sizeof(T)); }
#define VARIABLE(T) { T a = make_##T(0, 0, 10); \\
    printf(#T " %u\\n", variable_##T(7, a, 1, 2., a, 3, 4., a, 5, 6., a, 7, 8., a, 9, 10., a, 11, 12., a, 13, 14.)); }
"""
DOUBLE, FLOAT, LONG, LONG_DOUBLE = ir.DoubleType(), ir.FloatType(), ir.IntType(64), ir.X86FP80Type()


def _sources():
    types = HEADER + "".join(f"typedef {text} {name};\nDECLARE({name})\n" for name, (text, _) in UNIONS.items())
    provider = types + DEFINE + "".join(
        f"DEFINE({name})\n{name} global_{name}[2] = {{{values}}};\n" for name, (_, values) in UNIONS.items())
    checks = [f"CHECK({name})" for name in UNIONS]
    checks += [f"VARIABLE({name})" for name in UNIONS if name not in NOT_VARIABLE]
    return {"provider": provider, "caller": types + CHECK + "int main(void) {" + "\n".join(checks) + " return 0; }\n"}


@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
@pytest.mark.pcc_gate(unavailable=None if shutil.which("gcc") else "needs a Linux x86-64 GNU ABI oracle")
@pytest.mark.parametrize("opt", ["-O0", "-O2"])
def test_unions_interoperate_with_gcc(tmp_path, opt):
    gcc = shutil.which("gcc")
    for name, text in _sources().items():
        source = tmp_path / (name + ".c")
        source.write_text(text)
        subprocess.run([gcc, opt, "-c", source, "-o", tmp_path / (name + "-gcc.o")], check=True)
        subprocess.run([sys.executable, "-m", "pcc", "--target=x86_64-unknown-linux-gnu", "--backend=self",
                        "--no-cache", opt, "--emit-obj", tmp_path / (name + "-pcc.o"), source],
                       env=dict(os.environ, PCC_NO_AUTO_PCC1="1", CC="/nonexistent", CXX="/nonexistent"),
                       check=True, capture_output=True, timeout=60)
    outputs = {}
    for caller in ("gcc", "pcc"):
        for provider in ("gcc", "pcc"):
            program = tmp_path / (caller + "-to-" + provider)
            subprocess.run([gcc, tmp_path / f"caller-{caller}.o", tmp_path / f"provider-{provider}.o",
                            "-o", program], check=True)
            outputs[caller, provider] = subprocess.run(
                [program], check=True, capture_output=True, text=True, timeout=10).stdout.splitlines()
    for pair, lines in outputs.items():
        assert lines == outputs["gcc", "gcc"], pair


@pytest.mark.parametrize("members,size,alignment,everywhere,by_eightbytes", [
    ([DOUBLE], 8, 8, [DOUBLE], [DOUBLE]),
    ([ir.ArrayType(FLOAT, 4), FLOAT], 16, 4, [ir.ArrayType(FLOAT, 4)], [ir.ArrayType(FLOAT, 4)]),
    ([ir.ArrayType(DOUBLE, 4)], 32, 8, [ir.ArrayType(DOUBLE, 4)], [ir.ArrayType(DOUBLE, 4)]),
    ([DOUBLE, FLOAT], 8, 8, None, [DOUBLE]),
    ([DOUBLE, LONG], 8, 8, None, None),
    ([ir.LiteralStructType([DOUBLE, LONG]), ir.ArrayType(DOUBLE, 2)], 16, 8, None, [DOUBLE, LONG]),
    ([LONG_DOUBLE], 16, 16, [LONG_DOUBLE], [LONG_DOUBLE]),
    ([LONG_DOUBLE, DOUBLE], 16, 16, None, None),
    ([ir.ArrayType(DOUBLE, 5), FLOAT], 40, 8, None, None),
    ([LONG], 8, 8, None, None),
])
def test_body_follows_the_register_class(members, size, alignment, everywhere, by_eightbytes):
    assert floating_union_body(members, size, alignment, False) == everywhere
    assert floating_union_body(members, size, alignment, True) == by_eightbytes
