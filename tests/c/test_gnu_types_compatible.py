"""GNU type-compatibility operands are compile-time and preserve pointee types."""
import platform
import subprocess
import sys

import pytest

from pcc.frontends.c.evaluator.c_evaluator import CEvaluator, _normalize_simple_typeof_identifiers
from pcc.driver.project import TranslationUnit
from pcc.frontends.c.parse.ast_normalize import normalize
from pcc.frontends.c.parse.c_parse_driver import CParseDriver
from pcc.frontends.c.parse.c_parser import CParser
from tests.c.test_owned_atomic_scalar_regressions import TARGETS, _object, _forbid_process, _run_owned

# The C11 static-assert and GCC unconstify branches from PostgreSQL 17.4
# src/include/c.h. The reduced callers below preserve their real operand forms.
UNCONSTIFY = r"""
#define true 1
#define StaticAssertStmt(condition, errmessage) \
    do { _Static_assert(condition, errmessage); } while(0)
#define StaticAssertExpr(condition, errmessage) \
    ((void) ({ StaticAssertStmt(condition, errmessage); true; }))
#define unconstify(underlying_type, expr) \
    (StaticAssertExpr(__builtin_types_compatible_p(__typeof(expr), const underlying_type), \
                      "wrong cast"), \
     (underlying_type) (expr))
"""
PG_SOURCE = UNCONSTIFY + r"""
typedef struct PGresult { int code; } PGresult;
static const PGresult OOM_result = {42};
static const char oom_buffer[1] = {42};
static const char *const oom_buffer_ptr = oom_buffer;
int f(const char *buf) { return unconstify(char *, buf)[0]; }
int main(void) {
    PGresult *res = unconstify(PGresult *, &OOM_result);
    char *buf = unconstify(char *, oom_buffer_ptr);
    if (res->code != 42 || buf[0] != 42 || f("*") != 42) return 1;
    return 42;
}
"""

TYPE_SOURCE = r"""
#define COMPAT(a,b) __builtin_types_compatible_p(a,b)
typedef const int CI;
typedef int A[3];
typedef int Fn(void);
static int counter;
static char byte;
static int bump(void) { ++counter; return counter; }
static int array[3];
static const int *ptr;
int shadow;
static int shadow_check(double shadow) { return COMPAT(typeof(shadow), double); }
struct Nominal { int value; };
typedef struct Nominal Outer;
static int nominal_check(void) {
    struct Nominal { int value; };
    _Static_assert(!COMPAT(struct Nominal, Outer), "scope-distinct tag identity");
    return 1;
}
_Static_assert(sizeof(signed) == sizeof(int), "signed storage");
_Static_assert(COMPAT(const int, int), "top-level qualification");
_Static_assert(COMPAT(signed, int), "signed int spelling");
_Static_assert(COMPAT(unsigned, unsigned int), "unsigned int spelling");
_Static_assert(!COMPAT(int, unsigned), "signedness");
_Static_assert(COMPAT(CI, int), "typedef qualification");
_Static_assert(!COMPAT(CI *, int *), "typedef pointee qualification");
_Static_assert(COMPAT(int *const, int *), "qualified pointer");
_Static_assert(!COMPAT(int *const *, int **), "nested qualified pointer");
_Static_assert(COMPAT(const A, A), "qualified array");
_Static_assert(!COMPAT(const A *, A *), "nested qualified array");
_Static_assert(COMPAT(__typeof(array), int[3]), "array identity");
_Static_assert(!COMPAT(typeof(array), int *), "no top array decay");
_Static_assert(!COMPAT(typeof(array), int[4]), "array bound");
_Static_assert(COMPAT(__typeof__(&array), int (*)[3]), "pointer to array");
_Static_assert(!COMPAT(__typeof__(&array), const int (*)[3]), "nested array element qualifier");
_Static_assert(COMPAT(__typeof(ptr), const int *), "pointee type");
_Static_assert(!COMPAT(__typeof(ptr), int *), "pointee type negative");
_Static_assert(COMPAT(__typeof(*ptr), int), "indirection");
_Static_assert(COMPAT(__typeof(int *), int *), "typeof type name");
_Static_assert(COMPAT(__typeof(bump), Fn), "function identity");
_Static_assert(COMPAT(typeof(&bump), int (*)(void)), "function pointer");
_Static_assert(!COMPAT(typeof(&bump), int (*)(int)), "function parameter difference");
_Static_assert(COMPAT(int(const int), int(int)), "parameter qualification");
_Static_assert(COMPAT(const int(void), int(void)), "return qualification");
_Static_assert(COMPAT(typeof(++counter), int), "unevaluated increment");
_Static_assert(COMPAT(typeof(byte++), char), "incdec without promotion");
_Static_assert(COMPAT(__typeof__(bump()), int), "unevaluated call");
_Static_assert(COMPAT(__typeof((int)__builtin_types_compatible_p(__typeof(bump()),int)), int), "nested query");
enum { matches = COMPAT(int, const int) };
int main(void) {
    if (!COMPAT(__typeof(counter++), int) || !COMPAT(__typeof(bump()), int)) return 1;
    if (COMPAT(__typeof(ptr), int *) || matches != 1) return 2;
    if (counter != 0 || byte != 0 || !shadow_check(0.0) || !nominal_check()) return 3;
    return 42;
}
"""


