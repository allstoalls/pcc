"""C complex values: storage, conversions, arithmetic and by-value ABI.

C11 6.2.5p13 gives a complex type the representation of a two-element array of
its real type. The library and the driver below are each compiled by pcc and by
the platform C compiler, then cross-linked, so both sides of every call agree.
"""
from pathlib import Path
import shutil
import subprocess

import pytest

from pcc.backend.owned_object_emit import emit_owned_object
from pcc.driver.project import TranslationUnit
from pcc.frontends.c.codegen.c_complex_admission import TARGETS
from pcc.frontends.c.codegen.c_codegen import SemanticError
from pcc.frontends.c.codegen.c_declaration_state import CodegenError
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
from pcc.frontends.python.pipeline_targets import host_target_triple
from tests.owned_c_execution import compile_and_run_owned_c

GAP = "C complex types are not implemented"
LINUX = "x86_64-unknown-linux-gnu"

TYPES = r"""
#include <stdio.h>
#include <string.h>
#include <stddef.h>
typedef double _Complex cd;
typedef float _Complex cf;
typedef long double _Complex cl;
struct Mixed { char t; cf f; char u; cd d; int i; };
struct Counted { int refs; cd v; };
union Bits { cd d; float f[4]; long long words[2]; };
double cre(cd z);
double cim(cd z);
float fre(cf z);
float fim(cf z);
cd pack(double x, double y);
cf packf(float x, float y);
cd negate(cd z);
cf narrow(cd z);
cd widen(cf z);
double to_double(cd z);
unsigned to_unsigned(cd z);
cd from_int(int i);
int truth(cd z);
int logical_not(cd z);
_Bool to_bool(cf z);
int both(cd a, cd b);
cd add(cd a, cd b);
cd sub(cd a, cd b);
cd add_real(cd a, double b);
cd real_sub(double a, cd b);
cd mul_real(cd a, double b);
cd int_mul(int a, cd b);
cd div_real(cd a, float b);
cf compound(cf a, cf b, float c);
int equal(cd a, cd b);
int unequal(cd a, cd b);
int equal_real(cd a, double b);
cd pick(int c, cd a, cf b);
cd pick_int(int c, cd a);
cd many(int a, cd x, double p, cf y, float q, cd z, cf w, cd v, int b);
struct Counted counted(cd z);
cd apply(cd (*f)(cd), cd z);
double accumulate(double d, cd z);
cd fixed_then_variadic(cd z, int n, ...);
"""

LIBRARY = TYPES + r"""
#include <stdarg.h>
double cre(cd z) { return ((double *)&z)[0]; }
double cim(cd z) { return ((double *)&z)[1]; }
float fre(cf z) { return ((float *)&z)[0]; }
float fim(cf z) { return ((float *)&z)[1]; }
cd pack(double x, double y) { cd z; ((double *)&z)[0] = x; ((double *)&z)[1] = y; return z; }
cf packf(float x, float y) { cf z; ((float *)&z)[0] = x; ((float *)&z)[1] = y; return z; }
cd negate(cd z) { return -z; }
cf narrow(cd z) { return z; }
cd widen(cf z) { return z; }
double to_double(cd z) { return z; }
unsigned to_unsigned(cd z) { return (unsigned)z; }
cd from_int(int i) { return i; }
int truth(cd z) { return z ? 1 : 0; }
int logical_not(cd z) { return !z; }
_Bool to_bool(cf z) { return z; }
int both(cd a, cd b) { return a && b; }
cd add(cd a, cd b) { return a + b; }
cd sub(cd a, cd b) { return a - b; }
cd add_real(cd a, double b) { return a + b; }
cd real_sub(double a, cd b) { return a - b; }
cd mul_real(cd a, double b) { return a * b; }
cd int_mul(int a, cd b) { return a * b; }
cd div_real(cd a, float b) { return a / b; }
cf compound(cf a, cf b, float c) { a += b; a -= 1; a *= c; a /= 4.0f; return a; }
int equal(cd a, cd b) { return a == b; }
int unequal(cd a, cd b) { return a != b; }
int equal_real(cd a, double b) { return a == b; }
cd pick(int c, cd a, cf b) { return c ? a : b; }
cd pick_int(int c, cd a) { return c ? a : 3; }
cd many(int a, cd x, double p, cf y, float q, cd z, cf w, cd v, int b) {
    return x + y + z + w + v + p + q + a + b;
}
struct Counted counted(cd z) { struct Counted w = {5, z}; return w; }
cd apply(cd (*f)(cd), cd z) { return f(z); }
double accumulate(double d, cd z) { d += z; return d; }
cd fixed_then_variadic(cd z, int n, ...) {
    va_list args;
    double sum = 0;
    va_start(args, n);
    for (int i = 0; i < n; i++) sum += i % 2 ? va_arg(args, double) : va_arg(args, int);
    va_end(args);
    return z + sum;
}
"""

