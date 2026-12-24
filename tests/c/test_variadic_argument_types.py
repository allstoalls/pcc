"""C17 6.5.2.2: variadic arguments have complete object types."""
import subprocess

import pytest

from pcc.backend.owned_object_emit import emit_owned_object
from pcc.driver.project import TranslationUnit
from pcc.frontends.c.codegen.c_declaration_state import CodegenError
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
from tests.c.test_owned_atomic_scalar_regressions import _run_owned


TARGETS = ("x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu", "arm64-apple-darwin")
INVALID = (
    ("struct O;", "*((struct O *)0)", "incomplete structure or union"),
    ("union O;", "*((union O *)0)", "incomplete structure or union"),
    ("", "(void)0", "void expression"),
    ("void discard(void);", "discard()", "void expression"),
    ("void discard(void);", "(discard(), (void)1)", "void expression"),
    ("void discard(void); int select;", "select ? discard() : discard()", "void expression"),
    ("void (*discard)(void);", "discard()", "void expression"),
    ("", "_Generic(1, int: (void)0, default: 0)", "void expression"),
    ("", "({ (void)0; })", "void expression"),
)


def _compile(source, target, opt):
    evaluator = CEvaluator(target_triple=target, backend="self")
    return evaluator.compile_translation_units(
        [TranslationUnit("args.c", "args.c", source)],
        use_system_cpp=False, frontend_opt_level=opt,
    )[0][1]


@pytest.mark.parametrize("opt", (0, 2))
@pytest.mark.parametrize("target", TARGETS)
@pytest.mark.parametrize("declarations,argument,message", INVALID)
def test_variadic_value_types_are_complete_objects(target, opt, declarations, argument, message):
    source = declarations + " void take(int, ...); int main(void) { take(1, " + argument + "); return 0; }"
    with pytest.raises(CodegenError, match=message):
        _compile(source, target, opt)


@pytest.mark.parametrize("call", ("take(1, (void)0)", "fp(1, (void)0)", "old((void)0)"))
def test_void_value_is_not_an_indirect_or_unprototyped_argument(call):
    source = "void take(int,...); void (*fp)(int,...) = take; void old(); int main(void) { " + call + "; return 0; }"
    with pytest.raises(CodegenError, match="void expression"):
        _compile(source, TARGETS[0], 0)


PROGRAM = r"""
#include <stdarg.h>
struct Opaque;
struct Pair { int left, right; };
static int take(int marker, ...) {
    va_list ap;
    va_start(ap, marker);
    struct Pair pair = va_arg(ap, struct Pair);
    struct Opaque *opaque = va_arg(ap, struct Opaque *);
    int *array = va_arg(ap, int *);
    int narrow = va_arg(ap, int);
    double promoted = va_arg(ap, double);
    va_end(ap);
    return marker + pair.left + pair.right + (opaque == (void *)0)
        + array[0] + narrow + (int)promoted;
}
int main(void) {
    struct Pair pair = {11, 12};
    struct Opaque *opaque = 0;
    int array[] = {4, 9};
    return take(3, pair, opaque, array, (unsigned char)6, (float)5.0);
}
"""


VOID_CONTEXTS = r"""
#include <stdarg.h>
static int observed;
static void tick(int n) { observed += n; }
static int take(int marker, ...) {
    va_list ap;
    va_start(ap, marker);
    int value = va_arg(ap, int);
    va_end(ap);
    return value;
}
int main(void) {
    volatile int choose = 1;
    (void)tick(1);
    (void)(tick(2), 123);
    choose ? tick(3) : tick(99);
    int a = (tick(4), 5);
    int b = take(0, (tick(6), 7));
    void (*fp)(int) = tick;
    fp(2);
    return observed + a + b + 12;
}
"""


@pytest.mark.parametrize("source", (PROGRAM, VOID_CONTEXTS), ids=("promotions", "valid-void-contexts"))
@pytest.mark.parametrize("opt", (0, 2))
@pytest.mark.parametrize("target", TARGETS)
def test_valid_variadic_types_still_emit_owned_objects(target, opt, source, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("owned compilation invoked an external tool")

    monkeypatch.setattr(subprocess, "Popen", forbidden)
    ir = _compile(source, target, opt)
    assert emit_owned_object(ir, target)


@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
@pytest.mark.parametrize("source", (PROGRAM, VOID_CONTEXTS), ids=("promotions", "valid-void-contexts"))
def test_valid_variadic_values_obey_the_native_abi(source, tmp_path, monkeypatch):
    result = _run_owned(source, tmp_path, monkeypatch)
    assert (result.returncode, result.stdout, result.stderr) == (42, "", "")
