"""C constructs that stopped or miscompiled NumPy 2.4.4 sources."""
import pytest

from pcc.backend import BackendUnavailable
from pcc.backend.owned_object_emit import emit_owned_object
from pcc.driver.project import TranslationUnit
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
from pcc.frontends.c.preprocessor import _source_line_records, _source_lines
from pcc.frontends.python.pipeline_targets import host_target_triple
from tests.owned_c_execution import compile_and_run_owned_c

MACOS = "arm64-apple-darwin"
TARGETS = ("x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu", MACOS)
on_macos = pytest.mark.pcc_gate(unavailable=None if host_target_triple() == MACOS else "macOS C library")


def _object(source, target):
    units = CEvaluator(target_triple=target, backend="self").compile_translation_units(
        [TranslationUnit("package_source.c", None, source)],
        use_system_cpp=False, use_compile_cache=False)
    return emit_owned_object(units[0][1], target)


STATIC_LOCALS = r"""
int choose(int branch) {
    if (branch == 0) { static int value = 1; return value++; }
    if (branch == 1) { static int value = 10; return value++; }
    static const char *value[] = {"x", "y", 0};
    return value[0][0] == 'x' && value[2] == 0;
}
int nested(void) {
    static int value = 5;
    { static int value = 7; value++; if (value < 8) return -1; }
    return value++;
}
int sized(int which) {
    if (which) { static const char *names[] = {"a", "b", "c", 0}; return sizeof names / sizeof *names; }
    { static const char *names[] = {"a", 0}; return sizeof names / sizeof *names; }
}
int main(void) {
    if (choose(0) != 1 || choose(0) != 2) return 1;
    if (choose(1) != 10 || choose(1) != 11 || choose(0) != 3) return 2;
    if (!choose(2)) return 3;
    if (nested() != 5 || nested() != 6) return 4;
    if (sized(1) != 4 || sized(0) != 2) return 5;
    return 0;
}
"""


def test_sibling_scopes_keep_separate_static_locals():
    assert compile_and_run_owned_c(STATIC_LOCALS).returncode == 0


@pytest.mark.parametrize("target", TARGETS)
def test_sibling_static_locals_emit_objects(target):
    assert _object(STATIC_LOCALS, target)


def test_block_comment_newline_does_not_end_a_directive():
    source = (
        "#define ONE /* first\n second */ 1\n"
        "#define BODY(x) { /* spliced \\\n * and\n * plain */ \\\n x }\n"
        "/* leading\n*/ #define TWO 2\n"
        "int last;\n"
    )
    records = _source_line_records(source)
    texts = [record.text for record in records]
    assert texts[0].split() == ["#define", "ONE", "1"]
    assert texts[1].split() == ["#define", "BODY(x)", "{", "x", "}"]
    assert [(record.text, record.physical_line) for record in records][-1] == ("int last;", 9)
    assert any(text.split() == ["#define", "TWO", "2"] for text in texts)
    # Outside a directive every physical line is still reported.
    assert _source_lines("int a; /* x\n y */ int b;\n") == ["int a;  ", " int b;"]
    # The same source with a non-ASCII comment takes the byte-scanning path.
    assert _source_lines("#define ONE /* é\n */ 1\n")[0].split() == ["#define", "ONE", "1"]


def test_multiline_comment_in_directives_executes():
    source = r"""
#define ONE /* first
 second */ 1
#define STEP(x) \
    { /* a comment
       * over lines
       */ \
        total += x; \
    }
int line = __LINE__;
int main(void) { int total = 0; STEP(ONE) STEP(2) return total == 3 && line == 10 ? 0 : 1; }
"""
    assert compile_and_run_owned_c(source).returncode == 0


ADDRESS_OF_INDIRECTION = r"""
struct Base { int tag; };
struct Full { struct Base base; int more; };
struct Full object = {{4}, 5};
struct Base *base = &(*(struct Base *)(&object));
struct Full *same = &*&object;
int main(void) { return base->tag == 4 && same == &object ? 0 : 1; }
"""


def test_address_of_indirection_is_an_address_constant():
    assert compile_and_run_owned_c(ADDRESS_OF_INDIRECTION).returncode == 0


@pytest.mark.parametrize("target", TARGETS)
def test_address_of_indirection_emits_objects(target):
    assert _object(ADDRESS_OF_INDIRECTION, target)


AGGREGATE_TLS = r"""
#include <pthread.h>
struct Scratch { int n; double d[40]; char tail[5]; struct Scratch *next; };
static _Thread_local struct Scratch scratch;
static _Thread_local void *freelist[5] = {0};
static _Thread_local double rate = 1.5;
static _Thread_local int values[3] = {1, 2, 3};
static int total(void) {
    return scratch.n + (int)scratch.d[39] + scratch.tail[4] + (freelist[4] != 0)
        + values[2] + (int)(rate * 2) + (scratch.next != 0);
}
static void *worker(void *argument) {
    long before = total();
    scratch.n = 100; scratch.d[39] = 7; scratch.next = &scratch;
    freelist[4] = argument; values[2] = 50; rate = 9;
    return (void *)(before * 1000 + total());
}
int main(void) {
    pthread_t threads[3];
    void *result;
    scratch.n = 5; scratch.tail[4] = 1; values[2] = 9;
    for (int i = 0; i < 3; i++) if (pthread_create(&threads[i], 0, worker, &threads[i])) return 1;
    for (int i = 0; i < 3; i++) {
        pthread_join(threads[i], &result);
        if ((long)result != 6 * 1000 + 100 + 7 + 1 + 50 + 18 + 1) return 2;
    }
    return total() == 5 + 1 + 9 + 3 ? 0 : 3;
}
"""