DRIVER = TYPES + r"""
static cd zero;
static cd one_half = 1.5;
static const cf minus_three = -3;
static cf rounded = 0.1;
static cd minus_seven = -(cd)7;
cd table[3] = {1, {2}, 3.5};
static struct Mixed record = {'a', 1.5f, 'b', 2.5, 7};
static struct Counted counts[2] = {{1, 4.0}, {2}};
static union Bits bits = {9.0};
#define P(z) do { cd _z = (z); printf(#z " %a %a\n", cre(_z), cim(_z)); } while (0)
#define F(z) do { cf _z = (z); printf(#z " %a %a\n", (double)fre(_z), (double)fim(_z)); } while (0)
int main(void) {
    static cd local_static = 12;
    cd a = pack(1.25, -2.5), b = pack(-0.0, 3);
    cd items[4] = {1, pack(2, 3), {4}};
    struct Mixed m = {'x', packf(1, 2), 'y', pack(3, 4), 5}, copy = m;
    cd *pointer = &a, grid[2][2] = {{1, 2}, {3, 4}};
    P(zero); P(one_half); F(minus_three); F(rounded); P(minus_seven);
    P(table[1]); P(table[2]); F(record.f); P(record.d); P(counts[0].v); P(counts[1].v); P(bits.d);
    P(local_static); P(items[0]); P(items[1]); P(items[2]); P(items[3]); F(copy.f); P(copy.d);
    P(negate(b)); F(narrow(a)); P(widen(packf(1, 2))); P(from_int(-3));
    printf("%a %u\n", to_double(a), to_unsigned(pack(4000000000.0, 1)));
    printf("%d%d%d%d%d%d\n", truth(zero), truth(pack(0, 1)), truth(pack(-0.0, -0.0)),
           logical_not(zero), logical_not(a), to_bool(packf(0, 2)));
    printf("%d%d\n", both(a, b), both(a, zero));
    P(add(a, b)); P(sub(a, b)); P(add_real(b, -0.0)); P(real_sub(1, b)); P(real_sub(0, zero));
    P(mul_real(a, 3)); P(int_mul(-2, b)); P(div_real(a, 2)); F(compound(packf(1, 2), packf(3, 4), 3));
    printf("%d%d%d%d%d%d\n", equal(a, a), equal(a, b), unequal(a, b), unequal(a, a),
           equal_real(pack(2, 0), 2), equal_real(pack(2, 1), 2));
    P(pick(1, a, packf(5, 6))); P(pick(0, a, packf(5, 6))); P(pick_int(0, a)); P(pick_int(1, a));
    P(many(1, a, 2, packf(1, 1), 3, b, packf(2, 2), a, 4));
    P(many(1, a, 2.25, packf(1, 1), 3, b, packf(2, 2), a, 4));
    P(counted(a).v); printf("%d\n", counted(a).refs); P(apply(negate, a)); printf("%a\n", accumulate(1, a));
    P(fixed_then_variadic(a, 4, 1, 2.25, 3, 4.5));
    *pointer = *pointer + 1; P(*pointer); P(grid[1][0]); a = b; P(a); P((cd)1.5f); P((cd){2.5});
    printf("%d %d %d %d %d %d %d\n", (int)sizeof(cd), (int)sizeof(cf), (int)sizeof(struct Mixed),
           (int)offsetof(struct Mixed, f), (int)offsetof(struct Mixed, d), (int)_Alignof(cf),
           (int)sizeof(union Bits));
    printf("%d\n", sizeof(cl) == 2 * sizeof(long double));
    return 0;
}
"""