def _compile(source, target=TARGETS[0]):
    return CEvaluator(target_triple=target, backend="self").compile_translation_units(
        [TranslationUnit("types.c", "types.c", source)], use_system_cpp=False,
        frontend_opt_level=0, use_compile_cache=False,
    )[0][1]


@pytest.mark.parametrize("target", TARGETS)
@pytest.mark.parametrize("source", [PG_SOURCE, TYPE_SOURCE], ids=["postgres-forms", "type-controls"])
def test_gnu_types_compatible_emits_owned_object(target, source, monkeypatch):
    monkeypatch.setattr(subprocess, "Popen", _forbid_process)
    ir = _compile(source, target)
    assert "@__builtin_types_compatible_p" not in ir
    assert _object(source, target)


@pytest.mark.pcc_gate(probe=lambda: sys.platform == "linux" and platform.machine() == "x86_64")
@pytest.mark.parametrize("source", [PG_SOURCE, TYPE_SOURCE], ids=["postgres-forms", "type-controls"])
def test_gnu_types_compatible_native(source, tmp_path, monkeypatch):
    result = _run_owned(source, tmp_path, monkeypatch)
    assert (result.returncode, result.stdout, result.stderr) == (42, "", "")


@pytest.mark.parametrize("body", [
    "const int value=1; int f(void){return *unconstify(char *, &value);}",
    "int value=1; int f(void){return *unconstify(int *, &value);}",
])
def test_postgres_unconstify_rejects_wrong_cast(body):
    with pytest.raises(Exception, match="_Static_assert failed: wrong cast"):
        _compile(UNCONSTIFY + body)


@pytest.mark.parametrize("source,diagnostic", [
    ("int f(int n){int a[n];return __builtin_types_compatible_p(typeof(a),int[3]);}",
     "variably modified or incomplete arrays"),
    ("int f(void){return __builtin_types_compatible_p(typeof(missing),int);}",
     "[Uu]ndeclared|[Uu]ndefined|[Uu]nknown|Cannot infer"),
    ("int f(int x){return __builtin_types_compatible_p(typeof(x+2),int);}",
     "unsupported GNU typeof expression type"),
    ("int f(void){const int x=1;return __builtin_types_compatible_p(typeof(++x),int);}",
     "unsupported GNU typeof increment operand"),
    ("int f(void){return __builtin_types_compatible_p(typeof(++1),int);}",
     "unsupported GNU typeof increment operand"),
    ("enum E{A}; int f(void){return __builtin_types_compatible_p(enum E,unsigned);}",
     "unsupported GNU type compatibility operand: enum"),
    ("int f(void){return __builtin_types_compatible_p(int[],int[3]);}",
     "variably modified or incomplete arrays"),
])
def test_unsupported_gnu_type_operands_fail_closed(source, diagnostic):
    with pytest.raises(Exception, match=diagnostic):
        _compile(source)


def test_frozen_native_and_fresh_ply_grammar_agree(tmp_path):
    source = "typedef int I; I a; int f(void){return __builtin_types_compatible_p(__typeof(a), typeof(I));}"
    ply = CParser(lex_optimize=False, yacc_optimize=False, taboutputdir=str(tmp_path))
    assert normalize(CParseDriver().parse(source)) == normalize(ply.parse(source))


def test_scope_queries_are_not_guessed_by_legacy_declaration_normalizer():
    source = ("int value;\n"
              "int f(double value) {return __builtin_types_compatible_p(\n"
              "  __typeof(value), typeof(double));}\n"
              "typeof(value) legacy;\n")
    normalized = _normalize_simple_typeof_identifiers(source)
    assert "__typeof(value), typeof(double)" in normalized
    assert "int legacy;" in normalized
    # Literal parentheses and quoted builtin names do not consume query spans.
    source = 'int value;\nconst char *text = "__builtin_types_compatible_p(";\ntypeof(value) legacy;\n'
    assert "int legacy;" in _normalize_simple_typeof_identifiers(source)