@on_macos
def test_aggregate_thread_locals_are_separate_per_thread():
    assert compile_and_run_owned_c(AGGREGATE_TLS).returncode == 0


def test_thread_local_aggregate_holds_only_the_address_of_an_ordinary_object():
    source = "%s int shared; static _Thread_local int *slots[2] = {&shared}; int *f(void) { return slots[0]; }"
    assert _object(source % "", MACOS)
    with pytest.raises(BackendUnavailable, match="TLS address"):  # Every thread has its own.
        _object(source % "_Thread_local", MACOS)


@on_macos
def test_macos_math_prototypes_cover_every_real_type():
    source = r"""
    #include <math.h>
    #define SAME(name, value) \
        (_Generic(name(0.5), double: 1) && _Generic(name##f(0.5f), float: 1) \
         && _Generic(name##l(0.5L), long double: 1) \
         && fabs(name(0.5) - (value)) < 1e-12 && fabsf(name##f(0.5f) - (float)(value)) < 1e-6f \
         && fabsl(name##l(0.5L) - (value)) < 1e-12L)
    int main(void) {
        int exponent;
        float whole;
        if (!SAME(sqrt, 0.70710678118654752)) return 1;
        if (!SAME(exp, 1.6487212707001282)) return 2;
        if (!SAME(sin, 0.47942553860420301)) return 3;
        if (!SAME(log1p, 0.40546510810816438)) return 4;
        if (!SAME(expm1, 0.64872127070012815)) return 5;
        if (!SAME(floor, 0.0)) return 6;
        if (powf(2.0f, 3.0f) != 8.0f || hypotl(3.0L, 4.0L) != 5.0L || fmodf(5.5f, 2.0f) != 1.5f) return 7;
        if (frexpf(6.0f, &exponent) != 0.75f || exponent != 3 || ldexpl(0.75L, 3) != 6.0L) return 8;
        if (modff(2.25f, &whole) != 0.25f || whole != 2.0f) return 9;
        if (copysignf(1.0f, -0.0f) != -1.0f || nextafterf(1.0f, 2.0f) <= 1.0f) return 10;
        if (!isgreater(2.0, 1.0) || isless(NAN, 1.0) || !isunordered(NAN, 1.0)) return 11;
        return 0;
    }
    """
    assert compile_and_run_owned_c(source).returncode == 0


@on_macos
def test_macos_floating_environment_reports_exceptions():
    source = r"""
    #include <fenv.h>
    int main(void) {
        volatile double zero = 0.0, result;
        fenv_t saved;
        feclearexcept(FE_ALL_EXCEPT);
        result = 1.0 / zero;
        if (fetestexcept(FE_DIVBYZERO | FE_INVALID) != FE_DIVBYZERO) return 1;
        if (fegetenv(&saved) || feraiseexcept(FE_INVALID) || !fetestexcept(FE_INVALID)) return 2;
        if (fesetenv(&saved) || fetestexcept(FE_INVALID)) return 3;
        if (fesetround(FE_UPWARD) || fegetround() != FE_UPWARD) return 4;
        if (fesetenv(FE_DFL_ENV) || fetestexcept(FE_ALL_EXCEPT) || fegetround() != FE_TONEAREST) return 5;
        return 0;
    }
    """
    assert compile_and_run_owned_c(source).returncode == 0


@on_macos
def test_macos_package_headers_execute():
    source = r"""
    #include <dlfcn.h>
    #include <execinfo.h>
    #include <memory.h>
    #include <stdio.h>
    #include <xlocale.h>
    #include <zlib.h>
    int visible(void) { return 1; }
    int main(void) {
        z_stream stream = {0};
        unsigned char copy[sizeof(stream)];
        if (memcpy(copy, &stream, sizeof(stream)) != copy) return 6;
        if (sizeof(stream) != 112 || offsetof(z_stream, next_out) != 24 ||
            offsetof(z_stream, msg) != 48 || offsetof(z_stream, opaque) != 80) return 5;
        void *frames[4];
        char *end;
        Dl_info info;
        locale_t c = newlocale(LC_ALL_MASK, "C", NULL);
        FILE *out = fdopen(1, "w");
        if (!c || strtold_l("2.5x", &end, c) != 2.5L || *end != 'x' || freelocale(c)) return 1;
        if (backtrace(frames, 4) < 1) return 2;
        if (!dladdr((void *)visible, &info) || !info.dli_fname) return 3;
        if (!out || fputs("descriptor\n", out) < 0 || fflush(out)) return 4;
        return 0;
    }
    """
    result = compile_and_run_owned_c(source)
    assert (result.returncode, result.stdout) == (0, "descriptor\n")


@pytest.mark.parametrize("target,unowned", (
    # The x86-64 runtime owns the exception functions, not rounding control.
    ("x86_64-unknown-linux-gnu", "FE_TONEAREST"),
    ("aarch64-unknown-linux-gnu", "FE_DIVBYZERO"),
))
def test_linux_headers_declare_no_unowned_floating_environment(target, unowned):
    source = f"""
    #include <fenv.h>
    #ifdef {unowned}
    #error no owned provider
    #endif
    int f(void) {{ return 0; }}
    """
    assert _object(source, target)