EXPECTED = """\
zero 0x0p+0 0x0p+0
one_half 0x1.8p+0 0x0p+0
minus_three -0x1.8p+1 0x0p+0
rounded 0x1.99999ap-4 0x0p+0
minus_seven -0x1.cp+2 -0x0p+0
table[1] 0x1p+1 0x0p+0
table[2] 0x1.cp+1 0x0p+0
record.f 0x1.8p+0 0x0p+0
record.d 0x1.4p+1 0x0p+0
counts[0].v 0x1p+2 0x0p+0
counts[1].v 0x0p+0 0x0p+0
bits.d 0x1.2p+3 0x0p+0
local_static 0x1.8p+3 0x0p+0
items[0] 0x1p+0 0x0p+0
items[1] 0x1p+1 0x1.8p+1
items[2] 0x1p+2 0x0p+0
items[3] 0x0p+0 0x0p+0
copy.f 0x1p+0 0x1p+1
copy.d 0x1.8p+1 0x1p+2
negate(b) 0x0p+0 -0x1.8p+1
narrow(a) 0x1.4p+0 -0x1.4p+1
widen(packf(1, 2)) 0x1p+0 0x1p+1
from_int(-3) -0x1.8p+1 0x0p+0
0x1.4p+0 4000000000
010101
10
add(a, b) 0x1.4p+0 0x1p-1
sub(a, b) 0x1.4p+0 -0x1.6p+2
add_real(b, -0.0) -0x0p+0 0x1.8p+1
real_sub(1, b) 0x1p+0 -0x1.8p+1
real_sub(0, zero) 0x0p+0 -0x0p+0
mul_real(a, 3) 0x1.ep+1 -0x1.ep+2
int_mul(-2, b) 0x0p+0 -0x1.8p+2
div_real(a, 2) 0x1.4p-1 -0x1.4p+0
compound(packf(1, 2), packf(3, 4), 3) 0x1.2p+1 0x1.2p+2
101010
pick(1, a, packf(5, 6)) 0x1.4p+0 -0x1.4p+1
pick(0, a, packf(5, 6)) 0x1.4p+2 0x1.8p+2
pick_int(0, a) 0x1.8p+1 0x0p+0
pick_int(1, a) 0x1.4p+0 -0x1.4p+1
many(1, a, 2, packf(1, 1), 3, b, packf(2, 2), a, 4) 0x1.fp+3 0x1p+0
many(1, a, 2.25, packf(1, 1), 3, b, packf(2, 2), a, 4) 0x1.f8p+3 0x1p+0
counted(a).v 0x1.4p+0 -0x1.4p+1
5
apply(negate, a) -0x1.4p+0 0x1.4p+1
0x1.2p+1
fixed_then_variadic(a, 4, 1, 2.25, 3, 4.5) 0x1.8p+3 -0x1.4p+1
*pointer 0x1.2p+1 -0x1.4p+1
grid[1][0] 0x1.8p+1 0x0p+0
a -0x0p+0 0x1.8p+1
(cd)1.5f 0x1.8p+0 0x0p+0
(cd){2.5} 0x1.4p+1 0x0p+0
16 8 40 4 16 4 16
1
"""
LOWERING_UNAVAILABLE = None if host_target_triple() in TARGETS else "no complex lowering for this host"
COMPILER_UNAVAILABLE = None if shutil.which("cc") or shutil.which("gcc") else "platform C compiler is not installed"


def _object(source, target, opt=0):
    units = CEvaluator(target_triple=target, backend="self").compile_translation_units(
        [TranslationUnit("complex_values.c", None, source)],
        use_system_cpp=False, use_compile_cache=False, frontend_opt_level=opt)
    return emit_owned_object(units[0][1], target)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=LOWERING_UNAVAILABLE)
def test_complex_values_execute():
    result = compile_and_run_owned_c(LIBRARY + DRIVER.removeprefix(TYPES))
    assert (result.returncode, result.stdout, result.stderr) == (0, EXPECTED, "")


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=LOWERING_UNAVAILABLE or COMPILER_UNAVAILABLE)
@pytest.mark.parametrize("opt", (0, 2))
def test_complex_calls_agree_with_platform_compiler(tmp_path, opt):
    cc = shutil.which("cc") or shutil.which("gcc")
    target = host_target_triple()
    for name, source in (("library", LIBRARY), ("driver", DRIVER)):
        (tmp_path / f"{name}.c").write_text(source)
        (tmp_path / f"{name}.o").write_bytes(_object(source, target, opt))
    no_pie = ["-fno-pie", "-no-pie"] if "linux" in target else []
    # Check the fixture against the reference alone before either mixed link.
    for inputs in (("library.c", "driver.c"), ("library.o", "driver.c"), ("library.c", "driver.o")):
        binary = tmp_path / "program"
        build = subprocess.run(
            [cc, "-w", *no_pie, *(str(tmp_path / name) for name in inputs), "-o", str(binary)],
            capture_output=True, text=True, timeout=60)
        assert build.returncode == 0, build.stderr
        run = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30)
        assert (run.returncode, run.stdout) == (0, EXPECTED), inputs


@pytest.mark.parametrize("target", sorted(TARGETS))
@pytest.mark.parametrize("source", (LIBRARY, DRIVER), ids=("library", "driver"))
def test_complex_values_emit_objects(target, source):
    assert _object(source, target, 2)


@pytest.mark.usefixtures("host_compiler")
@pytest.mark.parametrize("use,reduced", (("", False), ("double g(void) { return creal(1.0); }", True)))
def test_complex_values_select_the_reduced_passes(use, reduced, monkeypatch):
    """<Python.h> includes <complex.h>; its prototypes alone are not a use.

    Both pipelines drop an unused static function, which may name a symbol that no unit defines.
    """
    from pcc.frontends.c.passes import PassPipeline

    selected, minimal = [], PassPipeline.minimal
    monkeypatch.setattr(PassPipeline, "minimal", lambda: selected.append(True) or minimal())
    source = ("#include <complex.h>\nint missing(void);\n"
              "static inline int unused(void) { return missing(); }\n"
              "static int used(void) { return 0; }\n"
              "int main(void) { return used(); }\n" + use)
    units = CEvaluator(target_triple="arm64-apple-darwin", backend="self").compile_translation_units(
        [TranslationUnit("prototypes.c", None, source)], use_system_cpp=False, use_compile_cache=False)
    defined = [line for line in units[0][1].splitlines() if line.startswith("define")]
    assert bool(selected) is reduced
    assert not any("unused" in line for line in defined) and any("used" in line for line in defined)


@pytest.mark.parametrize("source", (
    "double _Complex f(double _Complex a, double _Complex b) { return a * b; }",
    "double _Complex f(double _Complex a, double _Complex b) { return a / b; }",
    "double _Complex f(double a, double _Complex b) { return a / b; }",
    "void f(double _Complex a) { a++; }",
    "double _Complex f(double _Complex a) { return ~a; }",
    "double _Complex v = {1, 2};",
    "void f(void) { double _Complex v = {1, 2}; }",
    "volatile double _Complex v;",
    "typedef double _Complex C; void f(volatile C *p) { *p = 1; }",
    "int printf(const char *, ...); void f(double _Complex z) { printf(\"\", z); }",
    "int f(); int g(double _Complex z) { return f(z); }",
    "#include <stdarg.h>\nvoid f(int n, ...) { va_list a; va_start(a, n);"
    " double _Complex z = va_arg(a, double _Complex); va_end(a); }",
    "long double _Complex v = 1.0L + 2.0L;",
))
def test_unsupported_complex_semantics_are_diagnosed(source):
    with pytest.raises(CodegenError, match=GAP):
        _object(source, LINUX, 2)


@pytest.mark.parametrize("source,message", (
    ("int f(double _Complex a, double _Complex b) { return a < b; }", "invalid complex operands"),
    ("double _Complex f(double _Complex a) { return a % 2; }", "invalid complex operands"),
    ("int f(double _Complex a) { switch (a) { case 1: return 1; } return 0; }", "integer condition"),
    ("int x[2]; int f(double _Complex a) { return x[a]; }", "integer index"),
    ("double _Complex f(double _Complex z); double f(double z) { return z; }", "conflicting types"),
))
def test_invalid_complex_operations_are_rejected(source, message):
    with pytest.raises((CodegenError, SemanticError), match=message):
        _object(source, LINUX)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if host_target_triple() == "arm64-apple-darwin" else "libSystem complex functions")
def test_macos_complex_library_in_every_real_type():
    source = r"""
    #include <complex.h>
    #include <math.h>
    #include <stdio.h>
    int main(void) {
        double complex z = 3;
        float complex f;
        long double complex l;
        ((double *)&z)[1] = -4;
        f = z; l = z;
        if (cabs(z) != 5.0 || cabsf(f) != 5.0f || cabsl(l) != 5.0L) return 1;
        if (cimag(conj(z)) != 4.0 || cimagf(conjf(f)) != 4.0f || creall(conjl(l)) != 3.0L) return 2;
        if (csqrt(z) * 2.0 != csqrt(z) + csqrt(z) || creal(csqrt(z)) != 2.0) return 3;
        if (crealf(csqrtf(f)) != 2.0f || cimagl(csqrtl(l)) != -1.0L) return 4;
        if (fabs(creal(cexp(clog(z))) - 3.0) > 1e-14) return 5;
        return 0;
    }
    """
    result = compile_and_run_owned_c(source)
    assert (result.returncode, result.stderr) == (0, "")


# C11 7.3.1 and 7.3.9.3. The real and imaginary inputs are independent.
CONSTRUCTORS = r"""
#include <complex.h>
#include <stdio.h>
#include <string.h>
static float complex unit = _Complex_I;
static double complex pair = CMPLX(-0.0, 2.5);
static double complex expression = 2.0 + 3.0 * I;
static double complex rounded = 16777217 * I - I;
static int count;
static double read_once(double x) { count++; return x; }
static double complex from_parts(double x, double y) {
    return x + y * (double complex)_Complex_I;
}
int main(void) {
    float f[2];
    double d[2];
    unsigned long long bits[2];
    memcpy(f, &unit, sizeof f);
    memcpy(bits, &pair, sizeof bits);
    if (sizeof(I) != 2 * sizeof(float) || f[0] != 0 || f[1] != 1) return 1;
    if (bits[0] != 0x8000000000000000ULL || bits[1] != 0x4004000000000000ULL) return 2;
    float complex value = CMPLXF(read_once(3.5), read_once(-4));
    memcpy(f, &value, sizeof f);
    if (count != 2 || f[0] != 3.5 || f[1] != -4) return 3;
    double complex result = from_parts(-3.5, 1.25);
    memcpy(d, &result, sizeof d);
    if (d[0] != -3.5 || d[1] != 1.25) return 4;
    result = CMPLX(1.0, -0.0);
    memcpy(bits, &result, sizeof bits);
    if (bits[1] != 0x8000000000000000ULL) return 5;
    if (sizeof(CMPLX(read_once(1), read_once(2))) != sizeof result || count != 2) return 6;
    memcpy(d, &expression, sizeof d);
    if (d[0] != 2 || d[1] != 3) return 7;
    if (!_Generic(I, float _Complex: 1, default: 0)) return 8;
    memcpy(d, &rounded, sizeof d);
    if (d[1] != 16777215.0) return 9;
    printf("ok %d\n", count);
    return 0;
}
"""


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=LOWERING_UNAVAILABLE)
def test_complex_constructors_execute():
    result = compile_and_run_owned_c(CONSTRUCTORS)
    assert (result.returncode, result.stdout, result.stderr) == (0, "ok 2\n", "")


@pytest.mark.parametrize("target", sorted(TARGETS))
def test_complex_constructors_emit_objects(target):
    assert _object(CONSTRUCTORS, target, 2)


@pytest.mark.parametrize("arguments", ("2", "1, 2", "1.0f, 2.0", "1.0, 2.0, 3.0"))
def test_complex_builtin_rejects_invalid_components(arguments):
    with pytest.raises(CodegenError, match="__builtin_complex requires"):
        _object("int f(void) { return sizeof(__builtin_complex(" + arguments + ")); }", LINUX)


GNU_IMAGINARY_LITERALS = r"""
#include <stdio.h>
__complex__ double a = 1.0 + 2.0i;
__complex float b = 3.0f + 4.0iF;
_Complex c = 5.0 - 6.0j;
int main(void) {
    _Complex double x = 0x1.8p1j;
    _Complex float y = .5fi + 1e0jf;
    _Complex double z = 1.25J;
    printf("%d\n", a == 1.0 + 2.0i && b == 3.0f + 4.0Fi && c == 5.0 - 6.0i
          && x == 3.0i && y == 1.5if && z == 1.25i);
    return 0;
}
"""


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=LOWERING_UNAVAILABLE)
@pytest.mark.parametrize("optimize", [False, True])
def test_gnu_imaginary_floating_literals_and_type_aliases(tmp_path, optimize):
    from tests.owned_c_corpus import run_owned_c_corpus
    unit = TranslationUnit("imag.c", str(tmp_path / "imag.c"), GNU_IMAGINARY_LITERALS)
    result = run_owned_c_corpus(CEvaluator(), [unit], timeout=60, optimize=optimize)
    assert (result.returncode, result.stdout, result.stderr) == (0, "1\n", "")


def test_gnu_imaginary_literals_native_and_legacy_parser_agree():
    from pcc.frontends.c.parse.c_parser import CParser
    from pcc.frontends.c.parse.c_parse_driver import CParseDriver
    from pcc.frontends.c.parse.ast_normalize import normalize
    source = "__complex__ double a = 1.0i; __complex float b = 1e0jF; _Complex c = 0x1.8p1J;"
    assert normalize(CParser().parse(source)) == normalize(CParseDriver().parse(source))


GNU_COMPONENTS = r"""
#include <stdio.h>
typedef double _Complex cd;
cd z = 1.0+2.0i;
cd a[2];
cd make(void) { return 3.0+4.0i; }
int main(void) {
 int i=0;
 __real__ a[i++] = 5.0;
 __imag__ a[0] = 6.0;
 __real__ z += 2.0;
 (__imag__ z)++;
 double *r=&__real__ z; *r += 2;
 double *m=&__imag__ a[0]; *m=7;
 if (i != 1 || __real__ a[0]!=5 || __imag__ a[0]!=7 || __real__ z!=5 || __imag__ z!=3) return 1;
 if (__real__ make()!=3 || __imag__ make()!=4) return 2;
 if (sizeof(__real__ z)!=sizeof(double) || _Generic(__imag__ z, double:1, default:0)!=1) return 3;
 int n=8; __real__ n=12; if (n!=12 || __imag__ n++!=0 || n!=13) return 4;
 enum { E=9 }; if (__real__ E!=9 || __imag__ E!=0) return 5;
 float _Complex f=1.0f+2.0fi; float *fp=&__imag__ f; *fp=6.0f;
 if (__real__ f!=1.0f || __imag__ f!=6.0f || sizeof(__imag__ f)!=sizeof(float)) return 6;
 printf("parts-ok\n"); return 0;
}
"""


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=LOWERING_UNAVAILABLE)
@pytest.mark.parametrize("optimize", [False, True])
def test_gnu_component_read_write_address_and_evaluation_once(tmp_path, optimize):
    from tests.owned_c_corpus import run_owned_c_corpus
    unit = TranslationUnit("parts.c", str(tmp_path / "parts.c"), GNU_COMPONENTS)
    result = run_owned_c_corpus(CEvaluator(), [unit], timeout=60, optimize=optimize)
    assert (result.returncode, result.stdout, result.stderr) == (0, "parts-ok\n", "")


@pytest.mark.parametrize("source", ["int f(void){int x=1; __imag__ x=2; return x;}",
    "double *f(void){double x=1; return &__imag__ x;}",
    "int f(void){int x=1; ++__imag__ x; return x;}",
    "int f(void){int *p=0; return __real__ p;}"])
def test_gnu_component_rejects_invalid_lvalues_and_operands(source):
    ev=CEvaluator()
    unit=TranslationUnit("bad.c", "bad.c", source)
    with pytest.raises((CodegenError, SemanticError)):
        ev.compile_translation_units([unit], use_system_cpp=False, use_compile_cache=False)


def test_gnu_component_native_and_legacy_parser_agree():
    from pcc.frontends.c.parse.c_parser import CParser
    from pcc.frontends.c.parse.c_parse_driver import CParseDriver
    from pcc.frontends.c.parse.ast_normalize import normalize
    source = "_Complex double x; int f(void){__real__ x=1.0; return __imag x==0.0;}"
    assert normalize(CParser().parse(source)) == normalize(CParseDriver().parse(source))


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
def test_gnu_x87_component_address_and_rvalue(tmp_path):
    from tests.owned_c_corpus import run_owned_c_corpus
    source=r"""
long double _Complex make(void) { return 3.0L + 4.0iL; }
int main(void) {
    long double _Complex x;
    __real__ x=1.0L; __imag__ x=2.0L;
    long double *p=&__imag__ x; *p=5.0L;
    return __real__ x!=1.0L || __imag__ x!=5.0L || __imag__ make()!=4.0L
        || sizeof(__imag__ x)!=sizeof(long double);
}
"""
    unit=TranslationUnit("parts_x87.c",str(tmp_path/"parts_x87.c"),source)
    result=run_owned_c_corpus(CEvaluator(),[unit],timeout=60)
    assert (result.returncode,result.stdout,result.stderr)==(0,"","")
